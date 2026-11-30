"""Cierra la ruta tras un incidente grave actualizando las 5 tablas (HU-04)."""

import json
import random
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from app.application.dtos.incident_reported import SevereIncidentReportedEventDTO
from app.core.logging import correlation_id_ctx, logger
from app.domain.models.events import (
    EVENT_SOURCE,
    EVENT_VERSION,
    ROUTE_COMPLETED_EVENT,
    ROUTE_COMPLETED_ROUTING_KEY,
    route_completed_event,
)
from app.domain.models.route import Route, ensure_utc
from app.domain.models.travel_plan import TravelPlan
from app.domain.models.trip_simulation import haversine_km, random_destination
from app.domain.ports.repositories import AuditLogRecord, EventLogRecord, OutboxRecord

SIMULATION_SPEED_KMH = 40.0
_CONSUMER_OP = "SQS q.telemetria"


class AssignmentMessageStore(Protocol):
    """Persistencia coordinada por una sola transacción, sin commits internos."""

    def claim_event(self, event_id: str, kind: str) -> bool: ...

    def get_plan(self, assignment_id: str) -> TravelPlan | None: ...

    def get_active_route(self, assignment_id: str) -> Route | None: ...

    def close_active_route(self, route: Route) -> bool: ...

    def add_outbox(self, record: OutboxRecord) -> None: ...

    def add_event_log(self, record: EventLogRecord) -> None: ...

    def add_audit_log(self, record: AuditLogRecord) -> None: ...


def simulated_plan(route: Route) -> TravelPlan:
    """Fallback sin GPS: reproduce el mismo trayecto para una misma ruta."""
    destination = random_destination(route.origen, random.Random(route.id))
    distance = haversine_km(route.origen, destination)
    duration = max(1, round(distance * 3600 / SIMULATION_SPEED_KMH))
    return TravelPlan(
        origin=route.origen,
        destination=destination,
        duration_seconds=duration,
    )


def process_incident_event(
    event: SevereIncidentReportedEventDTO,
    store: AssignmentMessageStore,
    clock: Callable[[], datetime],
) -> None:
    """Procesa un incidente grave cerrando la ruta activa y actualizando las 5 tablas."""
    incoming_id = str(event.event_id)
    assignment_id = event.data.assignment_id
    corr_id = event.correlation_id or correlation_id_ctx.get() or incoming_id

    if not store.claim_event(incoming_id, event.event_type):
        return

    route = store.get_active_route(assignment_id)
    store.add_event_log(
        EventLogRecord(
            event_id=incoming_id,
            route_id=route.id if route is not None else None,
            event_type=event.event_type,
            version=EVENT_VERSION,
            occurred_at=ensure_utc(event.occurred_at),
            source=event.source,
            correlation_id=corr_id,
            direction="INCOMING",
            data=event.data.model_dump(mode="json"),
        )
    )

    if route is None:
        logger.info("No había ruta activa por cerrar; asignacion_id=%s", assignment_id)
        store.add_audit_log(
            AuditLogRecord(
                level="INFO",
                operation=_CONSUMER_OP,
                code="NO_ACTIVE_ROUTE",
                message=f"No había ruta activa por cerrar para asignación {assignment_id}",
                correlation_id=corr_id,
                event_id=incoming_id,
                context={"asignacion_id": assignment_id},
            )
        )
        return

    plan = store.get_plan(assignment_id) or simulated_plan(route)

    started_at = ensure_utc(route.hora_inicio)
    finished_at = max(started_at, ensure_utc(clock()))
    elapsed = (finished_at - started_at).total_seconds()
    position = plan.position_at(elapsed)
    distance = round(plan.distance_at(elapsed), 2)

    route.hora_inicio = started_at
    route.interrupt(hora_fin=finished_at, destino=position, distancia_km=distance)
    if not store.close_active_route(route):
        return

    outgoing = route_completed_event(route, correlation_id=corr_id)
    outgoing_id = str(outgoing["evento_id"])
    outgoing_payload = outgoing["payload"]
    outgoing_data = outgoing_payload if isinstance(outgoing_payload, dict) else {}

    store.add_outbox(
        OutboxRecord(
            evento_id=outgoing_id,
            route_id=route.id,
            tipo_evento=ROUTE_COMPLETED_EVENT,
            routing_key=ROUTE_COMPLETED_ROUTING_KEY,
            payload_json=json.dumps(outgoing, ensure_ascii=False),
        )
    )
    store.add_event_log(
        EventLogRecord(
            event_id=outgoing_id,
            route_id=route.id,
            event_type=ROUTE_COMPLETED_EVENT,
            version=EVENT_VERSION,
            occurred_at=finished_at,
            source=EVENT_SOURCE,
            correlation_id=corr_id,
            direction="OUTGOING",
            data=outgoing_data,
        )
    )
    store.add_audit_log(
        AuditLogRecord(
            level="INFO",
            operation=_CONSUMER_OP,
            code="ROUTE_INTERRUPTED",
            message=f"Ruta {route.id} interrumpida por incidente; distancia={distance} km",
            route_id=route.id,
            correlation_id=corr_id,
            event_id=outgoing_id,
            context={
                "asignacion_id": assignment_id,
                "incoming_event_id": incoming_id,
                "distancia_recorrida_km": distance,
            },
        )
    )
