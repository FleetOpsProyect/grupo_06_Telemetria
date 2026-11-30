"""Tests del contrato route_started_event (HU-01, criterio 6, DAS v3 §3.5)."""

import json

from app.domain.models.events import (
    EVENT_SOURCE,
    ROUTE_STARTED_EVENT,
    ROUTE_STARTED_ROUTING_KEY,
    route_started_data,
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


def test_route_started_data_contiene_campos_esperados() -> None:
    route = _route()
    datos = route_started_data(route)

    assert datos["ruta_id"] == "r1"
    assert datos["asignacion_id"] == "a1"
    assert datos["vehiculo_id"] == "v1"
    assert datos["conductor_id"] == "c1"
    assert datos["estado"] == "EN_CURSO"
    assert datos["hora_inicio"] == route.hora_inicio.isoformat()
    assert datos["coordenada_origen"] == {"latitud": 3.4516, "longitud": -76.5320}


def test_sobre_estandar_route_started_event_cumple_contrato_das_y_catalogo() -> None:
    route = _route()
    envelope = route_started_event(route)
    payload = json.loads(json.dumps(envelope))

    assert payload["event_type"] == payload["tipo_evento"] == ROUTE_STARTED_EVENT
    assert payload["source"] == "telemetry"
    assert payload["origen"] == EVENT_SOURCE == "fleetops-telemetria"
    assert payload["version"] == "1.0"
    assert payload["event_id"] == payload["evento_id"]
    assert payload["timestamp"]
    assert payload["data"]["route_id"] == payload["payload"]["ruta_id"] == "r1"
    assert ROUTE_STARTED_ROUTING_KEY == "telemetria.ruta.iniciada"
