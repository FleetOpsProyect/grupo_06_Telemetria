"""Modelos ORM de SQLAlchemy que mapean las tablas físicas de la base de datos."""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import BigInteger, Float

from app.infrastructure.db.session import Base


class RouteModel(Base):
    """Mapeo a la tabla física 'rutas' con índices compuestos de alto rendimiento."""

    __tablename__ = "rutas"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    asignacion_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    vehiculo_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    conductor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    hora_inicio: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hora_fin: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    latitud_origen: Mapped[float] = mapped_column(
        Numeric(10, 6, asdecimal=False), nullable=False, default=-3.4516
    )
    longitud_origen: Mapped[float] = mapped_column(
        Numeric(10, 6, asdecimal=False), nullable=False, default=-76.5320
    )
    # HU-03: datos del cierre (nulos mientras la ruta está EN_CURSO)
    latitud_destino: Mapped[float | None] = mapped_column(
        Numeric(10, 6, asdecimal=False), nullable=True
    )
    longitud_destino: Mapped[float | None] = mapped_column(
        Numeric(10, 6, asdecimal=False), nullable=True
    )
    distancia_recorrida_km: Mapped[float | None] = mapped_column(
        Numeric(10, 2, asdecimal=False), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    __table_args__ = (
        Index("idx_rutas_estado_hora_inicio", "estado", "hora_inicio"),
        Index("idx_rutas_asignacion_estado", "asignacion_id", "estado"),
        Index("idx_rutas_vehiculo_fecha", "vehiculo_id", "hora_inicio"),
        Index("idx_rutas_conductor_fecha", "conductor_id", "hora_inicio"),
    )


class OutboxModel(Base):
    """Mapeo a la tabla 'outbox_eventos' para el patrón Transactional Outbox."""

    __tablename__ = "outbox_eventos"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    evento_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    tipo_evento: Mapped[str] = mapped_column(String(64), nullable=False)
    routing_key: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDIENTE")
    intentos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("idx_outbox_estado", "estado", "created_at"),)


class ProcessedEventModel(Base):
    """Mapeo a la tabla 'eventos_procesados' para deduplicación idempotente."""

    __tablename__ = "eventos_procesados"

    evento_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tipo_evento: Mapped[str] = mapped_column(String(64), nullable=False)
    procesado_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class TravelPlanModel(Base):
    """Plan recibido por evento, independiente de cuándo se crea la ruta."""

    __tablename__ = "planes_viaje"

    asignacion_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    latitud_origen: Mapped[float] = mapped_column(Float)
    longitud_origen: Mapped[float] = mapped_column(Float)
    latitud_destino: Mapped[float] = mapped_column(Float)
    longitud_destino: Mapped[float] = mapped_column(Float)
    duracion_estimada_segundos: Mapped[int] = mapped_column(BigInteger)
