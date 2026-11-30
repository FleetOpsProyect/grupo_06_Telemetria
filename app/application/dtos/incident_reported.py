"""Entrada de la HU-04: reporte de un incidente grave desde G5."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SevereIncidentDataDTO(BaseModel):
    """Lee únicamente los datos necesarios para cerrar la ruta."""

    model_config = ConfigDict(extra="ignore", strict=True)

    assignment_id: Annotated[NonBlankText, Field(max_length=64)]
    severity: Literal["severe"] | None = None


class SevereIncidentReportedEventDTO(BaseModel):
    """Sobre publicado por Incidentes, no por Asignaciones."""

    model_config = ConfigDict(extra="ignore", strict=True)

    event_id: UUID
    event_type: Literal["severe_incident_reported_event"]
    occurred_at: AwareDatetime
    source: Literal["incident"]
    correlation_id: NonBlankText | None = None
    data: SevereIncidentDataDTO
