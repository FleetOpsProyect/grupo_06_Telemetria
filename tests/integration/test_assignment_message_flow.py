"""Simulación del flujo HU-04: interrupción por incidente grave y plan de viaje."""

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.models.route import Coordinate, Route, RouteStatus
from app.domain.models.travel_plan import TravelPlan
from app.infrastructure.db.orm_models import EventModel, LogModel, ProcessedEventModel
from app.infrastructure.messaging.assignment_handler import handle_incident_message
from app.infrastructure.repositories.assignment_message_store import (
    SqlAlchemyAssignmentMessageStore,
)
from app.infrastructure.repositories.outbox_repository import SqlAlchemyOutboxRepository
from app.infrastructure.repositories.processed_event_repo import SqlAlchemyProcessedEventRepository
from app.infrastructure.repositories.route_repository import SqlAlchemyRouteRepository

START = datetime(2026, 10, 5, 8, tzinfo=UTC)
FINISH = datetime(2026, 10, 5, 8, 15, tzinfo=UTC)


def save_demo_plan(db: Session) -> None:
    factory = sessionmaker(bind=db.get_bind())
    with factory.begin() as session:
        SqlAlchemyAssignmentMessageStore(session).save_plan(
            "asig-8472", TravelPlan(Coordinate(0, 0), Coordinate(0, 0.2), 1800)
        )


def catalog_interruption(kind: str = "severe_incident_reported_event") -> bytes:
    return json.dumps(
        {
            "event_id": str(uuid4()),
            "event_type": kind,
            "occurred_at": START.isoformat(),
            "source": "incident",
            "correlation_id": "demo-correlation",
            "data": {"assignment_id": "asig-8472", "incident_id": "inc-302", "severity": "severe"},
        }
    ).encode()


def save_active_route(db: Session) -> None:
    with Session(bind=db.get_bind()) as seed_session:
        SqlAlchemyRouteRepository(seed_session).add(
            Route("ruta-1", "asig-8472", "veh-1", "cond-1", hora_inicio=START)
        )
        seed_session.commit()


def deliver(db: Session, body: bytes) -> None:
    handle_incident_message(sessionmaker(bind=db.get_bind()), body, clock=lambda: FINISH)


def test_local_plan_is_used_to_close_route_once(db_session: Session) -> None:
    save_demo_plan(db_session)
    save_active_route(db_session)
    interrupted = catalog_interruption()

    deliver(db_session, interrupted)
    deliver(db_session, interrupted)
    deliver(db_session, catalog_interruption())

    route = SqlAlchemyRouteRepository(db_session).get_by_id("ruta-1")
    assert route is not None and route.estado == RouteStatus.INTERRUMPIDA
    assert route.distancia_recorrida_km == pytest.approx(11.12, abs=0.01)
    assert route.destino is not None and route.destino.longitud == pytest.approx(0.1)

    events = SqlAlchemyOutboxRepository(db_session).get_pending()
    assert len(events) == 1
    assert events[0].tipo_evento == "route_completed_event"
    assert events[0].routing_key == "telemetria.ruta.finalizada"
    event = json.loads(events[0].payload_json)
    assert event["tipo_evento"] == "route_completed_event"
    assert event["origen"] == "fleetops-telemetria"
    assert event["event_type"] == "route_completed_event"
    assert event["event_id"] == event["evento_id"]
    assert event["correlation_id"] == "demo-correlation"
    assert event["data"]["route_status"] == "INTERRUPTED"
    assert event["data"]["route_id"] == "ruta-1"
    assert event["data"]["distance_km"] == pytest.approx(11.12, abs=0.01)
    assert event["occurred_at"] == "2026-10-05T03:15:00-05:00"
    assert event["payload"] == {
        "ruta_id": "ruta-1",
        "asignacion_id": "asig-8472",
        "vehiculo_id": "veh-1",
        "conductor_id": "cond-1",
        "estado": "INTERRUMPIDA",
        "hora_inicio": START.isoformat(),
        "hora_fin": FINISH.isoformat(),
        "distancia_recorrida_km": pytest.approx(11.12, abs=0.01),
    }


@pytest.mark.parametrize("kind", ["minor_incident_reported_event", "interrupted_assignment_event"])
def test_only_severe_incident_closes_the_route(db_session: Session, kind: str) -> None:
    save_active_route(db_session)

    with pytest.raises(ValidationError):
        deliver(db_session, catalog_interruption(kind))

    route = SqlAlchemyRouteRepository(db_session).get_by_id("ruta-1")
    assert route is not None and route.estado == RouteStatus.EN_CURSO
    assert SqlAlchemyOutboxRepository(db_session).get_pending() == []


def test_interruption_without_plan_uses_simulation(db_session: Session) -> None:
    save_active_route(db_session)
    interrupted = catalog_interruption()
    deliver(db_session, interrupted)

    route = SqlAlchemyRouteRepository(db_session).get_by_id("ruta-1")
    assert route is not None and route.estado == RouteStatus.INTERRUMPIDA
    assert route.distancia_recorrida_km is not None
    assert 0 < route.distancia_recorrida_km <= 25
    assert SqlAlchemyProcessedEventRepository(db_session).is_processed(
        json.loads(interrupted)["event_id"]
    )
    assert len(SqlAlchemyOutboxRepository(db_session).get_pending()) == 1

    # Verifica las 5 tablas involucradas en HU-04: processed_events, events (IN/OUT) y logs
    processed = db_session.execute(select(ProcessedEventModel)).scalars().all()
    assert len(processed) == 1
    assert processed[0].event_type == "severe_incident_reported_event"

    event_logs = db_session.execute(select(EventModel)).scalars().all()
    assert {e.direction for e in event_logs} == {"INCOMING", "OUTGOING"}
    assert all(e.route_id == "ruta-1" for e in event_logs)

    audit_logs = db_session.execute(select(LogModel)).scalars().all()
    assert any(log.code == "ROUTE_INTERRUPTED" and log.route_id == "ruta-1" for log in audit_logs)


def test_interruption_without_active_route_is_consumed_without_outbox(db_session: Session) -> None:
    interrupted = catalog_interruption()
    deliver(db_session, interrupted)

    assert SqlAlchemyProcessedEventRepository(db_session).is_processed(
        json.loads(interrupted)["event_id"]
    )
    assert SqlAlchemyOutboxRepository(db_session).get_pending() == []
    audit_logs = db_session.execute(select(LogModel)).scalars().all()
    assert any(log.code == "NO_ACTIVE_ROUTE" for log in audit_logs)


def test_outbox_failure_rolls_back_route_and_event_id(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_active_route(db_session)
    save_demo_plan(db_session)
    interrupted = catalog_interruption()

    with monkeypatch.context() as patch:

        def fail(*_: object) -> None:
            raise RuntimeError("outbox no disponible")

        patch.setattr(SqlAlchemyAssignmentMessageStore, "add_outbox", fail)
        with pytest.raises(RuntimeError, match="outbox no disponible"):
            deliver(db_session, interrupted)

    route = SqlAlchemyRouteRepository(db_session).get_by_id("ruta-1")
    assert route is not None and route.estado == RouteStatus.EN_CURSO
    assert not SqlAlchemyProcessedEventRepository(db_session).is_processed(
        json.loads(interrupted)["event_id"]
    )
    db_session.rollback()

    deliver(db_session, interrupted)
    assert len(SqlAlchemyOutboxRepository(db_session).get_pending()) == 1
