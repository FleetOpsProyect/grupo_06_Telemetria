"""Configuración de base de datos relacional y gestión de sesiones con SQLAlchemy."""

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


def normalize_database_url(url: str) -> str:
    """Normaliza URLs `postgres://` al dialecto `postgresql://` requerido por SQLAlchemy 2.0."""
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://") :]
    return url


_database_url = normalize_database_url(settings.database_url)
_is_sqlite = "sqlite" in _database_url
_engine_kwargs: dict[str, Any] = {
    "pool_pre_ping": True,
    "pool_size": 5 if _is_sqlite else settings.db_pool_size,
    "max_overflow": 10 if _is_sqlite else settings.db_max_overflow,
}
if not _is_sqlite:
    _engine_kwargs["pool_recycle"] = 300
    _engine_kwargs["connect_args"] = {"connect_timeout": 5}

# Conexión relacional con pool de conexiones configurado para PostgreSQL en EC2/local
engine = create_engine(_database_url, **_engine_kwargs)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Clase base declarativa para modelos ORM de SQLAlchemy 2.0."""


def get_db() -> Generator[Session, None, None]:
    """
    Dependencia FastAPI para inyectar una sesión de base de datos por petición.

    Asegura el cierre automático al finalizar el ciclo de vida del request.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
