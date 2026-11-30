"""Endpoint HU-03: el conductor finaliza su ruta activa (POST /route, DAS v3)."""

from fastapi import APIRouter, Depends, status

from app.application.dtos.route_finish import RouteFinishDTO, RouteFinishedResponseDTO
from app.application.services.finish_service import FinishRouteService
from app.core.security import AuthenticatedUser, require_driver_authorization
from app.presentation.api.v1.responses import route_responses
from app.presentation.dependencies import get_finish_route_service

router = APIRouter(prefix="/route", tags=["Rutas"])


@router.post(
    "",
    response_model=RouteFinishedResponseDTO,
    status_code=status.HTTP_200_OK,
    summary="Finalizar ruta activa y calcular distancia recorrida (HU-03)",
    responses=route_responses(
        200,
        RouteFinishedResponseDTO,
        "Ruta FINALIZADA",
        {
            400: "DATOS_INVALIDOS o JSON_INVALIDO",
            401: "NO_AUTENTICADO",
            403: "ACCESO_DENEGADO",
            404: "RUTA_NO_ENCONTRADA",
            409: "ESTADO_RUTA_INVALIDO",
            503: "SERVICIO_NO_DISPONIBLE",
        },
    ),
)
def finalizar_ruta(
    dto: RouteFinishDTO,
    service: FinishRouteService = Depends(get_finish_route_service),
    driver: AuthenticatedUser = Depends(require_driver_authorization),
) -> RouteFinishedResponseDTO:
    """
    Cierra la ruta EN_CURSO de la asignación del conductor autenticado, calcula la distancia
    con Haversine (destino enviado o simulado a 5-25 km) y deja `route_completed_event` en outbox.
    """
    return service.finish_route(dto, conductor_id=driver.conductor_id or driver.user_id)
