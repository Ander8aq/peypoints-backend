import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from sqlmodel import Session, select
from standardwebhooks.webhooks import Webhook

from app.config import Settings, get_settings
from app.database import get_session, init_db
from app.models import (
    CanalCobro,
    Cliente,
    EstadoOrden,
    LedgerPuntos,
    ModoLealtad,
    NegocioConfig,
    Orden,
    RecompensasCanjeadas,
)
from app.pey_client import PeyAPIError, PeyChargeResult, PeyClient
from app.schemas import (
    CanjearCuponResponse,
    ClienteExpedienteResponse,
    CobrarRequest,
    CobrarResponse,
    CuponActivoResponse,
    HistorialPagoItem,
    NegocioConfigResponse,
    NegocioConfigUpdateRequest,
    OrdenResumenResponse,
    ProductoCatalogo,
    ProgresoCliente,
    ReenviarResponse,
)
from app.webhooks import create_webhooks_router, process_verified_pey_event
from app.ws_manager import ConnectionManager

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("peypoints.api")

ws_manager = ConnectionManager()
pey_client = PeyClient(settings=settings)

CATALOGO_PRODUCTOS: list[ProductoCatalogo] = [
    ProductoCatalogo(
        id="prod-americano",
        nombre="Americano",
        precio_mxn=45.00,
        descripcion="Café americano de especialidad 12 oz",
    ),
    ProductoCatalogo(
        id="prod-latte",
        nombre="Latte Sin Culpa",
        precio_mxn=65.00,
        descripcion="Espresso doble con leche vaporizada 12 oz",
    ),
    ProductoCatalogo(
        id="prod-flat-white",
        nombre="Flat White",
        precio_mxn=70.00,
        descripcion="Doble ristretto con microespuma sedosa 8 oz",
    ),
    ProductoCatalogo(
        id="prod-test-token",
        nombre="Test Token CoDi",
        precio_mxn=0.01,
        descripcion="Cargo real de prueba $0.01 MXN para validación CoDi/Banxico",
    ),
]


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Inicializa base de datos y pool HTTP de Pey al arrancar."""
    init_db()
    await pey_client.startup()
    logger.info(
        "PeyPoints Backend iniciado (env=%s, pey_mode=%s)",
        settings.app_env,
        settings.pey_mode,
    )
    try:
        yield
    finally:
        await pey_client.shutdown()
        logger.info("PeyPoints Backend detenido.")


app = FastAPI(
    title="PeyPoints / Lealtad CoDi API",
    description=(
        "Core Backend transaccional para cobros CoDi vía Pey, validación criptográfica "
        "de Standard Webhooks, Motor de Lealtad configurable y WebSockets en tiempo real."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

_cors_origins = settings.cors_origins_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=("*" not in _cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def telemetry_middleware(request: Request, call_next):
    """Registra latencia por endpoint y propaga X-Request-ID."""
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
    logger.info(
        "req_id=%s %s %s -> %s (%.2f ms)",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response


app.include_router(create_webhooks_router(ws_manager))


def _ensure_default_negocio(session: Session, negocio_id: int) -> NegocioConfig:
    negocio = session.get(NegocioConfig, negocio_id)
    if negocio:
        return negocio

    # Si no existe aún (ej. arranque limpio sin correr seed.py), crea el comercio base.
    negocio = NegocioConfig(
        id=negocio_id,
        nombre_negocio="Sin Culpa Coffee & Bakery",
        modo_lealtad=ModoLealtad.VISITS.value,
        regla_json={
            "visitas_meta": 5,
            "monto_minimo_ticket": 0.01,
            "premio_descripcion": "Bebida Gratis de 12 oz",
        },
        activo=True,
    )
    session.add(negocio)
    session.commit()
    session.refresh(negocio)
    return negocio


def _generate_num_ref() -> str:
    date_part = datetime.now(UTC).strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:6].upper()
    return f"REF-SIN-{date_part}-{suffix}"


async def _dispatch_pey_charge(
    *,
    canal: CanalCobro,
    telefono: str,
    monto_mxn: float,
    concepto: str,
    num_ref: str,
) -> PeyChargeResult:
    try:
        if canal == CanalCobro.PN:
            return await pey_client.create_push_notification(
                phone_number=telefono,
                amount_mxn=monto_mxn,
                concept=concepto,
                order_ref=num_ref,
            )
        return await pey_client.create_qr_charge(
            amount_mxn=monto_mxn,
            concept=concepto,
            order_ref=num_ref,
        )
    except PeyAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"message": exc.message, "pey_detail": exc.detail},
        ) from exc


@app.get("/health", tags=["Sistema"])
def healthcheck(session: Session = Depends(get_session)) -> dict[str, object]:
    """Verifica conectividad con la base de datos y estado del servicio."""
    negocio_count = len(session.exec(select(NegocioConfig)).all())
    db_backend = session.get_bind().dialect.name
    return {
        "status": "ok",
        "service": settings.app_name,
        "pey_mode": settings.pey_mode,
        "db_backend": db_backend,
        "ws_connections": ws_manager.active_count,
        "negocios_configurados": negocio_count,
    }


@app.post(
    "/api/ordenes/cobrar",
    response_model=CobrarResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Órdenes"],
)
async def cobrar_orden(
    payload: CobrarRequest,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> CobrarResponse:
    """Inicia el ciclo transaccional con CoDi a través de Pey."""
    negocio_id = payload.negocio_id or app_settings.default_negocio_id
    negocio = _ensure_default_negocio(session, negocio_id)

    cliente = session.exec(
        select(Cliente).where(Cliente.telefono == payload.telefono)
    ).first()
    if not cliente:
        cliente = Cliente(
            telefono=payload.telefono,
            nombre=payload.nombre_cliente or f"Cliente {payload.telefono[-4:]}",
        )
        session.add(cliente)
        session.commit()
        session.refresh(cliente)

    num_ref = _generate_num_ref()
    orden = Orden(
        num_ref=num_ref,
        negocio_id=negocio.id,  # type: ignore[arg-type]
        cliente_id=cliente.id,  # type: ignore[arg-type]
        monto_mxn=round(payload.monto_mxn, 2),
        canal=payload.canal.value,
        estado=EstadoOrden.PENDING.value,
    )
    session.add(orden)
    session.commit()
    session.refresh(orden)

    try:
        pey_result = await _dispatch_pey_charge(
            canal=payload.canal,
            telefono=cliente.telefono,
            monto_mxn=orden.monto_mxn,
            concepto=payload.concepto,
            num_ref=orden.num_ref,
        )
    except HTTPException:
        orden.estado = EstadoOrden.EXPIRED.value
        session.add(orden)
        session.commit()
        raise

    orden.pey_transaction_id = pey_result.pey_transaction_id
    session.add(orden)
    session.commit()
    session.refresh(orden)

    mensaje = (
        "Notificación Push CoDi despachada al dispositivo del cliente."
        if payload.canal == CanalCobro.PN
        else "Código QR CoDi generado para escaneo en caja."
    )

    return CobrarResponse(
        status="success",
        num_ref=orden.num_ref,
        pey_transaction_id=pey_result.pey_transaction_id,
        estado=orden.estado,
        canal=orden.canal,
        qr_data=pey_result.qr_data,
        mensaje=mensaje,
    )


@app.post(
    "/api/ordenes/{num_ref}/reenviar",
    response_model=ReenviarResponse,
    tags=["Órdenes"],
)
async def reenviar_orden(
    num_ref: str,
    session: Session = Depends(get_session),
) -> ReenviarResponse:
    """Reemite ante Pey una orden que se encuentra en estado EXPIRED."""
    orden = session.exec(select(Orden).where(Orden.num_ref == num_ref)).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada.")

    if orden.estado != EstadoOrden.EXPIRED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Solo se pueden reenviar órdenes EXPIRED (estado actual: {orden.estado}).",
        )

    cliente = session.get(Cliente, orden.cliente_id)
    if not cliente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado.")

    canal = CanalCobro(orden.canal)
    pey_result = await _dispatch_pey_charge(
        canal=canal,
        telefono=cliente.telefono,
        monto_mxn=orden.monto_mxn,
        concepto=f"Reintento {orden.num_ref[-6:]}",
        num_ref=orden.num_ref,
    )

    orden.estado = EstadoOrden.PENDING.value
    orden.pey_transaction_id = pey_result.pey_transaction_id
    session.add(orden)
    session.commit()
    session.refresh(orden)

    return ReenviarResponse(
        status="reissued",
        num_ref=orden.num_ref,
        nuevo_pey_transaction_id=pey_result.pey_transaction_id,
        estado=orden.estado,
        canal=orden.canal,
        qr_data=pey_result.qr_data,
    )


@app.post("/api/ordenes/{num_ref}/expirar", tags=["Órdenes"])
def expirar_orden(num_ref: str, session: Session = Depends(get_session)) -> dict[str, str]:
    """Marca manualmente una orden PENDING como EXPIRED (útil para expiración en caja)."""
    orden = session.exec(select(Orden).where(Orden.num_ref == num_ref)).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada.")
    if orden.estado != EstadoOrden.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"No se puede expirar una orden en estado {orden.estado}.",
        )
    orden.estado = EstadoOrden.EXPIRED.value
    session.add(orden)
    session.commit()
    return {"num_ref": orden.num_ref, "estado": orden.estado}


@app.get("/api/ordenes", response_model=list[OrdenResumenResponse], tags=["Órdenes"])
def listar_ordenes(
    limit: int = 25,
    session: Session = Depends(get_session),
) -> list[OrdenResumenResponse]:
    """Lista las órdenes más recientes para el tablero de caja."""
    ordenes = session.exec(
        select(Orden).order_by(Orden.id.desc()).limit(min(max(limit, 1), 100))  # type: ignore[union-attr]
    ).all()
    resultado: list[OrdenResumenResponse] = []
    for orden in ordenes:
        cliente = session.get(Cliente, orden.cliente_id)
        resultado.append(
            OrdenResumenResponse(
                num_ref=orden.num_ref,
                pey_transaction_id=orden.pey_transaction_id,
                cliente_nombre=cliente.nombre if cliente else "Cliente",
                cliente_telefono=cliente.telefono if cliente else "",
                monto_mxn=orden.monto_mxn,
                canal=orden.canal,
                estado=orden.estado,
                date_paid=orden.date_paid,
                notification_sent=orden.notification_sent,
                creado_en=orden.creado_en,
            )
        )
    return resultado


@app.get("/api/ordenes/{num_ref}", response_model=OrdenResumenResponse, tags=["Órdenes"])
def obtener_orden(num_ref: str, session: Session = Depends(get_session)) -> OrdenResumenResponse:
    """Consulta el estado puntual de una orden por num_ref."""
    orden = session.exec(select(Orden).where(Orden.num_ref == num_ref)).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada.")
    cliente = session.get(Cliente, orden.cliente_id)
    return OrdenResumenResponse(
        num_ref=orden.num_ref,
        pey_transaction_id=orden.pey_transaction_id,
        cliente_nombre=cliente.nombre if cliente else "Cliente",
        cliente_telefono=cliente.telefono if cliente else "",
        monto_mxn=orden.monto_mxn,
        canal=orden.canal,
        estado=orden.estado,
        date_paid=orden.date_paid,
        notification_sent=orden.notification_sent,
        creado_en=orden.creado_en,
    )


@app.get(
    "/api/clientes/{telefono}",
    response_model=ClienteExpedienteResponse,
    tags=["Clientes"],
)
def obtener_expediente_cliente(
    telefono: str,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> ClienteExpedienteResponse:
    """Retorna el expediente de lealtad completo del usuario para la vista de cliente."""
    digits = "".join(ch for ch in telefono if ch.isdigit())
    if len(digits) == 12 and digits.startswith("52"):
        digits = digits[2:]
    elif len(digits) == 13 and digits.startswith("521"):
        digits = digits[3:]

    cliente = session.exec(select(Cliente).where(Cliente.telefono == digits)).first()
    if not cliente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado.")

    negocio = _ensure_default_negocio(session, app_settings.default_negocio_id)
    regla = negocio.regla_json if isinstance(negocio.regla_json, dict) else {}
    visitas_meta = max(1, int(regla.get("visitas_meta", 5)))
    meta_mxn = float(regla.get("meta_mxn", 500.0))
    visitas_restantes = max(0, visitas_meta - cliente.visitas_acumuladas)

    cupones = session.exec(
        select(RecompensasCanjeadas)
        .where(
            RecompensasCanjeadas.cliente_id == cliente.id,
            RecompensasCanjeadas.canjeado == False,  # noqa: E712
        )
        .order_by(RecompensasCanjeadas.id.desc())  # type: ignore[union-attr]
    ).all()

    ordenes_pagadas = session.exec(
        select(Orden)
        .where(
            Orden.cliente_id == cliente.id,
            Orden.estado.in_([EstadoOrden.PAID.value, EstadoOrden.REWARDED.value]),  # type: ignore[attr-defined]
        )
        .order_by(Orden.id.desc())  # type: ignore[union-attr]
        .limit(10)
    ).all()

    historial: list[HistorialPagoItem] = []
    for orden in ordenes_pagadas:
        asiento = session.exec(
            select(LedgerPuntos).where(LedgerPuntos.orden_id == orden.id)
        ).first()
        historial.append(
            HistorialPagoItem(
                num_ref=orden.num_ref,
                monto_mxn=orden.monto_mxn,
                date_paid=orden.date_paid,
                beneficio_otorgado=asiento.beneficio_otorgado if asiento else None,
                ahorro_comision_mxn=asiento.ahorro_comision_mxn if asiento else None,
            )
        )

    return ClienteExpedienteResponse(
        telefono=cliente.telefono,
        nombre=cliente.nombre,
        modo_actual=negocio.modo_lealtad,
        progreso=ProgresoCliente(
            visitas_acumuladas=cliente.visitas_acumuladas,
            visitas_meta=visitas_meta,
            visitas_restantes=visitas_restantes,
            puntos_saldo=cliente.puntos_saldo,
            gasto_acumulado_mxn=cliente.gasto_acumulado_mxn,
            meta_mxn=meta_mxn,
            nivel_vip=cliente.nivel_vip,
        ),
        cupones_activos=[
            CuponActivoResponse(
                codigo_cupon=c.codigo_cupon,
                descripcion=c.descripcion,
                canjeado=c.canjeado,
            )
            for c in cupones
        ],
        historial_reciente=historial,
    )


@app.get(
    "/api/negocio/config",
    response_model=NegocioConfigResponse,
    tags=["Configuración"],
)
def obtener_config_negocio(
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> NegocioConfigResponse:
    """Retorna la configuración comercial y reglas de lealtad activas."""
    negocio = _ensure_default_negocio(session, app_settings.default_negocio_id)
    return NegocioConfigResponse(
        id=negocio.id,  # type: ignore[arg-type]
        nombre_negocio=negocio.nombre_negocio,
        modo_lealtad=negocio.modo_lealtad,
        regla_json=negocio.regla_json,
        activo=negocio.activo,
    )


@app.put(
    "/api/negocio/config",
    response_model=NegocioConfigResponse,
    tags=["Configuración"],
)
def actualizar_config_negocio(
    payload: NegocioConfigUpdateRequest,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> NegocioConfigResponse:
    """Actualiza dinámicamente el modo y parámetros del motor de lealtad."""
    negocio = _ensure_default_negocio(session, app_settings.default_negocio_id)
    negocio.modo_lealtad = payload.modo_lealtad.value
    negocio.regla_json = payload.regla_json
    negocio.activo = payload.activo

    session.add(negocio)
    session.commit()
    session.refresh(negocio)

    return NegocioConfigResponse(
        id=negocio.id,  # type: ignore[arg-type]
        nombre_negocio=negocio.nombre_negocio,
        modo_lealtad=negocio.modo_lealtad,
        regla_json=negocio.regla_json,
        activo=negocio.activo,
    )


@app.get("/api/productos", response_model=list[ProductoCatalogo], tags=["Catálogo"])
def listar_productos() -> list[ProductoCatalogo]:
    """Retorna el catálogo base de productos para demostración en mostrador."""
    return CATALOGO_PRODUCTOS


@app.post(
    "/api/recompensas/{codigo_cupon}/canjear",
    response_model=CanjearCuponResponse,
    tags=["Recompensas"],
)
def canjear_cupon(
    codigo_cupon: str,
    session: Session = Depends(get_session),
) -> CanjearCuponResponse:
    """Valida y marca como canjeado un cupón en mostrador."""
    cupon = session.exec(
        select(RecompensasCanjeadas).where(RecompensasCanjeadas.codigo_cupon == codigo_cupon)
    ).first()
    if not cupon:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cupón no encontrado.")
    if cupon.canjeado:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este cupón ya fue canjeado anteriormente.",
        )
    cupon.canjeado = True
    session.add(cupon)
    session.commit()
    session.refresh(cupon)
    return CanjearCuponResponse(
        status="redeemed",
        codigo_cupon=cupon.codigo_cupon,
        descripcion=cupon.descripcion,
        canjeado=cupon.canjeado,
    )


@app.get("/dev-console", response_class=HTMLResponse, tags=["Dev"])
def dev_console(app_settings: Settings = Depends(get_settings)) -> HTMLResponse:
    """Consola visual ligera para pruebas locales de cobros CoDi y WebSockets."""
    if not app_settings.allow_dev_simulation:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La consola de desarrollo está deshabilitada en este entorno.",
        )
    html_path = Path(__file__).parent / "static" / "dev_console.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.post("/api/dev/simular-pago/{num_ref}", tags=["Dev"])
async def simular_pago_codi(
    num_ref: str,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Simula un webhook firmado Standard Webhooks de Pey para pruebas locales sin Banxico."""
    if not app_settings.allow_dev_simulation:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La simulación de pagos está deshabilitada en este entorno.",
        )

    orden = session.exec(select(Orden).where(Orden.num_ref == num_ref)).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada.")
    if orden.estado == EstadoOrden.EXPIRED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La orden está EXPIRED. Usa /api/ordenes/{num_ref}/reenviar antes de pagar.",
        )

    event_type = (
        "codi.pn.payment_received"
        if orden.canal == CanalCobro.PN.value
        else "codi.qr.payment_received"
    )
    tx_id = orden.pey_transaction_id or f"pey_tx_{uuid.uuid4().hex[:12]}"
    payload = {
        "id": f"evt_{uuid.uuid4().hex[:10]}",
        "type": event_type,
        "amount": orden.monto_mxn,
        "numRef": orden.num_ref,
        "transactionId": tx_id,
        "datePaid": int(time.time()),
        "metadata": {"order_ref": orden.num_ref, "simulated": True},
    }
    raw_bytes = json.dumps(payload).encode("utf-8")

    # Firma criptográfica real usando Standard Webhooks para validar la ruta completa
    wh = Webhook(app_settings.pey_webhook_secret)
    msg_id = f"msg_{uuid.uuid4().hex[:12]}"
    now_dt = datetime.now(UTC)
    signature = wh.sign(msg_id=msg_id, timestamp=now_dt, data=raw_bytes)

    ack = await process_verified_pey_event(
        payload=payload,
        raw_body_str=raw_bytes.decode("utf-8"),
        session=session,
        ws_manager=ws_manager,
    )
    return {
        "simulated": True,
        "num_ref": orden.num_ref,
        "pey_transaction_id": tx_id,
        "webhook_signature": signature,
        "ack": ack.model_dump(),
    }


@app.websocket("/ws/tablero")
async def websocket_tablero(websocket: WebSocket) -> None:
    """Canal WebSocket en tiempo real para el dashboard de mostrador."""
    await ws_manager.connect(websocket)
    try:
        await ws_manager.send_personal_json(
            websocket,
            {
                "evento": "CONEXION_ESTABLECIDA",
                "data": {"clientes_activos": ws_manager.active_count},
            },
        )
        while True:
            message = await websocket.receive_text()
            if message.strip().lower() == "ping":
                await ws_manager.send_personal_json(websocket, {"evento": "PONG"})
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
