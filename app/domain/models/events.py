"""Contratos SNS de inicio y cierre de las rutas de Telemetría (catálogo + DAS v3 §10.1)."""

from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

from app.domain.models.route import Route, RouteStatus

EVENT_SOURCE = "fleetops-telemetria"
EVENT_VERSION = "1.0"
FLEETOPS_TIMEZONE = timezone(timedelta(hours=-5))

# Únicos dos eventos salientes definidos en DAS v3 §10.1
ROUTE_STARTED_EVENT = "route_started_event"
ROUTE_STARTED_ROUTING_KEY = "telemetria.ruta.iniciada"
ROUTE_COMPLETED_EVENT = "route_completed_event"
ROUTE_COMPLETED_ROUTING_KEY = "telemetria.ruta.finalizada"


def _envelope(
    event_type: str,
    occurred_at: datetime,
    payload: dict[str, object],
    data: dict[str, object],
    correlation_id: str | None,
) -> dict[str, object]:
    """Un único evento con el sobre del catálogo y la proyección del DAS."""
    event_id = str(uuid4())
    return {
        "event_id": event_id,
        "event_type": event_type,
        "occurred_at": occurred_at.astimezone(FLEETOPS_TIMEZONE).isoformat(),
        "source": "telemetry",
        "correlation_id": correlation_id or event_id,
        "data": data,
        "evento_id": event_id,
        "tipo_evento": event_type,
        "origen": EVENT_SOURCE,
        "timestamp": occurred_at.astimezone(UTC).isoformat(),
        "version": EVENT_VERSION,
        "payload": payload,
    }


def route_started_data(route: Route) -> dict[str, object]:
    """Datos del inicio en el esquema del DAS."""
    return {
        "ruta_id": route.id,
        "asignacion_id": route.asignacion_id,
        "vehiculo_id": route.vehiculo_id,
        "conductor_id": route.conductor_id,
        "estado": route.estado.value,
        "coordenada_origen": {"latitud": route.origen.latitud, "longitud": route.origen.longitud},
        "hora_inicio": route.hora_inicio.isoformat(),
    }


def route_started_event(route: Route, correlation_id: str | None = None) -> dict[str, object]:
    """Construye el sobre `route_started_event` para inicio de ruta (HU-01)."""
    return _envelope(
        ROUTE_STARTED_EVENT,
        route.hora_inicio,
        route_started_data(route),
        {
            "route_id": route.id,
            "assignment_id": route.asignacion_id,
            "vehicle_id": route.vehiculo_id,
            "driver_id": route.conductor_id,
            "route_status": "IN_PROGRESS",
            "origin": {"latitude": route.origen.latitud, "longitude": route.origen.longitud},
            "started_at": route.hora_inicio.astimezone(FLEETOPS_TIMEZONE).isoformat(),
        },
        correlation_id,
    )


def route_completed_event(route: Route, correlation_id: str | None = None) -> dict[str, object]:
    """Un solo contrato de cierre para HU-03 (normal) y HU-04 (interrupción)."""
    if route.en_curso or route.hora_fin is None or route.distancia_recorrida_km is None:
        raise ValueError("La ruta debe estar cerrada para emitir route_completed_event")

    route_status = "INTERRUPTED" if route.estado == RouteStatus.INTERRUMPIDA else "COMPLETED"
    return _envelope(
        ROUTE_COMPLETED_EVENT,
        route.hora_fin,
        {
            "ruta_id": route.id,
            "asignacion_id": route.asignacion_id,
            "vehiculo_id": route.vehiculo_id,
            "conductor_id": route.conductor_id,
            "estado": route.estado.value,
            "hora_inicio": route.hora_inicio.isoformat(),
            "hora_fin": route.hora_fin.isoformat(),
            "distancia_recorrida_km": route.distancia_recorrida_km,
        },
        {
            "route_id": route.id,
            "assignment_id": route.asignacion_id,
            "vehicle_id": route.vehiculo_id,
            "driver_id": route.conductor_id,
            "route_status": route_status,
            "started_at": route.hora_inicio.astimezone(FLEETOPS_TIMEZONE).isoformat(),
            "finished_at": route.hora_fin.astimezone(FLEETOPS_TIMEZONE).isoformat(),
            "distance_km": route.distancia_recorrida_km,
        },
        correlation_id,
    )
