"""Caso de uso HU-03: finalizar la ruta activa y calcular la distancia recorrida."""

import json
import random
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from app.application.dtos.route_finish import RouteFinishDTO, RouteFinishedResponseDTO
from app.core.exceptions import (
    DatabaseUnavailableError,
    EntityNotFoundError,
    ForbiddenError,
    InvalidStateTransitionError,
)
from app.core.logging import correlation_id_ctx, logger
from app.domain.models.events import (
    EVENT_SOURCE,
    EVENT_VERSION,
    ROUTE_COMPLETED_EVENT,
    ROUTE_COMPLETED_ROUTING_KEY,
    route_completed_event,
)
from app.domain.models.route import Coordinate, Route, ensure_utc
from app.domain.models.trip_simulation import random_destination, trip_distance_km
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

ESTADO_INVALIDO_MSG = "La ruta no se encuentra en estado EN_CURSO para ser finalizada"
_OPERATION = "POST /route"


class FinishRouteService:
    """
    Orquesta el cierre de la ruta (HU-03).

    1. Busca la ruta de la asignación (404 RUTA_NO_ENCONTRADA) y valida EN_CURSO (409).
    2. Usa el destino enviado o lo simula a 5-25 km; calcula la distancia con Haversine.
    3. Guarda cierre en `routes`, `outbox_events`, `events` (OUTGOING) y `logs` en 1 transacción.
    """

    def __init__(
        self,
        route_repo: IRouteRepository,
        outbox_repo: IOutboxRepository,
        unit_of_work: IUnitOfWork,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        rng: random.Random | None = None,
        event_log_repo: IEventLogRepository | None = None,
        audit_log_repo: IAuditLogRepository | None = None,
    ) -> None:
        self.route_repo = route_repo
        self.outbox_repo = outbox_repo
        self.unit_of_work = unit_of_work
        self.clock = clock
        self.rng = rng or random.SystemRandom()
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

    def finish_route(
        self, dto: RouteFinishDTO, conductor_id: str | None = None
    ) -> RouteFinishedResponseDTO:
        asignacion_id = dto.asignacion_id
        logger.info(f"Solicitud de finalización de ruta; asignacion_id={asignacion_id}")

        try:
            route = self.route_repo.get_by_asignacion_id(asignacion_id)
            if route is None:
                msg = f"No existe una ruta asociada a la asignación {asignacion_id}"
                self._audit(
                    "WARN",
                    "RUTA_NO_ENCONTRADA",
                    msg,
                    context={"asignacion_id": asignacion_id},
                )
                raise EntityNotFoundError(msg, code="RUTA_NO_ENCONTRADA")
            if conductor_id is not None and route.conductor_id != conductor_id:
                msg = "No tiene permisos para finalizar la ruta de otro conductor"
                self._audit(
                    "WARN",
                    "ACCESO_DENEGADO",
                    msg,
                    route_id=route.id,
                    context={
                        "asignacion_id": asignacion_id,
                        "requester_driver_id": conductor_id,
                    },
                )
                raise ForbiddenError(msg, code="ACCESO_DENEGADO")
            if not route.en_curso:
                logger.info(f"Ruta {route.id} en estado {route.estado}; no se finaliza")
                self._audit(
                    "WARN",
                    "ESTADO_RUTA_INVALIDO",
                    ESTADO_INVALIDO_MSG,
                    route_id=route.id,
                    context={"asignacion_id": asignacion_id, "estado": route.estado.value},
                )
                raise InvalidStateTransitionError(ESTADO_INVALIDO_MSG)

            self._close(route, dto)
            self._persist_with_event(route)
        except DatabaseUnavailableError as e:
            logger.error(f"Fallo de persistencia al finalizar ruta {asignacion_id}: {e.message}")
            raise DatabaseUnavailableError() from e

        logger.info(
            f"Ruta {route.id} FINALIZADA; distancia={route.distancia_recorrida_km} km "
            f"asignacion_id={asignacion_id}"
        )
        return RouteFinishedResponseDTO.from_domain(route)

    def _close(self, route: Route, dto: RouteFinishDTO) -> None:
        hora_inicio = ensure_utc(route.hora_inicio)
        hora_fin = max(hora_inicio, ensure_utc(self.clock()))
        if dto.destino_latitud is not None and dto.destino_longitud is not None:
            destino = Coordinate(latitud=dto.destino_latitud, longitud=dto.destino_longitud)
        else:
            destino = random_destination(route.origen, self.rng)
        distancia = trip_distance_km(route.origen, destino, hora_inicio, hora_fin)
        route.hora_inicio = hora_inicio
        route.finish(hora_fin=hora_fin, destino=destino, distancia_km=distancia)

    def _persist_with_event(self, route: Route) -> None:
        """Transactional Outbox: cierre en routes, outbox_events, events y logs en 1 transacción."""
        event = route_completed_event(route)
        event_id = str(event["evento_id"])
        corr_id = correlation_id_ctx.get()
        payload = event["payload"]
        payload_dict = payload if isinstance(payload, dict) else {}

        record = OutboxRecord(
            evento_id=event_id,
            route_id=route.id,
            tipo_evento=ROUTE_COMPLETED_EVENT,
            routing_key=ROUTE_COMPLETED_ROUTING_KEY,
            payload_json=json.dumps(event, ensure_ascii=False),
        )
        try:
            if not self.route_repo.finish(route):
                self.unit_of_work.rollback()
                logger.warning(f"Finalización concurrente rechazada para ruta {route.id}")
                raise InvalidStateTransitionError(ESTADO_INVALIDO_MSG)
            self.outbox_repo.add(record)
            if self.event_log_repo is not None:
                self.event_log_repo.add(
                    EventLogRecord(
                        event_id=event_id,
                        route_id=route.id,
                        event_type=ROUTE_COMPLETED_EVENT,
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
                        code="ROUTE_COMPLETED",
                        message=(
                            f"Ruta {route.id} finalizada; distancia="
                            f"{route.distancia_recorrida_km} km"
                        ),
                        route_id=route.id,
                        correlation_id=corr_id,
                        event_id=event_id,
                        context={
                            "asignacion_id": route.asignacion_id,
                            "distancia_recorrida_km": route.distancia_recorrida_km,
                        },
                    )
                )
            self.unit_of_work.commit()
        except DatabaseUnavailableError:
            self.unit_of_work.rollback()
            raise
