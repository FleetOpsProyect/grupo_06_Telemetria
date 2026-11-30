"""Persistencia del flujo de eventos HU-04 usando exclusivamente las 5 tablas del diagrama."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import Insert as PostgresInsert
from sqlalchemy.dialects.sqlite import Insert as SQLiteInsert
from sqlalchemy.orm import Session

from app.domain.models.route import Coordinate, Route
from app.domain.models.travel_plan import TravelPlan
from app.domain.ports.repositories import AuditLogRecord, EventLogRecord, OutboxRecord
from app.infrastructure.db.orm_models import EventModel, ProcessedEventModel
from app.infrastructure.repositories.audit_repositories import (
    SqlAlchemyAuditLogRepository,
    SqlAlchemyEventLogRepository,
)
from app.infrastructure.repositories.outbox_repository import SqlAlchemyOutboxRepository
from app.infrastructure.repositories.route_repository import SqlAlchemyRouteRepository


class SqlAlchemyAssignmentMessageStore:
    """Coordina processed_events, events, routes, outbox_events y logs en 1 transacción."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def _insert_processed(self) -> PostgresInsert | SQLiteInsert:
        dialect = self.session.get_bind().dialect.name
        if dialect == "postgresql":
            return PostgresInsert(ProcessedEventModel)
        if dialect == "sqlite":
            return SQLiteInsert(ProcessedEventModel)
        raise RuntimeError(f"Dialecto no soportado para procesar asignaciones: {dialect}")

    def claim_event(self, event_id: str, kind: str) -> bool:
        stmt = (
            self._insert_processed()
            .values(event_id=event_id, event_type=kind)
            .on_conflict_do_nothing(index_elements=[ProcessedEventModel.event_id])
            .returning(ProcessedEventModel.event_id)
        )
        return self.session.execute(stmt).scalar_one_or_none() is not None

    def save_plan(self, assignment_id: str, plan: TravelPlan) -> None:
        """Persiste un plan de viaje de prueba en la tabla `events` (sin tabla adicional)."""
        self.add_event_log(
            EventLogRecord(
                event_id=str(uuid4()),
                route_id=None,
                event_type="PlanViajeAsignacionEvent",
                version="1.0",
                occurred_at=datetime.now(UTC),
                source="demo",
                correlation_id=None,
                direction="INCOMING",
                data={
                    "asignacion_id": assignment_id,
                    "coordenada_origen": {
                        "latitud": plan.origin.latitud,
                        "longitud": plan.origin.longitud,
                    },
                    "coordenada_destino": {
                        "latitud": plan.destination.latitud,
                        "longitud": plan.destination.longitud,
                    },
                    "duracion_estimada_segundos": plan.duration_seconds,
                },
            )
        )

    def get_plan(self, assignment_id: str) -> TravelPlan | None:
        """Recupera el plan de viaje almacenado en `events` (`PlanViajeAsignacionEvent`)."""
        stmt = (
            select(EventModel)
            .where(
                EventModel.event_type == "PlanViajeAsignacionEvent",
                EventModel.direction == "INCOMING",
            )
            .order_by(EventModel.recorded_at.desc())
        )
        for model in self.session.execute(stmt).scalars().all():
            data = model.data
            if isinstance(data, dict) and data.get("asignacion_id") == assignment_id:
                orig = data["coordenada_origen"]
                dest = data["coordenada_destino"]
                return TravelPlan(
                    origin=Coordinate(
                        latitud=float(orig["latitud"]), longitud=float(orig["longitud"])
                    ),
                    destination=Coordinate(
                        latitud=float(dest["latitud"]), longitud=float(dest["longitud"])
                    ),
                    duration_seconds=int(data["duracion_estimada_segundos"]),
                )
        return None

    def get_active_route(self, assignment_id: str) -> Route | None:
        return SqlAlchemyRouteRepository(self.session).get_active_route_by_asignacion(assignment_id)

    def close_active_route(self, route: Route) -> bool:
        return SqlAlchemyRouteRepository(self.session).finish(route)

    def add_outbox(self, record: OutboxRecord) -> None:
        SqlAlchemyOutboxRepository(self.session).add(record)

    def add_event_log(self, record: EventLogRecord) -> None:
        SqlAlchemyEventLogRepository(self.session).add(record)

    def add_audit_log(self, record: AuditLogRecord) -> None:
        SqlAlchemyAuditLogRepository(self.session).add(record)
