import json
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.config import get_settings
from app.models import (
    Cliente,
    ClienteNegocioSaldo,
    EstadoOrden,
    LedgerPuntos,
    ModoLealtad,
    NegocioConfig,
    NivelVIP,
    Orden,
    RecompensasCanjeadas,
    utc_now,
)

_CENT = Decimal("0.01")
_FOUR_DEC = Decimal("0.0001")
_TPV_RATE = Decimal("0.035") * Decimal("1.16")


def _to_decimal(value: Any, default: Decimal) -> Decimal:
    if isinstance(value, bool):
        return default
    try:
        dec = Decimal(str(value))
        return dec if dec.is_finite() else default
    except (InvalidOperation, ValueError, TypeError):
        return default


def _to_int(value: Any, default: int, *, min_val: int = 1) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(value)
        return max(min_val, parsed)
    except (ValueError, TypeError):
        return default


def _coupon_expiration(config_params: dict[str, Any]) -> datetime | None:
    raw_days = config_params.get("vigencia_dias")
    if raw_days is None or raw_days == "":
        return None
    days = _to_int(raw_days, 0, min_val=0)
    if days <= 0:
        return None
    return utc_now() + timedelta(days=days)


def _can_emit_monthly_coupon(
    session: Session,
    *,
    cliente_id: int,
    negocio_id: int | None,
    config_params: dict[str, Any],
) -> tuple[bool, int]:
    raw_limit = config_params.get("limite_recompensas_mes")
    if raw_limit is None or raw_limit == "":
        return True, 0
    limit = _to_int(raw_limit, 0, min_val=0)
    if limit <= 0:
        return True, 0
    now = utc_now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    issued_this_month = int(
        session.exec(
            select(func.count())
            .select_from(RecompensasCanjeadas)
            .where(
                RecompensasCanjeadas.cliente_id == cliente_id,
                RecompensasCanjeadas.negocio_id == negocio_id,
                RecompensasCanjeadas.creado_en >= month_start,
            )
        ).one()
    )
    return issued_this_month < limit, limit


def get_or_create_cliente_saldo(
    session: Session,
    cliente: Cliente,
    negocio_id: int,
) -> ClienteNegocioSaldo:
    """Obtiene o inicializa el saldo de lealtad aislado para el par (cliente, negocio)."""
    saldo = session.exec(
        select(ClienteNegocioSaldo).where(
            ClienteNegocioSaldo.cliente_id == cliente.id,
            ClienteNegocioSaldo.negocio_id == negocio_id,
        )
    ).first()
    if saldo:
        return saldo

    default_negocio_id = get_settings().default_negocio_id
    if negocio_id == default_negocio_id:
        saldo = ClienteNegocioSaldo(
            cliente_id=cliente.id,  # type: ignore[arg-type]
            negocio_id=negocio_id,
            puntos_saldo=_to_decimal(cliente.puntos_saldo, Decimal("0.00")).quantize(_CENT),
            visitas_acumuladas=cliente.visitas_acumuladas,
            gasto_acumulado_mxn=_to_decimal(
                cliente.gasto_acumulado_mxn, Decimal("0.00")
            ).quantize(_CENT),
            nivel_vip=cliente.nivel_vip,
            actualizado_en=utc_now(),
        )
    else:
        saldo = ClienteNegocioSaldo(
            cliente_id=cliente.id,  # type: ignore[arg-type]
            negocio_id=negocio_id,
            puntos_saldo=Decimal("0.00"),
            visitas_acumuladas=0,
            gasto_acumulado_mxn=Decimal("0.00"),
            nivel_vip=NivelVIP.BRONCE.value,
            actualizado_en=utc_now(),
        )

    session.add(saldo)
    session.flush()
    return saldo


class LoyaltyStrategy(ABC):
    """Interfaz base para estrategias desacopladas del motor de lealtad."""

    @abstractmethod
    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        saldo: ClienteNegocioSaldo,
        orden: Orden,
        negocio: NegocioConfig,
        config_params: dict[str, Any],
    ) -> tuple[str, Decimal]:
        """Calcula y aplica la recompensa con aritmética exacta Decimal."""
        raise NotImplementedError

    @staticmethod
    def calcular_ahorro(monto_mxn: Decimal | float) -> Decimal:
        """Tasa estándar TPV: 3.5% + IVA (16%) = 4.06% real."""
        monto = _to_decimal(monto_mxn, Decimal("0.00"))
        return (monto * _TPV_RATE).quantize(_FOUR_DEC, rounding=ROUND_HALF_UP)


class PointsLoyaltyStrategy(LoyaltyStrategy):
    """Modo 1: Devuelve un porcentaje en saldo a favor (Cashback/Puntos)."""

    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        saldo: ClienteNegocioSaldo,
        orden: Orden,
        negocio: NegocioConfig,
        config_params: dict[str, Any],
    ) -> tuple[str, Decimal]:
        porcentaje_cashback = _to_decimal(
            config_params.get("porcentaje_cashback"), Decimal("0.05")
        )
        monto = _to_decimal(orden.monto_mxn, Decimal("0.00"))
        puntos_generados = (monto * porcentaje_cashback).quantize(_CENT, rounding=ROUND_HALF_UP)

        saldo_actual = _to_decimal(saldo.puntos_saldo, Decimal("0.00"))
        saldo.puntos_saldo = (saldo_actual + puntos_generados).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        saldo.actualizado_en = utc_now()
        session.add(saldo)

        beneficio = (
            f"Cashback: +{puntos_generados:.2f} puntos sumados "
            f"(Saldo total: {saldo.puntos_saldo:.2f})"
        )
        return beneficio, self.calcular_ahorro(monto)


class VisitsLoyaltyStrategy(LoyaltyStrategy):
    """Modo 2: Sistema de sellos digitales. Premia al alcanzar N visitas."""

    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        saldo: ClienteNegocioSaldo,
        orden: Orden,
        negocio: NegocioConfig,
        config_params: dict[str, Any],
    ) -> tuple[str, Decimal]:
        monto_minimo = _to_decimal(
            config_params.get("monto_minimo_ticket", config_params.get("monto_minimo")),
            Decimal("0.01"),
        )
        visitas_meta = _to_int(config_params.get("visitas_meta"), 5, min_val=1)
        premio_desc = str(
            config_params.get("premio_descripcion", "Bebida o Postre de Cortesía")
        )
        monto = _to_decimal(orden.monto_mxn, Decimal("0.00"))

        if monto >= monto_minimo:
            saldo.visitas_acumuladas += 1

            if saldo.visitas_acumuladas >= visitas_meta:
                saldo.visitas_acumuladas = 0
                can_emit, limit_mes = _can_emit_monthly_coupon(
                    session,
                    cliente_id=cliente.id,  # type: ignore[arg-type]
                    negocio_id=negocio.id,
                    config_params=config_params,
                )
                if can_emit:
                    codigo_cupon = f"WIN-{uuid.uuid4().hex[:8].upper()}"
                    cupon = RecompensasCanjeadas(
                        cliente_id=cliente.id,  # type: ignore[arg-type]
                        negocio_id=negocio.id,
                        codigo_cupon=codigo_cupon,
                        descripcion=premio_desc,
                        canjeado=False,
                        expira_en=_coupon_expiration(config_params),
                    )
                    session.add(cupon)
                    beneficio = (
                        f"¡Meta de sellos cumplida! Cupón otorgado: {codigo_cupon} ({premio_desc})"
                    )
                else:
                    beneficio = (
                        "Meta de sellos cumplida, pero se alcanzó el límite mensual de "
                        f"recompensas ({limit_mes}/mes)."
                    )
            else:
                beneficio = (
                    f"Sello registrado: {saldo.visitas_acumuladas}/{visitas_meta} "
                    "visitas para recompensa."
                )
        else:
            beneficio = (
                "Compra completada. Importe insuficiente para registrar sello "
                f"(Mínimo: ${monto_minimo:.2f} MXN)."
            )

        saldo.actualizado_en = utc_now()
        session.add(saldo)
        return beneficio, self.calcular_ahorro(monto)


class SpendGoalLoyaltyStrategy(LoyaltyStrategy):
    """Modo 3: Acumulador de gasto monetario. Desbloquea cupón al cruzar umbral."""

    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        saldo: ClienteNegocioSaldo,
        orden: Orden,
        negocio: NegocioConfig,
        config_params: dict[str, Any],
    ) -> tuple[str, Decimal]:
        meta_mxn = max(
            Decimal("0.01"),
            _to_decimal(config_params.get("meta_mxn"), Decimal("500.00")),
        )
        premio_desc = str(
            config_params.get(
                "premio_descripcion",
                "Bono de $50 MXN de descuento en tu próxima compra",
            )
        )
        monto = _to_decimal(orden.monto_mxn, Decimal("0.00"))
        gasto_actual = _to_decimal(saldo.gasto_acumulado_mxn, Decimal("0.00"))
        nuevo_gasto = (gasto_actual + monto).quantize(_CENT, rounding=ROUND_HALF_UP)

        if nuevo_gasto >= meta_mxn:
            excedente = (nuevo_gasto - meta_mxn).quantize(_CENT, rounding=ROUND_HALF_UP)
            saldo.gasto_acumulado_mxn = excedente

            can_emit, limit_mes = _can_emit_monthly_coupon(
                session,
                cliente_id=cliente.id,  # type: ignore[arg-type]
                negocio_id=negocio.id,
                config_params=config_params,
            )
            if can_emit:
                codigo_cupon = f"SPEND-{uuid.uuid4().hex[:8].upper()}"
                cupon = RecompensasCanjeadas(
                    cliente_id=cliente.id,  # type: ignore[arg-type]
                    negocio_id=negocio.id,
                    codigo_cupon=codigo_cupon,
                    descripcion=premio_desc,
                    canjeado=False,
                    expira_en=_coupon_expiration(config_params),
                )
                session.add(cupon)
                beneficio = (
                    f"¡Meta de consumo alcanzada! Cupón emitido: {codigo_cupon}. "
                    f"Remanente acumulado: ${excedente:.2f} MXN"
                )
            else:
                beneficio = (
                    "Meta de consumo alcanzada, pero se alcanzó el límite mensual de "
                    f"recompensas ({limit_mes}/mes). Remanente: ${excedente:.2f} MXN"
                )
        else:
            saldo.gasto_acumulado_mxn = nuevo_gasto
            restante = (meta_mxn - nuevo_gasto).quantize(_CENT, rounding=ROUND_HALF_UP)
            beneficio = (
                f"Gasto registrado: ${nuevo_gasto:.2f}/"
                f"${meta_mxn:.2f} MXN (Faltan: ${restante:.2f} MXN)"
            )

        saldo.actualizado_en = utc_now()
        session.add(saldo)
        return beneficio, self.calcular_ahorro(monto)


class MembershipLoyaltyStrategy(LoyaltyStrategy):
    """Modo 4: Ascenso de categorías VIP por concurrencia de pagos CoDi."""

    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        saldo: ClienteNegocioSaldo,
        orden: Orden,
        negocio: NegocioConfig,
        config_params: dict[str, Any],
    ) -> tuple[str, Decimal]:
        umbral_plata = _to_int(config_params.get("umbral_plata"), 5, min_val=1)
        umbral_oro = _to_int(config_params.get("umbral_oro"), 10, min_val=umbral_plata + 1)

        # Conteo eficiente en SQL sin cargar todas las órdenes en memoria (Riesgo #9).
        pagos_previos = session.exec(
            select(func.count())
            .select_from(Orden)
            .where(
                Orden.cliente_id == cliente.id,
                Orden.negocio_id == negocio.id,
                Orden.id != orden.id,
                Orden.estado.in_([EstadoOrden.PAID.value, EstadoOrden.REWARDED.value]),  # type: ignore[attr-defined]
            )
        ).one()
        contador_operaciones = int(pagos_previos) + 1

        nivel_anterior = saldo.nivel_vip
        if contador_operaciones >= umbral_oro:
            saldo.nivel_vip = NivelVIP.ORO.value
            privilegio = "15% de descuento permanente y refill ilimitado"
        elif contador_operaciones >= umbral_plata:
            saldo.nivel_vip = NivelVIP.PLATA.value
            privilegio = "10% de descuento directo"
        else:
            saldo.nivel_vip = NivelVIP.BRONCE.value
            privilegio = "Acumulación de beneficios estándar"

        saldo.actualizado_en = utc_now()
        session.add(saldo)
        if nivel_anterior != saldo.nivel_vip:
            beneficio = (
                f"¡Ascenso VIP a nivel {saldo.nivel_vip}! Beneficio activado: {privilegio}."
            )
        else:
            beneficio = (
                f"Nivel mantenido: {saldo.nivel_vip} ({contador_operaciones} "
                f"pagos CoDi registrados). Beneficio: {privilegio}."
            )

        return beneficio, self.calcular_ahorro(orden.monto_mxn)


class LoyaltyEngine:
    """Orquestador central del motor de lealtad."""

    _STRATEGIES: dict[str, LoyaltyStrategy] = {
        ModoLealtad.POINTS.value: PointsLoyaltyStrategy(),
        ModoLealtad.VISITS.value: VisitsLoyaltyStrategy(),
        ModoLealtad.SPEND_GOAL.value: SpendGoalLoyaltyStrategy(),
        ModoLealtad.MEMBERSHIP.value: MembershipLoyaltyStrategy(),
    }

    @classmethod
    def _parse_params(cls, regla_json: Any) -> dict[str, Any]:
        if isinstance(regla_json, str):
            try:
                parsed = json.loads(regla_json)
                return parsed if isinstance(parsed, dict) else {}
            except json.JSONDecodeError:
                return {}
        if isinstance(regla_json, dict):
            return regla_json
        return {}

    @classmethod
    def procesar_beneficio_con_cupon(
        cls,
        session: Session,
        orden: Orden,
        cliente: Cliente,
        negocio: NegocioConfig,
    ) -> tuple[LedgerPuntos, str | None, bool]:
        """Procesa de forma idempotente la recompensa (máx. 1 por orden y 1 por transacción)."""
        if not orden.pey_transaction_id:
            raise ValueError("La orden no tiene pey_transaction_id asignado para el ledger.")

        asiento_previo = session.exec(
            select(LedgerPuntos).where(
                (LedgerPuntos.pey_transaction_id == orden.pey_transaction_id)
                | (LedgerPuntos.orden_id == orden.id)
            )
        ).first()
        if asiento_previo:
            return asiento_previo, None, False

        saldo = get_or_create_cliente_saldo(
            session=session,
            cliente=cliente,
            negocio_id=negocio.id,  # type: ignore[arg-type]
        )
        config_params = cls._parse_params(negocio.regla_json)
        nuevo_cupon: str | None = None

        if not negocio.activo:
            beneficio = "Programa de lealtad pausado en comercio (pago confirmado sin devengo)."
            ahorro = LoyaltyStrategy.calcular_ahorro(orden.monto_mxn)
        else:
            estrategia = cls._STRATEGIES.get(
                negocio.modo_lealtad,
                cls._STRATEGIES[ModoLealtad.POINTS.value],
            )
            beneficio, ahorro = estrategia.evaluate(
                session, cliente, saldo, orden, negocio, config_params
            )
            for obj in session.new:
                if isinstance(obj, RecompensasCanjeadas):
                    nuevo_cupon = obj.codigo_cupon
                    break

        # Sincronizar el perfil resumen de Cliente únicamente para el comercio por defecto.
        if negocio.id == get_settings().default_negocio_id:
            cliente.puntos_saldo = saldo.puntos_saldo
            cliente.visitas_acumuladas = saldo.visitas_acumuladas
            cliente.gasto_acumulado_mxn = saldo.gasto_acumulado_mxn
            cliente.nivel_vip = saldo.nivel_vip
            session.add(cliente)

        asiento = LedgerPuntos(
            cliente_id=cliente.id,  # type: ignore[arg-type]
            orden_id=orden.id,  # type: ignore[arg-type]
            pey_transaction_id=orden.pey_transaction_id,
            modo_aplicado=negocio.modo_lealtad,
            beneficio_otorgado=beneficio,
            ahorro_comision_mxn=ahorro,
        )
        orden.estado = EstadoOrden.REWARDED.value

        session.add(asiento)
        session.add(orden)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            asiento_existente = session.exec(
                select(LedgerPuntos).where(
                    (LedgerPuntos.pey_transaction_id == orden.pey_transaction_id)
                    | (LedgerPuntos.orden_id == orden.id)
                )
            ).first()
            if asiento_existente:
                return asiento_existente, None, False
            raise

        session.refresh(asiento)
        return asiento, nuevo_cupon, True

    @classmethod
    def procesar_beneficio(
        cls,
        session: Session,
        orden: Orden,
        cliente: Cliente,
        negocio: NegocioConfig,
    ) -> LedgerPuntos:
        """Orquesta la evaluación y persistencia idempotente retornando el asiento contable."""
        asiento, _, _ = cls.procesar_beneficio_con_cupon(session, orden, cliente, negocio)
        return asiento
