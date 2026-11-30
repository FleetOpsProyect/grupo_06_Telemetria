"""Implementaciones de repositorios para las tablas de auditoría `events` y `logs`."""

from sqlalchemy.orm import Session

from app.core.logging import logger
from app.domain.ports.repositories import (
    AuditLogRecord,
    EventLogRecord,
    IAuditLogRepository,
    IEventLogRepository,
)
from app.infrastructure.db.orm_models import EventModel, LogModel


class SqlAlchemyEventLogRepository(IEventLogRepository):
    """Adaptador de persistencia para la tabla `events` (INCOMING / OUTGOING)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, record: EventLogRecord) -> EventLogRecord:
        """Inserta un registro de evento en `events` dentro de la transacción activa."""
        self.session.add(
            EventModel(
                event_id=record.event_id,
                route_id=record.route_id,
                event_type=record.event_type,
                version=record.version,
                occurred_at=record.occurred_at,
                source=record.source,
                correlation_id=record.correlation_id,
                direction=record.direction,
                data=record.data,
                recorded_at=record.recorded_at,
            )
        )
        return record


class SqlAlchemyAuditLogRepository(IAuditLogRepository):
    """Adaptador de persistencia para la tabla `logs` (auditoría de operaciones y errores)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def _to_model(self, record: AuditLogRecord) -> LogModel:
        return LogModel(
            id=record.id,
            route_id=record.route_id,
            logged_at=record.logged_at,
            level=record.level,
            operation=record.operation,
            code=record.code,
            message=record.message,
            correlation_id=record.correlation_id,
            event_id=record.event_id,
            context=record.context,
        )

    def add(self, record: AuditLogRecord) -> AuditLogRecord:
        """Inserta un log dentro de la transacción activa (misma UoW de escritura)."""
        self.session.add(self._to_model(record))
        return record

    def record(self, record: AuditLogRecord) -> None:
        """Persiste un log de auditoría en operaciones de lectura o rechazo sin afectar el flujo."""
        try:
            self.session.add(self._to_model(record))
            self.session.commit()
        except Exception as exc:
            self.session.rollback()
            logger.warning(f"No fue posible persistir log de auditoría en BD: {exc}")
