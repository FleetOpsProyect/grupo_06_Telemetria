"""Endpoint HU-01: el conductor inicia la ruta de su asignación (POST /route/start)."""

from fastapi import APIRouter, Depends, status

from app.application.dtos.route import RouteResponseDTO
from app.application.dtos.route_start import RouteStartDTO
from app.application.services.start_service import StartRouteService
from app.core.security import AuthenticatedUser, require_driver_authorization
from app.presentation.api.v1.responses import route_responses
from app.presentation.dependencies import get_start_route_service

router = APIRouter(prefix="/route", tags=["Rutas"])


@router.post(
    "/start",
    response_model=RouteResponseDTO,
    status_code=status.HTTP_201_CREATED,
    summary="Iniciar ruta asociada a una asignación (HU-01)",
    responses=route_responses(
        201,
        RouteResponseDTO,
        "Ruta iniciada en estado EN_CURSO",
        {
            400: "DATOS_INVALIDOS o JSON_INVALIDO",
            401: "NO_AUTENTICADO",
            403: "ACCESO_DENEGADO",
            404: "ASIGNACION_NO_ENCONTRADA",
            409: "ASIGNACION_NO_PENDIENTE o RUTA_DUPLICADA",
            503: "DEPENDENCIA_NO_DISPONIBLE (Asignaciones) o SERVICIO_NO_DISPONIBLE (BD)",
        },
    ),
)
def start_route(
    dto: RouteStartDTO,
    service: StartRouteService = Depends(get_start_route_service),
    driver: AuthenticatedUser = Depends(require_driver_authorization),
) -> RouteResponseDTO:
    """
    Valida la asignación contra el MS de Asignaciones y propiedad del conductor, registra la
    ruta EN_CURSO con origen en el Centro de Operaciones y deja `route_started_event` en outbox.
    """
    return service.start_route(dto, conductor_id=driver.conductor_id or driver.user_id)
