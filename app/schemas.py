from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import CanalCobro, ModoLealtad, NivelVIP, RolUsuario, TipoProductoServicio
from app.validators import (
    validate_mexican_phone,
    validate_safe_logo_url,
    validate_safe_text,
    validate_strict_int,
    validate_strict_money,
    validate_strict_ratio,
)

# ---------------------------------------------------------------------------
# Autenticación y Usuarios
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    """Credenciales de acceso para obtener token JWT."""

    username: str = Field(..., min_length=2, max_length=60)
    password: str = Field(..., min_length=4, max_length=128)


class RegistroClienteRequest(BaseModel):
    """Registro público exclusivo para clientes (nunca permite asignar roles administrativos)."""

    username: str = Field(..., min_length=3, max_length=60)
    nombre: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8, max_length=128)
    telefono: str | None = Field(default=None)
    rol: str | None = Field(default=None)

    @field_validator("username")
    @classmethod
    def _clean_username(cls, value: str) -> str:
        cleaned = validate_safe_text(value, field_name="username", min_len=3, max_len=60)
        if " " in cleaned:
            raise ValueError("username no puede contener espacios.")
        return cleaned.lower()

    @field_validator("nombre")
    @classmethod
    def _clean_nombre(cls, value: str) -> str:
        return validate_safe_text(value, field_name="nombre", min_len=2, max_len=100)

    @field_validator("telefono")
    @classmethod
    def _clean_tel(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        return validate_mexican_phone(value)


class UsuarioCreateRequest(BaseModel):
    """Creación de usuarios por un administrador (ADMIN, CAJERO o CLIENTE)."""

    username: str = Field(..., min_length=3, max_length=60)
    nombre: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8, max_length=128)
    rol: RolUsuario = Field(default=RolUsuario.CAJERO)
    telefono: str | None = Field(default=None)
    activo: bool = True

    @field_validator("username")
    @classmethod
    def _clean_username(cls, value: str) -> str:
        cleaned = validate_safe_text(value, field_name="username", min_len=3, max_len=60)
        if " " in cleaned:
            raise ValueError("username no puede contener espacios.")
        return cleaned.lower()

    @field_validator("nombre")
    @classmethod
    def _clean_nombre(cls, value: str) -> str:
        return validate_safe_text(value, field_name="nombre", min_len=2, max_len=100)

    @field_validator("telefono")
    @classmethod
    def _clean_tel(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        return validate_mexican_phone(value)


class UsuarioResponse(BaseModel):
    """Representación pública segura de un usuario (nunca expone password_hash)."""

    id: int
    username: str
    nombre: str
    rol: str
    negocio_id: int
    telefono: str | None = None
    activo: bool
    creado_en: datetime


class TokenResponse(BaseModel):
    """Respuesta de login con JWT Bearer y perfil del usuario."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    usuario: UsuarioResponse


# ---------------------------------------------------------------------------
# Órdenes y Doble Confirmación al Pagar
# ---------------------------------------------------------------------------


class _CobroBaseRequest(BaseModel):
    """Campos comunes validados para preparar o emitir un cobro CoDi.

    extra='ignore' garantiza que cualquier negocio_id enviado por el cliente sea ignorado (N1).
    """

    model_config = ConfigDict(extra="ignore")

    telefono: str = Field(..., examples=["7221234567"])
    monto_mxn: Decimal = Field(..., examples=[65.00])
    canal: CanalCobro = Field(default=CanalCobro.PN, examples=["PN"])
    concepto: str = Field(..., min_length=1, max_length=40, examples=["Latte Sin Culpa"])
    nombre_cliente: str | None = Field(default=None, max_length=100)
    expiracion_segundos: int | None = Field(default=None, examples=[360])

    @field_validator("expiracion_segundos", mode="before")
    @classmethod
    def _validate_expiracion_segundos(cls, value: Any) -> int | None:
        if value is None or value == "":
            return None
        return validate_strict_int(
            value,
            field_name="expiracion_segundos",
            min_val=60,
            max_val=3600,
        )

    @field_validator("telefono", mode="before")
    @classmethod
    def _validate_phone(cls, value: Any) -> str:
        return validate_mexican_phone(value)

    @field_validator("monto_mxn", mode="before")
    @classmethod
    def _validate_amount(cls, value: Any) -> Decimal:
        return validate_strict_money(value, field_name="monto_mxn")

    @field_validator("concepto", mode="before")
    @classmethod
    def _validate_concepto(cls, value: Any) -> str:
        return validate_safe_text(
            value,
            field_name="concepto",
            min_len=1,
            max_len=40,
            forbid_plus=True,
            max_words=10,
        )

    @field_validator("nombre_cliente", mode="before")
    @classmethod
    def _validate_nombre_cliente(cls, value: Any) -> str | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return validate_safe_text(
            value,
            field_name="nombre_cliente",
            min_len=2,
            max_len=100,
            forbid_plus=True,
        )


class PrepararCobroRequest(_CobroBaseRequest):
    """Paso 1 de doble confirmación: valida y prepara el resumen antes de cobrar ante Pey."""


class PrepararCobroResponse(BaseModel):
    """Resumen de pre-cobro con token temporal para el Paso 2 de confirmación."""

    status: str = "awaiting_confirmation"
    num_ref: str
    confirmacion_token: str
    expira_confirmacion_en: datetime
    cliente_nombre: str
    cliente_telefono: str
    monto_mxn: float
    canal: str
    concepto: str
    estado: str = "AWAITING_CONFIRMATION"
    mensaje: str


class ConfirmarCobroRequest(BaseModel):
    """Paso 2 de doble confirmación para autorizar el envío real del cobro CoDi."""

    confirmacion_token: str = Field(..., min_length=8, max_length=128)
    confirmado: bool = True


class CobrarRequest(_CobroBaseRequest):
    """Payload para iniciar cobro CoDi (exige doble confirmación explícita)."""

    confirmado: bool = False
    confirmacion_token: str | None = None


class CobrarResponse(BaseModel):
    """Respuesta al iniciar un cobro CoDi."""

    status: str = "success"
    num_ref: str
    pey_transaction_id: str
    estado: str
    canal: str
    qr_data: str | None = None
    concepto: str | None = None
    expira_en: datetime | None = None
    mensaje: str


class ReenviarResponse(BaseModel):
    """Respuesta al reemitir una orden expirada o fallida."""

    status: str = "reissued"
    num_ref: str
    nuevo_pey_transaction_id: str
    estado: str
    canal: str
    qr_data: str | None = None
    concepto: str | None = None
    expira_en: datetime | None = None


# ---------------------------------------------------------------------------
# Clientes y Expediente
# ---------------------------------------------------------------------------


class ProgresoCliente(BaseModel):
    """Resumen de progreso de lealtad del cliente."""

    visitas_acumuladas: int
    visitas_meta: int
    visitas_restantes: int
    puntos_saldo: float
    gasto_acumulado_mxn: float
    meta_mxn: float
    nivel_vip: str


class CuponActivoResponse(BaseModel):
    """Cupón disponible o historial de cupones del cliente."""

    codigo_cupon: str
    descripcion: str
    canjeado: bool
    expira_en: datetime | None = None
    canjeado_en: datetime | None = None
    creado_en: datetime | None = None


class HistorialPagoItem(BaseModel):
    """Resumen de un pago confirmado del cliente."""

    num_ref: str
    monto_mxn: float
    date_paid: datetime | None = None
    beneficio_otorgado: str | None = None
    ahorro_comision_mxn: float | None = None


class ClienteExpedienteResponse(BaseModel):
    """Expediente completo de lealtad del cliente para frontend."""

    telefono: str
    nombre: str
    modo_actual: str
    progreso: ProgresoCliente
    cupones_activos: list[CuponActivoResponse]
    cupones_historial: list[CuponActivoResponse] = Field(default_factory=list)
    historial_reciente: list[HistorialPagoItem]


class ClienteResumenResponse(BaseModel):
    """Elemento del listado general de clientes para caja/admin."""

    id: int
    telefono: str
    nombre: str
    puntos_saldo: float
    visitas_acumuladas: int
    gasto_acumulado_mxn: float
    nivel_vip: str
    cupones_activos_count: int
    creado_en: datetime


class ClienteUpdateRequest(BaseModel):
    """Actualización de nombre de un cliente existente."""

    nombre: str = Field(..., min_length=2, max_length=100)

    @field_validator("nombre", mode="before")
    @classmethod
    def _validate_nombre(cls, value: Any) -> str:
        return validate_safe_text(value, field_name="nombre", min_len=2, max_len=100)


# ---------------------------------------------------------------------------
# Configuración de Negocio y Reglas de Lealtad (B8 + Bloqueo 30..365 días)
# ---------------------------------------------------------------------------


class NegocioConfigUpdateRequest(BaseModel):
    """Payload validado para actualizar estrategia de lealtad y metadatos del comercio."""

    modo_lealtad: ModoLealtad
    regla_json: dict[str, Any]
    activo: bool = True
    periodo_bloqueo_dias: int = Field(default=30, ge=30, le=365)
    # Metadatos opcionales del negocio (Tabla 2 Info Negocio)
    nombre_negocio: str | None = Field(default=None, max_length=120)
    horario: str | None = Field(default=None, max_length=120)
    descripcion: str | None = Field(default=None, max_length=255)
    ubicacion: str | None = Field(default=None, max_length=255)
    redes: str | None = Field(default=None, max_length=255)
    logo_url: str | None = Field(default=None, max_length=255)

    @field_validator("periodo_bloqueo_dias", mode="before")
    @classmethod
    def _validate_lock_days(cls, value: Any) -> int:
        if value is None:
            return 30
        return validate_strict_int(
            value,
            field_name="periodo_bloqueo_dias",
            min_val=30,
            max_val=365,
        )

    @field_validator(
        "nombre_negocio", "horario", "descripcion", "ubicacion", "redes", mode="before"
    )
    @classmethod
    def _validate_optional_text(cls, value: Any) -> str | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return validate_safe_text(value, field_name="campo_negocio", min_len=1, max_len=255)

    @field_validator("logo_url", mode="before")
    @classmethod
    def _validate_logo_url(cls, value: Any) -> str | None:
        return validate_safe_logo_url(value)

    @model_validator(mode="after")
    def _validate_regla_json(self) -> "NegocioConfigUpdateRequest":
        if not isinstance(self.regla_json, dict):
            raise ValueError("regla_json debe ser un objeto JSON válido.")

        # Prohibir símbolo '+' en cualquier valor de texto de los 4 módulos de recompensa.
        for key, raw_val in self.regla_json.items():
            if isinstance(raw_val, str) and "+" in raw_val:
                raise ValueError(f"El parámetro '{key}' no puede contener el símbolo '+'.")

        normalized: dict[str, Any] = {}

        if self.modo_lealtad == ModoLealtad.VISITS:
            visitas_meta = validate_strict_int(
                self.regla_json.get("visitas_meta", 5),
                field_name="visitas_meta",
                min_val=1,
                max_val=1000,
            )
            raw_min = self.regla_json.get(
                "monto_minimo_ticket",
                self.regla_json.get("monto_minimo", Decimal("0.01")),
            )
            monto_min = validate_strict_money(raw_min, field_name="monto_minimo_ticket")
            premio_desc = validate_safe_text(
                self.regla_json.get("premio_descripcion", "Bebida o Postre de Cortesía"),
                field_name="premio_descripcion",
                min_len=1,
                max_len=120,
                forbid_plus=True,
            )
            normalized = {
                "visitas_meta": visitas_meta,
                "monto_minimo_ticket": float(monto_min),
                "premio_descripcion": premio_desc,
            }

        elif self.modo_lealtad == ModoLealtad.POINTS:
            porcentaje = validate_strict_ratio(
                self.regla_json.get("porcentaje_cashback", Decimal("0.05")),
                field_name="porcentaje_cashback",
            )
            normalized = {"porcentaje_cashback": float(porcentaje)}

        elif self.modo_lealtad == ModoLealtad.SPEND_GOAL:
            meta_mxn = validate_strict_money(
                self.regla_json.get("meta_mxn", Decimal("500.00")),
                field_name="meta_mxn",
            )
            premio_desc = validate_safe_text(
                self.regla_json.get(
                    "premio_descripcion",
                    "Bono de $50 MXN de descuento en tu próxima compra",
                ),
                field_name="premio_descripcion",
                min_len=1,
                max_len=120,
                forbid_plus=True,
            )
            normalized = {
                "meta_mxn": float(meta_mxn),
                "premio_descripcion": premio_desc,
            }

        elif self.modo_lealtad == ModoLealtad.MEMBERSHIP:
            umbral_plata = validate_strict_int(
                self.regla_json.get("umbral_plata", 5),
                field_name="umbral_plata",
                min_val=1,
                max_val=10000,
            )
            umbral_oro = validate_strict_int(
                self.regla_json.get("umbral_oro", 10),
                field_name="umbral_oro",
                min_val=2,
                max_val=10000,
            )
            if umbral_oro <= umbral_plata:
                raise ValueError("umbral_oro debe ser estrictamente mayor que umbral_plata.")
            normalized = {
                "umbral_plata": umbral_plata,
                "umbral_oro": umbral_oro,
            }

        raw_vig = self.regla_json.get("vigencia_dias")
        if raw_vig is not None and raw_vig != "":
            normalized["vigencia_dias"] = validate_strict_int(
                raw_vig,
                field_name="vigencia_dias",
                min_val=1,
                max_val=3650,
            )

        raw_lim = self.regla_json.get("limite_recompensas_mes")
        if raw_lim is not None and raw_lim != "":
            normalized["limite_recompensas_mes"] = validate_strict_int(
                raw_lim,
                field_name="limite_recompensas_mes",
                min_val=1,
                max_val=1000,
            )

        raw_cond = self.regla_json.get("condiciones_canje")
        if raw_cond is not None and (not isinstance(raw_cond, str) or raw_cond.strip()):
            normalized["condiciones_canje"] = validate_safe_text(
                raw_cond,
                field_name="condiciones_canje",
                min_len=1,
                max_len=200,
                forbid_plus=True,
            )

        self.regla_json = normalized
        return self


class NegocioConfigResponse(BaseModel):
    """Representación pública de la configuración del comercio."""

    id: int
    nombre_negocio: str
    modo_lealtad: str
    regla_json: dict[str, Any]
    activo: bool
    horario: str | None = None
    descripcion: str | None = None
    ubicacion: str | None = None
    redes: str | None = None
    logo_url: str | None = None
    periodo_bloqueo_dias: int = 30
    ultimo_cambio_programa_en: datetime | None = None
    bloqueado_hasta: datetime | None = None


# ---------------------------------------------------------------------------
# Webhooks y Órdenes Resumen
# ---------------------------------------------------------------------------


class WebhookAckResponse(BaseModel):
    """Respuesta idempotente para eventos de Pey."""

    received: bool = True
    idempotent_processed: bool = True
    detail: str | None = None


class OrdenResumenResponse(BaseModel):
    """Vista resumida de orden para monitoreo en tablero o polling."""

    num_ref: str
    pey_transaction_id: str | None
    cliente_nombre: str
    cliente_telefono: str
    monto_mxn: float
    canal: str
    estado: str
    qr_data: str | None = None
    concepto: str | None = None
    expira_en: datetime | None = None
    doble_cobro_detectado: bool = False
    date_paid: datetime | None
    notification_sent: bool
    creado_en: datetime


class AuditEventResponse(BaseModel):
    """Evento sanitizado de auditoría técnica del comercio."""

    id: int
    tipo: str
    accion: str
    referencia: str | None = None
    estado: str
    detalle: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    creado_en: datetime


# ---------------------------------------------------------------------------
# Catálogo SQL de Productos y Servicios
# ---------------------------------------------------------------------------


class ProductoCatalogo(BaseModel):
    """Producto o servicio de catálogo del comercio."""

    id: str
    nombre: str
    precio_mxn: float
    descripcion: str
    tipo: str = TipoProductoServicio.PRODUCTO.value
    activo: bool = True


class ProductoCreateRequest(BaseModel):
    """Alta de producto o servicio en el catálogo SQL."""

    codigo: str = Field(..., min_length=2, max_length=64)
    nombre: str = Field(..., min_length=2, max_length=120)
    precio_mxn: Decimal
    descripcion: str = Field(..., min_length=2, max_length=255)
    tipo: TipoProductoServicio = Field(default=TipoProductoServicio.PRODUCTO)

    @field_validator("codigo", mode="before")
    @classmethod
    def _validate_codigo(cls, value: Any) -> str:
        cleaned = validate_safe_text(value, field_name="codigo", min_len=2, max_len=64)
        return cleaned.lower().replace(" ", "-")

    @field_validator("nombre", mode="before")
    @classmethod
    def _validate_nombre(cls, value: Any) -> str:
        return validate_safe_text(value, field_name="nombre", min_len=2, max_len=120)

    @field_validator("precio_mxn", mode="before")
    @classmethod
    def _validate_precio(cls, value: Any) -> Decimal:
        return validate_strict_money(value, field_name="precio_mxn")

    @field_validator("descripcion", mode="before")
    @classmethod
    def _validate_desc(cls, value: Any) -> str:
        return validate_safe_text(value, field_name="descripcion", min_len=2, max_len=255)


class ProductoUpdateRequest(BaseModel):
    """Edición de producto o servicio existente."""

    nombre: str | None = None
    precio_mxn: Decimal | None = None
    descripcion: str | None = None
    tipo: TipoProductoServicio | None = None
    activo: bool | None = None

    @field_validator("nombre", mode="before")
    @classmethod
    def _validate_nombre(cls, value: Any) -> str | None:
        if value is None:
            return None
        return validate_safe_text(value, field_name="nombre", min_len=2, max_len=120)

    @field_validator("precio_mxn", mode="before")
    @classmethod
    def _validate_precio(cls, value: Any) -> Decimal | None:
        if value is None:
            return None
        return validate_strict_money(value, field_name="precio_mxn")

    @field_validator("descripcion", mode="before")
    @classmethod
    def _validate_desc(cls, value: Any) -> str | None:
        if value is None:
            return None
        return validate_safe_text(value, field_name="descripcion", min_len=2, max_len=255)


# ---------------------------------------------------------------------------
# Recompensas y Canje de Cupones
# ---------------------------------------------------------------------------


class CanjearCuponCodigoRequest(BaseModel):
    """Payload alternativo para canje de cupón por código desde formulario."""

    codigo_cupon: str | None = Field(default=None, max_length=64)
    codigo: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _resolve_code(self) -> "CanjearCuponCodigoRequest":
        raw = (self.codigo_cupon or self.codigo or "").strip().upper()
        if not raw:
            raise ValueError("Debes proporcionar codigo_cupon.")
        if "+" in raw or "<" in raw or ">" in raw:
            raise ValueError("El código de cupón contiene caracteres inválidos.")
        self.codigo_cupon = raw
        return self


class CanjearCuponResponse(BaseModel):
    """Respuesta al validar y canjear un cupón en caja."""

    status: str
    codigo_cupon: str
    descripcion: str
    canjeado: bool


class CuponDetalleResponse(BaseModel):
    """Detalle de consulta previa de un cupón por código."""

    codigo_cupon: str
    descripcion: str
    canjeado: bool
    cliente_nombre: str
    cliente_telefono: str
    creado_en: datetime


# ---------------------------------------------------------------------------
# CRM de Empresas Afiliadas y Recompensas por Nivel
# ---------------------------------------------------------------------------


class EmpresaAfiliadaCreateRequest(BaseModel):
    """Alta de empresa afiliada en el CRM."""

    nombre: str = Field(..., min_length=2, max_length=120)
    giro: str | None = Field(default=None, max_length=80)
    descripcion: str = Field(..., min_length=2, max_length=255)
    contacto: str | None = Field(default=None, max_length=120)
    ubicacion: str | None = Field(default=None, max_length=255)
    logo_url: str | None = Field(default=None, max_length=255)
    activa: bool = True

    @field_validator("nombre", "descripcion", mode="before")
    @classmethod
    def _validate_req_text(cls, value: Any) -> str:
        return validate_safe_text(value, field_name="texto", min_len=2, max_len=255)

    @field_validator("giro", "contacto", "ubicacion", mode="before")
    @classmethod
    def _validate_opt_text(cls, value: Any) -> str | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return validate_safe_text(value, field_name="campo", min_len=1, max_len=255)

    @field_validator("logo_url", mode="before")
    @classmethod
    def _validate_logo(cls, value: Any) -> str | None:
        return validate_safe_logo_url(value)


class EmpresaAfiliadaUpdateRequest(BaseModel):
    """Actualización de empresa afiliada en el CRM."""

    nombre: str | None = None
    giro: str | None = None
    descripcion: str | None = None
    contacto: str | None = None
    ubicacion: str | None = None
    logo_url: str | None = None
    activa: bool | None = None

    @field_validator("nombre", "giro", "descripcion", "contacto", "ubicacion", mode="before")
    @classmethod
    def _validate_opt_text(cls, value: Any) -> str | None:
        if value is None:
            return None
        return validate_safe_text(value, field_name="campo", min_len=1, max_len=255)

    @field_validator("logo_url", mode="before")
    @classmethod
    def _validate_logo(cls, value: Any) -> str | None:
        return validate_safe_logo_url(value)


class RecompensaAfiliadaResponse(BaseModel):
    """Recompensa ofrecida por una empresa afiliada según nivel VIP."""

    id: int
    empresa_id: int
    empresa_nombre: str | None = None
    titulo: str
    descripcion: str
    nivel_minimo: str
    puntos_costo: float
    activa: bool
    creado_en: datetime


class EmpresaAfiliadaResponse(BaseModel):
    """Empresa afiliada del CRM con sus recompensas asociadas."""

    id: int
    nombre: str
    giro: str | None = None
    descripcion: str
    contacto: str | None = None
    ubicacion: str | None = None
    logo_url: str | None = None
    activa: bool
    creado_en: datetime
    recompensas: list[RecompensaAfiliadaResponse] = Field(default_factory=list)


class RecompensaAfiliadaCreateRequest(BaseModel):
    """Creación de recompensa con empresa afiliada."""

    empresa_id: int = Field(..., gt=0)
    titulo: str = Field(..., min_length=2, max_length=120)
    descripcion: str = Field(..., min_length=2, max_length=255)
    nivel_minimo: NivelVIP = Field(default=NivelVIP.BRONCE)
    puntos_costo: Decimal = Field(default=Decimal("0.00"))
    activa: bool = True

    @field_validator("titulo", "descripcion", mode="before")
    @classmethod
    def _validate_text(cls, value: Any) -> str:
        return validate_safe_text(value, field_name="recompensa", min_len=2, max_len=255)

    @field_validator("puntos_costo", mode="before")
    @classmethod
    def _validate_puntos(cls, value: Any) -> Decimal:
        return validate_strict_money(
            value,
            field_name="puntos_costo",
            min_amount=Decimal("0.00"),
            max_amount=Decimal("999999.99"),
        )


class RecompensaAfiliadaUpdateRequest(BaseModel):
    """Actualización de recompensa afiliada."""

    titulo: str | None = None
    descripcion: str | None = None
    nivel_minimo: NivelVIP | None = None
    puntos_costo: Decimal | None = None
    activa: bool | None = None

    @field_validator("titulo", "descripcion", mode="before")
    @classmethod
    def _validate_text(cls, value: Any) -> str | None:
        if value is None:
            return None
        return validate_safe_text(value, field_name="recompensa", min_len=2, max_len=255)

    @field_validator("puntos_costo", mode="before")
    @classmethod
    def _validate_puntos(cls, value: Any) -> Decimal | None:
        if value is None:
            return None
        return validate_strict_money(
            value,
            field_name="puntos_costo",
            min_amount=Decimal("0.00"),
            max_amount=Decimal("999999.99"),
        )


class EmitirRecompensaAfiliadaRequest(BaseModel):
    """Solicitud para emitir un cupón de empresa afiliada para un cliente."""

    telefono: str = Field(..., examples=["7221234567"])

    @field_validator("telefono", mode="before")
    @classmethod
    def _validate_phone(cls, value: Any) -> str:
        return validate_mexican_phone(value)


class EmitirRecompensaAfiliadaResponse(BaseModel):
    """Cupón emitido de una empresa afiliada."""

    status: str = "issued"
    codigo_cupon: str
    empresa_nombre: str
    titulo: str
    descripcion: str
    puntos_descontados: float
    puntos_saldo_restante: float
