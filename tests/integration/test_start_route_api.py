"""Tests de integración HU-01: POST /route/start con SQLite en memoria."""

from collections.abc import Generator

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import CircuitBreakerOpenError
from app.domain.ports.external_services import AssignmentSnapshot, IAssignmentsClient
from app.infrastructure.db.orm_models import EventModel, LogModel, OutboxEventModel, RouteModel
from app.main import app
from app.presentation.dependencies import get_assignments_client

URL = "/route/start"


def _driver_headers(role: str = "CONDUCTOR", conductor_id: str = "cond-101") -> dict[str, str]:
    token = jwt.encode(
        {"sub": conductor_id, "role": role},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return {"Authorization": f"Bearer {token}"}


class FakeAssignmentsClient(IAssignmentsClient):
    """Doble de prueba configurable del MS de Asignaciones."""

    def __init__(self) -> None:
        self.estado: str | None = "PENDIENTE"  # None simula un 404
        self.error: Exception | None = None
        self.calls = 0

    def get_assignment(self, asignacion_id: str) -> AssignmentSnapshot | None:
        self.calls += 1
        if self.error:
            raise self.error
        if self.estado is None:
            return None
        return AssignmentSnapshot(
            asignacion_id=asignacion_id,
            estado=self.estado,
            vehiculo_id="veh-501",
            conductor_id="cond-101",
        )


@pytest.fixture
def fake_assignments(client: TestClient) -> Generator[FakeAssignmentsClient, None, None]:
    fake = FakeAssignmentsClient()
    app.dependency_overrides[get_assignments_client] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_assignments_client, None)


# ---------- 201 (criterios 3, 5, 6 y 9) ----------


def test_201_y_get_posterior_devuelve_los_mismos_datos(
    client: TestClient, fake_assignments: FakeAssignmentsClient
) -> None:
    response = client.post(URL, json={"asignacion_id": "asig-001"}, headers=_driver_headers())

    assert response.status_code == 201
    created = response.json()
    assert created["estado"] == "EN_CURSO"
    assert (created["vehiculo_id"], created["conductor_id"]) == ("veh-501", "cond-101")
    assert (created["origen_latitud"], created["origen_longitud"]) == (3.4516, -76.532)

    fetched = client.get(f"/route/{created['id']}")
    assert fetched.status_code == 200
    detail = fetched.json()
    assert detail["id"] == created["id"]
    assert detail["asignacion_id"] == created["asignacion_id"]
    assert detail["vehiculo_id"] == created["vehiculo_id"]
    assert detail["conductor_id"] == created["conductor_id"]
    assert detail["estado"] == created["estado"]
    assert detail["hora_inicio"] == created["hora_inicio"]
    assert detail["origen"] == {"latitud": 3.4516, "longitud": -76.532}


def test_deja_route_started_event_pendiente_en_outbox(
    client: TestClient, fake_assignments: FakeAssignmentsClient, db_session: Session
) -> None:
    response = client.post(URL, json={"asignacion_id": "asig-outbox"}, headers=_driver_headers())
    route_id = response.json()["id"]

    outbox = db_session.execute(select(OutboxEventModel)).scalars().all()
    assert len(outbox) == 1
    assert outbox[0].route_id == route_id
    assert outbox[0].event_type == "route_started_event"
    assert outbox[0].routing_key == "telemetria.ruta.iniciada"
    assert outbox[0].publication_status == "PENDING"
    assert outbox[0].message["event_type"] == "route_started_event"
    assert outbox[0].message["payload"]["ruta_id"] == route_id

    events = db_session.execute(select(EventModel)).scalars().all()
    assert len(events) == 1
    assert events[0].event_id == outbox[0].event_id
    assert events[0].route_id == route_id
    assert events[0].direction == "OUTGOING"

    logs = db_session.execute(select(LogModel)).scalars().all()
    assert any(log.code == "ROUTE_STARTED" and log.route_id == route_id for log in logs)


def test_ignora_coordenadas_enviadas_por_el_cliente(
    client: TestClient, fake_assignments: FakeAssignmentsClient
) -> None:
    payload = {"asignacion_id": "asig-coords", "origen_latitud": 0, "origen_longitud": 0}

    response = client.post(URL, json=payload, headers=_driver_headers())

    assert response.status_code == 201
    assert response.json()["origen_latitud"] == 3.4516


# ---------- Seguridad (401 / 403) ----------


def test_401_sin_token_y_403_rol_no_conductor(
    client: TestClient, fake_assignments: FakeAssignmentsClient
) -> None:
    no_auth = client.post(URL, json={"asignacion_id": "asig-unauth"})
    assert no_auth.status_code == 401
    assert no_auth.json()["codigo"] == "NO_AUTENTICADO"

    wrong_role = client.post(
        URL, json={"asignacion_id": "asig-admin"}, headers=_driver_headers(role="ADMIN")
    )
    assert wrong_role.status_code == 403
    assert wrong_role.json()["codigo"] == "ACCESO_DENEGADO"


def test_403_anti_idor_no_permite_iniciar_asignacion_de_otro_conductor(
    client: TestClient, fake_assignments: FakeAssignmentsClient, db_session: Session
) -> None:
    resp = client.post(
        URL,
        json={"asignacion_id": "asig-ajena-start"},
        headers=_driver_headers(conductor_id="cond-999"),
    )

    assert resp.status_code == 403
    assert resp.json()["codigo"] == "ACCESO_DENEGADO"
    assert db_session.execute(select(RouteModel)).first() is None
    assert db_session.execute(select(OutboxEventModel)).first() is None
    logs = db_session.execute(select(LogModel)).scalars().all()
    assert any(log.code == "ACCESO_DENEGADO" for log in logs)


# ---------- Errores (criterios 1, 2, 4 y 7) ----------


@pytest.mark.parametrize("payload", [{}, {"asignacion_id": ""}, {"asignacion_id": "   "}])
def test_400_datos_invalidos_sin_crear_nada(
    client: TestClient,
    fake_assignments: FakeAssignmentsClient,
    db_session: Session,
    payload: dict[str, str],
) -> None:
    response = client.post(URL, json=payload, headers=_driver_headers())

    assert response.status_code == 400
    assert response.json()["codigo"] == "DATOS_INVALIDOS"
    assert response.json()["mensaje"] == "El campo asignacion_id es obligatorio"
    assert db_session.execute(select(RouteModel)).first() is None
    assert fake_assignments.calls == 0


def test_400_json_invalido(client: TestClient, fake_assignments: FakeAssignmentsClient) -> None:
    response = client.post(
        URL,
        content=b'{"asignacion_id": ',
        headers={**_driver_headers(), "Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json()["codigo"] == "JSON_INVALIDO"


def test_404_asignacion_no_encontrada(
    client: TestClient, fake_assignments: FakeAssignmentsClient
) -> None:
    fake_assignments.estado = None

    response = client.post(URL, json={"asignacion_id": "asig-x"}, headers=_driver_headers())

    assert response.status_code == 404
    assert response.json()["codigo"] == "ASIGNACION_NO_ENCONTRADA"


def test_409_asignacion_no_pendiente(
    client: TestClient, fake_assignments: FakeAssignmentsClient
) -> None:
    fake_assignments.estado = "CANCELADA"

    response = client.post(URL, json={"asignacion_id": "asig-cancel"}, headers=_driver_headers())

    assert response.status_code == 409
    assert response.json()["codigo"] == "ASIGNACION_NO_PENDIENTE"


def test_409_ruta_duplicada(client: TestClient, fake_assignments: FakeAssignmentsClient) -> None:
    assert (
        client.post(URL, json={"asignacion_id": "asig-dup"}, headers=_driver_headers()).status_code
        == 201
    )

    response = client.post(URL, json={"asignacion_id": "asig-dup"}, headers=_driver_headers())

    assert response.status_code == 409
    assert response.json()["codigo"] == "RUTA_DUPLICADA"


def test_503_dependencia_no_disponible_sin_persistir(
    client: TestClient, fake_assignments: FakeAssignmentsClient, db_session: Session
) -> None:
    fake_assignments.error = CircuitBreakerOpenError("circuito abierto")

    response = client.post(URL, json={"asignacion_id": "asig-down"}, headers=_driver_headers())

    assert response.status_code == 503
    assert response.json()["codigo"] == "DEPENDENCIA_NO_DISPONIBLE"
    assert db_session.execute(select(OutboxEventModel)).first() is None
