"""Script semilla idempotente para inicializar datos de demostración de LoyalT."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlmodel import Session, select

from app.auth import hash_password, verify_password
from app.config import get_settings
from app.database import engine, init_db
from app.loyalty_engine import get_or_create_cliente_saldo
from app.models import (
    CanalCobro,
    Cliente,
    EmpresaAfiliada,
    EstadoOrden,
    LedgerPuntos,
    ModoLealtad,
    NegocioConfig,
    NivelVIP,
    Orden,
    ProductoServicio,
    RecompensaAfiliada,
    RolUsuario,
    TipoProductoServicio,
    Usuario,
)


def run_seed() -> None:
    """Puebla la base de datos local con datos realistas para pruebas y demo en vivo."""
    init_db()
    settings = get_settings()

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
                horario="Lunes a Domingo 07:30 - 21:00",
                descripcion="Café de especialidad y panadería artesanal con pagos CoDi.",
                ubicacion="Toluca, Estado de México",
                redes="@sinculpacoffee",
                periodo_bloqueo_dias=30,
            )
            session.add(negocio)
            session.commit()
            session.refresh(negocio)

        # 2. Usuarios de acceso con roles (ADMIN y CAJERO)
        admin_user = session.exec(
            select(Usuario).where(Usuario.username == settings.seed_admin_username)
        ).first()
        if not admin_user:
            admin_user = Usuario(
                username=settings.seed_admin_username,
                nombre="Administrador LoyalT",
                password_hash=hash_password(settings.seed_admin_password),
                rol=RolUsuario.ADMIN.value,
                negocio_id=negocio.id,  # type: ignore[arg-type]
                activo=True,
            )
            session.add(admin_user)
        else:
            dirty_admin = False
            if not verify_password(settings.seed_admin_password, admin_user.password_hash):
                admin_user.password_hash = hash_password(settings.seed_admin_password)
                dirty_admin = True
            if "PeyPoints" in (admin_user.nombre or ""):
                admin_user.nombre = "Administrador LoyalT"
                dirty_admin = True
            if dirty_admin:
                session.add(admin_user)

        cajero_user = session.exec(
            select(Usuario).where(Usuario.username == settings.seed_cajero_username)
        ).first()
        if not cajero_user:
            cajero_user = Usuario(
                username=settings.seed_cajero_username,
                nombre="Cajero Mostrador",
                password_hash=hash_password(settings.seed_cajero_password),
                rol=RolUsuario.CAJERO.value,
                negocio_id=negocio.id,  # type: ignore[arg-type]
                activo=True,
            )
            session.add(cajero_user)
        elif not verify_password(settings.seed_cajero_password, cajero_user.password_hash):
            cajero_user.password_hash = hash_password(settings.seed_cajero_password)
            session.add(cajero_user)
        session.commit()

        # 3. Catálogo SQL de Productos y Servicios
        productos_seed = [
            (
                "prod-americano",
                "Americano",
                Decimal("45.00"),
                "Café americano de especialidad 12 oz",
                TipoProductoServicio.PRODUCTO.value,
            ),
            (
                "prod-latte",
                "Latte Sin Culpa",
                Decimal("65.00"),
                "Espresso doble con leche vaporizada 12 oz",
                TipoProductoServicio.PRODUCTO.value,
            ),
            (
                "prod-flat-white",
                "Flat White",
                Decimal("70.00"),
                "Doble ristretto con microespuma sedosa 8 oz",
                TipoProductoServicio.PRODUCTO.value,
            ),
            (
                "prod-test-token",
                "Test Token CoDi",
                Decimal("0.01"),
                "Cargo real de prueba $0.01 MXN para validación CoDi/Banxico",
                TipoProductoServicio.SERVICIO.value,
            ),
        ]
        for codigo, nombre, precio, desc, tipo in productos_seed:
            existente = session.exec(
                select(ProductoServicio).where(ProductoServicio.codigo == codigo)
            ).first()
            if not existente:
                session.add(
                    ProductoServicio(
                        codigo=codigo,
                        negocio_id=negocio.id,  # type: ignore[arg-type]
                        nombre=nombre,
                        precio_mxn=precio,
                        descripcion=desc,
                        tipo=tipo,
                        activo=True,
                    )
                )
        session.commit()

        # 4. Cliente 1 (Recurrente): Mauricio Martínez con 4 de 5 visitas
        mauricio = session.exec(
            select(Cliente).where(Cliente.telefono == "7221234567")
        ).first()
        if not mauricio:
            mauricio = Cliente(
                telefono="7221234567",
                nombre="Mauricio Martínez",
                puntos_saldo=Decimal("0.00"),
                visitas_acumuladas=4,
                gasto_acumulado_mxn=Decimal("245.00"),
                nivel_vip=NivelVIP.BRONCE.value,
            )
            session.add(mauricio)
            session.commit()
            session.refresh(mauricio)
        get_or_create_cliente_saldo(session, mauricio, negocio.id)  # type: ignore[arg-type]

        hist_ref = "REF-SIN-20261205-SEED01"
        hist_orden = session.exec(select(Orden).where(Orden.num_ref == hist_ref)).first()
        if not hist_orden:
            paid_at = datetime.now(UTC) - timedelta(days=1)
            hist_orden = Orden(
                num_ref=hist_ref,
                negocio_id=negocio.id,  # type: ignore[arg-type]
                cliente_id=mauricio.id,  # type: ignore[arg-type]
                monto_mxn=Decimal("65.00"),
                canal=CanalCobro.PN.value,
                concepto="Latte Sin Culpa",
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
                ahorro_comision_mxn=(
                    Decimal("65.00") * Decimal("0.035") * Decimal("1.16")
                ).quantize(Decimal("0.0001")),
            )
            session.add(asiento)
            session.commit()

        # 5. Cliente 2 (Nuevo): Ander González sin historial
        ander = session.exec(
            select(Cliente).where(Cliente.telefono == "5511223344")
        ).first()
        if not ander:
            ander = Cliente(
                telefono="5511223344",
                nombre="Ander González",
                puntos_saldo=Decimal("0.00"),
                visitas_acumuladas=0,
                gasto_acumulado_mxn=Decimal("0.00"),
                nivel_vip=NivelVIP.BRONCE.value,
            )
            session.add(ander)
            session.commit()
            session.refresh(ander)
        get_or_create_cliente_saldo(session, ander, negocio.id)  # type: ignore[arg-type]
        session.commit()

        # 6. CRM Empresas Afiliadas y Recompensas por Nivel
        emp_cine = session.exec(
            select(EmpresaAfiliada).where(EmpresaAfiliada.nombre == "Cine Reforma")
        ).first()
        if not emp_cine:
            emp_cine = EmpresaAfiliada(
                nombre="Cine Reforma",
                giro="Entretenimiento",
                descripcion="Salas de cine afiliadas con beneficios exclusivos LoyalT.",
                contacto="alianzas@cinereforma.mx",
                ubicacion="Av. Reforma 120, Toluca",
                activa=True,
            )
            session.add(emp_cine)
            session.commit()
            session.refresh(emp_cine)

            session.add(
                RecompensaAfiliada(
                    empresa_id=emp_cine.id,  # type: ignore[arg-type]
                    titulo="2x1 en Boletos Tradicionales",
                    descripcion="Aplica de lunes a jueves presentando tu cupón digital.",
                    nivel_minimo=NivelVIP.PLATA.value,
                    puntos_costo=Decimal("25.00"),
                    activa=True,
                )
            )
            session.add(
                RecompensaAfiliada(
                    empresa_id=emp_cine.id,  # type: ignore[arg-type]
                    titulo="Combo Palomitas VIP",
                    descripcion="Palomitas grandes gratis para clientes nivel ORO.",
                    nivel_minimo=NivelVIP.ORO.value,
                    puntos_costo=Decimal("0.00"),
                    activa=True,
                )
            )
            session.commit()

        emp_gym = session.exec(
            select(EmpresaAfiliada).where(EmpresaAfiliada.nombre == "FitClub Centro")
        ).first()
        if not emp_gym:
            emp_gym = EmpresaAfiliada(
                nombre="FitClub Centro",
                giro="Salud y Bienestar",
                descripcion="Gimnasio afiliado con pases de cortesía por nivel.",
                contacto="contacto@fitclub.mx",
                ubicacion="Centro Histórico, Toluca",
                activa=True,
            )
            session.add(emp_gym)
            session.commit()
            session.refresh(emp_gym)

            session.add(
                RecompensaAfiliada(
                    empresa_id=emp_gym.id,  # type: ignore[arg-type]
                    titulo="Pase de 1 Día Gratis",
                    descripcion="Acceso completo a instalaciones para cualquier miembro.",
                    nivel_minimo=NivelVIP.BRONCE.value,
                    puntos_costo=Decimal("10.00"),
                    activa=True,
                )
            )
            session.commit()

    print("Seed completado exitosamente:")
    print('  - Comercio: "Sin Culpa Coffee & Bakery" (modo VISITS, meta 5 visitas)')
    print(
        f"  - Usuarios: {settings.seed_admin_username} (ADMIN), "
        f"{settings.seed_cajero_username} (CAJERO)"
    )
    print("  - Catálogo SQL: Americano ($45.00), Latte ($65.00), Flat White ($70.00), Test ($0.01)")
    print("  - Cliente 1: Mauricio Martínez (7221234567) — 4/5 visitas")
    print("  - Cliente 2: Ander González (5511223344) — 0/5 visitas (nuevo)")
    print("  - CRM Afiliados: Cine Reforma y FitClub Centro")


if __name__ == "__main__":
    run_seed()
