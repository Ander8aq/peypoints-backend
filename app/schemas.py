from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.models import CanalCobro, ModoLealtad


class CobrarRequest(BaseModel):
    """Payload de entrada para iniciar un cobro CoDi vía Pey."""

    telefono: str = Field(..., min_length=10, max_length=15, examples=["7221234567"])
    monto_mxn: float = Field(..., gt=0, le=100000, examples=[0.01])
    canal: CanalCobro = Field(default=CanalCobro.PN, examples=["PN"])
    concepto: str = Field(..., min_length=1, max_length=40, examples=["Latte Sin Culpa"])
    nombre_cliente: str | None = Field(default=None, max_length=100)
    negocio_id: int | None = Field(default=None, gt=0)

    @field_validator("telefono")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        digits = "".join(ch for ch in value if ch.isdigit())
        if len(digits) == 12 and digits.startswith("52"):
            digits = digits[2:]
        elif len(digits) == 13 and digits.startswith("521"):
            digits = digits[3:]
        if len(digits) != 10:
            raise ValueError("El teléfono debe contener exactamente 10 dígitos.")
        return digits


class CobrarResponse(BaseModel):
    """Respuesta al iniciar un cobro CoDi."""

    status: str = "success"
    num_ref: str
    pey_transaction_id: str
    estado: str
    canal: str
    qr_data: str | None = None
    mensaje: str


class ReenviarResponse(BaseModel):
    """Respuesta al reemitir una orden expirada."""

    status: str = "reissued"
    num_ref: str
    nuevo_pey_transaction_id: str
    estado: str
    canal: str
    qr_data: str | None = None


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
    historial_reciente: list[HistorialPagoItem]


class NegocioConfigUpdateRequest(BaseModel):
    """Payload para actualizar dinámicamente la estrategia de lealtad del comercio."""

    modo_lealtad: ModoLealtad
    regla_json: dict[str, Any]
    activo: bool = True


class NegocioConfigResponse(BaseModel):
    """Representación pública de la configuración del comercio."""

    id: int
    nombre_negocio: str
    modo_lealtad: str
    regla_json: dict[str, Any]
    activo: bool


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
    date_paid: datetime | None
    notification_sent: bool
    creado_en: datetime


class ProductoCatalogo(BaseModel):
    """Producto de catálogo de prueba para demostración en mostrador."""

    id: str
    nombre: str
    precio_mxn: float
    descripcion: str


class CanjearCuponResponse(BaseModel):
    """Respuesta al validar y canjear un cupón en caja."""

    status: str
    codigo_cupon: str
    descripcion: str
    canjeado: bool
