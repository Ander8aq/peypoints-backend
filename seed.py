"""Script semilla idempotente para inicializar datos de demostración de PeyPoints."""

from datetime import UTC, datetime, timedelta

from sqlmodel import Session, select

from app.database import engine, init_db
from app.models import (
    CanalCobro,
    Cliente,
    EstadoOrden,
    LedgerPuntos,
    ModoLealtad,
    NegocioConfig,
    NivelVIP,
    Orden,
)


def run_seed() -> None:
    """Puebla la base de datos local con datos realistas para pruebas y demo en vivo."""
    init_db()

    with Session(engine) as session:
        # 1. Establecimiento principal
        negocio = session.exec(
            select(NegocioConfig).where(
                NegocioConfig.nombre_negocio == "Sin Culpa Coffee & Bakery"
            )
        ).first()
        if not negocio:
            negocio = NegocioConfig(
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

        # 2. Cliente 1 (Recurrente): Mauricio Martínez con 4 de 5 visitas
        mauricio = session.exec(
            select(Cliente).where(Cliente.telefono == "7221234567")
        ).first()
        if not mauricio:
            mauricio = Cliente(
                telefono="7221234567",
                nombre="Mauricio Martínez",
                puntos_saldo=0.0,
                visitas_acumuladas=4,
                gasto_acumulado_mxn=245.0,
                nivel_vip=NivelVIP.BRONCE.value,
            )
            session.add(mauricio)
            session.commit()
            session.refresh(mauricio)

        # Orden histórica de referencia para Mauricio (sin duplicar si ya existe)
        hist_ref = "REF-SIN-20261205-SEED01"
        hist_orden = session.exec(select(Orden).where(Orden.num_ref == hist_ref)).first()
        if not hist_orden:
            paid_at = datetime.now(UTC) - timedelta(days=1)
            hist_orden = Orden(
                num_ref=hist_ref,
                negocio_id=negocio.id,  # type: ignore[arg-type]
                cliente_id=mauricio.id,  # type: ignore[arg-type]
                monto_mxn=65.00,
                canal=CanalCobro.PN.value,
                estado=EstadoOrden.REWARDED.value,
                pey_transaction_id="pey_tx_seed_mauricio_001",
                date_paid=paid_at,
                notification_sent=True,
            )
            session.add(hist_orden)
            session.commit()
            session.refresh(hist_orden)

            asiento = LedgerPuntos(
                cliente_id=mauricio.id,  # type: ignore[arg-type]
                orden_id=hist_orden.id,  # type: ignore[arg-type]
                pey_transaction_id="pey_tx_seed_mauricio_001",
                modo_aplicado=ModoLealtad.VISITS.value,
                beneficio_otorgado="Sello registrado: 4/5 visitas para recompensa.",
                ahorro_comision_mxn=round(65.00 * 0.035 * 1.16, 4),
            )
            session.add(asiento)
            session.commit()

        # 3. Cliente 2 (Nuevo): Ander González sin historial
        ander = session.exec(
            select(Cliente).where(Cliente.telefono == "5511223344")
        ).first()
        if not ander:
            ander = Cliente(
                telefono="5511223344",
                nombre="Ander González",
                puntos_saldo=0.0,
                visitas_acumuladas=0,
                gasto_acumulado_mxn=0.0,
                nivel_vip=NivelVIP.BRONCE.value,
            )
            session.add(ander)
            session.commit()

    print("Seed completado exitosamente:")
    print('  - Comercio: "Sin Culpa Coffee & Bakery" (modo VISITS, meta 5 visitas)')
    print(
        "  - Productos: Americano ($45.00), Latte ($65.00), Flat White ($70.00), Test ($0.01)"
    )
    print("  - Cliente 1: Mauricio Martínez (7221234567) — 4/5 visitas")
    print("  - Cliente 2: Ander González (5511223344) — 0/5 visitas (nuevo)")


if __name__ == "__main__":
    run_seed()
