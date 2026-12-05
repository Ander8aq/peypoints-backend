from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Column, String, Text
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    """Retorna la estampa de tiempo actual en UTC."""
    return datetime.now(UTC)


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

    PENDING = "PENDING"
    PAID = "PAID"
    REWARDED = "REWARDED"
    EXPIRED = "EXPIRED"


class NivelVIP(StrEnum):
    """Niveles de membresía VIP."""

    BRONCE = "BRONCE"
    PLATA = "PLATA"
    ORO = "ORO"


class NegocioConfig(SQLModel, table=True):
    """Configuración comercial y reglas activas del motor de lealtad por comercio."""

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


class Cliente(SQLModel, table=True):
    """Perfil de cliente identificado por su número celular de 10 dígitos (CoDi)."""

    __tablename__ = "clientes"

    id: int | None = Field(default=None, primary_key=True)
    telefono: str = Field(sa_column=Column(String(10), unique=True, index=True, nullable=False))
    nombre: str = Field(sa_column=Column(String(100), nullable=False))
    puntos_saldo: float = Field(default=0.0, nullable=False)
    visitas_acumuladas: int = Field(default=0, nullable=False)
    gasto_acumulado_mxn: float = Field(default=0.0, nullable=False)
    nivel_vip: str = Field(
        default=NivelVIP.BRONCE.value,
        sa_column=Column(String(20), nullable=False, default=NivelVIP.BRONCE.value),
    )
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class Orden(SQLModel, table=True):
    """Orden transaccional de cobro CoDi y su ciclo de vida."""

    __tablename__ = "ordenes"

    id: int | None = Field(default=None, primary_key=True)
    num_ref: str = Field(sa_column=Column(String(64), unique=True, index=True, nullable=False))
    negocio_id: int = Field(foreign_key="negocios_config.id", nullable=False, index=True)
    cliente_id: int = Field(foreign_key="clientes.id", nullable=False, index=True)
    monto_mxn: float = Field(nullable=False)
    canal: str = Field(sa_column=Column(String(10), nullable=False))
    estado: str = Field(
        default=EstadoOrden.PENDING.value,
        sa_column=Column(String(20), index=True, nullable=False),
    )
    pey_transaction_id: str | None = Field(
        default=None,
        sa_column=Column(String(128), unique=True, index=True, nullable=True),
    )
    date_paid: datetime | None = Field(default=None, nullable=True)
    notification_sent: bool = Field(default=False, nullable=False)
    raw_webhook_payload: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class LedgerPuntos(SQLModel, table=True):
    """Asiento contable inmutable de recompensas con llave de idempotencia."""

    __tablename__ = "ledger_puntos"

    id: int | None = Field(default=None, primary_key=True)
    cliente_id: int = Field(foreign_key="clientes.id", nullable=False, index=True)
    orden_id: int = Field(foreign_key="ordenes.id", nullable=False, index=True)
    pey_transaction_id: str = Field(
        sa_column=Column(String(128), unique=True, index=True, nullable=False),
    )
    modo_aplicado: str = Field(sa_column=Column(String(30), nullable=False))
    beneficio_otorgado: str = Field(sa_column=Column(String(255), nullable=False))
    ahorro_comision_mxn: float = Field(nullable=False)
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)


class RecompensasCanjeadas(SQLModel, table=True):
    """Cupones emitidos por metas de visitas o gasto y su estado de canje."""

    __tablename__ = "recompensas_canjeadas"

    id: int | None = Field(default=None, primary_key=True)
    cliente_id: int = Field(foreign_key="clientes.id", nullable=False, index=True)
    codigo_cupon: str = Field(
        sa_column=Column(String(32), unique=True, index=True, nullable=False),
    )
    descripcion: str = Field(sa_column=Column(String(255), nullable=False))
    canjeado: bool = Field(default=False, nullable=False)
    creado_en: datetime = Field(default_factory=utc_now, nullable=False)
