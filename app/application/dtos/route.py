"""DTOs base de coordenadas y respuesta de inicio de ruta (HU-01, DAS v3 §2.4)."""

from typing import Annotated

from pydantic import BaseModel, Field

from app.domain.models.route import Route

Latitud = Annotated[float, Field(ge=-90, le=90)]
Longitud = Annotated[float, Field(ge=-180, le=180)]


class CoordinateDTO(BaseModel):
    """Coordenada geográfica en grados decimales."""

    latitud: Latitud
    longitud: Longitud


class RouteResponseDTO(BaseModel):
    """Respuesta `201 Created` de `POST /route/start` según contrato DAS v3 §2.4."""

    id: str
    asignacion_id: str
    vehiculo_id: str
    conductor_id: str
    estado: str
    hora_inicio: str
    origen_latitud: float
    origen_longitud: float

    model_config = {"from_attributes": True}

    @classmethod
    def from_domain(cls, route: Route) -> "RouteResponseDTO":
        """Mapea la entidad de dominio Route a la respuesta inicial de HU-01."""
        return cls(
            id=route.id,
            asignacion_id=route.asignacion_id,
            vehiculo_id=route.vehiculo_id,
            conductor_id=route.conductor_id,
            estado=route.estado.value,
            hora_inicio=route.hora_inicio.isoformat(),
            origen_latitud=route.origen.latitud,
            origen_longitud=route.origen.longitud,
        )
