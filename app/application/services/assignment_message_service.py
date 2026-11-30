"""Procesa eventos de interrupción y plan de viaje sin depender de AWS ni SQLAlchemy (HU-04)."""

import json
import random
from collections.abc import Callable
from datetime import datetime
from typing import Protocol
from uuid import uuid4

from app.application.dtos.assignment_interrupted import (
    AssignmentInterruptedEventDTO,
    SevereIncidentReportedEventDTO,
)
from app.application.dtos.travel_plan import TravelPlanEventDTO
from app.core.logging import logger
from app.domain.models.events import (
    ROUTE_COMPLETED_EVENT,
    ROUTE_COMPLETED_ROUTING_KEY,
    route_completed_event,
)
from app.domain.models.route import Coordinate, Route, ensure_utc
from app.domain.models.travel_plan import TravelPlan
from app.domain.models.trip_simulation import random_destination, trip_distance_km
from app.domain.ports.repositories import OutboxRecord


class TravelPlanNotAvailableError(Exception):
    """El consumidor puede reintentar cuando llegue el plan de viaje."""


class AssignmentMessageStore(Protocol):
    """Persistencia coordinada por una sola transacción, sin commits internos."""

    def claim_event(self, event_id: str, kind: str) -> bool: ...

    def save_plan(self, assignment_id: str, plan: TravelPlan) -> None: ...

    def get_plan(self, assignment_id: str) -> TravelPlan | None: ...

    def get_active_route(self, assignment_id: str) -> Route | None: ...

    def close_active_route(self, route: Route) -> bool: ...

    def add_outbox(self, record: OutboxRecord) -> None: ...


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


def process_assignment_event(
    event: IncomingInterruptionEvent,
    store: AssignmentMessageStore,
    clock: Callable[[], datetime],
    rng: random.Random | None = None,
) -> None:
    """Procesa planes de viaje e interrupciones de ruta de forma idempotente y atómica."""
    if not store.claim_event(str(event.evento_id), event.tipo_evento):
        return

    if isinstance(event, TravelPlanEventDTO):
        data = event.datos
        store.save_plan(
            data.asignacion_id,
            TravelPlan(
                origin=Coordinate(data.coordenada_origen.latitud, data.coordenada_origen.longitud),
                destination=Coordinate(
                    data.coordenada_destino.latitud, data.coordenada_destino.longitud
                ),
                duration_seconds=data.duracion_estimada_segundos,
            ),
        )
        return

    assignment_id = (
        event.payload.asignacion_id
        if isinstance(event, SevereIncidentReportedEventDTO)
        else event.datos.asignacion_id
    )

    route = store.get_active_route(assignment_id)
    if route is None:
        logger.info("No había ruta activa por cerrar; asignacion_id=%s", assignment_id)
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
    store.add_outbox(
        OutboxRecord(
            id=str(uuid4()),
            evento_id=str(outgoing["evento_id"]),
            tipo_evento=ROUTE_COMPLETED_EVENT,
            routing_key=ROUTE_COMPLETED_ROUTING_KEY,
            payload_json=json.dumps(outgoing, ensure_ascii=False),
        )
    )
