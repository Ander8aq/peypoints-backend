import json
import logging
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlmodel import Session, select
from standardwebhooks.webhooks import Webhook, WebhookVerificationError

from app.config import Settings, get_settings
from app.database import get_session
from app.loyalty_engine import LoyaltyEngine
from app.models import (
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
        # Soporta epoch en segundos o milisegundos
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


async def process_verified_pey_event(
    *,
    payload: dict[str, Any],
    raw_body_str: str,
    session: Session,
    ws_manager: ConnectionManager,
) -> WebhookAckResponse:
    """Procesa de forma idempotente un evento verificado de Pey."""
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

    codi_qr_id_raw = data_obj.get("codiQrId") or payload.get("codiQrId")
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
        orden_exp = None
        for candidate_tx in (pey_tx_id, codi_qr_id):
            if candidate_tx:
                orden_exp = session.exec(
                    select(Orden).where(Orden.pey_transaction_id == candidate_tx)
                ).first()
                if orden_exp:
                    break
        if not orden_exp and order_ref:
            orden_exp = session.exec(select(Orden).where(Orden.num_ref == order_ref)).first()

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

    # Localizar orden por transactionId, codiQrId o num_ref (incluyendo externalMetadata)
    orden: Orden | None = None
    for candidate_tx in (pey_tx_id, codi_qr_id):
        if candidate_tx:
            orden = session.exec(
                select(Orden).where(Orden.pey_transaction_id == candidate_tx)
            ).first()
            if orden:
                break
    if not orden and order_ref:
        orden = session.exec(select(Orden).where(Orden.num_ref == order_ref)).first()

    if not orden:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada para el webhook recibido.",
        )

    effective_tx_id = pey_tx_id or orden.pey_transaction_id
    if not effective_tx_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El webhook no contiene transactionId ni la orden posee pey_transaction_id.",
        )

    # Chequeo de idempotencia estricta en ledger_puntos
    existing_ledger = session.exec(
        select(LedgerPuntos).where(LedgerPuntos.pey_transaction_id == effective_tx_id)
    ).first()
    if existing_ledger:
        logger.info("Webhook duplicado ignorado idempotentemente tx=%s", effective_tx_id)
        return WebhookAckResponse(received=True, idempotent_processed=True)

    cliente = session.get(Cliente, orden.cliente_id)
    negocio = session.get(NegocioConfig, orden.negocio_id)
    if not cliente or not negocio:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cliente o negocio asociado a la orden no existe.",
        )

    # Transición PENDING/EXPIRED -> PAID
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

    ws_payload = {
        "evento": "PAGO_CONFIRMADO",
        "data": {
            "num_ref": orden.num_ref,
            "pey_transaction_id": effective_tx_id,
            "cliente": cliente.nombre,
            "telefono": cliente.telefono,
            "monto_mxn": orden.monto_mxn,
            "estado": orden.estado,
            "beneficio_otorgado": asiento.beneficio_otorgado,
            "ahorro_comision_mxn": asiento.ahorro_comision_mxn,
            "nuevo_cupon": nuevo_cupon,
            "timestamp": (orden.date_paid or utc_now()).isoformat().replace("+00:00", "Z"),
            "raw_audit_payload": payload,
        },
    }

    sent_clients = await ws_manager.broadcast_json(ws_payload)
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
