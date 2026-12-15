import json
import logging
import time
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlmodel import Session, select
from standardwebhooks.webhooks import Webhook, WebhookVerificationError

from app.config import Settings, get_settings
from app.database import get_session
from app.loyalty_engine import LoyaltyEngine
from app.models import (
    AuditEvent,
    Cliente,
    EstadoOrden,
    LedgerPuntos,
    NegocioConfig,
    Orden,
    utc_now,
)
from app.schemas import WebhookAckResponse
from app.ws_manager import ConnectionManager

logger = logging.getLogger("peypoints.webhooks")

SUPPORTED_PAYMENT_EVENTS = {
    "codi.pn.payment_received",
    "codi.qr.payment_received",
}

EXPIRED_EVENTS = {
    "codi.pn.expired",
    "codi.qr.expired",
}


def verify_standard_webhook_request(
    raw_body: bytes,
    headers: dict[str, str],
    secret: str,
    tolerance_seconds: int = 300,
) -> dict[str, Any]:
    """Verifica firma HMAC-SHA256 y ventana anti-replay siguiendo Standard Webhooks."""
    normalized_headers = {k.lower(): v for k, v in headers.items()}
    wh_id = normalized_headers.get("webhook-id")
    wh_timestamp = normalized_headers.get("webhook-timestamp")
    wh_signature = normalized_headers.get("webhook-signature")

    if not wh_id or not wh_timestamp or not wh_signature:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Faltan cabeceras requeridas: webhook-id, webhook-timestamp, webhook-signature.",
        )

    try:
        ts_int = int(wh_timestamp)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cabecera webhook-timestamp inválida.",
        ) from exc

    now_epoch = int(time.time())
    if abs(now_epoch - ts_int) > tolerance_seconds:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Webhook rechazado por tolerancia de timestamp (posible replay attack).",
        )

    try:
        wh = Webhook(secret)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "Configuración inválida de PEY_WEBHOOK_SECRET "
                "(debe ser Base64 válido con prefijo whsec_)."
            ),
        ) from exc

    try:
        parsed = wh.verify(
            raw_body,
            {
                "webhook-id": wh_id,
                "webhook-timestamp": wh_timestamp,
                "webhook-signature": wh_signature,
            },
        )
    except WebhookVerificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Firma criptográfica de webhook inválida: {exc}",
        ) from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El cuerpo del webhook no es JSON válido.",
        ) from exc

    if not isinstance(parsed, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El payload del webhook debe ser un objeto JSON.",
        )
    return parsed


def _parse_date_paid(raw_value: Any) -> datetime:
    if isinstance(raw_value, (int, float)):
        epoch = raw_value / 1000.0 if raw_value > 1e12 else float(raw_value)
        return datetime.fromtimestamp(epoch, tz=UTC)
    if isinstance(raw_value, str) and raw_value.strip():
        try:
            iso_str = raw_value.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(iso_str)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        except ValueError:
            pass
    return utc_now()


def _to_cents(raw_amount: Any) -> int | None:
    """Convierte un monto numérico a centavos enteros exactos o retorna None si es inválido."""
    if raw_amount is None or isinstance(raw_amount, bool):
        return None
    try:
        dec = Decimal(str(raw_amount))
        if not dec.is_finite() or dec <= Decimal("0"):
            return None
        return int((dec * 100).to_integral_value(rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _find_orden_for_webhook(
    session: Session,
    *,
    pey_tx_id: str | None,
    codi_qr_id: str | None,
    order_ref: str | None,
) -> Orden | None:
    """Localiza una orden por transactionId actual, codiQrId, historial previo o num_ref."""
    for candidate_tx in (pey_tx_id, codi_qr_id):
        if candidate_tx:
            orden = session.exec(
                select(Orden).where(Orden.pey_transaction_id == candidate_tx)
            ).first()
            if orden:
                return orden

    if order_ref:
        orden = session.exec(select(Orden).where(Orden.num_ref == order_ref)).first()
        if orden:
            return orden

    # Búsqueda en transacciones_previas para detectar pagos de solicitudes reenviadas (N3).
    candidates = {tx for tx in (pey_tx_id, codi_qr_id) if tx}
    if candidates:
        recent_orders = session.exec(
            select(Orden).order_by(Orden.id.desc()).limit(200)  # type: ignore[union-attr]
        ).all()
        for item in recent_orders:
            prev_list = item.transacciones_previas or []
            if any(tx in prev_list for tx in candidates):
                return item

    return None


def _mask_phone(telefono: str) -> str:
    if len(telefono) >= 4:
        return f"******{telefono[-4:]}"
    return "******"


async def process_verified_pey_event(
    *,
    payload: dict[str, Any],
    raw_body_str: str,
    session: Session,
    ws_manager: ConnectionManager,
) -> WebhookAckResponse:
    """Procesa de forma idempotente y segura un evento verificado de Pey."""
    event_type = str(payload.get("type") or payload.get("event") or "").strip()
    raw_data = payload.get("data")
    data_obj: dict[str, Any] = raw_data if isinstance(raw_data, dict) else payload

    raw_meta = data_obj.get("metadata")
    metadata: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    raw_ext_meta = metadata.get("externalMetadata")
    ext_meta: dict[str, Any] = raw_ext_meta if isinstance(raw_ext_meta, dict) else {}

    tx_id_raw = (
        data_obj.get("transactionId")
        or data_obj.get("transaction_id")
        or data_obj.get("pey_transaction_id")
        or payload.get("transactionId")
    )
    pey_tx_id = str(tx_id_raw) if tx_id_raw else None

    codi_qr_id_raw = (
        data_obj.get("codiQrId")
        or data_obj.get("codiPnId")
        or payload.get("codiQrId")
        or payload.get("codiPnId")
        or metadata.get("codiQrId")
        or metadata.get("codiPnId")
    )
    codi_qr_id = str(codi_qr_id_raw) if codi_qr_id_raw else None

    order_ref_raw = (
        data_obj.get("reference")
        or ext_meta.get("order_ref")
        or metadata.get("order_ref")
        or data_obj.get("numRef")
        or payload.get("numRef")
    )
    order_ref = str(order_ref_raw) if order_ref_raw else None

    if event_type in EXPIRED_EVENTS:
        orden_exp = _find_orden_for_webhook(
            session,
            pey_tx_id=pey_tx_id,
            codi_qr_id=codi_qr_id,
            order_ref=order_ref,
        )
        if orden_exp and orden_exp.estado == EstadoOrden.PENDING.value:
            orden_exp.estado = EstadoOrden.EXPIRED.value
            orden_exp.raw_webhook_payload = raw_body_str
            session.add(orden_exp)
            session.commit()
        return WebhookAckResponse(received=True, idempotent_processed=True, detail="expired_event")

    if event_type not in SUPPORTED_PAYMENT_EVENTS:
        logger.info("Evento Pey ignorado (no soportado): %s", event_type)
        return WebhookAckResponse(
            received=True,
            idempotent_processed=True,
            detail=f"ignored_event:{event_type}",
        )

    orden = _find_orden_for_webhook(
        session,
        pey_tx_id=pey_tx_id,
        codi_qr_id=codi_qr_id,
        order_ref=order_ref,
    )

    # Riesgo #3: si la orden no existe, responder 200 y registrar para evitar reintentos infinitos.
    if not orden:
        logger.warning(
            "Webhook recibido para orden inexistente (tx=%s, qr=%s, ref=%s).",
            pey_tx_id,
            codi_qr_id,
            order_ref,
        )
        return WebhookAckResponse(
            received=True,
            idempotent_processed=False,
            detail="order_not_found",
        )

    if orden.estado == EstadoOrden.AWAITING_CONFIRMATION.value:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La orden aún no fue confirmada en caja para cobro CoDi.",
        )

    effective_tx_id = pey_tx_id or orden.pey_transaction_id
    if not effective_tx_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El webhook no contiene transactionId ni la orden posee pey_transaction_id.",
        )

    # B3: validación estricta del monto pagado contra el monto de la orden (en centavos exactos).
    raw_amount = (
        data_obj.get("amount") if data_obj.get("amount") is not None else payload.get("amount")
    )
    paid_cents = _to_cents(raw_amount)
    expected_cents = _to_cents(orden.monto_mxn)
    if paid_cents is None or expected_cents is None or paid_cents != expected_cents:
        logger.error(
            "Monto de webhook rechazado para orden=%s: esperado=%s MXN, recibido=%s",
            orden.num_ref,
            orden.monto_mxn,
            raw_amount,
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "El monto pagado en el webhook no coincide con el monto de la orden "
                f"(esperado: ${orden.monto_mxn}, recibido: {raw_amount})."
            ),
        )

    # Chequeo 1 de idempotencia: exactamente el mismo pey_transaction_id ya procesado.
    existing_tx_ledger = session.exec(
        select(LedgerPuntos).where(LedgerPuntos.pey_transaction_id == effective_tx_id)
    ).first()
    if existing_tx_ledger:
        logger.info("Webhook duplicado ignorado idempotentemente tx=%s", effective_tx_id)
        return WebhookAckResponse(received=True, idempotent_processed=True)

    # B4 + N3: si la orden ya está PAID/REWARDED o ya tiene asiento en ledger con otro tx_id,
    # bloquear premio múltiple y emitir alerta de doble cobro.
    existing_order_ledger = session.exec(
        select(LedgerPuntos).where(LedgerPuntos.orden_id == orden.id)
    ).first()
    if (
        orden.estado in {EstadoOrden.PAID.value, EstadoOrden.REWARDED.value}
        or existing_order_ledger is not None
    ):
        prev_txs = list(orden.transacciones_previas or [])
        if effective_tx_id not in prev_txs:
            prev_txs.append(effective_tx_id)
        orden.transacciones_previas = prev_txs
        orden.doble_cobro_detectado = True
        session.add(orden)
        session.add(
            AuditEvent(
                negocio_id=orden.negocio_id,
                tipo="OPERACION",
                accion="DOBLE_COBRO_DETECTADO",
                referencia=orden.num_ref,
                estado="WARN",
                detalle=(
                    "Segundo pago CoDi detectado para orden ya liquidada "
                    f"(${orden.monto_mxn:.2f} MXN)."
                ),
                metadata_json={"pey_transaction_id_duplicado": effective_tx_id},
            )
        )
        session.commit()

        logger.warning(
            "DOBLE COBRO DETECTADO en orden=%s: tx_original=%s, tx_duplicado=%s",
            orden.num_ref,
            orden.pey_transaction_id,
            effective_tx_id,
        )
        await ws_manager.broadcast_json(
            {
                "evento": "DOBLE_COBRO_DETECTADO",
                "data": {
                    "num_ref": orden.num_ref,
                    "pey_transaction_id_duplicado": effective_tx_id,
                    "monto_mxn": float(orden.monto_mxn),
                    "mensaje": (
                        "Se detectó un segundo pago CoDi para una orden ya liquidada. "
                        "No se otorgó recompensa duplicada; verificar devolución con el cliente."
                    ),
                    "timestamp": utc_now().isoformat().replace("+00:00", "Z"),
                },
            },
            negocio_id=orden.negocio_id,
        )
        return WebhookAckResponse(
            received=True,
            idempotent_processed=True,
            detail="already_rewarded_double_payment_alert",
        )

    cliente = session.get(Cliente, orden.cliente_id)
    negocio = session.get(NegocioConfig, orden.negocio_id)
    if not cliente or not negocio:
        logger.error("Cliente o negocio inexistente para orden=%s", orden.num_ref)
        return WebhookAckResponse(
            received=True,
            idempotent_processed=False,
            detail="order_relations_missing",
        )

    # Transición PENDING/EXPIRED/FAILED -> PAID
    orden.pey_transaction_id = effective_tx_id
    orden.estado = EstadoOrden.PAID.value
    orden.date_paid = _parse_date_paid(data_obj.get("datePaid") or data_obj.get("date_paid"))
    orden.raw_webhook_payload = raw_body_str
    session.add(orden)
    session.flush()

    # Ejecución atómica del motor de lealtad (PAID -> REWARDED)
    asiento, nuevo_cupon, created = LoyaltyEngine.procesar_beneficio_con_cupon(
        session=session,
        orden=orden,
        cliente=cliente,
        negocio=negocio,
    )

    if not created:
        return WebhookAckResponse(received=True, idempotent_processed=True)

    # B7: payload WebSocket sanitizado sin raw_audit_payload ni datos bancarios/CLABE.
    ws_payload = {
        "evento": "PAGO_CONFIRMADO",
        "data": {
            "num_ref": orden.num_ref,
            "pey_transaction_id": effective_tx_id,
            "cliente": cliente.nombre,
            "telefono_masked": _mask_phone(cliente.telefono),
            "monto_mxn": float(orden.monto_mxn),
            "estado": orden.estado,
            "beneficio_otorgado": asiento.beneficio_otorgado,
            "ahorro_comision_mxn": float(asiento.ahorro_comision_mxn),
            "nuevo_cupon": nuevo_cupon,
            "timestamp": (orden.date_paid or utc_now()).isoformat().replace("+00:00", "Z"),
        },
    }

    sent_clients = await ws_manager.broadcast_json(ws_payload, negocio_id=orden.negocio_id)
    session.add(
        AuditEvent(
            negocio_id=orden.negocio_id,
            tipo="RECOMPENSA",
            accion="PAGO_CONFIRMADO",
            referencia=orden.num_ref,
            estado="OK",
            detalle=(
                f"Pago CoDi confirmado (${orden.monto_mxn:.2f} MXN). "
                f"{asiento.beneficio_otorgado}"
            )[:255],
            metadata_json={
                "pey_transaction_id": effective_tx_id,
                "monto_mxn": float(orden.monto_mxn),
                "nuevo_cupon": nuevo_cupon,
            },
        )
    )
    if sent_clients > 0:
        orden.notification_sent = True
        session.add(orden)
    session.commit()

    return WebhookAckResponse(received=True, idempotent_processed=True)


def create_webhooks_router(ws_manager: ConnectionManager) -> APIRouter:
    """Construye el router de webhooks con acceso al ConnectionManager de WebSockets."""
    router = APIRouter(tags=["Webhooks"])

    @router.post("/webhooks/pey", response_model=WebhookAckResponse)
    async def receive_pey_webhook(
        request: Request,
        session: Session = Depends(get_session),
        settings: Settings = Depends(get_settings),
    ) -> WebhookAckResponse:
        raw_body = await request.body()
        payload = verify_standard_webhook_request(
            raw_body=raw_body,
            headers=dict(request.headers),
            secret=settings.pey_webhook_secret,
            tolerance_seconds=settings.pey_webhook_tolerance_seconds,
        )
        return await process_verified_pey_event(
            payload=payload,
            raw_body_str=raw_body.decode("utf-8", errors="replace"),
            session=session,
            ws_manager=ws_manager,
        )

    return router
