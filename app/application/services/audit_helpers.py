"""Helpers compartidos de auditoría y Transactional Outbox para servicios de rutas."""

import json
from datetime import UTC, datetime
from typing import Any

from app.core.logging import correlation_id_ctx
from app.domain.models.events import EVENT_SOURCE, EVENT_VERSION
from app.domain.models.route import Route
from app.domain.ports.repositories import (
    AuditLogRecord,
    EventLogRecord,
    IAuditLogRepository,
    IEventLogRepository,
    IOutboxRepository,
    OutboxRecord,
)


def record_audit(
    audit_log_repo: IAuditLogRepository | None,
    *,
    level: str,
    operation: str,
    code: str,
    message: str,
    route_id: str | None = None,
    context: dict[str, Any] | None = None,
) -> None:
    """Registra una entrada de auditoría independiente si el repositorio está configurado."""
    if audit_log_repo is None:
        return
    audit_log_repo.record(
        AuditLogRecord(
            level=level,
            operation=operation,
            code=code,
            message=message,
            route_id=route_id,
            correlation_id=correlation_id_ctx.get(),
            context=context,
        )
    )


def stage_outgoing_event(
    *,
    outbox_repo: IOutboxRepository,
    event_log_repo: IEventLogRepository | None,
    audit_log_repo: IAuditLogRepository | None,
    route: Route,
    event: dict[str, object],
    event_type: str,
    routing_key: str,
    operation: str,
    audit_code: str,
    audit_message: str,
    audit_context: dict[str, Any],
) -> None:
    """Encola el evento en outbox_events, events (OUTGOING) y logs dentro de la transacción."""
    event_id = str(event["evento_id"])
    corr_id = correlation_id_ctx.get()
    payload = event["payload"]
    payload_dict = payload if isinstance(payload, dict) else {}

    outbox_repo.add(
        OutboxRecord(
            evento_id=event_id,
            route_id=route.id,
            tipo_evento=event_type,
            routing_key=routing_key,
            payload_json=json.dumps(event, ensure_ascii=False),
        )
    )
    if event_log_repo is not None:
        event_log_repo.add(
            EventLogRecord(
                event_id=event_id,
                route_id=route.id,
                event_type=event_type,
                version=EVENT_VERSION,
                occurred_at=datetime.now(UTC),
                source=EVENT_SOURCE,
                correlation_id=corr_id,
                direction="OUTGOING",
                data=payload_dict,
            )
        )
    if audit_log_repo is not None:
        audit_log_repo.add(
            AuditLogRecord(
                level="INFO",
                operation=operation,
                code=audit_code,
                message=audit_message,
                route_id=route.id,
                correlation_id=corr_id,
                event_id=event_id,
                context=audit_context,
            )
        )
