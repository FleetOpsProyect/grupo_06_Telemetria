"""Entrada para el cuerpo JSON de un mensaje local o de una cola SQS (HU-04)."""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.application.dtos.incident_reported import SevereIncidentReportedEventDTO
from app.application.services.assignment_message_service import process_incident_event
from app.infrastructure.repositories.assignment_message_store import (
    SqlAlchemyAssignmentMessageStore,
)


def handle_incident_message(
    session_factory: Callable[[], Session],
    body: str | bytes,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    """Abre una sesión por entrega; un retorno normal garantiza el commit."""
    event = SevereIncidentReportedEventDTO.model_validate_json(body)
    with session_factory() as session, session.begin():
        process_incident_event(event, SqlAlchemyAssignmentMessageStore(session), clock)
