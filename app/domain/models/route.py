"""Entidad de dominio agregada Ruta, tipo de valor Coordinate y utilidades UTC."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from math import asin, cos, radians, sin, sqrt


def ensure_utc(value: datetime) -> datetime:
    """Normaliza un datetime a UTC (SQLite devuelve naive, PostgreSQL devuelve aware)."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def ensure_utc_optional(value: datetime | None) -> datetime | None:
    """Normaliza un datetime opcional a UTC preservando None."""
    return ensure_utc(value) if value is not None else None


class RouteStatus(StrEnum):
    """Catálogo de estados de una ruta."""

    EN_CURSO = "EN_CURSO"
    FINALIZADA = "FINALIZADA"
    INTERRUMPIDA = "INTERRUMPIDA"


@dataclass(frozen=True)
class Coordinate:
    """Tipo de valor inmutable que representa una coordenada geográfica (grados decimales)."""

    latitud: float
    longitud: float

    def radians(self) -> tuple[float, float]:
        """Retorna la pareja (latitud, longitud) en radianes."""
        return radians(self.latitud), radians(self.longitud)

    def angular_distance_to(self, other: "Coordinate") -> float:
        """Distancia angular central sobre la esfera unitaria (fórmula de Haversine)."""
        lat1, lon1 = self.radians()
        lat2, lon2 = other.radians()
        a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
        return 2 * asin(sqrt(max(0.0, min(a, 1.0))))


# HU-01: Mientras no exista GPS físico, la ruta sale del centro de operaciones de FleetCorp
CENTRO_OPERACIONES = Coordinate(latitud=3.4516, longitud=-76.5320)


class Route:
    """Entidad de dominio que define el ciclo de vida y atributos esenciales de una ruta."""

    def __init__(
        self,
        id: str,
        asignacion_id: str,
        vehiculo_id: str,
        conductor_id: str,
        estado: RouteStatus = RouteStatus.EN_CURSO,
        origen: Coordinate | None = None,
        hora_inicio: datetime | None = None,
        hora_fin: datetime | None = None,
        destino: Coordinate | None = None,
        distancia_recorrida_km: float | None = None,
    ) -> None:
        self.id = id
        self.asignacion_id = asignacion_id
        self.vehiculo_id = vehiculo_id
        self.conductor_id = conductor_id
        self.estado = estado
        self.origen = origen or CENTRO_OPERACIONES
        self.hora_inicio = ensure_utc(hora_inicio) if hora_inicio else datetime.now(UTC)
        self.hora_fin = ensure_utc_optional(hora_fin)
        self.destino = destino
        self.distancia_recorrida_km = distancia_recorrida_km

    @property
    def en_curso(self) -> bool:
        """Indica si la ruta todavía puede finalizarse o interrumpirse."""
        return self.estado == RouteStatus.EN_CURSO

    def finish(self, hora_fin: datetime, destino: Coordinate, distancia_km: float) -> None:
        """HU-03: cierra la ruta como FINALIZADA con su destino y distancia recorrida."""
        self._close(RouteStatus.FINALIZADA, hora_fin, destino, distancia_km)

    def interrupt(self, hora_fin: datetime, destino: Coordinate, distancia_km: float) -> None:
        """HU-04: cierra la ruta como INTERRUMPIDA con posición y distancia parcial."""
        self._close(RouteStatus.INTERRUMPIDA, hora_fin, destino, distancia_km)

    def _close(
        self,
        target_status: RouteStatus,
        hora_fin: datetime,
        destino: Coordinate,
        distancia_km: float,
    ) -> None:
        if not self.en_curso:
            raise ValueError("Solo una ruta EN_CURSO puede cerrarse")
        self.estado = target_status
        self.hora_fin = ensure_utc(hora_fin)
        self.destino = destino
        self.distancia_recorrida_km = distancia_km

    @classmethod
    def start_new(
        cls,
        id: str,
        asignacion_id: str,
        vehiculo_id: str,
        conductor_id: str,
        origen: Coordinate = CENTRO_OPERACIONES,
    ) -> "Route":
        """Fabrica una nueva instancia de ruta en estado EN_CURSO."""
        return cls(
            id=id,
            asignacion_id=asignacion_id,
            vehiculo_id=vehiculo_id,
            conductor_id=conductor_id,
            estado=RouteStatus.EN_CURSO,
            hora_inicio=datetime.now(UTC),
            origen=origen,
        )
