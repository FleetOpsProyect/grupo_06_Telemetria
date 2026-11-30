"""Demo aislada de la HU-04 para el Swagger local."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.application.dtos.route_query import RouteDetailDTO
from app.domain.models.route import Coordinate, Route
from app.domain.models.travel_plan import Coordinate as PlanCoordinate
from app.domain.models.travel_plan import TravelPlan
from app.infrastructure.db.session import Base
from app.infrastructure.messaging.assignment_handler import handle_incident_message
from app.infrastructure.repositories.assignment_message_store import (
    SqlAlchemyAssignmentMessageStore,
)
from app.infrastructure.repositories.outbox_repository import SqlAlchemyOutboxRepository
from app.infrastructure.repositories.route_repository import SqlAlchemyRouteRepository

router = APIRouter(prefix="/demo", tags=["Demo local · HU-04"])


class InterruptionDemoRequest(BaseModel):
    elapsed_minutes: int = Field(default=15, ge=0, le=120)
    include_plan: bool = True


class InterruptionDemoResponse(BaseModel):
    route: RouteDetailDTO
    outbound_event: dict[str, object]
    outbox_count: int


@router.post("/route-interruption", summary="Simular incidente y verificar cierre idempotente")
def simulate_route_interruption(body: InterruptionDemoRequest) -> InterruptionDemoResponse:
    """Inyecta JSON en el mismo handler de SQS. No toca datos reales ni publica a SNS."""
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine)
        finished_at = datetime.now(UTC)
        route = Route(
            str(uuid4()),
            "demo-assignment",
            "demo-vehicle",
            "demo-driver",
            origen=Coordinate(0, 0),
            hora_inicio=finished_at - timedelta(minutes=body.elapsed_minutes),
        )
        with factory() as session:
            SqlAlchemyRouteRepository(session).save(route)

        if body.include_plan:
            # Preparar datos en SQLite no agrega otro evento al contrato de entrada.
            with factory.begin() as session:
                SqlAlchemyAssignmentMessageStore(session).save_plan(
                    route.asignacion_id,
                    TravelPlan(PlanCoordinate(0, 0), PlanCoordinate(0, 0.2), 1800),
                )
        interruption = json.dumps(
            {
                "event_id": str(uuid4()),
                "event_type": "severe_incident_reported_event",
                "occurred_at": finished_at.isoformat(),
                "source": "incident",
                "data": {"assignment_id": route.asignacion_id, "severity": "severe"},
            }
        )
        for _ in range(2):
            handle_incident_message(factory, interruption, clock=lambda: finished_at)
        with factory() as session:
            closed_route = SqlAlchemyRouteRepository(session).get_by_id(route.id)
            pending = SqlAlchemyOutboxRepository(session).get_pending()
            if closed_route is None or len(pending) != 1:
                raise RuntimeError("La demo HU-04 no produjo el cierre y el evento esperados")
            return InterruptionDemoResponse(
                route=RouteDetailDTO.from_domain(closed_route),
                outbound_event=json.loads(pending[0].payload_json),
                outbox_count=len(pending),
            )
    finally:
        engine.dispose()
