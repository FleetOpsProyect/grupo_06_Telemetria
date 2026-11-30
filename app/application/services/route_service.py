"""Servicio de aplicación para consultas de rutas (HU-02 y HU-05)."""

import re

from app.application.dtos.common import PaginatedResponse
from app.application.dtos.route_query import RouteDetailDTO, RouteSummaryDTO
from app.core.exceptions import (
    DatabaseUnavailableError,
    EntityNotFoundError,
    ForbiddenError,
    ValidationError,
)
from app.core.logging import logger
from app.domain.models.route import RouteStatus
from app.domain.ports.repositories import IRouteRepository

_ASSIGNMENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class RouteService:
    """Orquesta las consultas paginadas, por ID y por asignación del conductor."""

    def __init__(self, route_repo: IRouteRepository) -> None:
        self.route_repo = route_repo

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
    ) -> PaginatedResponse[RouteSummaryDTO]:
        """Lista rutas paginadas con filtros opcionales y orden descendente."""
        if fecha_desde and fecha_hasta and fecha_desde > fecha_hasta:
            raise ValidationError(
                message="La fecha_desde no puede ser mayor que fecha_hasta",
                details=[
                    {"campo": "fecha_desde", "detalle": "Debe ser menor o igual a fecha_hasta"}
                ],
            )
        try:
            routes, total = self.route_repo.list_routes(
                asignacion_id=asignacion_id,
                vehiculo_id=vehiculo_id,
                conductor_id=conductor_id,
                estado=estado,
                fecha_desde=fecha_desde,
                fecha_hasta=fecha_hasta,
                page=page,
                size=size,
            )
        except DatabaseUnavailableError as exc:
            logger.error(f"Error de persistencia al listar rutas: {exc}")
            raise
        return PaginatedResponse[RouteSummaryDTO](
            contenido=[RouteSummaryDTO.from_domain(r) for r in routes],
            page=page,
            size=size,
            total=total,
        )

    def get_route_detail(self, route_id: str) -> RouteDetailDTO:
        """Consulta el detalle completo de una ruta por su identificador (HU-05)."""
        route = self.route_repo.get_by_id(route_id)
        if not route:
            raise EntityNotFoundError(
                f"No existe una ruta con id {route_id}", code="RUTA_NO_ENCONTRADA"
            )
        return RouteDetailDTO.from_domain(route)

    def get_driver_route_by_assignment(
        self, asignacion_id: str, conductor_id: str
    ) -> RouteDetailDTO:
        """
        HU-02: Consulta de solo lectura de la ruta asociada a una asignación del conductor.

        - Valida formato de `asignacion_id` (400 DATOS_INVALIDOS).
        - Consulta únicamente la base de datos local (503 SERVICIO_NO_DISPONIBLE si falla).
        - Verifica existencia (404 RUTA_NO_ENCONTRADA) y propiedad Anti-IDOR (403 ACCESO_DENEGADO).
        """
        if not _ASSIGNMENT_ID_PATTERN.match(asignacion_id):
            raise ValidationError(
                message="El campo asignacion_id tiene un formato inválido",
                details=[
                    {
                        "campo": "asignacion_id",
                        "detalle": (
                            "Debe ser un identificador alfanumérico válido de 1 a 64 caracteres"
                        ),
                    }
                ],
            )

        try:
            route = self.route_repo.get_by_asignacion_id(asignacion_id)
        except DatabaseUnavailableError as exc:
            logger.error(f"Error de persistencia al consultar asignación {asignacion_id}: {exc}")
            raise

        if route is None:
            raise EntityNotFoundError(
                f"No existe una ruta asociada a la asignación {asignacion_id}",
                code="RUTA_NO_ENCONTRADA",
            )

        if route.conductor_id != conductor_id:
            raise ForbiddenError(
                "No tiene permisos para consultar rutas de otro conductor",
                code="ACCESO_DENEGADO",
            )

        return RouteDetailDTO.from_domain(route)
