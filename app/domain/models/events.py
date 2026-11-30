"""Sobre estándar unificado y constructores de eventos de dominio (DAS v3 §10.1)."""

from datetime import UTC, datetime
from uuid import uuid4

from app.domain.models.route import Route

EVENT_SOURCE = "fleetops-telemetria"
EVENT_VERSION = "1.0"

# Únicos dos eventos salientes definidos en DAS v3 §10.1
ROUTE_STARTED_EVENT = "route_started_event"
ROUTE_STARTED_ROUTING_KEY = "telemetria.ruta.iniciada"
ROUTE_COMPLETED_EVENT = "route_completed_event"
ROUTE_COMPLETED_ROUTING_KEY = "telemetria.ruta.finalizada"


def build_event_envelope(tipo_evento: str, payload: dict[str, object]) -> dict[str, object]:
    """Construye el sobre estándar de eventos del ecosistema FleetOps (DAS v3)."""
    return {
        "evento_id": str(uuid4()),
        "tipo_evento": tipo_evento,
        "origen": EVENT_SOURCE,
        "timestamp": datetime.now(UTC).isoformat(),
        "version": EVENT_VERSION,
        "payload": payload,
    }


def route_started_event(route: Route) -> dict[str, object]:
    """Construye el sobre `route_started_event` para inicio de ruta (HU-01)."""
    return build_event_envelope(
        tipo_evento=ROUTE_STARTED_EVENT,
        payload={
            "ruta_id": route.id,
            "asignacion_id": route.asignacion_id,
            "vehiculo_id": route.vehiculo_id,
            "conductor_id": route.conductor_id,
            "estado": route.estado.value,
            "hora_inicio": route.hora_inicio.isoformat(),
        },
    )


def route_completed_event(route: Route) -> dict[str, object]:
    """Construye el sobre `route_completed_event` para cierre FINALIZADA o INTERRUMPIDA."""
    if route.hora_fin is None or route.distancia_recorrida_km is None:
        raise ValueError("La ruta debe estar cerrada para emitir route_completed_event")
    return build_event_envelope(
        tipo_evento=ROUTE_COMPLETED_EVENT,
        payload={
            "ruta_id": route.id,
            "asignacion_id": route.asignacion_id,
            "vehiculo_id": route.vehiculo_id,
            "conductor_id": route.conductor_id,
            "estado": route.estado.value,
            "hora_inicio": route.hora_inicio.isoformat(),
            "hora_fin": route.hora_fin.isoformat(),
            "distancia_recorrida_km": route.distancia_recorrida_km,
        },
    )
