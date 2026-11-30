"""Procesa eventos de interrupción y plan de viaje actualizando las 5 tablas (HU-04)."""

import json
import random
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from app.application.dtos.assignment_interrupted import (
    AssignmentInterruptedEventDTO,
    SevereIncidentReportedEventDTO,
)
from app.application.dtos.travel_plan import TravelPlanEventDTO
from app.core.logging import correlation_id_ctx, logger
from app.domain.models.events import (
    EVENT_SOURCE,
    EVENT_VERSION,
    ROUTE_COMPLETED_EVENT,
    ROUTE_COMPLETED_ROUTING_KEY,
    route_completed_event,
)
from app.domain.models.route import Coordinate, Route, ensure_utc
from app.domain.models.travel_plan import TravelPlan
from app.domain.models.trip_simulation import random_destination, trip_distance_km
from app.domain.ports.repositories import AuditLogRecord, EventLogRecord, OutboxRecord

_CONSUMER_OP = "SQS q.telemetria"


class TravelPlanNotAvailableError(Exception):
    """El consumidor puede reintentar cuando llegue el plan de viaje."""


class AssignmentMessageStore(Protocol):
    """Persistencia coordinada por una sola transacción, sin commits internos."""

    def claim_event(self, event_id: str, kind: str) -> bool: ...

    def get_plan(self, assignment_id: str) -> TravelPlan | None: ...

    def get_active_route(self, assignment_id: str) -> Route | None: ...

    def close_active_route(self, route: Route) -> bool: ...

    def add_outbox(self, record: OutboxRecord) -> None: ...

    def add_event_log(self, record: EventLogRecord) -> None: ...

    def add_audit_log(self, record: AuditLogRecord) -> None: ...


IncomingInterruptionEvent = (
    TravelPlanEventDTO | AssignmentInterruptedEventDTO | SevereIncidentReportedEventDTO
)


def _compute_interruption_metrics(
    event: AssignmentInterruptedEventDTO | SevereIncidentReportedEventDTO,
    route: Route,
    plan: TravelPlan | None,
    started_at: datetime,
    finished_at: datetime,
    rng: random.Random,
) -> tuple[Coordinate, float]:
    """Calcula coordenada intermedia y distancia parcial según plan o simulación Haversine."""
    if plan is not None:
        elapsed = (finished_at - started_at).total_seconds()
        position = plan.position_at(elapsed)
        distance = round(plan.distance_at(elapsed), 2)
        return position, distance

    if isinstance(event, AssignmentInterruptedEventDTO):
        raise TravelPlanNotAvailableError(f"Plan de viaje pendiente: {route.asignacion_id}")

    if event.payload.coordenadas is not None:
        position = Coordinate(
            latitud=event.payload.coordenadas.latitud,
            longitud=event.payload.coordenadas.longitud,
        )
    else:
        position = random_destination(route.origen, rng)

    distance = trip_distance_km(route.origen, position, started_at, finished_at)
    return position, distance


def _incoming_metadata(
    event: IncomingInterruptionEvent,
) -> tuple[str, datetime, dict[str, object]]:
    """Extrae (assignment_id, occurred_at, data_dict) de cualquiera de los eventos de entrada."""
    if isinstance(event, SevereIncidentReportedEventDTO):
        return (
            event.payload.asignacion_id,
            ensure_utc(event.timestamp),
            event.payload.model_dump(mode="json"),
        )
    return (
        event.datos.asignacion_id,
        ensure_utc(event.fecha_evento),
        event.datos.model_dump(mode="json"),
    )


def process_assignment_event(
    event: IncomingInterruptionEvent,
    store: AssignmentMessageStore,
    clock: Callable[[], datetime],
    rng: random.Random | None = None,
) -> None:
    """Procesa planes de viaje e interrupciones actualizando las 5 tablas en una transacción."""
    incoming_id = str(event.evento_id)
    corr_id = correlation_id_ctx.get()

    if not store.claim_event(incoming_id, event.tipo_evento):
        return

    assignment_id, occurred_at, incoming_data = _incoming_metadata(event)

    if isinstance(event, TravelPlanEventDTO):
        store.add_event_log(
            EventLogRecord(
                event_id=incoming_id,
                route_id=None,
                event_type=event.tipo_evento,
                version=event.version,
                occurred_at=occurred_at,
                source=event.origen,
                correlation_id=corr_id,
                direction="INCOMING",
                data=incoming_data,
            )
        )
        store.add_audit_log(
            AuditLogRecord(
                level="INFO",
                operation=_CONSUMER_OP,
                code="TRAVEL_PLAN_RECORDED",
                message=f"Plan de viaje registrado para asignación {assignment_id}",
                correlation_id=corr_id,
                event_id=incoming_id,
                context={"asignacion_id": assignment_id},
            )
        )
        return

    route = store.get_active_route(assignment_id)
    store.add_event_log(
        EventLogRecord(
            event_id=incoming_id,
            route_id=route.id if route is not None else None,
            event_type=event.tipo_evento,
            version=event.version,
            occurred_at=occurred_at,
            source=event.origen,
            correlation_id=corr_id,
            direction="INCOMING",
            data=incoming_data,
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

    started_at = ensure_utc(route.hora_inicio)
    finished_at = max(started_at, ensure_utc(clock()))
    plan = store.get_plan(assignment_id)
    position, distance = _compute_interruption_metrics(
        event=event,
        route=route,
        plan=plan,
        started_at=started_at,
        finished_at=finished_at,
        rng=rng or random.SystemRandom(),
    )

    route.hora_inicio = started_at
    route.interrupt(hora_fin=finished_at, destino=position, distancia_km=distance)
    if not store.close_active_route(route):
        return

    outgoing = route_completed_event(route)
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
