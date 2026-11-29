"""DTOs de consulta paginada, detalle histórico (HU-05) y consulta del conductor (HU-02)."""

from typing import Any

from pydantic import BaseModel

from app.application.dtos.route import CoordinateDTO
from app.domain.models.route import Coordinate, Route


def _to_coordinate_dto(coord: Coordinate) -> CoordinateDTO:
    """Convierte una coordenada de dominio a su representación DTO."""
    return CoordinateDTO(latitud=coord.latitud, longitud=coord.longitud)


def _summary_fields(route: Route) -> dict[str, Any]:
    """Extrae los campos comunes de resumen de una ruta sin duplicación entre DTOs."""
    return {
        "id": route.id,
        "asignacion_id": route.asignacion_id,
        "vehiculo_id": route.vehiculo_id,
        "distancia_recorrida_km": route.distancia_recorrida_km,
        "hora_inicio": route.hora_inicio.isoformat(),
        "hora_fin": route.hora_fin.isoformat() if route.hora_fin else None,
        "estado": route.estado.value,
    }


class RouteSummaryDTO(BaseModel):
    """Vista resumida de una ruta para cada elemento de `contenido` en GET /route."""

    id: str
    asignacion_id: str
    vehiculo_id: str
    distancia_recorrida_km: float | None
    hora_inicio: str
    hora_fin: str | None
    estado: str

    @classmethod
    def from_domain(cls, route: Route) -> "RouteSummaryDTO":
        """Mapea la entidad de dominio Route al resumen del listado paginado."""
        return cls(**_summary_fields(route))


class RouteDetailDTO(RouteSummaryDTO):
    """Vista completa de una ruta para GET /route/{id}, incluyendo coordenadas."""

    conductor_id: str
    coordenada_origen: CoordinateDTO
    coordenada_destino: CoordinateDTO | None

    @classmethod
    def from_domain(cls, route: Route) -> "RouteDetailDTO":
        """Mapea la entidad de dominio Route al detalle completo con origen y destino."""
        return cls(
            **_summary_fields(route),
            conductor_id=route.conductor_id,
            coordenada_origen=_to_coordinate_dto(route.origen),
            coordenada_destino=_to_coordinate_dto(route.destino) if route.destino else None,
        )


class DriverAssignmentRouteDTO(RouteSummaryDTO):
    """Vista de ruta por asignación para el conductor autenticado (HU-02)."""

    conductor_id: str
    origen: CoordinateDTO
    destino: CoordinateDTO | None

    @classmethod
    def from_domain(cls, route: Route) -> "DriverAssignmentRouteDTO":
        """Mapea la entidad de dominio Route al contrato de GET /route/assignment/{id}."""
        return cls(
            **_summary_fields(route),
            conductor_id=route.conductor_id,
            origen=_to_coordinate_dto(route.origen),
            destino=_to_coordinate_dto(route.destino) if route.destino else None,
        )
