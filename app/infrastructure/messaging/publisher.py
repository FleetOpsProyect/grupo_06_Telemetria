"""Publicador de eventos en AWS SNS y worker de despacho de Outbox."""

import json
from typing import Any

from app.core.config import settings
from app.core.logging import correlation_id_ctx, logger
from app.domain.ports.event_publisher import IEventPublisher
from app.domain.ports.repositories import (
    AuditLogRecord,
    IAuditLogRepository,
    IOutboxRepository,
)
from app.infrastructure.messaging.connection import get_sns_client


def _event_type(payload_json: str, key: str, default: str) -> str:
    """Lee un tipo del JSON para usarlo como atributo de filtrado en SNS."""
    try:
        data = json.loads(payload_json)
    except ValueError:
        return default
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, str) and value else default


class SnsEventPublisher(IEventPublisher):
    """Adaptador que publica los eventos del outbox en el tópico SNS de FleetOps."""

    def __init__(self, topic_arn: str | None = None, client: Any | None = None) -> None:
        self.topic_arn = topic_arn or settings.sns_topic_arn
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = get_sns_client()
        return self._client

    def publish(self, routing_key: str, payload_json: str) -> bool:
        """
        Publica en SNS con event_type y los atributos históricos tipo_evento/routing_key.

        Las suscripciones SQS de otros servicios filtran por esos atributos.
        """
        if not self.topic_arn:
            logger.warning("SNS_TOPIC_ARN no está configurado; el evento queda pendiente.")
            return False
        try:
            legacy_type = _event_type(payload_json, "tipo_evento", routing_key)
            self.client.publish(
                TopicArn=self.topic_arn,
                Message=payload_json,
                MessageAttributes={
                    "tipo_evento": {
                        "DataType": "String",
                        "StringValue": legacy_type,
                    },
                    "event_type": {
                        "DataType": "String",
                        "StringValue": _event_type(payload_json, "event_type", legacy_type),
                    },
                    "routing_key": {"DataType": "String", "StringValue": routing_key},
                },
            )
            return True
        except Exception as e:
            logger.error(f"Error al publicar mensaje en SNS: {e}")
            return False


def dispatch_pending_outbox_events(
    outbox_repo: IOutboxRepository,
    publisher: IEventPublisher,
    audit_log_repo: IAuditLogRepository | None = None,
) -> int:
    """Worker que despacha los eventos `PENDING` de `outbox_events` hacia AWS SNS."""
    pending = outbox_repo.get_pending(limit=20)
    dispatched_count = 0

    for item in pending:
        try:
            success = publisher.publish(item.routing_key, item.payload_json)
            if success:
                outbox_repo.mark_published(item.evento_id)
                dispatched_count += 1
                if audit_log_repo is not None:
                    audit_log_repo.record(
                        AuditLogRecord(
                            level="INFO",
                            operation="OUTBOX_WORKER",
                            code="OUTBOX_PUBLISHED",
                            message=f"Evento {item.tipo_evento} publicado en SNS",
                            route_id=item.route_id,
                            correlation_id=correlation_id_ctx.get(),
                            event_id=item.evento_id,
                            context={"routing_key": item.routing_key},
                        )
                    )
            else:
                outbox_repo.mark_failed(item.evento_id)
        except Exception as e:
            logger.error(f"Fallo al despachar outbox {item.evento_id}: {e}")
            outbox_repo.mark_failed(item.evento_id)

    return dispatched_count
