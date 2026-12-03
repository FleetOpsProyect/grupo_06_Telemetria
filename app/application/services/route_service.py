"""Servicio de aplicación para consultas de rutas con auditoría en `logs` (HU-02 y HU-05)."""

import re
from uuid import UUID

from app.application.dtos.common import PaginatedResponse
from app.application.dtos.route_query import RouteDetailDTO, RouteSummaryDTO
from app.application.services.audit_helpers import record_audit
from app.core.exceptions import (
    DatabaseUnavailableError,
    EntityNotFoundError,
    ForbiddenError,
    ValidationError,
)
from app.core.logging import logger
from app.domain.models.route import RouteStatus
from app.domain.ports.repositories import IAuditLogRepository, IRouteRepository

_ASSIGNMENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class RouteService:
    """Orquesta las consultas paginadas, por ID y por asignación del conductor."""

    def __init__(
        self,
        route_repo: IRouteRepository,
        audit_log_repo: IAuditLogRepository | None = None,
    ) -> None:
        self.route_repo = route_repo
        self.audit_log_repo = audit_log_repo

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

        record_audit(
            self.audit_log_repo,
            level="INFO",
            operation="GET /route",
            code="ROUTES_LISTED",
            message=f"Consulta de rutas completada (total={total})",
            context={
                "total": total,
                "page": page,
                "size": size,
                "conductor_id": conductor_id,
                "estado": estado.value if estado else None,
            },
        )
        return PaginatedResponse[RouteSummaryDTO](
            contenido=[RouteSummaryDTO.from_domain(r) for r in routes],
            page=page,
            size=size,
            total=total,
        )

    def get_route_detail(self, route_id: str) -> RouteDetailDTO:
        """Consulta el detalle completo de una ruta por su identificador (HU-05)."""

        try:
            UUID(route_id)
        except ValueError as exc:
            raise ValidationError(
                message="El campo route_id tiene un formato inválido",
                details=[
                    {
                        "campo": "route_id",
                        "detalle": "Debe ser un UUID válido",
                    }
                ],
            ) from exc

        route = self.route_repo.get_by_id(route_id)
        if not route:
            msg = f"No existe una ruta con id {route_id}"
            record_audit(
                self.audit_log_repo,
                level="WARN",
                operation="GET /route/{id}",
                code="RUTA_NO_ENCONTRADA",
                message=msg,
                context={"route_id": route_id},
            )
            raise EntityNotFoundError(msg, code="RUTA_NO_ENCONTRADA")

        record_audit(
            self.audit_log_repo,
            level="INFO",
            operation="GET /route/{id}",
            code="ROUTE_DETAIL_FOUND",
            message=f"Detalle consultado para ruta {route.id}",
            route_id=route.id,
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
        operation = "GET /route/assignment/{asignacion_id}"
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
            msg = f"No existe una ruta asociada a la asignación {asignacion_id}"
            record_audit(
                self.audit_log_repo,
                level="WARN",
                operation=operation,
                code="RUTA_NO_ENCONTRADA",
                message=msg,
                context={"asignacion_id": asignacion_id, "conductor_id": conductor_id},
            )
            raise EntityNotFoundError(msg, code="RUTA_NO_ENCONTRADA")

        if route.conductor_id != conductor_id:
            msg = "No tiene permisos para consultar rutas de otro conductor"
            record_audit(
                self.audit_log_repo,
                level="WARN",
                operation=operation,
                code="ACCESO_DENEGADO",
                message=msg,
                route_id=route.id,
                context={"asignacion_id": asignacion_id, "requester_driver_id": conductor_id},
            )
            raise ForbiddenError(msg, code="ACCESO_DENEGADO")

        record_audit(
            self.audit_log_repo,
            level="INFO",
            operation=operation,
            code="DRIVER_ROUTE_FOUND",
            message=f"Conductor {conductor_id} consultó ruta {route.id}",
            route_id=route.id,
            context={"asignacion_id": asignacion_id, "estado": route.estado.value},
        )
        return RouteDetailDTO.from_domain(route)
