"""Tests de integración HU-02: GET /api/v1/route/assignment/{asignacion_id} y GET /api/v1/route."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import DatabaseUnavailableError
from app.domain.models.route import Coordinate, Route, RouteStatus
from app.infrastructure.db.orm_models import LogModel, RouteModel
from app.infrastructure.db.session import normalize_database_url
from app.infrastructure.repositories.route_repository import SqlAlchemyRouteRepository
from app.main import app
from app.presentation.dependencies import get_route_repository

ASSIGNMENT_URL = "/api/v1/route/assignment"
LIST_URL = "/api/v1/route"


def _auth_headers(
    conductor_id: str = "cond-101",
    *,
    role: str = "CONDUCTOR",
    secret: str | None = None,
    expired: bool = False,
) -> dict[str, str]:
    payload: dict[str, object] = {"sub": conductor_id, "role": role}
    if expired:
        payload["exp"] = datetime.now(UTC) - timedelta(minutes=10)
    token = jwt.encode(
        payload,
        secret or settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return {"Authorization": f"Bearer {token}"}


def _seed_route(
    db: Session,
    *,
    route_id: str,
    asignacion_id: str,
    conductor_id: str = "cond-101",
    vehiculo_id: str = "veh-501",
    estado: RouteStatus = RouteStatus.EN_CURSO,
    hora_inicio: datetime | None = None,
) -> Route:
    inicio = hora_inicio or datetime.now(UTC)
    route = Route(
        id=route_id,
        asignacion_id=asignacion_id,
        vehiculo_id=vehiculo_id,
        conductor_id=conductor_id,
        estado=RouteStatus.EN_CURSO,
        hora_inicio=inicio,
        origen=Coordinate(latitud=3.4516, longitud=-76.5320),
    )
    with Session(bind=db.get_bind()) as seed:
        repo = SqlAlchemyRouteRepository(seed)
        repo.add(route)
        if estado in (RouteStatus.FINALIZADA, RouteStatus.INTERRUMPIDA):
            route.estado = estado
            route.hora_fin = inicio + timedelta(hours=1)
            route.destino = Coordinate(latitud=3.4372, longitud=-76.5225)
            route.distancia_recorrida_km = 14.25
            repo.finish(route)
        seed.commit()
    return route


# ---------- Criterio 1: Autenticación JWT (401) y Rol (403) ----------


def test_assignment_sin_token_retorna_401_no_autenticado(client: TestClient) -> None:
    resp = client.get(f"{ASSIGNMENT_URL}/asig-001")

    assert resp.status_code == 401
    assert resp.json()["codigo"] == "NO_AUTENTICADO"


def test_assignment_con_token_invalido_o_expirado_retorna_401(client: TestClient) -> None:
    malformed = client.get(
        f"{ASSIGNMENT_URL}/asig-001", headers={"Authorization": "Bearer token-invalido"}
    )
    assert malformed.status_code == 401
    assert malformed.json()["codigo"] == "NO_AUTENTICADO"

    expired = client.get(
        f"{ASSIGNMENT_URL}/asig-001", headers=_auth_headers("cond-101", expired=True)
    )
    assert expired.status_code == 401
    assert expired.json()["codigo"] == "NO_AUTENTICADO"


def test_assignment_con_rol_no_conductor_retorna_403(client: TestClient) -> None:
    resp = client.get(f"{ASSIGNMENT_URL}/asig-001", headers=_auth_headers("admin-1", role="ADMIN"))

    assert resp.status_code == 403
    assert resp.json()["codigo"] == "ACCESO_DENEGADO"


# ---------- Criterio 2: Aislamiento Anti-IDOR (403) ----------


def test_assignment_ruta_de_otro_conductor_retorna_403_anti_idor(
    client: TestClient, db_session: Session
) -> None:
    _seed_route(db_session, route_id="r-ajena", asignacion_id="asig-ajena", conductor_id="cond-999")

    resp = client.get(f"{ASSIGNMENT_URL}/asig-ajena", headers=_auth_headers("cond-101"))

    assert resp.status_code == 403
    body = resp.json()
    assert body["codigo"] == "ACCESO_DENEGADO"
    assert body["mensaje"] == "No tiene permisos para consultar rutas de otro conductor"


# ---------- Criterio 3 y 6: Consulta por asignación (200 / 400 / Solo lectura) ----------


def test_assignment_ruta_en_curso_retorna_200_y_no_muta_estado(
    client: TestClient, db_session: Session
) -> None:
    _seed_route(
        db_session,
        route_id="r-activa",
        asignacion_id="f47ac10b-58cc-4372-a567-0e02b2c3d479",
        conductor_id="cond-101",
        estado=RouteStatus.EN_CURSO,
    )

    resp = client.get(
        f"{ASSIGNMENT_URL}/f47ac10b-58cc-4372-a567-0e02b2c3d479",
        headers=_auth_headers("cond-101"),
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == "r-activa"
    assert body["asignacion_id"] == "f47ac10b-58cc-4372-a567-0e02b2c3d479"
    assert body["vehiculo_id"] == "veh-501"
    assert body["conductor_id"] == "cond-101"
    assert body["estado"] == "EN_CURSO"
    assert body["hora_fin"] is None
    assert body["distancia_recorrida_km"] is None
    assert body["origen"] == {"latitud": 3.4516, "longitud": -76.532}
    assert body["destino"] is None

    # Verifica operación de solo lectura en BD (`routes`) y auditoría en `logs`
    stored = db_session.execute(select(RouteModel).where(RouteModel.id == "r-activa")).scalar_one()
    assert stored.status == "IN_PROGRESS"
    assert stored.ended_at is None
    logs = db_session.execute(select(LogModel)).scalars().all()
    assert any(log.code == "DRIVER_ROUTE_FOUND" and log.route_id == "r-activa" for log in logs)


@pytest.mark.parametrize("estado", [RouteStatus.FINALIZADA, RouteStatus.INTERRUMPIDA])
def test_assignment_ruta_historica_retorna_200_con_metricas(
    client: TestClient, db_session: Session, estado: RouteStatus
) -> None:
    _seed_route(
        db_session,
        route_id=f"r-{estado.value}",
        asignacion_id=f"asig-{estado.value}",
        conductor_id="cond-101",
        estado=estado,
    )

    resp = client.get(
        f"/route/assignment/asig-{estado.value}",
        headers=_auth_headers("cond-101"),
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["estado"] == estado.value
    assert body["hora_fin"] is not None
    assert body["distancia_recorrida_km"] == 14.25
    assert body["destino"] == {"latitud": 3.4372, "longitud": -76.5225}


@pytest.mark.parametrize("bad_id", ["%20%20%20", "asig@invalida!", "a" * 65])
def test_assignment_formato_invalido_retorna_400(client: TestClient, bad_id: str) -> None:
    resp = client.get(f"{ASSIGNMENT_URL}/{bad_id}", headers=_auth_headers("cond-101"))

    assert resp.status_code == 400
    assert resp.json()["codigo"] == "DATOS_INVALIDOS"


# ---------- Criterio 5: Sin ruta registrada (404) ----------


def test_assignment_inexistente_retorna_404(client: TestClient) -> None:
    resp = client.get(f"{ASSIGNMENT_URL}/asig-no-existe", headers=_auth_headers("cond-101"))

    assert resp.status_code == 404
    body = resp.json()
    assert body["codigo"] == "RUTA_NO_ENCONTRADA"
    assert body["mensaje"] == "No existe una ruta asociada a la asignación asig-no-existe"


# ---------- Criterio 4: Historial propio del conductor en GET /route ----------


def test_historial_conductor_filtra_automaticamente_por_token_y_ordena_desc(
    client: TestClient, db_session: Session
) -> None:
    ahora = datetime.now(UTC)
    _seed_route(
        db_session,
        route_id="r-c1-vieja",
        asignacion_id="a-c1-1",
        conductor_id="cond-101",
        estado=RouteStatus.FINALIZADA,
        hora_inicio=ahora - timedelta(hours=3),
    )
    _seed_route(
        db_session,
        route_id="r-c1-nueva",
        asignacion_id="a-c1-2",
        conductor_id="cond-101",
        estado=RouteStatus.EN_CURSO,
        hora_inicio=ahora - timedelta(hours=1),
    )
    _seed_route(
        db_session,
        route_id="r-c2-ajena",
        asignacion_id="a-c2-1",
        conductor_id="cond-202",
        estado=RouteStatus.EN_CURSO,
        hora_inicio=ahora,
    )

    # Incluso si el cliente intenta inyectar conductor_id en query, prevalece el token JWT
    resp = client.get(
        f"{LIST_URL}?conductor_id=cond-202&page=0&size=10",
        headers=_auth_headers("cond-101"),
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert [item["id"] for item in body["contenido"]] == ["r-c1-nueva", "r-c1-vieja"]

    # Filtro por estado sobre rutas propias
    solo_activas = client.get(
        f"{LIST_URL}?estado=EN_CURSO",
        headers=_auth_headers("cond-101"),
    )
    assert solo_activas.status_code == 200
    assert solo_activas.json()["total"] == 1
    assert solo_activas.json()["contenido"][0]["id"] == "r-c1-nueva"


def test_historial_conductor_sin_rutas_retorna_lista_vacia(
    client: TestClient, db_session: Session
) -> None:
    _seed_route(db_session, route_id="r-otro", asignacion_id="a-otro", conductor_id="cond-999")

    resp = client.get(LIST_URL, headers=_auth_headers("cond-sin-rutas"))

    assert resp.status_code == 200
    assert resp.json() == {"contenido": [], "page": 0, "size": 20, "total": 0}


def test_list_routes_con_token_invalido_retorna_401(client: TestClient) -> None:
    resp = client.get(LIST_URL, headers={"Authorization": "Bearer invalido"})

    assert resp.status_code == 401
    assert resp.json()["codigo"] == "NO_AUTENTICADO"


# ---------- Criterio 7: Fallo de persistencia (503) y normalización URL PostgreSQL ----------


def test_assignment_bd_caida_retorna_503(client: TestClient) -> None:
    repo_mock = MagicMock()
    repo_mock.get_by_asignacion_id.side_effect = DatabaseUnavailableError()
    app.dependency_overrides[get_route_repository] = lambda: repo_mock
    try:
        resp = client.get(f"{ASSIGNMENT_URL}/asig-503", headers=_auth_headers("cond-101"))
        assert resp.status_code == 503
        assert resp.json()["codigo"] == "SERVICIO_NO_DISPONIBLE"
    finally:
        app.dependency_overrides.clear()


def test_normalize_database_url_convierte_postgres_a_postgresql() -> None:
    assert (
        normalize_database_url("postgres://user:pass@1.2.3.4:5432/telemetria")
        == "postgresql://user:pass@1.2.3.4:5432/telemetria"
    )
    assert (
        normalize_database_url("postgresql://user:pass@1.2.3.4:5432/telemetria")
        == "postgresql://user:pass@1.2.3.4:5432/telemetria"
    )


def test_settings_construye_database_url_desde_postgres_vars() -> None:
    from app.core.config import Settings

    cfg = Settings(
        _env_file=None,  # type: ignore[call-arg]
        postgres_host="ec2-db.internal",
        postgres_port=5432,
        postgres_db="telemetria_db",
        postgres_user="telemetria_user",
        postgres_password="secret",
    )
    assert (
        cfg.database_url == "postgresql://telemetria_user:secret@ec2-db.internal:5432/telemetria_db"
    )
