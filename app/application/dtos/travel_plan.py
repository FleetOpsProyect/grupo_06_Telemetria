"""Contrato del plan de viaje publicado por Asignaciones para estimar avance (HU-04)."""

from typing import Literal

from pydantic import ConfigDict, PositiveInt

from app.application.dtos.assignment_interrupted import (
    AssignmentEventDTO,
    AssignmentInterruptedDataDTO,
)
from app.application.dtos.route import CoordinateDTO


class StrictCoordinateDTO(CoordinateDTO):
    """Coordenada con validación estricta (sin coerción implícita de strings)."""

    model_config = ConfigDict(strict=True)


class TravelPlanDataDTO(AssignmentInterruptedDataDTO):
    """Datos mínimos para estimar el avance geodésico de una ruta."""

    coordenada_origen: StrictCoordinateDTO
    coordenada_destino: StrictCoordinateDTO
    duracion_estimada_segundos: PositiveInt


class TravelPlanEventDTO(AssignmentEventDTO):
    """Plan inicial asociado a una asignación."""

    tipo_evento: Literal["PlanViajeAsignacionEvent"]
    datos: TravelPlanDataDTO
