"""Modelos ORM de SQLAlchemy alineados exactamente con el diagrama relacional (5 tablas)."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base

# Tipos nativos en PostgreSQL (uuid / jsonb) con fallback compatible en SQLite para tests
UUIDType = PG_UUID(as_uuid=False).with_variant(String(64), "sqlite")
JSONBType = JSON().with_variant(JSONB, "postgresql")


class RouteModel(Base):
    """Tabla `routes`: historial inmutable de recorridos de la flota."""

    __tablename__ = "routes"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True)
    assignment_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    vehicle_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    driver_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    origin_latitude: Mapped[float] = mapped_column(
        Numeric(9, 6, asdecimal=False), nullable=False, default=3.451600
    )
    origin_longitude: Mapped[float] = mapped_column(
        Numeric(9, 6, asdecimal=False), nullable=False, default=-76.532000
    )
    destination_latitude: Mapped[float | None] = mapped_column(
        Numeric(9, 6, asdecimal=False), nullable=True
    )
    destination_longitude: Mapped[float | None] = mapped_column(
        Numeric(9, 6, asdecimal=False), nullable=True
    )
    distance_traveled_km: Mapped[float | None] = mapped_column(
        Numeric(12, 2, asdecimal=False), nullable=True
    )

    __table_args__ = (
        Index("idx_routes_status_started_at", "status", "started_at"),
        Index("idx_routes_assignment_status", "assignment_id", "status"),
        Index("idx_routes_vehicle_started_at", "vehicle_id", "started_at"),
        Index("idx_routes_driver_started_at", "driver_id", "started_at"),
    )


class OutboxEventModel(Base):
    """Tabla `outbox_events`: patrón Transactional Outbox para publicación en AWS SNS."""

    __tablename__ = "outbox_events"

    event_id: Mapped[str] = mapped_column(UUIDType, primary_key=True)
    route_id: Mapped[str | None] = mapped_column(
        UUIDType, ForeignKey("routes.id"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    routing_key: Mapped[str] = mapped_column(String(150), nullable=False)
    message: Mapped[dict[str, Any]] = mapped_column(JSONBType, nullable=False)
    publication_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("idx_outbox_publication_status", "publication_status", "created_at"),)


class ProcessedEventModel(Base):
    """Tabla `processed_events`: deduplicación idempotente (Idempotent Consumer)."""

    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(UUIDType, primary_key=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class EventModel(Base):
    """Tabla `events`: bitácora auditable de eventos entrantes (INCOMING) y salientes (OUTGOING)."""

    __tablename__ = "events"

    event_id: Mapped[str] = mapped_column(UUIDType, primary_key=True)
    route_id: Mapped[str | None] = mapped_column(
        UUIDType, ForeignKey("routes.id"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONBType, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class LogModel(Base):
    """Tabla `logs`: auditoría estructurada de operaciones, resultados y errores del servicio."""

    __tablename__ = "logs"

    id: Mapped[str] = mapped_column(UUIDType, primary_key=True)
    route_id: Mapped[str | None] = mapped_column(
        UUIDType, ForeignKey("routes.id"), nullable=True, index=True
    )
    logged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    level: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    event_id: Mapped[str | None] = mapped_column(UUIDType, nullable=True)
    context: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)


# Alias semántico para compatibilidad interna de nombres ORM
OutboxModel = OutboxEventModel
