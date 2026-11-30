"""Caso de uso HU-01: iniciar la ruta asociada a una asignación PENDIENTE."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.application.dtos.route import RouteResponseDTO
from app.application.dtos.route_start import RouteStartDTO
from app.core.exceptions import (
    DatabaseUnavailableError,
    DuplicateEntityError,
    EntityNotFoundError,
    ForbiddenError,
    InvalidStateTransitionError,
)
from app.core.logging import correlation_id_ctx, logger
from app.domain.models.events import (
    EVENT_SOURCE,
    EVENT_VERSION,
    ROUTE_STARTED_EVENT,
    ROUTE_STARTED_ROUTING_KEY,
    route_started_event,
)
from app.domain.models.route import Route
from app.domain.ports.external_services import IAssignmentsClient
from app.domain.ports.repositories import (
    AuditLogRecord,
    EventLogRecord,
    IAuditLogRepository,
    IEventLogRepository,
    IOutboxRepository,
    IRouteRepository,
    IUnitOfWork,
    OutboxRecord,
)

_OPERATION = "POST /route/start"


def _duplicate_route_message(asignacion_id: str) -> str:
    return f"Ya existe una ruta registrada para la asignación {asignacion_id}"


class StartRouteService:
    """
    Orquesta el inicio de ruta (HU-01).

    1. Unicidad local: una asignación tiene una sola ruta (409 RUTA_DUPLICADA).
    2. Validación síncrona con Asignaciones (404 / 409 ASIGNACION_NO_PENDIENTE / 503).
    3. Guarda `routes`, `outbox_events`, `events` (OUTGOING) y `logs` en la misma transacción.
    """

    def __init__(
        self,
        route_repo: IRouteRepository,
        outbox_repo: IOutboxRepository,
        assignments_client: IAssignmentsClient,
        unit_of_work: IUnitOfWork,
        event_log_repo: IEventLogRepository | None = None,
        audit_log_repo: IAuditLogRepository | None = None,
    ) -> None:
        self.route_repo = route_repo
        self.outbox_repo = outbox_repo
        self.assignments_client = assignments_client
        self.unit_of_work = unit_of_work
        self.event_log_repo = event_log_repo
        self.audit_log_repo = audit_log_repo

    def _audit(
        self,
        level: str,
        code: str,
        message: str,
        *,
        route_id: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        if self.audit_log_repo is not None:
            self.audit_log_repo.record(
                AuditLogRecord(
                    level=level,
                    operation=_OPERATION,
                    code=code,
                    message=message,
                    route_id=route_id,
                    correlation_id=correlation_id_ctx.get(),
                    context=context,
                )
            )

    def start_route(self, dto: RouteStartDTO, conductor_id: str | None = None) -> RouteResponseDTO:
        asignacion_id = dto.asignacion_id
        logger.info(f"Solicitud de inicio de ruta; asignacion_id={asignacion_id}")

        try:
            existing = self.route_repo.get_by_asignacion_id(asignacion_id)
            if existing is not None:
                msg = _duplicate_route_message(asignacion_id)
                self._audit(
                    "WARN",
                    "RUTA_DUPLICADA",
                    msg,
                    route_id=existing.id,
                    context={"asignacion_id": asignacion_id},
                )
                raise DuplicateEntityError(msg)

            assignment = self.assignments_client.get_assignment(asignacion_id)
            if assignment is None:
                msg = f"No existe una asignación con id {asignacion_id}"
                self._audit(
                    "WARN",
                    "ASIGNACION_NO_ENCONTRADA",
                    msg,
                    context={"asignacion_id": asignacion_id},
                )
                raise EntityNotFoundError(msg, code="ASIGNACION_NO_ENCONTRADA")
            if conductor_id is not None and assignment.conductor_id != conductor_id:
                msg = "No tiene permisos para iniciar la ruta de otro conductor"
                self._audit(
                    "WARN",
                    "ACCESO_DENEGADO",
                    msg,
                    context={
                        "asignacion_id": asignacion_id,
                        "requester_driver_id": conductor_id,
                    },
                )
                raise ForbiddenError(msg, code="ACCESO_DENEGADO")
            if assignment.estado != "PENDIENTE":
                logger.info(
                    f"Asignación {asignacion_id} en estado {assignment.estado}; no se inicia ruta"
                )
                msg = "La asignación no se encuentra en estado PENDIENTE para iniciar ruta"
                self._audit(
                    "WARN",
                    "ASIGNACION_NO_PENDIENTE",
                    msg,
                    context={"asignacion_id": asignacion_id, "estado": assignment.estado},
                )
                raise InvalidStateTransitionError(msg, code="ASIGNACION_NO_PENDIENTE")

            route = Route.start_new(
                id=str(uuid4()),
                asignacion_id=asignacion_id,
                vehiculo_id=assignment.vehiculo_id,
                conductor_id=assignment.conductor_id,
            )
            self._persist_with_event(route)
        except DatabaseUnavailableError as e:
            logger.error(f"Fallo de persistencia al iniciar ruta {asignacion_id}: {e.message}")
            raise DatabaseUnavailableError() from e

        logger.info(f"Ruta {route.id} iniciada (EN_CURSO) para asignación {asignacion_id}")
        return RouteResponseDTO.from_domain(route)

    def _persist_with_event(self, route: Route) -> None:
        """Transactional Outbox: ruta, outbox_events, events y logs se confirman juntos."""
        corr_id = correlation_id_ctx.get()
        event = route_started_event(route, correlation_id=corr_id)
        event_id = str(event["evento_id"])
        payload = event["payload"]
        payload_dict = payload if isinstance(payload, dict) else {}

        record = OutboxRecord(
            evento_id=event_id,
            route_id=route.id,
            tipo_evento=ROUTE_STARTED_EVENT,
            routing_key=ROUTE_STARTED_ROUTING_KEY,
            payload_json=json.dumps(event, ensure_ascii=False),
        )
        try:
            self.route_repo.add(route)
            self.outbox_repo.add(record)
            if self.event_log_repo is not None:
                self.event_log_repo.add(
                    EventLogRecord(
                        event_id=event_id,
                        route_id=route.id,
                        event_type=ROUTE_STARTED_EVENT,
                        version=EVENT_VERSION,
                        occurred_at=datetime.now(UTC),
                        source=EVENT_SOURCE,
                        correlation_id=corr_id,
                        direction="OUTGOING",
                        data=payload_dict,
                    )
                )
            if self.audit_log_repo is not None:
                self.audit_log_repo.add(
                    AuditLogRecord(
                        level="INFO",
                        operation=_OPERATION,
                        code="ROUTE_STARTED",
                        message=f"Ruta {route.id} iniciada para asignación {route.asignacion_id}",
                        route_id=route.id,
                        correlation_id=corr_id,
                        event_id=event_id,
                        context={
                            "asignacion_id": route.asignacion_id,
                            "vehiculo_id": route.vehiculo_id,
                            "conductor_id": route.conductor_id,
                        },
                    )
                )
            self.unit_of_work.commit()
        except DuplicateEntityError as e:
            self.unit_of_work.rollback()
            logger.warning(f"Inicio concurrente rechazado para asignación {route.asignacion_id}")
            raise DuplicateEntityError(_duplicate_route_message(route.asignacion_id)) from e
        except DatabaseUnavailableError:
            self.unit_of_work.rollback()
            raise
