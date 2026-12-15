import asyncio
import hmac
import json
import logging
import secrets
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, update
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, col, select
from standardwebhooks.webhooks import Webhook

from app.auth import (
    authenticate_websocket,
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from app.config import Settings, get_settings
from app.database import engine, get_session, init_db
from app.loyalty_engine import get_or_create_cliente_saldo
from app.models import (
    NIVEL_VIP_RANK,
    AuditEvent,
    CanalCobro,
    Cliente,
    ClienteNegocioSaldo,
    EmpresaAfiliada,
    EstadoOrden,
    LedgerPuntos,
    ModoLealtad,
    NegocioConfig,
    Orden,
    ProductoServicio,
    RecompensaAfiliada,
    RecompensasCanjeadas,
    RolUsuario,
    TipoProductoServicio,
    Usuario,
    utc_now,
)
from app.pey_client import PeyAPIError, PeyChargeResult, PeyClient
from app.schemas import (
    AuditEventResponse,
    CanjearCuponCodigoRequest,
    CanjearCuponResponse,
    ClienteExpedienteResponse,
    ClienteResumenResponse,
    ClienteUpdateRequest,
    CobrarRequest,
    CobrarResponse,
    ConfirmarCobroRequest,
    CuponActivoResponse,
    CuponDetalleResponse,
    EmitirRecompensaAfiliadaRequest,
    EmitirRecompensaAfiliadaResponse,
    EmpresaAfiliadaCreateRequest,
    EmpresaAfiliadaResponse,
    EmpresaAfiliadaUpdateRequest,
    HistorialPagoItem,
    LoginRequest,
    NegocioConfigResponse,
    NegocioConfigUpdateRequest,
    OrdenResumenResponse,
    PrepararCobroRequest,
    PrepararCobroResponse,
    ProductoCatalogo,
    ProductoCreateRequest,
    ProductoUpdateRequest,
    ProgresoCliente,
    RecompensaAfiliadaCreateRequest,
    RecompensaAfiliadaResponse,
    RecompensaAfiliadaUpdateRequest,
    ReenviarResponse,
    RegistroClienteRequest,
    TokenResponse,
    UsuarioCreateRequest,
    UsuarioResponse,
)
from app.validators import validate_mexican_phone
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

_CONFIRMATION_TTL_SECONDS = 120


class _SimpleRateLimiter:
    """Limitador de tasa por IP en ventana deslizante (B10 / P-12)."""

    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], list[float]] = {}

    def check(self, *, bucket: str, client_ip: str, limit: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        key = (bucket, client_ip)
        cutoff = now - window_seconds
        recent = [ts for ts in self._hits.get(key, []) if ts > cutoff]
        if len(recent) >= limit:
            self._hits[key] = recent
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Demasiadas solicitudes desde esta IP. Intenta nuevamente en unos segundos.",
            )
        recent.append(now)
        self._hits[key] = recent

    def reset(self) -> None:
        self._hits.clear()


rate_limiter = _SimpleRateLimiter()


def _rate_limit(bucket: str, limit: int, window_seconds: int = 60):
    def _dep(request: Request) -> None:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        client_ip = forwarded or (request.client.host if request.client else "unknown")
        rate_limiter.check(
            bucket=bucket,
            client_ip=client_ip,
            limit=limit,
            window_seconds=window_seconds,
        )

    return _dep


def _user_negocio_id(user: Usuario, app_settings: Settings) -> int:
    return int(user.negocio_id or app_settings.default_negocio_id)


def _record_audit(
    session: Session,
    *,
    negocio_id: int,
    tipo: str,
    accion: str,
    detalle: str,
    estado: str = "OK",
    referencia: str | None = None,
    metadata_json: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            negocio_id=negocio_id,
            tipo=tipo,
            accion=accion,
            referencia=referencia,
            estado=estado,
            detalle=detalle[:255],
            metadata_json=metadata_json or {},
        )
    )

_DEFAULT_PRODUCTOS_SEED: list[dict[str, Any]] = [
    {
        "codigo": "prod-americano",
        "nombre": "Americano",
        "precio_mxn": Decimal("45.00"),
        "descripcion": "Café americano de especialidad 12 oz",
        "tipo": TipoProductoServicio.PRODUCTO.value,
    },
    {
        "codigo": "prod-latte",
        "nombre": "Latte Sin Culpa",
        "precio_mxn": Decimal("65.00"),
        "descripcion": "Espresso doble con leche vaporizada 12 oz",
        "tipo": TipoProductoServicio.PRODUCTO.value,
    },
    {
        "codigo": "prod-flat-white",
        "nombre": "Flat White",
        "precio_mxn": Decimal("70.00"),
        "descripcion": "Doble ristretto con microespuma sedosa 8 oz",
        "tipo": TipoProductoServicio.PRODUCTO.value,
    },
    {
        "codigo": "prod-test-token",
        "nombre": "Test Token CoDi",
        "precio_mxn": Decimal("0.01"),
        "descripcion": "Cargo real de prueba $0.01 MXN para validación CoDi/Banxico",
        "tipo": TipoProductoServicio.SERVICIO.value,
    },
]


def _as_utc(dt: datetime) -> datetime:
    """Normaliza datetimes naive (SQLite) a UTC aware para comparaciones seguras."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _expire_overdue_orders(session: Session) -> int:
    """Expira automáticamente en servidor las órdenes PENDING o pre-confirmaciones vencidas."""
    now = utc_now()
    stmt_pending = (
        update(Orden)
        .where(
            col(Orden.estado) == EstadoOrden.PENDING.value,
            col(Orden.expira_en).is_not(None),
            col(Orden.expira_en) <= now,
        )
        .values(estado=EstadoOrden.EXPIRED.value)
    )
    stmt_confirm = (
        update(Orden)
        .where(
            col(Orden.estado) == EstadoOrden.AWAITING_CONFIRMATION.value,
            col(Orden.confirmacion_expira_en).is_not(None),
            col(Orden.confirmacion_expira_en) <= now,
        )
        .values(estado=EstadoOrden.EXPIRED.value, confirmacion_token=None)
    )
    res1 = session.execute(stmt_pending)
    res2 = session.execute(stmt_confirm)
    updated = int(getattr(res1, "rowcount", 0) or 0) + int(getattr(res2, "rowcount", 0) or 0)
    if updated > 0:
        session.commit()
    return updated


async def _background_expiration_loop() -> None:
    """Tarea periódica para expirar órdenes PENDING vencidas en el servidor (Riesgo #5)."""
    while True:
        await asyncio.sleep(30)
        try:
            with Session(engine) as bg_session:
                expired = _expire_overdue_orders(bg_session)
                if expired > 0:
                    logger.info(
                        "Expiración automática en servidor: %s orden(es) marcadas EXPIRED.",
                        expired,
                    )
        except Exception as exc:
            logger.warning("Error en barrido de expiración automática: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Inicializa base de datos, pool HTTP de Pey y tarea de expiración al arrancar."""
    init_db()
    await pey_client.startup()
    exp_task = asyncio.create_task(_background_expiration_loop())
    logger.info(
        "PeyPoints Backend iniciado (env=%s, pey_mode=%s)",
        settings.app_env,
        settings.pey_mode,
    )
    try:
        yield
    finally:
        exp_task.cancel()
        with suppress(asyncio.CancelledError):
            await exp_task
        await pey_client.shutdown()
        logger.info("PeyPoints Backend detenido.")


app = FastAPI(
    title="PeyPoints / Lealtad CoDi API",
    description=(
        "Core Backend transaccional para cobros CoDi vía Pey, autenticación JWT con roles, "
        "doble confirmación de cobros, validación criptográfica de Standard Webhooks, "
        "Motor de Lealtad configurable, CRM de empresas afiliadas y WebSockets en tiempo real."
    ),
    version="2.0.0",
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


def _ensure_default_negocio(
    session: Session,
    negocio_id: int,
    app_settings: Settings,
) -> NegocioConfig:
    """Obtiene el comercio; solo auto-crea el comercio por defecto (N1: no crea IDs arbitrarios)."""
    negocio = session.get(NegocioConfig, negocio_id)
    if negocio:
        return negocio

    if negocio_id != app_settings.default_negocio_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comercio no encontrado.",
        )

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
        periodo_bloqueo_dias=30,
    )
    session.add(negocio)
    session.commit()
    session.refresh(negocio)
    return negocio


def _ensure_default_productos(session: Session, negocio_id: int) -> list[ProductoServicio]:
    """Garantiza que existan productos base en SQL si el catálogo del comercio está vacío."""
    existentes = list(
        session.exec(
            select(ProductoServicio)
            .where(ProductoServicio.negocio_id == negocio_id, ProductoServicio.activo == True)  # noqa: E712
            .order_by(ProductoServicio.id)  # type: ignore[arg-type]
        ).all()
    )
    if existentes:
        return existentes

    any_in_negocio = session.exec(
        select(func.count())
        .select_from(ProductoServicio)
        .where(ProductoServicio.negocio_id == negocio_id)
    ).one()
    if int(any_in_negocio) > 0:
        return []

    creados: list[ProductoServicio] = []
    for item in _DEFAULT_PRODUCTOS_SEED:
        prod = ProductoServicio(
            codigo=item["codigo"],
            negocio_id=negocio_id,
            nombre=item["nombre"],
            precio_mxn=item["precio_mxn"],
            descripcion=item["descripcion"],
            tipo=item["tipo"],
            activo=True,
        )
        session.add(prod)
        creados.append(prod)
    session.commit()
    for prod in creados:
        session.refresh(prod)
    return creados


def _get_or_update_cliente(
    session: Session,
    *,
    telefono: str,
    nombre_cliente: str | None,
) -> Cliente:
    """Obtiene o crea el cliente, actualizando su nombre si se envía uno nuevo."""
    cliente = session.exec(select(Cliente).where(Cliente.telefono == telefono)).first()
    if not cliente:
        cliente = Cliente(
            telefono=telefono,
            nombre=nombre_cliente or f"Cliente {telefono[-4:]}",
        )
        session.add(cliente)
        session.commit()
        session.refresh(cliente)
        return cliente

    if nombre_cliente and nombre_cliente != cliente.nombre:
        cliente.nombre = nombre_cliente
        session.add(cliente)
        session.commit()
        session.refresh(cliente)
    return cliente


def _generate_num_ref() -> str:
    date_part = datetime.now(UTC).strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:6].upper()
    return f"REF-SIN-{date_part}-{suffix}"


def _usuario_to_response(usuario: Usuario) -> UsuarioResponse:
    return UsuarioResponse(
        id=usuario.id,  # type: ignore[arg-type]
        username=usuario.username,
        nombre=usuario.nombre,
        rol=usuario.rol,
        negocio_id=usuario.negocio_id,
        telefono=usuario.telefono,
        activo=usuario.activo,
        creado_en=usuario.creado_en,
    )


def _negocio_to_response(negocio: NegocioConfig) -> NegocioConfigResponse:
    return NegocioConfigResponse(
        id=negocio.id,  # type: ignore[arg-type]
        nombre_negocio=negocio.nombre_negocio,
        modo_lealtad=negocio.modo_lealtad,
        regla_json=negocio.regla_json,
        activo=negocio.activo,
        horario=negocio.horario,
        descripcion=negocio.descripcion,
        ubicacion=negocio.ubicacion,
        redes=negocio.redes,
        logo_url=negocio.logo_url,
        periodo_bloqueo_dias=negocio.periodo_bloqueo_dias,
        ultimo_cambio_programa_en=negocio.ultimo_cambio_programa_en,
        bloqueado_hasta=negocio.bloqueado_hasta,
    )


async def _dispatch_pey_charge(
    *,
    canal: CanalCobro,
    telefono: str,
    monto_mxn: Decimal,
    concepto: str,
    num_ref: str,
    expiration_seconds: int | None = None,
) -> PeyChargeResult:
    try:
        if canal == CanalCobro.PN:
            return await pey_client.create_push_notification(
                phone_number=telefono,
                amount_mxn=monto_mxn,
                concept=concepto,
                order_ref=num_ref,
                expiration_seconds=expiration_seconds,
            )
        return await pey_client.create_qr_charge(
            amount_mxn=monto_mxn,
            concept=concepto,
            order_ref=num_ref,
            expiration_seconds=expiration_seconds,
        )
    except PeyAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"message": exc.message, "pey_detail": exc.detail},
        ) from exc


# ---------------------------------------------------------------------------
# Sistema / Healthcheck
# ---------------------------------------------------------------------------


@app.get("/health", tags=["Sistema"], response_model=None)
def healthcheck(
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> dict[str, object] | JSONResponse:
    """Verifica conectividad real con la base de datos y estado del servicio."""
    try:
        session.exec(select(1)).one()
        negocio_count = int(
            session.exec(select(func.count()).select_from(NegocioConfig)).one()
        )
        db_backend = session.get_bind().dialect.name
    except SQLAlchemyError as exc:
        logger.error("Error de conectividad con base de datos en /health: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "error",
                "service": app_settings.app_name,
                "db_connected": False,
                "detail": "No se pudo verificar la conexión con la base de datos.",
            },
        )

    return {
        "status": "ok",
        "service": app_settings.app_name,
        "pey_mode": app_settings.pey_mode,
        "db_connected": True,
        "db_backend": db_backend,
        "ws_connections": ws_manager.active_count,
        "negocios_configurados": negocio_count,
    }


# ---------------------------------------------------------------------------
# Autenticación y Usuarios (B1 + Ideas App)
# ---------------------------------------------------------------------------


def _authenticate_user(session: Session, username: str, password: str) -> Usuario:
    usuario = session.exec(
        select(Usuario).where(Usuario.username == username.strip().lower())
    ).first()
    if not usuario or not usuario.activo or not verify_password(password, usuario.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales inválidas.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return usuario


@app.post(
    "/api/auth/login",
    response_model=TokenResponse,
    tags=["Autenticación"],
    dependencies=[Depends(_rate_limit("auth_login", limit=20, window_seconds=60))],
)
def login_json(
    payload: LoginRequest,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Inicia sesión con usuario/contraseña y retorna token JWT Bearer."""
    usuario = _authenticate_user(session, payload.username, payload.password)
    token, expires_in = create_access_token(
        user_id=usuario.id,  # type: ignore[arg-type]
        username=usuario.username,
        rol=usuario.rol,
        negocio_id=usuario.negocio_id,
        settings=app_settings,
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        usuario=_usuario_to_response(usuario),
    )


@app.post(
    "/api/auth/token",
    response_model=TokenResponse,
    tags=["Autenticación"],
    dependencies=[Depends(_rate_limit("auth_token", limit=20, window_seconds=60))],
)
async def login_oauth2_form(
    request: Request,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Endpoint OAuth2 password flow (form-urlencoded o JSON) compatible con Swagger UI."""
    content_type = request.headers.get("content-type", "").lower()
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    username = ""
    password = ""
    if "application/json" in content_type:
        try:
            body_json = json.loads(raw_body)
            if isinstance(body_json, dict):
                username = str(body_json.get("username", ""))
                password = str(body_json.get("password", ""))
        except json.JSONDecodeError:
            pass
    else:
        parsed = parse_qs(raw_body, keep_blank_values=False)
        username = (parsed.get("username") or [""])[0]
        password = (parsed.get("password") or [""])[0]

    usuario = _authenticate_user(session, username, password)
    token, expires_in = create_access_token(
        user_id=usuario.id,  # type: ignore[arg-type]
        username=usuario.username,
        rol=usuario.rol,
        negocio_id=usuario.negocio_id,
        settings=app_settings,
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        usuario=_usuario_to_response(usuario),
    )


@app.post(
    "/api/auth/registro",
    response_model=UsuarioResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Autenticación"],
    dependencies=[Depends(_rate_limit("auth_registro", limit=15, window_seconds=60))],
)
def registrar_cliente_usuario(
    payload: RegistroClienteRequest,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> UsuarioResponse:
    """Registro público exclusivo de clientes; bloquea escalada y secuestro de teléfonos (P-02)."""
    if payload.rol is not None and payload.rol.strip().upper() != RolUsuario.CLIENTE.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para asignar roles administrativos o de cajero.",
        )

    existing = session.exec(select(Usuario).where(Usuario.username == payload.username)).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El nombre de usuario ya está registrado.",
        )

    if payload.telefono:
        existing_tel_user = session.exec(
            select(Usuario).where(Usuario.telefono == payload.telefono)
        ).first()
        if existing_tel_user:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ese número telefónico ya está vinculado a otra cuenta.",
            )
        existing_cliente = session.exec(
            select(Cliente).where(Cliente.telefono == payload.telefono)
        ).first()
        if existing_cliente:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Este teléfono ya cuenta con historial en tienda; solicita al personal "
                    "en mostrador la vinculación verificada de tu cuenta."
                ),
            )

    negocio = _ensure_default_negocio(session, app_settings.default_negocio_id, app_settings)
    usuario = Usuario(
        username=payload.username,
        nombre=payload.nombre,
        password_hash=hash_password(payload.password),
        rol=RolUsuario.CLIENTE.value,
        negocio_id=negocio.id,  # type: ignore[arg-type]
        telefono=payload.telefono,
        activo=True,
    )
    session.add(usuario)
    session.commit()
    session.refresh(usuario)
    return _usuario_to_response(usuario)


@app.get("/api/auth/me", response_model=UsuarioResponse, tags=["Autenticación"])
def obtener_usuario_actual(
    current_user: Usuario = Depends(get_current_user),
) -> UsuarioResponse:
    """Retorna el perfil y rol del usuario autenticado."""
    return _usuario_to_response(current_user)


@app.get("/api/auth/usuarios", response_model=list[UsuarioResponse], tags=["Autenticación"])
def listar_usuarios(
    session: Session = Depends(get_session),
    _admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
) -> list[UsuarioResponse]:
    """Lista los usuarios registrados (solo ADMIN)."""
    usuarios = session.exec(select(Usuario).order_by(Usuario.id)).all()  # type: ignore[arg-type]
    return [_usuario_to_response(u) for u in usuarios]


@app.post(
    "/api/auth/usuarios",
    response_model=UsuarioResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Autenticación"],
)
def crear_usuario_admin(
    payload: UsuarioCreateRequest,
    session: Session = Depends(get_session),
    admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
    app_settings: Settings = Depends(get_settings),
) -> UsuarioResponse:
    """Crea un usuario con rol ADMIN, CAJERO o CLIENTE (solo ADMIN)."""
    existing = session.exec(select(Usuario).where(Usuario.username == payload.username)).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El nombre de usuario ya existe.",
        )
    if payload.telefono:
        existing_tel = session.exec(
            select(Usuario).where(Usuario.telefono == payload.telefono)
        ).first()
        if existing_tel:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ese número telefónico ya está vinculado a otro usuario.",
            )
    negocio_id = admin.negocio_id or app_settings.default_negocio_id
    _ensure_default_negocio(session, negocio_id, app_settings)
    usuario = Usuario(
        username=payload.username,
        nombre=payload.nombre,
        password_hash=hash_password(payload.password),
        rol=payload.rol.value,
        negocio_id=negocio_id,
        telefono=payload.telefono,
        activo=payload.activo,
    )
    session.add(usuario)
    session.commit()
    session.refresh(usuario)
    return _usuario_to_response(usuario)


# ---------------------------------------------------------------------------
# Órdenes y Doble Confirmación al Pagar
# ---------------------------------------------------------------------------


@app.post(
    "/api/ordenes/preparar-cobro",
    response_model=PrepararCobroResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Órdenes"],
    dependencies=[Depends(_rate_limit("ordenes_cobrar", limit=40, window_seconds=60))],
)
def preparar_cobro_orden(
    payload: PrepararCobroRequest,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> PrepararCobroResponse:
    """Paso 1 de doble confirmación: registra pre-orden y genera token sin enviar cobro a Pey."""
    negocio_id = current_user.negocio_id or app_settings.default_negocio_id
    negocio = _ensure_default_negocio(session, negocio_id, app_settings)
    cliente = _get_or_update_cliente(
        session,
        telefono=payload.telefono,
        nombre_cliente=payload.nombre_cliente,
    )

    num_ref = _generate_num_ref()
    confirm_token = secrets.token_urlsafe(18)
    confirm_expires = utc_now() + timedelta(seconds=_CONFIRMATION_TTL_SECONDS)

    orden = Orden(
        num_ref=num_ref,
        negocio_id=negocio.id,  # type: ignore[arg-type]
        cliente_id=cliente.id,  # type: ignore[arg-type]
        monto_mxn=payload.monto_mxn,
        canal=payload.canal.value,
        concepto=payload.concepto,
        estado=EstadoOrden.AWAITING_CONFIRMATION.value,
        confirmacion_token=confirm_token,
        confirmacion_expira_en=confirm_expires,
    )
    session.add(orden)
    session.commit()
    session.refresh(orden)

    return PrepararCobroResponse(
        status="awaiting_confirmation",
        num_ref=orden.num_ref,
        confirmacion_token=confirm_token,
        expira_confirmacion_en=confirm_expires,
        cliente_nombre=cliente.nombre,
        cliente_telefono=cliente.telefono,
        monto_mxn=float(orden.monto_mxn),
        canal=orden.canal,
        concepto=payload.concepto,
        estado=orden.estado,
        mensaje=(
            f"Confirma el cobro de ${orden.monto_mxn:.2f} MXN a {cliente.nombre} "
            f"({cliente.telefono}) usando POST /api/ordenes/{orden.num_ref}/confirmar."
        ),
    )


@app.post(
    "/api/ordenes/{num_ref}/confirmar",
    response_model=CobrarResponse,
    tags=["Órdenes"],
)
async def confirmar_cobro_orden(
    num_ref: str,
    payload: ConfirmarCobroRequest,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> CobrarResponse:
    """Paso 2 de doble confirmación: valida token temporal y despacha el cobro CoDi ante Pey."""
    if not payload.confirmado:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debes enviar confirmado=true para autorizar el cobro.",
        )

    negocio_id = _user_negocio_id(current_user, app_settings)
    orden = session.exec(
        select(Orden).where(Orden.num_ref == num_ref, Orden.negocio_id == negocio_id)
    ).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada.")

    if orden.estado != EstadoOrden.AWAITING_CONFIRMATION.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"La orden no está pendiente de confirmación (estado actual: {orden.estado}).",
        )

    if (
        not orden.confirmacion_token
        or not hmac.compare_digest(orden.confirmacion_token, payload.confirmacion_token)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token de doble confirmación inválido.",
        )

    if orden.confirmacion_expira_en and utc_now() > _as_utc(orden.confirmacion_expira_en):
        orden.estado = EstadoOrden.EXPIRED.value
        orden.confirmacion_token = None
        session.add(orden)
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El tiempo para confirmar este cobro expiró. Prepara una nueva orden.",
        )

    cliente = session.get(Cliente, orden.cliente_id)
    if not cliente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado.")

    orden.estado = EstadoOrden.PENDING.value
    orden.confirmacion_token = None
    orden.expira_en = utc_now() + timedelta(seconds=app_settings.pey_default_expiration_seconds)
    session.add(orden)
    session.commit()
    session.refresh(orden)

    canal = CanalCobro(orden.canal)
    try:
        pey_result = await _dispatch_pey_charge(
            canal=canal,
            telefono=cliente.telefono,
            monto_mxn=orden.monto_mxn,
            concepto=orden.concepto or f"Cobro {orden.num_ref[-6:]}",
            num_ref=orden.num_ref,
        )
    except HTTPException:
        orden.estado = EstadoOrden.FAILED.value
        session.add(orden)
        session.commit()
        raise

    orden.pey_transaction_id = pey_result.pey_transaction_id
    orden.qr_data = pey_result.qr_data
    session.add(orden)
    _record_audit(
        session,
        negocio_id=orden.negocio_id,
        tipo="OPERACION",
        accion="COBRO_CONFIRMADO_CAJA",
        referencia=orden.num_ref,
        detalle=f"Cobro CoDi {orden.canal} por ${orden.monto_mxn:.2f} MXN despachado a Pey.",
        metadata_json={"canal": orden.canal, "monto_mxn": float(orden.monto_mxn)},
    )
    session.commit()
    session.refresh(orden)

    mensaje = (
        "Notificación Push CoDi despachada al dispositivo del cliente."
        if canal == CanalCobro.PN
        else "Código QR CoDi generado para escaneo en caja."
    )
    return CobrarResponse(
        status="success",
        num_ref=orden.num_ref,
        pey_transaction_id=pey_result.pey_transaction_id,
        estado=orden.estado,
        canal=orden.canal,
        qr_data=pey_result.qr_data,
        concepto=orden.concepto,
        expira_en=orden.expira_en,
        mensaje=mensaje,
    )


@app.post(
    "/api/ordenes/cobrar",
    response_model=CobrarResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Órdenes"],
    dependencies=[Depends(_rate_limit("ordenes_cobrar", limit=40, window_seconds=60))],
)
async def cobrar_orden(
    payload: CobrarRequest,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> CobrarResponse:
    """Inicia un cobro CoDi exigiendo doble confirmación explícita (confirmado=true)."""
    if not payload.confirmado:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Se requiere doble confirmación al pagar. Usa POST /api/ordenes/preparar-cobro "
                "seguido de POST /api/ordenes/{num_ref}/confirmar, o envía confirmado=true "
                "tras confirmar el resumen en caja."
            ),
        )

    # N1: ignorar negocio_id enviado por el cliente y usar el del usuario autenticado.
    negocio_id = _user_negocio_id(current_user, app_settings)
    negocio = _ensure_default_negocio(session, negocio_id, app_settings)

    cliente = _get_or_update_cliente(
        session,
        telefono=payload.telefono,
        nombre_cliente=payload.nombre_cliente,
    )

    exp_secs = payload.expiracion_segundos or app_settings.pey_default_expiration_seconds
    num_ref = _generate_num_ref()
    orden = Orden(
        num_ref=num_ref,
        negocio_id=negocio.id,  # type: ignore[arg-type]
        cliente_id=cliente.id,  # type: ignore[arg-type]
        monto_mxn=payload.monto_mxn,
        canal=payload.canal.value,
        concepto=payload.concepto,
        estado=EstadoOrden.PENDING.value,
        expira_en=utc_now() + timedelta(seconds=exp_secs),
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
            expiration_seconds=exp_secs,
        )
    except HTTPException:
        # Riesgo #7: marcar FAILED (no EXPIRED) si Pey falla al emitir el cobro.
        orden.estado = EstadoOrden.FAILED.value
        session.add(orden)
        _record_audit(
            session,
            negocio_id=orden.negocio_id,
            tipo="ERROR",
            accion="COBRO_FALLIDO",
            referencia=orden.num_ref,
            estado="ERROR",
            detalle=f"Fallo al emitir cobro {orden.canal} por ${orden.monto_mxn:.2f} MXN.",
            metadata_json={"canal": orden.canal, "monto_mxn": float(orden.monto_mxn)},
        )
        session.commit()
        raise

    orden.pey_transaction_id = pey_result.pey_transaction_id
    orden.qr_data = pey_result.qr_data
    session.add(orden)
    _record_audit(
        session,
        negocio_id=orden.negocio_id,
        tipo="OPERACION",
        accion="COBRO_INICIADO",
        referencia=orden.num_ref,
        detalle=(
            f"Cobro CoDi {orden.canal} emitido por ${orden.monto_mxn:.2f} MXN "
            f"({payload.concepto})."
        ),
        metadata_json={
            "canal": orden.canal,
            "monto_mxn": float(orden.monto_mxn),
            "expiracion_segundos": exp_secs,
        },
    )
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
        concepto=orden.concepto,
        expira_en=orden.expira_en,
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
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> ReenviarResponse:
    """Reemite ante Pey una orden EXPIRED o FAILED preservando transacciones previas (N3)."""
    _expire_overdue_orders(session)
    negocio_id = _user_negocio_id(current_user, app_settings)
    orden = session.exec(
        select(Orden).where(Orden.num_ref == num_ref, Orden.negocio_id == negocio_id)
    ).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada.")

    if orden.estado not in {EstadoOrden.EXPIRED.value, EstadoOrden.FAILED.value}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Solo se pueden reenviar órdenes EXPIRED o FAILED "
                f"(estado actual: {orden.estado})."
            ),
        )

    existing_ledger = session.exec(
        select(LedgerPuntos).where(LedgerPuntos.orden_id == orden.id)
    ).first()
    if existing_ledger:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Esta orden ya fue liquidada y premiada; no puede reenviarse.",
        )

    cliente = session.get(Cliente, orden.cliente_id)
    if not cliente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado.")

    canal = CanalCobro(orden.canal)
    pey_result = await _dispatch_pey_charge(
        canal=canal,
        telefono=cliente.telefono,
        monto_mxn=orden.monto_mxn,
        concepto=orden.concepto or f"Reintento {orden.num_ref[-6:]}",
        num_ref=orden.num_ref,
    )

    prev_txs = list(orden.transacciones_previas or [])
    if orden.pey_transaction_id and orden.pey_transaction_id not in prev_txs:
        prev_txs.append(orden.pey_transaction_id)

    orden.transacciones_previas = prev_txs
    orden.estado = EstadoOrden.PENDING.value
    orden.pey_transaction_id = pey_result.pey_transaction_id
    orden.qr_data = pey_result.qr_data
    orden.expira_en = utc_now() + timedelta(seconds=app_settings.pey_default_expiration_seconds)
    session.add(orden)
    _record_audit(
        session,
        negocio_id=orden.negocio_id,
        tipo="OPERACION",
        accion="ORDEN_REEMITIDA",
        referencia=orden.num_ref,
        detalle=f"Orden reemitida por ${orden.monto_mxn:.2f} MXN ({orden.canal}).",
        metadata_json={"nuevo_pey_transaction_id": pey_result.pey_transaction_id},
    )
    session.commit()
    session.refresh(orden)

    await ws_manager.broadcast_json(
        {
            "evento": "ORDEN_REEMITIDA",
            "data": {"num_ref": orden.num_ref, "estado": orden.estado, "canal": orden.canal},
        },
        negocio_id=orden.negocio_id,
    )

    return ReenviarResponse(
        status="reissued",
        num_ref=orden.num_ref,
        nuevo_pey_transaction_id=pey_result.pey_transaction_id,
        estado=orden.estado,
        canal=orden.canal,
        qr_data=pey_result.qr_data,
        concepto=orden.concepto,
        expira_en=orden.expira_en,
    )


@app.post("/api/ordenes/{num_ref}/expirar", tags=["Órdenes"])
async def expirar_orden(
    num_ref: str,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Marca manualmente una orden PENDING como EXPIRED (aislada por negocio_id)."""
    negocio_id = _user_negocio_id(current_user, app_settings)
    orden = session.exec(
        select(Orden).where(Orden.num_ref == num_ref, Orden.negocio_id == negocio_id)
    ).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada.")
    if orden.estado != EstadoOrden.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"No se puede expirar una orden en estado {orden.estado}.",
        )
    orden.estado = EstadoOrden.EXPIRED.value
    session.add(orden)
    _record_audit(
        session,
        negocio_id=orden.negocio_id,
        tipo="OPERACION",
        accion="ORDEN_EXPIRADA",
        referencia=orden.num_ref,
        estado="WARN",
        detalle=f"Orden marcada manualmente como EXPIRED (${orden.monto_mxn:.2f} MXN).",
        metadata_json={"canal": orden.canal},
    )
    session.commit()
    await ws_manager.broadcast_json(
        {"evento": "ORDEN_EXPIRADA", "data": {"num_ref": orden.num_ref, "estado": orden.estado}},
        negocio_id=orden.negocio_id,
    )
    return {"num_ref": orden.num_ref, "estado": orden.estado}


@app.get("/api/ordenes", response_model=list[OrdenResumenResponse], tags=["Órdenes"])
def listar_ordenes(
    limit: int = 25,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> list[OrdenResumenResponse]:
    """Lista las órdenes más recientes del comercio autenticado con JOIN único (sin N+1)."""
    _expire_overdue_orders(session)
    negocio_id = _user_negocio_id(current_user, app_settings)
    rows = session.exec(
        select(Orden, Cliente)
        .join(Cliente, Orden.cliente_id == Cliente.id)  # type: ignore[arg-type]
        .where(Orden.negocio_id == negocio_id)
        .order_by(Orden.id.desc())  # type: ignore[union-attr]
        .limit(min(max(limit, 1), 100))
    ).all()
    return [
        OrdenResumenResponse(
            num_ref=orden.num_ref,
            pey_transaction_id=orden.pey_transaction_id,
            cliente_nombre=cliente.nombre,
            cliente_telefono=cliente.telefono,
            monto_mxn=float(orden.monto_mxn),
            canal=orden.canal,
            estado=orden.estado,
            qr_data=orden.qr_data,
            concepto=orden.concepto,
            expira_en=orden.expira_en,
            doble_cobro_detectado=orden.doble_cobro_detectado,
            date_paid=orden.date_paid,
            notification_sent=orden.notification_sent,
            creado_en=orden.creado_en,
        )
        for orden, cliente in rows
    ]


@app.get("/api/ordenes/{num_ref}", response_model=OrdenResumenResponse, tags=["Órdenes"])
def obtener_orden(
    num_ref: str,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> OrdenResumenResponse:
    """Consulta el estado puntual de una orden del comercio autenticado por num_ref."""
    _expire_overdue_orders(session)
    negocio_id = _user_negocio_id(current_user, app_settings)
    row = session.exec(
        select(Orden, Cliente)
        .join(Cliente, Orden.cliente_id == Cliente.id)  # type: ignore[arg-type]
        .where(Orden.num_ref == num_ref, Orden.negocio_id == negocio_id)
    ).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada.")
    orden, cliente = row
    return OrdenResumenResponse(
        num_ref=orden.num_ref,
        pey_transaction_id=orden.pey_transaction_id,
        cliente_nombre=cliente.nombre,
        cliente_telefono=cliente.telefono,
        monto_mxn=float(orden.monto_mxn),
        canal=orden.canal,
        estado=orden.estado,
        qr_data=orden.qr_data,
        concepto=orden.concepto,
        expira_en=orden.expira_en,
        doble_cobro_detectado=orden.doble_cobro_detectado,
        date_paid=orden.date_paid,
        notification_sent=orden.notification_sent,
        creado_en=orden.creado_en,
    )


# ---------------------------------------------------------------------------
# Clientes (Listado, Edición de Nombre y Expediente)
# ---------------------------------------------------------------------------


@app.get("/api/clientes", response_model=list[ClienteResumenResponse], tags=["Clientes"])
def listar_clientes(
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> list[ClienteResumenResponse]:
    """Lista los clientes registrados con búsqueda por nombre o teléfono."""
    stmt = select(Cliente)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            Cliente.nombre.ilike(pattern) | Cliente.telefono.ilike(pattern)  # type: ignore[attr-defined]
        )
    clientes = session.exec(
        stmt.order_by(Cliente.id.desc()).offset(offset).limit(limit)  # type: ignore[union-attr]
    ).all()
    if not clientes:
        return []

    negocio_id = _user_negocio_id(current_user, app_settings)
    cliente_ids = [c.id for c in clientes if c.id is not None]
    cupon_rows = session.exec(
        select(col(RecompensasCanjeadas.cliente_id), func.count())
        .where(
            col(RecompensasCanjeadas.cliente_id).in_(cliente_ids),
            col(RecompensasCanjeadas.negocio_id) == negocio_id,
            col(RecompensasCanjeadas.canjeado) == False,  # noqa: E712
        )
        .group_by(col(RecompensasCanjeadas.cliente_id))
    ).all()
    cupon_counts = {int(cid): int(cnt) for cid, cnt in cupon_rows}

    resultado: list[ClienteResumenResponse] = []
    for c in clientes:
        saldo = get_or_create_cliente_saldo(session, c, negocio_id)
        resultado.append(
            ClienteResumenResponse(
                id=c.id,  # type: ignore[arg-type]
                telefono=c.telefono,
                nombre=c.nombre,
                puntos_saldo=float(saldo.puntos_saldo),
                visitas_acumuladas=saldo.visitas_acumuladas,
                gasto_acumulado_mxn=float(saldo.gasto_acumulado_mxn),
                nivel_vip=saldo.nivel_vip,
                cupones_activos_count=cupon_counts.get(c.id or -1, 0),
                creado_en=c.creado_en,
            )
        )
    session.commit()
    return resultado


@app.put("/api/clientes/{telefono}", response_model=ClienteResumenResponse, tags=["Clientes"])
def actualizar_cliente(
    telefono: str,
    payload: ClienteUpdateRequest,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> ClienteResumenResponse:
    """Actualiza el nombre de un cliente existente."""
    try:
        clean_phone = validate_mexican_phone(telefono)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    cliente = session.exec(select(Cliente).where(Cliente.telefono == clean_phone)).first()
    if not cliente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado.")

    cliente.nombre = payload.nombre
    session.add(cliente)
    session.commit()
    session.refresh(cliente)

    negocio_id = current_user.negocio_id or app_settings.default_negocio_id
    saldo = get_or_create_cliente_saldo(session, cliente, negocio_id)
    session.commit()

    cupones_activos = int(
        session.exec(
            select(func.count())
            .select_from(RecompensasCanjeadas)
            .where(
                RecompensasCanjeadas.cliente_id == cliente.id,
                RecompensasCanjeadas.canjeado == False,  # noqa: E712
            )
        ).one()
    )
    return ClienteResumenResponse(
        id=cliente.id,  # type: ignore[arg-type]
        telefono=cliente.telefono,
        nombre=cliente.nombre,
        puntos_saldo=float(saldo.puntos_saldo),
        visitas_acumuladas=saldo.visitas_acumuladas,
        gasto_acumulado_mxn=float(saldo.gasto_acumulado_mxn),
        nivel_vip=saldo.nivel_vip,
        cupones_activos_count=cupones_activos,
        creado_en=cliente.creado_en,
    )


@app.get(
    "/api/clientes/{telefono}",
    response_model=ClienteExpedienteResponse,
    tags=["Clientes"],
)
def obtener_expediente_cliente(
    telefono: str,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(
        require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO, RolUsuario.CLIENTE)
    ),
    app_settings: Settings = Depends(get_settings),
) -> ClienteExpedienteResponse:
    """Retorna el expediente de lealtad completo del cliente (sin N+1 y con control de rol)."""
    try:
        clean_phone = validate_mexican_phone(telefono)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if current_user.rol == RolUsuario.CLIENTE.value and current_user.telefono != clean_phone:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Un cliente solo puede consultar su propio expediente.",
        )

    cliente = session.exec(select(Cliente).where(Cliente.telefono == clean_phone)).first()
    if not cliente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado.")

    negocio_id = current_user.negocio_id or app_settings.default_negocio_id
    negocio = _ensure_default_negocio(session, negocio_id, app_settings)
    saldo = get_or_create_cliente_saldo(session, cliente, negocio.id)  # type: ignore[arg-type]
    session.commit()

    regla = negocio.regla_json if isinstance(negocio.regla_json, dict) else {}
    try:
        visitas_meta = max(1, int(regla.get("visitas_meta", 5)))
    except (ValueError, TypeError):
        visitas_meta = 5
    try:
        meta_mxn = float(regla.get("meta_mxn", 500.0))
    except (ValueError, TypeError):
        meta_mxn = 500.0
    visitas_restantes = max(0, visitas_meta - saldo.visitas_acumuladas)

    now_utc = utc_now()
    cupones_todos = session.exec(
        select(RecompensasCanjeadas)
        .where(
            RecompensasCanjeadas.cliente_id == cliente.id,
            RecompensasCanjeadas.negocio_id == negocio.id,
        )
        .order_by(RecompensasCanjeadas.id.desc())  # type: ignore[union-attr]
        .limit(25)
    ).all()
    cupones = [
        c
        for c in cupones_todos
        if not c.canjeado and (c.expira_en is None or _as_utc(c.expira_en) > now_utc)
    ]

    ordenes_pagadas = session.exec(
        select(Orden)
        .where(
            Orden.cliente_id == cliente.id,
            Orden.negocio_id == negocio.id,
            Orden.estado.in_([EstadoOrden.PAID.value, EstadoOrden.REWARDED.value]),  # type: ignore[attr-defined]
        )
        .order_by(Orden.id.desc())  # type: ignore[union-attr]
        .limit(10)
    ).all()

    orden_ids = [o.id for o in ordenes_pagadas if o.id is not None]
    asientos_by_orden: dict[int, LedgerPuntos] = {}
    if orden_ids:
        asientos = session.exec(
            select(LedgerPuntos).where(LedgerPuntos.orden_id.in_(orden_ids))  # type: ignore[attr-defined]
        ).all()
        asientos_by_orden = {a.orden_id: a for a in asientos}

    historial: list[HistorialPagoItem] = []
    for orden in ordenes_pagadas:
        asiento = asientos_by_orden.get(orden.id or -1)
        historial.append(
            HistorialPagoItem(
                num_ref=orden.num_ref,
                monto_mxn=float(orden.monto_mxn),
                date_paid=orden.date_paid,
                beneficio_otorgado=asiento.beneficio_otorgado if asiento else None,
                ahorro_comision_mxn=(
                    float(asiento.ahorro_comision_mxn) if asiento else None
                ),
            )
        )

    return ClienteExpedienteResponse(
        telefono=cliente.telefono,
        nombre=cliente.nombre,
        modo_actual=negocio.modo_lealtad,
        progreso=ProgresoCliente(
            visitas_acumuladas=saldo.visitas_acumuladas,
            visitas_meta=visitas_meta,
            visitas_restantes=visitas_restantes,
            puntos_saldo=float(saldo.puntos_saldo),
            gasto_acumulado_mxn=float(saldo.gasto_acumulado_mxn),
            meta_mxn=meta_mxn,
            nivel_vip=saldo.nivel_vip,
        ),
        cupones_activos=[
            CuponActivoResponse(
                codigo_cupon=c.codigo_cupon,
                descripcion=c.descripcion,
                canjeado=c.canjeado,
                expira_en=c.expira_en,
                canjeado_en=c.canjeado_en,
                creado_en=c.creado_en,
            )
            for c in cupones
        ],
        cupones_historial=[
            CuponActivoResponse(
                codigo_cupon=c.codigo_cupon,
                descripcion=c.descripcion,
                canjeado=c.canjeado,
                expira_en=c.expira_en,
                canjeado_en=c.canjeado_en,
                creado_en=c.creado_en,
            )
            for c in cupones_todos
        ],
        historial_reciente=historial,
    )


# ---------------------------------------------------------------------------
# Configuración de Negocio y Bloqueo de Programa de Lealtad (30..365 días)
# ---------------------------------------------------------------------------


@app.get(
    "/api/negocio/config",
    response_model=NegocioConfigResponse,
    tags=["Configuración"],
)
def obtener_config_negocio(
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(
        require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO, RolUsuario.CLIENTE)
    ),
    app_settings: Settings = Depends(get_settings),
) -> NegocioConfigResponse:
    """Retorna la configuración comercial y reglas de lealtad activas."""
    negocio_id = current_user.negocio_id or app_settings.default_negocio_id
    negocio = _ensure_default_negocio(session, negocio_id, app_settings)
    return _negocio_to_response(negocio)


@app.put(
    "/api/negocio/config",
    response_model=NegocioConfigResponse,
    tags=["Configuración"],
)
def actualizar_config_negocio(
    payload: NegocioConfigUpdateRequest,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
    app_settings: Settings = Depends(get_settings),
) -> NegocioConfigResponse:
    """Actualiza el programa de lealtad respetando el bloqueo mínimo de 1 mes y máximo de 1 año."""
    negocio_id = _user_negocio_id(current_user, app_settings)
    negocio = _ensure_default_negocio(session, negocio_id, app_settings)

    old_rule = negocio.regla_json if isinstance(negocio.regla_json, dict) else {}
    _core_keys = (
        "visitas_meta",
        "monto_minimo_ticket",
        "porcentaje_cashback",
        "meta_mxn",
        "umbral_plata",
        "umbral_oro",
    )
    core_rule_changes = negocio.modo_lealtad != payload.modo_lealtad.value or any(
        old_rule.get(k) != payload.regla_json.get(k) for k in _core_keys
    )
    is_prod_env = app_settings.app_env.strip().lower() in {"production", "prod", "staging"}

    now = utc_now()
    if core_rule_changes:
        if (
            is_prod_env
            and negocio.bloqueado_hasta is not None
            and now < _as_utc(negocio.bloqueado_hasta)
        ):
            until_iso = _as_utc(negocio.bloqueado_hasta).isoformat().replace("+00:00", "Z")
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "No se puede cambiar el programa de lealtad durante el periodo de permanencia "
                    f"activo (bloqueado hasta {until_iso}). El límite es de mínimo 30 días (1 mes) "
                    "y máximo 365 días (1 año)."
                ),
            )
        negocio.modo_lealtad = payload.modo_lealtad.value
        negocio.regla_json = payload.regla_json
        negocio.periodo_bloqueo_dias = payload.periodo_bloqueo_dias
        negocio.ultimo_cambio_programa_en = now
        negocio.bloqueado_hasta = now + timedelta(days=payload.periodo_bloqueo_dias)
    else:
        negocio.regla_json = payload.regla_json
        negocio.periodo_bloqueo_dias = payload.periodo_bloqueo_dias

    negocio.activo = payload.activo
    if payload.nombre_negocio is not None:
        negocio.nombre_negocio = payload.nombre_negocio
    if payload.horario is not None:
        negocio.horario = payload.horario
    if payload.descripcion is not None:
        negocio.descripcion = payload.descripcion
    if payload.ubicacion is not None:
        negocio.ubicacion = payload.ubicacion
    if payload.redes is not None:
        negocio.redes = payload.redes
    if payload.logo_url is not None:
        negocio.logo_url = payload.logo_url

    session.add(negocio)
    _record_audit(
        session,
        negocio_id=negocio.id,  # type: ignore[arg-type]
        tipo="CONFIGURACION",
        accion="CONFIG_ACTUALIZADA",
        referencia=negocio.modo_lealtad,
        detalle=f"Regla de lealtad actualizada a {negocio.modo_lealtad} (activo={negocio.activo}).",
        metadata_json={"modo_lealtad": negocio.modo_lealtad, "activo": negocio.activo},
    )
    session.commit()
    session.refresh(negocio)
    return _negocio_to_response(negocio)


# ---------------------------------------------------------------------------
# Catálogo SQL de Productos / Servicios
# ---------------------------------------------------------------------------


@app.get("/api/productos", response_model=list[ProductoCatalogo], tags=["Catálogo"])
def listar_productos(
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(
        require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO, RolUsuario.CLIENTE)
    ),
    app_settings: Settings = Depends(get_settings),
) -> list[ProductoCatalogo]:
    """Retorna el catálogo SQL de productos/servicios del comercio."""
    negocio_id = current_user.negocio_id or app_settings.default_negocio_id
    _ensure_default_negocio(session, negocio_id, app_settings)
    productos = _ensure_default_productos(session, negocio_id)
    return [
        ProductoCatalogo(
            id=p.codigo,
            nombre=p.nombre,
            precio_mxn=float(p.precio_mxn),
            descripcion=p.descripcion,
            tipo=p.tipo,
            activo=p.activo,
        )
        for p in productos
    ]


@app.post(
    "/api/productos",
    response_model=ProductoCatalogo,
    status_code=status.HTTP_201_CREATED,
    tags=["Catálogo"],
)
def crear_producto(
    payload: ProductoCreateRequest,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
    app_settings: Settings = Depends(get_settings),
) -> ProductoCatalogo:
    """Agrega un producto o servicio al catálogo SQL (solo ADMIN)."""
    negocio_id = current_user.negocio_id or app_settings.default_negocio_id
    _ensure_default_negocio(session, negocio_id, app_settings)

    existing = session.exec(
        select(ProductoServicio).where(
            ProductoServicio.codigo == payload.codigo,
            ProductoServicio.negocio_id == negocio_id,
        )
    ).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un producto/servicio con ese código.",
        )

    prod = ProductoServicio(
        codigo=payload.codigo,
        negocio_id=negocio_id,
        nombre=payload.nombre,
        precio_mxn=payload.precio_mxn,
        descripcion=payload.descripcion,
        tipo=payload.tipo.value,
        activo=True,
    )
    session.add(prod)
    session.commit()
    session.refresh(prod)
    return ProductoCatalogo(
        id=prod.codigo,
        nombre=prod.nombre,
        precio_mxn=float(prod.precio_mxn),
        descripcion=prod.descripcion,
        tipo=prod.tipo,
        activo=prod.activo,
    )


@app.put("/api/productos/{codigo}", response_model=ProductoCatalogo, tags=["Catálogo"])
def actualizar_producto(
    codigo: str,
    payload: ProductoUpdateRequest,
    session: Session = Depends(get_session),
    admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
    app_settings: Settings = Depends(get_settings),
) -> ProductoCatalogo:
    """Actualiza un producto o servicio del catálogo SQL (solo ADMIN, aislado por comercio)."""
    negocio_id = _user_negocio_id(admin, app_settings)
    prod = session.exec(
        select(ProductoServicio).where(
            ProductoServicio.codigo == codigo,
            ProductoServicio.negocio_id == negocio_id,
        )
    ).first()
    if not prod:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Producto no encontrado.")

    if payload.nombre is not None:
        prod.nombre = payload.nombre
    if payload.precio_mxn is not None:
        prod.precio_mxn = payload.precio_mxn
    if payload.descripcion is not None:
        prod.descripcion = payload.descripcion
    if payload.tipo is not None:
        prod.tipo = payload.tipo.value
    if payload.activo is not None:
        prod.activo = payload.activo

    session.add(prod)
    session.commit()
    session.refresh(prod)
    return ProductoCatalogo(
        id=prod.codigo,
        nombre=prod.nombre,
        precio_mxn=float(prod.precio_mxn),
        descripcion=prod.descripcion,
        tipo=prod.tipo,
        activo=prod.activo,
    )


@app.delete("/api/productos/{codigo}", tags=["Catálogo"])
def desactivar_producto(
    codigo: str,
    session: Session = Depends(get_session),
    admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
    app_settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Desactiva un producto o servicio del catálogo SQL (solo ADMIN, aislado por comercio)."""
    negocio_id = _user_negocio_id(admin, app_settings)
    prod = session.exec(
        select(ProductoServicio).where(
            ProductoServicio.codigo == codigo,
            ProductoServicio.negocio_id == negocio_id,
        )
    ).first()
    if not prod:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Producto no encontrado.")
    prod.activo = False
    session.add(prod)
    session.commit()
    return {"status": "deactivated", "id": prod.codigo}


# ---------------------------------------------------------------------------
# Recompensas y Canje Atómico de Cupones (B13 + Canje por código)
# ---------------------------------------------------------------------------


def _redeem_coupon_atomic(
    session: Session, raw_code: str, negocio_id: int
) -> CanjearCuponResponse:
    """Canjea un cupón del comercio en un SQL UPDATE atómico validando vigencia."""
    normalized_code = raw_code.strip().upper()
    if not normalized_code:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El código de cupón no puede estar vacío.",
        )

    now = utc_now()
    stmt = (
        update(RecompensasCanjeadas)
        .where(
            col(RecompensasCanjeadas.codigo_cupon) == normalized_code,
            col(RecompensasCanjeadas.negocio_id) == negocio_id,
            col(RecompensasCanjeadas.canjeado) == False,  # noqa: E712
            (col(RecompensasCanjeadas.expira_en).is_(None))
            | (col(RecompensasCanjeadas.expira_en) > now),
        )
        .values(canjeado=True, canjeado_en=now)
    )
    result = session.execute(stmt)
    session.commit()

    if int(getattr(result, "rowcount", 0) or 0) == 0:
        cupon_existente = session.exec(
            select(RecompensasCanjeadas).where(
                RecompensasCanjeadas.codigo_cupon == normalized_code,
                RecompensasCanjeadas.negocio_id == negocio_id,
            )
        ).first()
        if not cupon_existente:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cupón no encontrado.",
            )
        if cupon_existente.canjeado:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Este cupón ya fue canjeado anteriormente.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este cupón ha expirado y ya no puede canjearse.",
        )

    cupon = session.exec(
        select(RecompensasCanjeadas).where(
            RecompensasCanjeadas.codigo_cupon == normalized_code,
            RecompensasCanjeadas.negocio_id == negocio_id,
        )
    ).first()
    assert cupon is not None
    _record_audit(
        session,
        negocio_id=negocio_id,
        tipo="RECOMPENSA",
        accion="CUPON_CANJEADO",
        referencia=cupon.codigo_cupon,
        detalle=f"Cupón {cupon.codigo_cupon} canjeado en mostrador ({cupon.descripcion}).",
    )
    session.commit()
    return CanjearCuponResponse(
        status="redeemed",
        codigo_cupon=cupon.codigo_cupon,
        descripcion=cupon.descripcion,
        canjeado=cupon.canjeado,
    )


@app.get(
    "/api/recompensas/{codigo_cupon}",
    response_model=CuponDetalleResponse,
    tags=["Recompensas"],
)
def consultar_cupon(
    codigo_cupon: str,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> CuponDetalleResponse:
    """Consulta la validez de un cupón del comercio por código antes de canjearlo en caja."""
    normalized_code = codigo_cupon.strip().upper()
    negocio_id = _user_negocio_id(current_user, app_settings)
    row = session.exec(
        select(RecompensasCanjeadas, Cliente)
        .join(Cliente, RecompensasCanjeadas.cliente_id == Cliente.id)  # type: ignore[arg-type]
        .where(
            RecompensasCanjeadas.codigo_cupon == normalized_code,
            RecompensasCanjeadas.negocio_id == negocio_id,
        )
    ).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cupón no encontrado.")
    cupon, cliente = row
    return CuponDetalleResponse(
        codigo_cupon=cupon.codigo_cupon,
        descripcion=cupon.descripcion,
        canjeado=cupon.canjeado,
        cliente_nombre=cliente.nombre,
        cliente_telefono=cliente.telefono,
        creado_en=cupon.creado_en,
    )


@app.post(
    "/api/recompensas/canjear",
    response_model=CanjearCuponResponse,
    tags=["Recompensas"],
)
def canjear_cupon_por_codigo(
    payload: CanjearCuponCodigoRequest,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> CanjearCuponResponse:
    """Valida y canjea atómicamente un cupón enviando el código en el cuerpo JSON."""
    assert payload.codigo_cupon is not None
    return _redeem_coupon_atomic(
        session, payload.codigo_cupon, _user_negocio_id(current_user, app_settings)
    )


@app.post(
    "/api/recompensas/{codigo_cupon}/canjear",
    response_model=CanjearCuponResponse,
    tags=["Recompensas"],
)
def canjear_cupon(
    codigo_cupon: str,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> CanjearCuponResponse:
    """Valida y marca como canjeado atómicamente un cupón en mostrador."""
    return _redeem_coupon_atomic(
        session, codigo_cupon, _user_negocio_id(current_user, app_settings)
    )


# ---------------------------------------------------------------------------
# CRM — Administración de Recompensas con Empresas Afiliadas (Ideas App)
# ---------------------------------------------------------------------------


def _recompensa_afiliada_to_response(
    recompensa: RecompensaAfiliada,
    empresa_nombre: str | None = None,
) -> RecompensaAfiliadaResponse:
    return RecompensaAfiliadaResponse(
        id=recompensa.id,  # type: ignore[arg-type]
        empresa_id=recompensa.empresa_id,
        empresa_nombre=empresa_nombre,
        titulo=recompensa.titulo,
        descripcion=recompensa.descripcion,
        nivel_minimo=recompensa.nivel_minimo,
        puntos_costo=float(recompensa.puntos_costo),
        activa=recompensa.activa,
        creado_en=recompensa.creado_en,
    )


@app.get(
    "/api/crm/empresas-afiliadas",
    response_model=list[EmpresaAfiliadaResponse],
    tags=["CRM Afiliados"],
)
def listar_empresas_afiliadas(
    solo_activas: bool = True,
    nivel_vip: str | None = Query(default=None),
    session: Session = Depends(get_session),
    _current_user: Usuario = Depends(
        require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO, RolUsuario.CLIENTE)
    ),
) -> list[EmpresaAfiliadaResponse]:
    """Lista las empresas afiliadas del CRM junto con sus recompensas por nivel."""
    stmt = select(EmpresaAfiliada)
    if solo_activas:
        stmt = stmt.where(EmpresaAfiliada.activa == True)  # noqa: E712
    empresas = session.exec(stmt.order_by(EmpresaAfiliada.id)).all()  # type: ignore[arg-type]
    if not empresas:
        return []

    empresa_ids = [e.id for e in empresas if e.id is not None]
    rec_stmt = select(RecompensaAfiliada).where(
        RecompensaAfiliada.empresa_id.in_(empresa_ids)  # type: ignore[attr-defined]
    )
    if solo_activas:
        rec_stmt = rec_stmt.where(RecompensaAfiliada.activa == True)  # noqa: E712
    recompensas = session.exec(rec_stmt.order_by(RecompensaAfiliada.id)).all()  # type: ignore[arg-type]

    user_rank = NIVEL_VIP_RANK.get(nivel_vip.upper()) if nivel_vip else None
    rec_by_empresa: dict[int, list[RecompensaAfiliadaResponse]] = {}
    empresa_names = {e.id: e.nombre for e in empresas}
    for r in recompensas:
        if user_rank is not None and NIVEL_VIP_RANK.get(r.nivel_minimo, 0) > user_rank:
            continue
        rec_by_empresa.setdefault(r.empresa_id, []).append(
            _recompensa_afiliada_to_response(r, empresa_names.get(r.empresa_id))
        )

    return [
        EmpresaAfiliadaResponse(
            id=e.id,  # type: ignore[arg-type]
            nombre=e.nombre,
            giro=e.giro,
            descripcion=e.descripcion,
            contacto=e.contacto,
            ubicacion=e.ubicacion,
            logo_url=e.logo_url,
            activa=e.activa,
            creado_en=e.creado_en,
            recompensas=rec_by_empresa.get(e.id or -1, []),
        )
        for e in empresas
    ]


@app.post(
    "/api/crm/empresas-afiliadas",
    response_model=EmpresaAfiliadaResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["CRM Afiliados"],
)
def crear_empresa_afiliada(
    payload: EmpresaAfiliadaCreateRequest,
    session: Session = Depends(get_session),
    _admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
) -> EmpresaAfiliadaResponse:
    """Registra una empresa afiliada en el CRM (solo ADMIN)."""
    existing = session.exec(
        select(EmpresaAfiliada).where(EmpresaAfiliada.nombre == payload.nombre)
    ).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe una empresa afiliada con ese nombre.",
        )

    empresa = EmpresaAfiliada(
        nombre=payload.nombre,
        giro=payload.giro,
        descripcion=payload.descripcion,
        contacto=payload.contacto,
        ubicacion=payload.ubicacion,
        logo_url=payload.logo_url,
        activa=payload.activa,
    )
    session.add(empresa)
    session.commit()
    session.refresh(empresa)
    return EmpresaAfiliadaResponse(
        id=empresa.id,  # type: ignore[arg-type]
        nombre=empresa.nombre,
        giro=empresa.giro,
        descripcion=empresa.descripcion,
        contacto=empresa.contacto,
        ubicacion=empresa.ubicacion,
        logo_url=empresa.logo_url,
        activa=empresa.activa,
        creado_en=empresa.creado_en,
        recompensas=[],
    )


@app.put(
    "/api/crm/empresas-afiliadas/{empresa_id}",
    response_model=EmpresaAfiliadaResponse,
    tags=["CRM Afiliados"],
)
def actualizar_empresa_afiliada(
    empresa_id: int,
    payload: EmpresaAfiliadaUpdateRequest,
    session: Session = Depends(get_session),
    _admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
) -> EmpresaAfiliadaResponse:
    """Actualiza los datos de una empresa afiliada en el CRM (solo ADMIN)."""
    empresa = session.get(EmpresaAfiliada, empresa_id)
    if not empresa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa afiliada no encontrada.",
        )

    if payload.nombre is not None:
        empresa.nombre = payload.nombre
    if payload.giro is not None:
        empresa.giro = payload.giro
    if payload.descripcion is not None:
        empresa.descripcion = payload.descripcion
    if payload.contacto is not None:
        empresa.contacto = payload.contacto
    if payload.ubicacion is not None:
        empresa.ubicacion = payload.ubicacion
    if payload.logo_url is not None:
        empresa.logo_url = payload.logo_url
    if payload.activa is not None:
        empresa.activa = payload.activa

    session.add(empresa)
    session.commit()
    session.refresh(empresa)

    recompensas = session.exec(
        select(RecompensaAfiliada).where(RecompensaAfiliada.empresa_id == empresa.id)
    ).all()
    return EmpresaAfiliadaResponse(
        id=empresa.id,  # type: ignore[arg-type]
        nombre=empresa.nombre,
        giro=empresa.giro,
        descripcion=empresa.descripcion,
        contacto=empresa.contacto,
        ubicacion=empresa.ubicacion,
        logo_url=empresa.logo_url,
        activa=empresa.activa,
        creado_en=empresa.creado_en,
        recompensas=[_recompensa_afiliada_to_response(r, empresa.nombre) for r in recompensas],
    )


@app.delete("/api/crm/empresas-afiliadas/{empresa_id}", tags=["CRM Afiliados"])
def desactivar_empresa_afiliada(
    empresa_id: int,
    session: Session = Depends(get_session),
    _admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
) -> dict[str, object]:
    """Desactiva una empresa afiliada del CRM (solo ADMIN)."""
    empresa = session.get(EmpresaAfiliada, empresa_id)
    if not empresa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa afiliada no encontrada.",
        )
    empresa.activa = False
    session.add(empresa)
    session.commit()
    return {"status": "deactivated", "empresa_id": empresa_id}


@app.get(
    "/api/crm/recompensas-afiliadas",
    response_model=list[RecompensaAfiliadaResponse],
    tags=["CRM Afiliados"],
)
def listar_recompensas_afiliadas(
    empresa_id: int | None = Query(default=None, gt=0),
    nivel_vip: str | None = Query(default=None),
    solo_activas: bool = True,
    session: Session = Depends(get_session),
    _current_user: Usuario = Depends(
        require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO, RolUsuario.CLIENTE)
    ),
) -> list[RecompensaAfiliadaResponse]:
    """Lista las recompensas de empresas afiliadas filtrables por empresa y nivel VIP."""
    stmt = select(RecompensaAfiliada, EmpresaAfiliada).join(
        EmpresaAfiliada, RecompensaAfiliada.empresa_id == EmpresaAfiliada.id  # type: ignore[arg-type]
    )
    if empresa_id is not None:
        stmt = stmt.where(RecompensaAfiliada.empresa_id == empresa_id)
    if solo_activas:
        stmt = stmt.where(
            RecompensaAfiliada.activa == True,  # noqa: E712
            EmpresaAfiliada.activa == True,  # noqa: E712
        )
    rows = session.exec(stmt.order_by(RecompensaAfiliada.id)).all()  # type: ignore[arg-type]
    user_rank = NIVEL_VIP_RANK.get(nivel_vip.upper()) if nivel_vip else None

    result: list[RecompensaAfiliadaResponse] = []
    for rec, emp in rows:
        if user_rank is not None and NIVEL_VIP_RANK.get(rec.nivel_minimo, 0) > user_rank:
            continue
        result.append(_recompensa_afiliada_to_response(rec, emp.nombre))
    return result


@app.post(
    "/api/crm/recompensas-afiliadas",
    response_model=RecompensaAfiliadaResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["CRM Afiliados"],
)
def crear_recompensa_afiliada(
    payload: RecompensaAfiliadaCreateRequest,
    session: Session = Depends(get_session),
    _admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
) -> RecompensaAfiliadaResponse:
    """Crea una recompensa por nivel VIP asociada a una empresa afiliada (solo ADMIN)."""
    empresa = session.get(EmpresaAfiliada, payload.empresa_id)
    if not empresa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa afiliada no encontrada.",
        )

    recompensa = RecompensaAfiliada(
        empresa_id=payload.empresa_id,
        titulo=payload.titulo,
        descripcion=payload.descripcion,
        nivel_minimo=payload.nivel_minimo.value,
        puntos_costo=payload.puntos_costo,
        activa=payload.activa,
    )
    session.add(recompensa)
    session.commit()
    session.refresh(recompensa)
    return _recompensa_afiliada_to_response(recompensa, empresa.nombre)


@app.put(
    "/api/crm/recompensas-afiliadas/{recompensa_id}",
    response_model=RecompensaAfiliadaResponse,
    tags=["CRM Afiliados"],
)
def actualizar_recompensa_afiliada(
    recompensa_id: int,
    payload: RecompensaAfiliadaUpdateRequest,
    session: Session = Depends(get_session),
    _admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
) -> RecompensaAfiliadaResponse:
    """Actualiza una recompensa afiliada del CRM (solo ADMIN)."""
    recompensa = session.get(RecompensaAfiliada, recompensa_id)
    if not recompensa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recompensa afiliada no encontrada.",
        )

    if payload.titulo is not None:
        recompensa.titulo = payload.titulo
    if payload.descripcion is not None:
        recompensa.descripcion = payload.descripcion
    if payload.nivel_minimo is not None:
        recompensa.nivel_minimo = payload.nivel_minimo.value
    if payload.puntos_costo is not None:
        recompensa.puntos_costo = payload.puntos_costo
    if payload.activa is not None:
        recompensa.activa = payload.activa

    session.add(recompensa)
    session.commit()
    session.refresh(recompensa)
    empresa = session.get(EmpresaAfiliada, recompensa.empresa_id)
    return _recompensa_afiliada_to_response(recompensa, empresa.nombre if empresa else None)


@app.delete("/api/crm/recompensas-afiliadas/{recompensa_id}", tags=["CRM Afiliados"])
def desactivar_recompensa_afiliada(
    recompensa_id: int,
    session: Session = Depends(get_session),
    _admin: Usuario = Depends(require_roles(RolUsuario.ADMIN)),
) -> dict[str, object]:
    """Desactiva una recompensa afiliada del CRM (solo ADMIN)."""
    recompensa = session.get(RecompensaAfiliada, recompensa_id)
    if not recompensa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recompensa afiliada no encontrada.",
        )
    recompensa.activa = False
    session.add(recompensa)
    session.commit()
    return {"status": "deactivated", "recompensa_id": recompensa_id}


@app.post(
    "/api/crm/recompensas-afiliadas/{recompensa_id}/emitir",
    response_model=EmitirRecompensaAfiliadaResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["CRM Afiliados"],
)
def emitir_recompensa_afiliada(
    recompensa_id: int,
    payload: EmitirRecompensaAfiliadaRequest,
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(
        require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO, RolUsuario.CLIENTE)
    ),
    app_settings: Settings = Depends(get_settings),
) -> EmitirRecompensaAfiliadaResponse:
    """Emite un cupón de empresa afiliada validando nivel VIP mínimo y saldo de puntos."""
    if current_user.rol == RolUsuario.CLIENTE.value and current_user.telefono != payload.telefono:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Un cliente solo puede emitir recompensas para su propio teléfono.",
        )

    recompensa = session.get(RecompensaAfiliada, recompensa_id)
    if not recompensa or not recompensa.activa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recompensa afiliada no encontrada o inactiva.",
        )

    empresa = session.get(EmpresaAfiliada, recompensa.empresa_id)
    if not empresa or not empresa.activa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La empresa afiliada no se encuentra activa.",
        )

    cliente = session.exec(select(Cliente).where(Cliente.telefono == payload.telefono)).first()
    if not cliente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado.")

    negocio_id = current_user.negocio_id or app_settings.default_negocio_id
    saldo = get_or_create_cliente_saldo(session, cliente, negocio_id)

    cliente_rank = NIVEL_VIP_RANK.get(saldo.nivel_vip, 0)
    required_rank = NIVEL_VIP_RANK.get(recompensa.nivel_minimo, 0)
    if cliente_rank < required_rank:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Nivel insuficiente: se requiere nivel {recompensa.nivel_minimo} "
                f"(nivel actual: {saldo.nivel_vip})."
            ),
        )

    costo = Decimal(str(recompensa.puntos_costo)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if costo > Decimal("0.00"):
        deduct_stmt = (
            update(ClienteNegocioSaldo)
            .where(
                col(ClienteNegocioSaldo.id) == saldo.id,
                col(ClienteNegocioSaldo.puntos_saldo) >= costo,
            )
            .values(
                puntos_saldo=col(ClienteNegocioSaldo.puntos_saldo) - costo,
                actualizado_en=utc_now(),
            )
        )
        deduct_res = session.execute(deduct_stmt)
        if int(getattr(deduct_res, "rowcount", 0) or 0) == 0:
            session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Saldo de puntos insuficiente (requerido: {costo:.2f}, "
                    f"disponible: {float(saldo.puntos_saldo):.2f})."
                ),
            )
        session.flush()
        session.refresh(saldo)

    nuevo_saldo = Decimal(str(saldo.puntos_saldo)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if negocio_id == app_settings.default_negocio_id:
        cliente.puntos_saldo = nuevo_saldo
        session.add(cliente)

    codigo_cupon = f"AFIL-{uuid.uuid4().hex[:8].upper()}"
    cupon = RecompensasCanjeadas(
        cliente_id=cliente.id,  # type: ignore[arg-type]
        negocio_id=negocio_id,
        empresa_afiliada_id=empresa.id,
        codigo_cupon=codigo_cupon,
        descripcion=f"[{empresa.nombre}] {recompensa.titulo}: {recompensa.descripcion}",
        canjeado=False,
    )
    session.add(cupon)
    session.commit()
    session.refresh(cupon)

    return EmitirRecompensaAfiliadaResponse(
        status="issued",
        codigo_cupon=cupon.codigo_cupon,
        empresa_nombre=empresa.nombre,
        titulo=recompensa.titulo,
        descripcion=cupon.descripcion,
        puntos_descontados=float(costo),
        puntos_saldo_restante=float(nuevo_saldo),
    )


# ---------------------------------------------------------------------------
# Auditoría Técnica Persistente (P-11)
# ---------------------------------------------------------------------------


@app.get("/api/auditoria", response_model=list[AuditEventResponse], tags=["Auditoría"])
def listar_auditoria(
    tipo: str = "ALL",
    estado: str = "ALL",
    q: str = "",
    limit: int = Query(default=100, ge=1, le=200),
    session: Session = Depends(get_session),
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> list[AuditEventResponse]:
    """Retorna registros persistentes y sanitizados de auditoría aislados por comercio."""
    negocio_id = _user_negocio_id(current_user, app_settings)
    rows = session.exec(
        select(AuditEvent)
        .where(AuditEvent.negocio_id == negocio_id)
        .order_by(AuditEvent.id.desc())  # type: ignore[union-attr]
        .limit(limit)
    ).all()
    tipo_f = tipo.strip().upper()
    estado_f = estado.strip().upper()
    query = q.strip().lower()
    result: list[AuditEventResponse] = []
    for ev in rows:
        if tipo_f != "ALL" and ev.tipo.upper() != tipo_f:
            continue
        if estado_f != "ALL" and ev.estado.upper() != estado_f:
            continue
        if query:
            haystack = f"{ev.accion} {ev.referencia or ''} {ev.detalle}".lower()
            if query not in haystack:
                continue
        result.append(
            AuditEventResponse(
                id=ev.id,  # type: ignore[arg-type]
                tipo=ev.tipo,
                accion=ev.accion,
                referencia=ev.referencia,
                estado=ev.estado,
                detalle=ev.detalle,
                metadata_json=ev.metadata_json,
                creado_en=ev.creado_en,
            )
        )
    return result


# ---------------------------------------------------------------------------
# Desarrollo Local y Simulación (B5: deshabilitado fuera de local + requiere login)
# ---------------------------------------------------------------------------


_STATIC_DIR = Path(__file__).parent / "static"
if (_STATIC_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_STATIC_DIR / "assets")), name="assets")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def frontend_root() -> HTMLResponse:
    """Sirve la aplicación web principal PeyPoints."""
    return HTMLResponse(content=(_STATIC_DIR / "index.html").read_text(encoding="utf-8"))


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
    current_user: Usuario = Depends(require_roles(RolUsuario.ADMIN, RolUsuario.CAJERO)),
    app_settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Simula un webhook firmado Standard Webhooks de Pey solo en entorno local/mock."""
    if not app_settings.allow_dev_simulation:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La simulación de pagos está deshabilitada en este entorno.",
        )

    negocio_id = _user_negocio_id(current_user, app_settings)
    orden = session.exec(
        select(Orden).where(Orden.num_ref == num_ref, Orden.negocio_id == negocio_id)
    ).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada.")
    if orden.estado in {
        EstadoOrden.EXPIRED.value,
        EstadoOrden.FAILED.value,
        EstadoOrden.AWAITING_CONFIRMATION.value,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"No se puede simular pago para una orden en estado {orden.estado}.",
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
        "amount": float(orden.monto_mxn),
        "numRef": orden.num_ref,
        "transactionId": tx_id,
        "datePaid": int(time.time()),
        "metadata": {"order_ref": orden.num_ref, "simulated": True},
    }
    raw_bytes = json.dumps(payload).encode("utf-8")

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


# ---------------------------------------------------------------------------
# WebSocket Autenticado (B7)
# ---------------------------------------------------------------------------


@app.websocket("/ws/tablero")
async def websocket_tablero(
    websocket: WebSocket,
    session: Session = Depends(get_session),
    app_settings: Settings = Depends(get_settings),
) -> None:
    """Canal WebSocket autenticado en tiempo real para el dashboard de mostrador."""
    user = authenticate_websocket(websocket, session, app_settings)
    if user is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user_negocio_id = _user_negocio_id(user, app_settings)
    await ws_manager.connect(websocket, negocio_id=user_negocio_id)
    try:
        await ws_manager.send_personal_json(
            websocket,
            {
                "evento": "CONEXION_ESTABLECIDA",
                "data": {
                    "clientes_activos": ws_manager.active_count,
                    "usuario": user.username,
                    "rol": user.rol,
                },
            },
        )
        while True:
            message = await websocket.receive_text()
            if message.strip().lower() == "ping":
                await ws_manager.send_personal_json(websocket, {"evento": "PONG"})
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
