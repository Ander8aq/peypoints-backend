from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Column,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    """Retorna la estampa de tiempo actual en UTC."""
    return datetime.now(UTC)


class RolUsuario(StrEnum):
    """Roles de usuario del sistema para control de acceso (RBAC)."""

    ADMIN = "ADMIN"
    CAJERO = "CAJERO"
    CLIENTE = "CLIENTE"


class ModoLealtad(StrEnum):
    """Modos soportados por el Motor de Lealtad Strategy."""

    POINTS = "POINTS"
    VISITS = "VISITS"
    SPEND_GOAL = "SPEND_GOAL"
    MEMBERSHIP = "MEMBERSHIP"


class CanalCobro(StrEnum):
    """Canales CoDi soportados a través de Pey."""

    PN = "PN"
    QR = "QR"


class EstadoOrden(StrEnum):
    """Estados válidos de la máquina de estados transaccional."""

    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    PENDING = "PENDING"
    PAID = "PAID"
    REWARDED = "REWARDED"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"


class NivelVIP(StrEnum):
    """Niveles de membresía VIP."""

    BRONCE = "BRONCE"
    PLATA = "PLATA"
    ORO = "ORO"


NIVEL_VIP_RANK: dict[str, int] = {
    NivelVIP.BRONCE.value: 0,
    NivelVIP.PLATA.value: 1,
    NivelVIP.ORO.value: 2,
}


class TipoProductoServicio(StrEnum):
    """Clasificación de catálogo del comercio (Tabla 3 Productos/Servicios)."""

    PRODUCTO = "PRODUCTO"
    SERVICIO = "SERVICIO"


class NegocioConfig(SQLModel, table=True):
    """Configuración comercial, metadatos y reglas activas del motor de lealtad por comercio."""

    __tablename__ = "negocios_config"

    id: int | None = Field(default=None, primary_key=True)
    nombre_negocio: str = Field(sa_column=Column(String(120), nullable=False))
    modo_lealtad: str = Field(
        default=ModoLealtad.VISITS.value,
        sa_column=Column(String(30), nullable=False),
    )
    regla_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    activo: bool = Field(default=True, nullable=False)
    # Metadatos del negocio (Tabla 2 Info Negocio)
    horario: str | None = Field(default=None, sa_column=Column(String(120), nullable=True))
    descripcion: str | None = Field(default=None, sa_column=Column(String(255), nullable=True))
    ubicacion: str | None = Field(default=None, sa_column=Column(String(255), nullable=True))
    redes: str | None = Field(default=None, sa_column=Column(String(255), nullable=True))
    logo_url: str | None = Field(default=None, sa_column=Column(String(255), nullable=True))
    # Periodo de bloqueo para cambio de programa de lealtad (30 a 365 días)
    periodo_bloqueo_dias: int = Field(default=30, nullable=False)
    ultimo_cambio_programa_en: datetime | None = Field(default=None, nullable=True)
    bloqueado_hasta: datetime | None = Field(default=None, nullable=True)


class Usuario(SQLModel, table=True):
    """Usuarios del sistema para login y control de acceso basado en roles."""

    __tablename__ = "usuarios"

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(sa_column=Column(String(60), unique=True, index=True, nullable=False))
    nombre: str = Field(sa_column=Column(String(100), nullable=False))
    password_hash: str = Field(sa_column=Column(String(255), nullable=False))
    rol: str = Field(
        default=RolUsuario.CLIENTE.value,
        sa_column=Column(String(20), index=True, nullable=False),
    )
    negocio_id: int = Field(default=1, foreign_key="negocios_config.id", nullable=False, index=True)
    telefono: str | None = Field(
        default=None, sa_column=Column(String(10), unique=True, index=True, nullable=True)
    )
    activo: bool = Field(default=True, nullable=False)
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class Cliente(SQLModel, table=True):
    """Perfil de cliente identificado por su número celular de 10 dígitos (CoDi)."""

    __tablename__ = "clientes"

    id: int | None = Field(default=None, primary_key=True)
    telefono: str = Field(sa_column=Column(String(10), unique=True, index=True, nullable=False))
    nombre: str = Field(sa_column=Column(String(100), nullable=False))
    puntos_saldo: Decimal = Field(
        default=Decimal("0.00"),
        sa_column=Column(Numeric(12, 2), nullable=False, default=Decimal("0.00")),
    )
    visitas_acumuladas: int = Field(default=0, nullable=False)
    gasto_acumulado_mxn: Decimal = Field(
        default=Decimal("0.00"),
        sa_column=Column(Numeric(12, 2), nullable=False, default=Decimal("0.00")),
    )
    nivel_vip: str = Field(
        default=NivelVIP.BRONCE.value,
        sa_column=Column(String(20), nullable=False, default=NivelVIP.BRONCE.value),
    )
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class ClienteNegocioSaldo(SQLModel, table=True):
    """Saldos de lealtad aislados por comercio para evitar mezcla entre negocios."""

    __tablename__ = "clientes_negocio_saldos"
    __table_args__ = (
        UniqueConstraint("cliente_id", "negocio_id", name="uq_cliente_negocio_saldo"),
    )

    id: int | None = Field(default=None, primary_key=True)
    cliente_id: int = Field(foreign_key="clientes.id", nullable=False, index=True)
    negocio_id: int = Field(foreign_key="negocios_config.id", nullable=False, index=True)
    puntos_saldo: Decimal = Field(
        default=Decimal("0.00"),
        sa_column=Column(Numeric(12, 2), nullable=False, default=Decimal("0.00")),
    )
    visitas_acumuladas: int = Field(default=0, nullable=False)
    gasto_acumulado_mxn: Decimal = Field(
        default=Decimal("0.00"),
        sa_column=Column(Numeric(12, 2), nullable=False, default=Decimal("0.00")),
    )
    nivel_vip: str = Field(
        default=NivelVIP.BRONCE.value,
        sa_column=Column(String(20), nullable=False, default=NivelVIP.BRONCE.value),
    )
    actualizado_en: datetime = Field(default_factory=utc_now, nullable=False)


class ProductoServicio(SQLModel, table=True):
    """Catálogo SQL de productos o servicios del comercio."""

    __tablename__ = "productos_servicios"
    __table_args__ = (
        UniqueConstraint("negocio_id", "codigo", name="uq_producto_negocio_codigo"),
    )

    id: int | None = Field(default=None, primary_key=True)
    codigo: str = Field(sa_column=Column(String(64), index=True, nullable=False))
    negocio_id: int = Field(default=1, foreign_key="negocios_config.id", nullable=False, index=True)
    nombre: str = Field(sa_column=Column(String(120), nullable=False))
    precio_mxn: Decimal = Field(sa_column=Column(Numeric(12, 2), nullable=False))
    descripcion: str = Field(sa_column=Column(String(255), nullable=False))
    tipo: str = Field(
        default=TipoProductoServicio.PRODUCTO.value,
        sa_column=Column(String(20), nullable=False),
    )
    activo: bool = Field(default=True, nullable=False)
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class Orden(SQLModel, table=True):
    """Orden transaccional de cobro CoDi y su ciclo de vida."""

    __tablename__ = "ordenes"

    id: int | None = Field(default=None, primary_key=True)
    num_ref: str = Field(sa_column=Column(String(64), unique=True, index=True, nullable=False))
    negocio_id: int = Field(foreign_key="negocios_config.id", nullable=False, index=True)
    cliente_id: int = Field(foreign_key="clientes.id", nullable=False, index=True)
    monto_mxn: Decimal = Field(sa_column=Column(Numeric(12, 2), nullable=False))
    canal: str = Field(sa_column=Column(String(10), nullable=False))
    concepto: str | None = Field(default=None, sa_column=Column(String(40), nullable=True))
    estado: str = Field(
        default=EstadoOrden.PENDING.value,
        sa_column=Column(String(32), index=True, nullable=False),
    )
    pey_transaction_id: str | None = Field(
        default=None,
        sa_column=Column(String(128), unique=True, index=True, nullable=True),
    )
    qr_data: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    date_paid: datetime | None = Field(default=None, nullable=True)
    expira_en: datetime | None = Field(default=None, nullable=True)
    confirmacion_token: str | None = Field(
        default=None,
        sa_column=Column(String(128), nullable=True),
    )
    confirmacion_expira_en: datetime | None = Field(default=None, nullable=True)
    doble_cobro_detectado: bool = Field(default=False, nullable=False)
    transacciones_previas: list[str] | None = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=True),
    )
    notification_sent: bool = Field(default=False, nullable=False)
    raw_webhook_payload: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class LedgerPuntos(SQLModel, table=True):
    """Asiento contable inmutable de recompensas con unicidad por orden y transacción."""

    __tablename__ = "ledger_puntos"

    id: int | None = Field(default=None, primary_key=True)
    cliente_id: int = Field(foreign_key="clientes.id", nullable=False, index=True)
    orden_id: int = Field(
        sa_column=Column(Integer, ForeignKey("ordenes.id"), unique=True, index=True, nullable=False)
    )
    pey_transaction_id: str = Field(
        sa_column=Column(String(128), unique=True, index=True, nullable=False),
    )
    modo_aplicado: str = Field(sa_column=Column(String(30), nullable=False))
    beneficio_otorgado: str = Field(sa_column=Column(String(255), nullable=False))
    ahorro_comision_mxn: Decimal = Field(sa_column=Column(Numeric(12, 4), nullable=False))
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class EmpresaAfiliada(SQLModel, table=True):
    """Empresas afiliadas para el CRM de administración de recompensas."""

    __tablename__ = "empresas_afiliadas"

    id: int | None = Field(default=None, primary_key=True)
    nombre: str = Field(sa_column=Column(String(120), unique=True, index=True, nullable=False))
    giro: str | None = Field(default=None, sa_column=Column(String(80), nullable=True))
    descripcion: str = Field(sa_column=Column(String(255), nullable=False))
    contacto: str | None = Field(default=None, sa_column=Column(String(120), nullable=True))
    ubicacion: str | None = Field(default=None, sa_column=Column(String(255), nullable=True))
    logo_url: str | None = Field(default=None, sa_column=Column(String(255), nullable=True))
    activa: bool = Field(default=True, nullable=False)
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class RecompensaAfiliada(SQLModel, table=True):
    """Recompensas configuradas por nivel VIP con empresas afiliadas (CRM)."""

    __tablename__ = "recompensas_afiliadas"

    id: int | None = Field(default=None, primary_key=True)
    empresa_id: int = Field(foreign_key="empresas_afiliadas.id", nullable=False, index=True)
    titulo: str = Field(sa_column=Column(String(120), nullable=False))
    descripcion: str = Field(sa_column=Column(String(255), nullable=False))
    nivel_minimo: str = Field(
        default=NivelVIP.BRONCE.value,
        sa_column=Column(String(20), nullable=False),
    )
    puntos_costo: Decimal = Field(
        default=Decimal("0.00"),
        sa_column=Column(Numeric(12, 2), nullable=False, default=Decimal("0.00")),
    )
    activa: bool = Field(default=True, nullable=False)
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class RecompensasCanjeadas(SQLModel, table=True):
    """Cupones emitidos por metas de visitas, gasto o empresas afiliadas."""

    __tablename__ = "recompensas_canjeadas"

    id: int | None = Field(default=None, primary_key=True)
    cliente_id: int = Field(foreign_key="clientes.id", nullable=False, index=True)
    negocio_id: int | None = Field(default=1, foreign_key="negocios_config.id", nullable=True)
    empresa_afiliada_id: int | None = Field(
        default=None, foreign_key="empresas_afiliadas.id", nullable=True
    )
    codigo_cupon: str = Field(
        sa_column=Column(String(32), unique=True, index=True, nullable=False),
    )
    descripcion: str = Field(sa_column=Column(String(255), nullable=False))
    canjeado: bool = Field(default=False, nullable=False)
    expira_en: datetime | None = Field(default=None, nullable=True)
    canjeado_en: datetime | None = Field(default=None, nullable=True)
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class AuditEvent(SQLModel, table=True):
    """Registro persistente y sanitizado de auditoría técnica aislado por comercio."""

    __tablename__ = "auditoria_eventos"

    id: int | None = Field(default=None, primary_key=True)
    negocio_id: int = Field(default=1, foreign_key="negocios_config.id", nullable=False, index=True)
    tipo: str = Field(sa_column=Column(String(30), index=True, nullable=False))
    accion: str = Field(sa_column=Column(String(64), nullable=False))
    referencia: str | None = Field(
        default=None, sa_column=Column(String(64), index=True, nullable=True)
    )
    estado: str = Field(default="OK", sa_column=Column(String(16), index=True, nullable=False))
    detalle: str = Field(sa_column=Column(String(255), nullable=False))
    metadata_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    creado_en: datetime = Field(default_factory=utc_now, index=True, nullable=False)
