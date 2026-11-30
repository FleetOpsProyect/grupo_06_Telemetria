"""Puertos e interfaces abstractas para la persistencia de las 5 tablas del dominio."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.domain.models.route import Route, RouteStatus


@dataclass
class OutboxRecord:
    """Registro transaccional en la tabla `outbox_events`."""

    evento_id: str
    tipo_evento: str
    routing_key: str
    payload_json: str
    route_id: str | None = None
    estado: str = "PENDING"
    intentos: int = 0
    created_at: datetime | None = None
    published_at: datetime | None = None

    @property
    def id(self) -> str:
        """Clave primaria del registro outbox (`event_id`)."""
        return self.evento_id


@dataclass
class EventLogRecord:
    """Registro auditable de evento entrante o saliente en la tabla `events`."""

    event_id: str
    event_type: str
    version: str
    occurred_at: datetime
    source: str
    direction: str  # "INCOMING" | "OUTGOING"
    data: dict[str, Any]
    route_id: str | None = None
    correlation_id: str | None = None
    recorded_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class AuditLogRecord:
    """Registro de auditoría de operación/error en la tabla `logs`."""

    level: str  # "DEBUG" | "INFO" | "WARN" | "ERROR"
    operation: str
    message: str
    code: str | None = None
    route_id: str | None = None
    correlation_id: str | None = None
    event_id: str | None = None
    context: dict[str, Any] | None = None
    id: str = field(default_factory=lambda: str(uuid4()))
    logged_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class IUnitOfWork(ABC):
    """Puerto para la unidad de trabajo (Unit of Work) que coordina transacciones."""

    @abstractmethod
    def commit(self) -> None:
        """Confirma los cambios en la base de datos."""

    @abstractmethod
    def rollback(self) -> None:
        """Revierte los cambios en caso de error."""


class IRouteRepository(ABC):
    """Puerto para el repositorio de rutas (`routes`)."""

    @abstractmethod
    def add(self, route: Route) -> Route:
        """Agrega una nueva ruta a la base de datos dentro de la transacción activa."""

    @abstractmethod
    def get_by_id(self, route_id: str) -> Route | None:
        """Busca una ruta por su identificador único."""

    @abstractmethod
    def get_by_asignacion_id(self, asignacion_id: str) -> Route | None:
        """Busca una ruta asociada a una asignación."""

    @abstractmethod
    def get_active_route_by_asignacion(self, asignacion_id: str) -> Route | None:
        """Busca la ruta activa (EN_CURSO / IN_PROGRESS) de una asignación."""

    @abstractmethod
    def finish(self, route: Route) -> bool:
        """Guarda el cierre condicional (solo si sigue IN_PROGRESS) en `routes`."""

    @abstractmethod
    def list_routes(
        self,
        asignacion_id: str | None = None,
        vehiculo_id: str | None = None,
        conductor_id: str | None = None,
        estado: RouteStatus | None = None,
        fecha_desde: str | None = None,
        fecha_hasta: str | None = None,
        page: int = 0,
        size: int = 20,
    ) -> tuple[list[Route], int]:
        """Consulta rutas históricas con filtros y paginación ordenada descendente."""


class IOutboxRepository(ABC):
    """Puerto para el repositorio del patrón Transactional Outbox (`outbox_events`)."""

    @abstractmethod
    def add(self, record: OutboxRecord) -> OutboxRecord:
        """Guarda un evento en `outbox_events` dentro de la transacción activa."""

    @abstractmethod
    def get_pending(self, limit: int = 50) -> list[OutboxRecord]:
        """Obtiene eventos en estado `PENDING` para publicación en AWS SNS."""

    @abstractmethod
    def mark_published(self, event_id: str) -> None:
        """Marca el evento outbox como `PUBLISHED` y fija `published_at`."""

    @abstractmethod
    def mark_failed(self, event_id: str) -> None:
        """Incrementa `attempts` y marca `FAILED` tras exceder el límite de reintentos."""


class IProcessedEventRepository(ABC):
    """Puerto para deduplicación idempotente (`processed_events`)."""

    @abstractmethod
    def is_processed(self, evento_id: str) -> bool:
        """Verifica si un evento ya fue procesado con anterioridad."""

    @abstractmethod
    def mark_processed(self, evento_id: str, tipo_evento: str) -> None:
        """Registra un `event_id` en `processed_events`."""


class IEventLogRepository(ABC):
    """Puerto para la bitácora de eventos entrantes y salientes (`events`)."""

    @abstractmethod
    def add(self, record: EventLogRecord) -> EventLogRecord:
        """Registra un evento en `events` dentro de la transacción activa."""


class IAuditLogRepository(ABC):
    """Puerto para la bitácora de auditoría operacional (`logs`)."""

    @abstractmethod
    def add(self, record: AuditLogRecord) -> AuditLogRecord:
        """Registra un log en `logs` dentro de la transacción activa."""

    @abstractmethod
    def record(self, record: AuditLogRecord) -> None:
        """Persiste un log de auditoría de forma independiente (ej. en lecturas o errores)."""
