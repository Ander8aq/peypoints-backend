import logging
from collections.abc import Generator
from typing import Any

from sqlalchemy import event, inspect, text
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings

logger = logging.getLogger("peypoints.database")


def normalize_database_url(database_url: str) -> str:
    """Normaliza esquemas de URL para MySQL (PyMySQL) y PostgreSQL."""
    url = database_url.strip()
    if url.startswith("mysql://"):
        return "mysql+pymysql://" + url[len("mysql://") :]
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://") :]
    return url


def _build_engine(database_url: str):
    """Construye el engine de SQLAlchemy/SQLModel optimizado para SQLite, MySQL o Postgres."""
    normalized_url = normalize_database_url(database_url)
    connect_args: dict[str, Any] = {}
    engine_kwargs: dict[str, Any] = {
        "echo": False,
        "pool_pre_ping": True,
    }

    if normalized_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    elif normalized_url.startswith("mysql"):
        connect_args["connect_timeout"] = 10
        connect_args["charset"] = "utf8mb4"
        engine_kwargs["pool_recycle"] = 240
        engine_kwargs["pool_size"] = 3
        engine_kwargs["max_overflow"] = 5

    eng = create_engine(
        normalized_url,
        connect_args=connect_args,
        **engine_kwargs,
    )

    if normalized_url.startswith("sqlite"):

        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()

    return eng


engine = _build_engine(get_settings().database_url)


def _ensure_schema_migrations(target_engine: Any) -> None:
    """Aplica migraciones aditivas idempotentes sobre bases de datos existentes."""
    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names())

    alter_specs: dict[str, list[tuple[str, str]]] = {
        "negocios_config": [
            ("horario", "VARCHAR(120)"),
            ("descripcion", "VARCHAR(255)"),
            ("ubicacion", "VARCHAR(255)"),
            ("redes", "VARCHAR(255)"),
            ("logo_url", "VARCHAR(255)"),
            ("periodo_bloqueo_dias", "INTEGER NOT NULL DEFAULT 30"),
            ("ultimo_cambio_programa_en", "DATETIME"),
            ("bloqueado_hasta", "DATETIME"),
        ],
        "ordenes": [
            ("concepto", "VARCHAR(40)"),
            ("qr_data", "TEXT"),
            ("expira_en", "DATETIME"),
            ("confirmacion_token", "VARCHAR(128)"),
            ("confirmacion_expira_en", "DATETIME"),
            ("doble_cobro_detectado", "BOOLEAN NOT NULL DEFAULT 0"),
            ("transacciones_previas", "JSON NULL"),
        ],
        "recompensas_canjeadas": [
            ("negocio_id", "INTEGER DEFAULT 1"),
            ("empresa_afiliada_id", "INTEGER"),
            ("expira_en", "DATETIME"),
            ("canjeado_en", "DATETIME"),
        ],
    }

    with target_engine.begin() as conn:
        for table_name, columns in alter_specs.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_ddl in columns:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))

        if target_engine.dialect.name == "mysql":
            mysql_alter_stmts: list[tuple[str, str]] = [
                (
                    "ordenes",
                    "ALTER TABLE ordenes MODIFY COLUMN estado "
                    "VARCHAR(32) NOT NULL DEFAULT 'PENDING'",
                ),
                (
                    "ordenes",
                    "ALTER TABLE ordenes MODIFY COLUMN monto_mxn DECIMAL(12,2) NOT NULL",
                ),
                (
                    "clientes",
                    "ALTER TABLE clientes MODIFY COLUMN puntos_saldo "
                    "DECIMAL(12,2) NOT NULL DEFAULT 0.00",
                ),
                (
                    "clientes",
                    "ALTER TABLE clientes MODIFY COLUMN gasto_acumulado_mxn "
                    "DECIMAL(12,2) NOT NULL DEFAULT 0.00",
                ),
                (
                    "ledger_puntos",
                    "ALTER TABLE ledger_puntos MODIFY COLUMN ahorro_comision_mxn "
                    "DECIMAL(12,4) NOT NULL",
                ),
            ]
            for table_name, ddl in mysql_alter_stmts:
                if table_name in existing_tables:
                    try:
                        conn.execute(text(ddl))
                    except Exception as exc:
                        logger.warning("Migración MySQL omitida (%s): %s", ddl, exc)

        if "usuarios" in existing_tables:
            u_indexes = inspector.get_indexes("usuarios")
            has_unique_tel = any(
                idx.get("unique") and idx.get("column_names") == ["telefono"] for idx in u_indexes
            )
            if not has_unique_tel:
                try:
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX ix_usuarios_telefono_unique "
                            "ON usuarios (telefono)"
                        )
                    )
                except Exception as exc:
                    logger.warning(
                        "No se pudo crear índice único en usuarios(telefono): %s", exc
                    )

        if "ledger_puntos" in existing_tables:
            indexes = inspector.get_indexes("ledger_puntos")
            has_unique_orden = any(
                idx.get("unique") and idx.get("column_names") == ["orden_id"] for idx in indexes
            )
            if not has_unique_orden:
                try:
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX ix_ledger_puntos_orden_id_unique "
                            "ON ledger_puntos (orden_id)"
                        )
                    )
                except Exception as exc:
                    logger.warning(
                        "No se pudo crear índice único en ledger_puntos(orden_id): %s", exc
                    )


def init_db() -> None:
    """Crea todas las tablas declaradas en SQLModel y aplica migraciones aditivas."""
    import app.models  # noqa: F401

    SQLModel.metadata.create_all(engine)
    _ensure_schema_migrations(engine)


def get_session() -> Generator[Session, None, None]:
    """Dependencia FastAPI que provee una sesión transaccional por petición."""
    with Session(engine) as session:
        yield session
