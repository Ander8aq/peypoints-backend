import json
import uuid
from abc import ABC, abstractmethod
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models import (
    Cliente,
    EstadoOrden,
    LedgerPuntos,
    ModoLealtad,
    NegocioConfig,
    NivelVIP,
    Orden,
    RecompensasCanjeadas,
)


class LoyaltyStrategy(ABC):
    """Interfaz base para estrategias desacopladas del motor de lealtad."""

    @abstractmethod
    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        orden: Orden,
        config_params: dict[str, Any],
    ) -> tuple[str, float]:
        """Calcula y aplica la recompensa.

        Retorna:
        - beneficio_otorgado (str): Mensaje descriptivo del beneficio otorgado.
        - ahorro_comision_mxn (float): Comparativa de comisión bancaria no pagada.
        """
        raise NotImplementedError

    @staticmethod
    def calcular_ahorro(monto_mxn: float) -> float:
        """Tasa estándar TPV: 3.5% + IVA (16%) = 4.06% real."""
        return round(monto_mxn * 0.035 * 1.16, 4)


class PointsLoyaltyStrategy(LoyaltyStrategy):
    """Modo 1: Devuelve un porcentaje en saldo a favor (Cashback/Puntos)."""

    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        orden: Orden,
        config_params: dict[str, Any],
    ) -> tuple[str, float]:
        porcentaje_cashback = float(config_params.get("porcentaje_cashback", 0.05))
        puntos_generados = round(orden.monto_mxn * porcentaje_cashback, 2)

        cliente.puntos_saldo = round(cliente.puntos_saldo + puntos_generados, 2)
        session.add(cliente)

        beneficio = (
            f"Cashback: +{puntos_generados} puntos sumados (Saldo total: {cliente.puntos_saldo})"
        )
        return beneficio, self.calcular_ahorro(orden.monto_mxn)


class VisitsLoyaltyStrategy(LoyaltyStrategy):
    """Modo 2: Sistema de sellos digitales. Premia al alcanzar N visitas."""

    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        orden: Orden,
        config_params: dict[str, Any],
    ) -> tuple[str, float]:
        monto_minimo = float(
            config_params.get("monto_minimo_ticket", config_params.get("monto_minimo", 0.01))
        )
        visitas_meta = max(1, int(config_params.get("visitas_meta", 5)))
        premio_desc = str(
            config_params.get("premio_descripcion", "Bebida o Postre de Cortesía")
        )

        if orden.monto_mxn >= monto_minimo:
            cliente.visitas_acumuladas += 1

            if cliente.visitas_acumuladas >= visitas_meta:
                codigo_cupon = f"WIN-{uuid.uuid4().hex[:8].upper()}"
                cupon = RecompensasCanjeadas(
                    cliente_id=cliente.id,  # type: ignore[arg-type]
                    codigo_cupon=codigo_cupon,
                    descripcion=premio_desc,
                    canjeado=False,
                )
                session.add(cupon)
                cliente.visitas_acumuladas = 0
                beneficio = (
                    f"¡Meta de sellos cumplida! Cupón otorgado: {codigo_cupon} ({premio_desc})"
                )
            else:
                beneficio = (
                    f"Sello registrado: {cliente.visitas_acumuladas}/{visitas_meta} "
                    "visitas para recompensa."
                )
        else:
            beneficio = (
                "Compra completada. Importe insuficiente para registrar sello "
                f"(Mínimo: ${monto_minimo} MXN)."
            )

        session.add(cliente)
        return beneficio, self.calcular_ahorro(orden.monto_mxn)


class SpendGoalLoyaltyStrategy(LoyaltyStrategy):
    """Modo 3: Acumulador de gasto monetario. Desbloquea cupón al cruzar umbral."""

    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        orden: Orden,
        config_params: dict[str, Any],
    ) -> tuple[str, float]:
        meta_mxn = max(0.01, float(config_params.get("meta_mxn", 500.0)))
        premio_desc = str(
            config_params.get(
                "premio_descripcion",
                "Bono de $50 MXN de descuento en tu próxima compra",
            )
        )

        cliente.gasto_acumulado_mxn = round(cliente.gasto_acumulado_mxn + orden.monto_mxn, 2)

        if cliente.gasto_acumulado_mxn >= meta_mxn:
            excedente = round(cliente.gasto_acumulado_mxn - meta_mxn, 2)
            cliente.gasto_acumulado_mxn = excedente

            codigo_cupon = f"SPEND-{uuid.uuid4().hex[:8].upper()}"
            cupon = RecompensasCanjeadas(
                cliente_id=cliente.id,  # type: ignore[arg-type]
                codigo_cupon=codigo_cupon,
                descripcion=premio_desc,
                canjeado=False,
            )
            session.add(cupon)
            beneficio = (
                f"¡Meta de consumo alcanzada! Cupón emitido: {codigo_cupon}. "
                f"Remanente acumulado: ${excedente:.2f} MXN"
            )
        else:
            restante = round(meta_mxn - cliente.gasto_acumulado_mxn, 2)
            beneficio = (
                f"Gasto registrado: ${cliente.gasto_acumulado_mxn:.2f}/"
                f"${meta_mxn:.2f} MXN (Faltan: ${restante:.2f} MXN)"
            )

        session.add(cliente)
        return beneficio, self.calcular_ahorro(orden.monto_mxn)


class MembershipLoyaltyStrategy(LoyaltyStrategy):
    """Modo 4: Ascenso de categorías VIP por concurrencia de pagos CoDi."""

    def evaluate(
        self,
        session: Session,
        cliente: Cliente,
        orden: Orden,
        config_params: dict[str, Any],
    ) -> tuple[str, float]:
        umbral_plata = int(config_params.get("umbral_plata", 5))
        umbral_oro = int(config_params.get("umbral_oro", 10))

        # Excluimos la orden actual por si ya fue flusheada como PAID para evitar doble conteo.
        pagos_previos = session.exec(
            select(Orden).where(
                Orden.cliente_id == cliente.id,
                Orden.id != orden.id,
                Orden.estado.in_([EstadoOrden.PAID.value, EstadoOrden.REWARDED.value]),  # type: ignore[attr-defined]
            )
        ).all()
        contador_operaciones = len(pagos_previos) + 1

        nivel_anterior = cliente.nivel_vip
        if contador_operaciones >= umbral_oro:
            cliente.nivel_vip = NivelVIP.ORO.value
            privilegio = "15% de descuento permanente y refill ilimitado"
        elif contador_operaciones >= umbral_plata:
            cliente.nivel_vip = NivelVIP.PLATA.value
            privilegio = "10% de descuento directo"
        else:
            cliente.nivel_vip = NivelVIP.BRONCE.value
            privilegio = "Acumulación de beneficios estándar"

        session.add(cliente)
        if nivel_anterior != cliente.nivel_vip:
            beneficio = (
                f"¡Ascenso VIP a nivel {cliente.nivel_vip}! Beneficio activado: {privilegio}."
            )
        else:
            beneficio = (
                f"Nivel mantenido: {cliente.nivel_vip} ({contador_operaciones} "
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
            parsed = json.loads(regla_json)
            return parsed if isinstance(parsed, dict) else {}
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
        """Procesa de forma idempotente la recompensa y retorna (asiento, nuevo_cupon, creado)."""
        if not orden.pey_transaction_id:
            raise ValueError("La orden no tiene pey_transaction_id asignado para el ledger.")

        asiento_previo = session.exec(
            select(LedgerPuntos).where(
                LedgerPuntos.pey_transaction_id == orden.pey_transaction_id
            )
        ).first()
        if asiento_previo:
            return asiento_previo, None, False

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
            beneficio, ahorro = estrategia.evaluate(session, cliente, orden, config_params)
            for obj in session.new:
                if isinstance(obj, RecompensasCanjeadas):
                    nuevo_cupon = obj.codigo_cupon
                    break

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
                    LedgerPuntos.pey_transaction_id == orden.pey_transaction_id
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
