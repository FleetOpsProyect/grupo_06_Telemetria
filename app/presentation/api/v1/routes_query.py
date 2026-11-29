"""Endpoints de consulta de rutas: historial paginado (HU-02/HU-05), detalle y asignación."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, status

from app.application.dtos.common import ErrorResponse, PaginatedResponse
from app.application.dtos.route_query import (
    DriverAssignmentRouteDTO,
    RouteDetailDTO,
    RouteSummaryDTO,
)
from app.application.services.route_service import RouteService
from app.core.security import (
    AuthenticatedUser,
    require_driver_authorization,
    resolve_driver_filter,
    verify_authorization,
)
from app.domain.models.route import RouteStatus
from app.presentation.dependencies import get_route_service

router = APIRouter(prefix="/route", tags=["Rutas"])


@router.get(
    "",
    response_model=PaginatedResponse[RouteSummaryDTO],
    status_code=status.HTTP_200_OK,
    summary="Listar rutas con filtros y paginación (HU-02 / HU-05)",
    responses={
        200: {"model": PaginatedResponse[RouteSummaryDTO], "description": "Listado paginado"},
        400: {"model": ErrorResponse, "description": "DATOS_INVALIDOS"},
        401: {"model": ErrorResponse, "description": "NO_AUTENTICADO"},
        503: {"model": ErrorResponse, "description": "SERVICIO_NO_DISPONIBLE"},
    },
)
def listar_rutas(
    asignacion_id: str | None = Query(default=None, min_length=1),
    vehiculo_id: str | None = Query(default=None, min_length=1),
    estado: RouteStatus | None = Query(default=None),
    fecha_desde: date | None = Query(default=None),
    fecha_hasta: date | None = Query(default=None),
    page: int = Query(default=0, ge=0),
    size: int = Query(default=20, ge=1, le=100),
    service: RouteService = Depends(get_route_service),
    auth: dict[str, Any] = Depends(verify_authorization),
) -> PaginatedResponse[RouteSummaryDTO]:
    """
    Retorna rutas paginadas ordenadas descendentemente por `hora_inicio`.

    Si el token JWT corresponde a un `CONDUCTOR`, restringe automáticamente los resultados
    al `conductor_id` extraído del token (HU-02).
    """
    conductor_id = resolve_driver_filter(auth)
    return service.list_routes(
        asignacion_id=asignacion_id,
        vehiculo_id=vehiculo_id,
        conductor_id=conductor_id,
        estado=estado,
        fecha_desde=fecha_desde.isoformat() if fecha_desde else None,
        fecha_hasta=fecha_hasta.isoformat() if fecha_hasta else None,
        page=page,
        size=size,
    )


@router.get(
    "/assignment/{asignacion_id}",
    response_model=DriverAssignmentRouteDTO,
    status_code=status.HTTP_200_OK,
    summary="Consultar ruta activa o histórica por asignación del conductor (HU-02)",
    responses={
        200: {"model": DriverAssignmentRouteDTO, "description": "Ruta encontrada"},
        400: {"model": ErrorResponse, "description": "DATOS_INVALIDOS"},
        401: {"model": ErrorResponse, "description": "NO_AUTENTICADO"},
        403: {"model": ErrorResponse, "description": "ACCESO_DENEGADO"},
        404: {"model": ErrorResponse, "description": "RUTA_NO_ENCONTRADA"},
        503: {"model": ErrorResponse, "description": "SERVICIO_NO_DISPONIBLE"},
    },
)
def obtener_ruta_por_asignacion(
    asignacion_id: str,
    service: RouteService = Depends(get_route_service),
    driver: AuthenticatedUser = Depends(require_driver_authorization),
) -> DriverAssignmentRouteDTO:
    """
    Consulta de solo lectura sobre la base de datos local para la asignación del conductor.

    Exige token JWT válido con rol `CONDUCTOR` y verifica aislamiento Anti-IDOR.
    """
    return service.get_driver_route_by_assignment(
        asignacion_id=asignacion_id,
        conductor_id=driver.conductor_id or driver.user_id,
    )


@router.get(
    "/{route_id}",
    response_model=RouteDetailDTO,
    status_code=status.HTTP_200_OK,
    summary="Consultar detalle completo de una ruta por ID (HU-05)",
    responses={
        200: {"model": RouteDetailDTO, "description": "Detalle de la ruta"},
        401: {"model": ErrorResponse, "description": "NO_AUTENTICADO"},
        404: {"model": ErrorResponse, "description": "RUTA_NO_ENCONTRADA"},
        503: {"model": ErrorResponse, "description": "SERVICIO_NO_DISPONIBLE"},
    },
)
def obtener_ruta_detalle(
    route_id: str,
    service: RouteService = Depends(get_route_service),
    _auth: dict[str, Any] = Depends(verify_authorization),
) -> RouteDetailDTO:
    """Retorna ruta incluyendo origen y destino."""
    return service.get_route_detail(route_id)
