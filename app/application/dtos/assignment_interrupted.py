"""Contratos de entrada de eventos de interrupción de ruta (HU-04, DAS v3 §3.6)."""

from typing import Annotated, Literal

from pydantic import UUID4, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.application.dtos.route import CoordinateDTO

NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AssignmentInterruptedDataDTO(BaseModel):
    """Datos mínimos requeridos (Tolerant Reader: ignora campos extra de otros servicios)."""

    model_config = ConfigDict(extra="ignore", strict=True)

    asignacion_id: Annotated[NonBlankText, Field(max_length=64)]


class SevereIncidentPayloadDTO(AssignmentInterruptedDataDTO):
    """Payload de `severe_incident_reported_event` (DAS v3 §3.6); coordenadas opcionales."""

    coordenadas: CoordinateDTO | None = None


class AssignmentEventDTO(BaseModel):
    """Campos comunes del sobre legado de Asignaciones."""

    model_config = ConfigDict(extra="ignore", strict=True)

    evento_id: UUID4
    version: NonBlankText
    fecha_evento: AwareDatetime
    origen: NonBlankText


class AssignmentInterruptedEventDTO(AssignmentEventDTO):
    """Contrato de interrupción de asignación (`AsignacionInterrumpidaEvent`)."""

    tipo_evento: Literal["AsignacionInterrumpidaEvent"]
    datos: AssignmentInterruptedDataDTO


class SevereIncidentReportedEventDTO(BaseModel):
    """Contrato oficial DAS v3 §3.6: incidente grave emitido por MS Incidentes."""

    model_config = ConfigDict(extra="ignore", strict=True)

    evento_id: UUID4
    tipo_evento: Literal["severe_incident_reported_event"]
    origen: NonBlankText
    timestamp: AwareDatetime
    version: NonBlankText
    payload: SevereIncidentPayloadDTO
