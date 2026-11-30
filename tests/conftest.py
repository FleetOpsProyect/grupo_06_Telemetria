"""Fixtures compartidos de Pytest según el estándar de la Guía del Dojo."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as app_main
from app.core.config import settings
from app.infrastructure.db.session import Base, get_db
from app.main import app


@pytest.fixture(autouse=True)
def isolate_test_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aísla las pruebas del archivo .env local (EC2/producción) para ejecución determinista."""
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "debug", True)
    monkeypatch.setattr(settings, "messaging_workers_enabled", False)
    monkeypatch.setattr(app_main, "engine", ENGINE)


# Motor SQLite en memoria para tests ultra-rápidos sin necesidad de Docker
ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=ENGINE)


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """
    Crea y destruye las tablas para cada test unitario.
    Garantiza que cada test parte de una base de datos limpia y aislada.
    """
    Base.metadata.create_all(bind=ENGINE)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=ENGINE)


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """
    Cliente HTTP de prueba con la base de datos en memoria inyectada.
    Equivalente al TestRestTemplate de Spring Boot según la guía académica.
    """

    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
