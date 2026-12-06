from collections.abc import Generator
from typing import Any

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings


def normalize_database_url(database_url: str) -> str:
    """Normaliza esquemas de URL para usar el driver PyMySQL cuando se indique mysql://."""
    url = database_url.strip()
    if url.startswith("mysql://"):
        return "mysql+pymysql://" + url[len("mysql://") :]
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


def init_db() -> None:
    """Crea todas las tablas declaradas en SQLModel si no existen."""
    import app.models  # noqa: F401

    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    """Dependencia FastAPI que provee una sesión transaccional por petición."""
    with Session(engine) as session:
        yield session
