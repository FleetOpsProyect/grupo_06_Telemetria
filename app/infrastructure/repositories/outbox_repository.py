"""Implementación del repositorio para `outbox_events` (Transactional Outbox)."""

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.ports.repositories import IOutboxRepository, OutboxRecord
from app.infrastructure.db.orm_models import OutboxEventModel


def _parse_message_json(payload_json: str) -> dict[str, Any]:
    """Deserializa el sobre JSON para almacenarlo como `jsonb` en `outbox_events.message`."""
    try:
        parsed = json.loads(payload_json)
        return parsed if isinstance(parsed, dict) else {"raw": parsed}
    except ValueError:
        return {"raw": payload_json}


class SqlAlchemyOutboxRepository(IOutboxRepository):
    """Adaptador de persistencia para la tabla `outbox_events`."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, record: OutboxRecord) -> OutboxRecord:
        """Agrega un evento saliente en `outbox_events` dentro de la transacción activa."""
        self.session.add(
            OutboxEventModel(
                event_id=record.evento_id,
                route_id=record.route_id,
                event_type=record.tipo_evento,
                routing_key=record.routing_key,
                message=_parse_message_json(record.payload_json),
                publication_status=record.estado,
                attempts=record.intentos,
            )
        )
        return record

    def get_pending(self, limit: int = 50) -> list[OutboxRecord]:
        """Obtiene eventos en estado `PENDING` ordenados cronológicamente."""
        stmt = (
            select(OutboxEventModel)
            .where(OutboxEventModel.publication_status == "PENDING")
            .order_by(OutboxEventModel.created_at)
            .limit(limit)
        )
        models = self.session.execute(stmt).scalars().all()
        return [
            OutboxRecord(
                evento_id=str(m.event_id),
                route_id=str(m.route_id) if m.route_id is not None else None,
                tipo_evento=m.event_type,
                routing_key=m.routing_key,
                payload_json=json.dumps(m.message, ensure_ascii=False),
                estado=m.publication_status,
                intentos=m.attempts,
                created_at=m.created_at,
                published_at=m.published_at,
            )
            for m in models
        ]

    def mark_published(self, event_id: str) -> None:
        """Marca el evento como `PUBLISHED` y registra `published_at` en UTC."""
        model = self.session.get(OutboxEventModel, event_id)
        if model:
            model.publication_status = "PUBLISHED"
            model.published_at = datetime.now(UTC)
            self.session.commit()

    def mark_failed(self, event_id: str) -> None:
        """Incrementa `attempts` y marca `FAILED` si alcanza el umbral de reintentos."""
        model = self.session.get(OutboxEventModel, event_id)
        if model:
            model.attempts += 1
            if model.attempts >= 5:
                model.publication_status = "FAILED"
            self.session.commit()
