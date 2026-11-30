"""Cierra la ruta tras un incidente grave sin depender de AWS ni de SQLAlchemy."""

import json
import random
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from app.application.dtos.incident_reported import SevereIncidentReportedEventDTO
from app.core.logging import logger
from app.domain.models.events import (
    ROUTE_COMPLETED_EVENT,
    ROUTE_COMPLETED_ROUTING_KEY,
    route_completed_event,
)
from app.domain.models.route import Coordinate as RouteCoordinate
from app.domain.models.route import Route
from app.domain.models.travel_plan import Coordinate, TravelPlan
from app.domain.models.trip_simulation import haversine_km, random_destination
from app.domain.ports.repositories import OutboxRecord

SIMULATION_SPEED_KMH = 40.0


class AssignmentMessageStore(Protocol):
    """Persistencia coordinada por una sola transacción, sin commits internos."""

    def claim_event(self, event_id: str, kind: str) -> bool: ...

    def get_plan(self, assignment_id: str) -> TravelPlan | None: ...

    def get_active_route(self, assignment_id: str) -> Route | None: ...

    def close_active_route(self, route: Route) -> bool: ...

    def add_outbox(self, record: OutboxRecord) -> None: ...


def utc(value: datetime) -> datetime:
    # SQLite quita tzinfo al recuperar DateTime; los timestamps almacenados son UTC.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def simulated_plan(route: Route) -> TravelPlan:
    """Fallback sin GPS: reproduce el mismo trayecto para una misma ruta."""
    destination = random_destination(route.origen, random.Random(route.id))
    distance = haversine_km(route.origen, destination)
    duration = max(1, round(distance * 3600 / SIMULATION_SPEED_KMH))
    return TravelPlan(
        Coordinate(route.origen.latitud, route.origen.longitud),
        Coordinate(destination.latitud, destination.longitud),
        duration,
    )


def process_incident_event(
    event: SevereIncidentReportedEventDTO,
    store: AssignmentMessageStore,
    clock: Callable[[], datetime],
) -> None:
    event_id = str(event.event_id)
    assignment_id = event.data.assignment_id
    if not store.claim_event(event_id, event.event_type):
        return

    route = store.get_active_route(assignment_id)
    if route is None:
        logger.info("No había ruta activa por cerrar; asignacion_id=%s", assignment_id)
        return

    plan = store.get_plan(assignment_id) or simulated_plan(route)

    started_at = utc(route.hora_inicio)
    finished_at = max(started_at, utc(clock()))
    elapsed = (finished_at - started_at).total_seconds()
    position = plan.position_at(elapsed)
    route.hora_inicio = started_at
    route.interrupt(
        finished_at,
        RouteCoordinate(position.latitude, position.longitude),
        round(plan.distance_at(elapsed), 2),
    )
    if not store.close_active_route(route):
        return

    envelope = route_completed_event(route, correlation_id=event.correlation_id or event_id)
    store.add_outbox(
        OutboxRecord(
            id=str(uuid4()),
            evento_id=str(envelope["event_id"]),
            tipo_evento=ROUTE_COMPLETED_EVENT,
            routing_key=ROUTE_COMPLETED_ROUTING_KEY,
            payload_json=json.dumps(envelope),
        )
    )
