"""Tests del contenido de route_started_event (HU-01, criterio 6, DAS v3 §3.5)."""

import json

from app.domain.models.events import (
    EVENT_SOURCE,
    ROUTE_STARTED_EVENT,
    ROUTE_STARTED_ROUTING_KEY,
    route_started_event,
)
from app.domain.models.route import Coordinate, Route


def _route() -> Route:
    """Crea una instancia de Route para pruebas."""
    return Route(
        id="r1",
        asignacion_id="a1",
        vehiculo_id="v1",
        conductor_id="c1",
        origen=Coordinate(latitud=3.4516, longitud=-76.5320),
    )


def test_sobre_estandar_route_started_event_cumple_contrato_das_v3() -> None:
    route = _route()

    event = route_started_event(route)
    parsed = json.loads(json.dumps(event))

    assert parsed["tipo_evento"] == ROUTE_STARTED_EVENT == "route_started_event"
    assert parsed["origen"] == EVENT_SOURCE == "fleetops-telemetria"
    assert parsed["version"] == "1.0"
    assert parsed["evento_id"]
    assert parsed["timestamp"]
    assert parsed["payload"] == {
        "ruta_id": "r1",
        "asignacion_id": "a1",
        "vehiculo_id": "v1",
        "conductor_id": "c1",
        "estado": "EN_CURSO",
        "hora_inicio": route.hora_inicio.isoformat(),
    }
    assert ROUTE_STARTED_ROUTING_KEY == "telemetria.ruta.iniciada"
