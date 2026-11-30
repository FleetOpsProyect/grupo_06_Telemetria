"""Implementación concreta del repositorio de rutas (`routes`) mediante SQLAlchemy."""

from datetime import UTC, datetime

from sqlalchemy import desc, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import DatabaseUnavailableError, DuplicateEntityError
from app.domain.models.route import Coordinate, Route, RouteStatus, ensure_utc_optional
from app.domain.ports.repositories import IRouteRepository
from app.infrastructure.db.orm_models import RouteModel

# Mapeo entre estados de dominio/API (HU) y catálogo de columna `routes.status` del diagrama ER
_DOMAIN_TO_DB_STATUS: dict[RouteStatus, str] = {
    RouteStatus.EN_CURSO: "IN_PROGRESS",
    RouteStatus.FINALIZADA: "COMPLETED",
    RouteStatus.INTERRUMPIDA: "INTERRUPTED",
}
_DB_TO_DOMAIN_STATUS: dict[str, RouteStatus] = {
    "IN_PROGRESS": RouteStatus.EN_CURSO,
    "COMPLETED": RouteStatus.FINALIZADA,
    "INTERRUPTED": RouteStatus.INTERRUMPIDA,
    # Compatibilidad defensiva por si existen filas previas en español
    "EN_CURSO": RouteStatus.EN_CURSO,
    "FINALIZADA": RouteStatus.FINALIZADA,
    "INTERRUMPIDA": RouteStatus.INTERRUMPIDA,
}


def to_db_status(status: RouteStatus) -> str:
    """Traduce `RouteStatus` de dominio al valor almacenado en `routes.status`."""
    return _DOMAIN_TO_DB_STATUS[status]


def to_domain_status(raw: str) -> RouteStatus:
    """Traduce `routes.status` de BD al enum `RouteStatus` de dominio."""
    return _DB_TO_DOMAIN_STATUS[raw]


class SqlAlchemyRouteRepository(IRouteRepository):
    """Adaptador de persistencia relacional para la tabla `routes`."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def _to_domain(self, model: RouteModel) -> Route:
        """Mapea un modelo ORM `RouteModel` a la entidad pura de dominio `Route`."""
        return Route(
            id=str(model.id),
            asignacion_id=model.assignment_id,
            vehiculo_id=model.vehicle_id,
            conductor_id=model.driver_id,
            estado=to_domain_status(model.status),
            hora_inicio=ensure_utc_optional(model.started_at),
            hora_fin=ensure_utc_optional(model.ended_at),
            origen=Coordinate(
                latitud=float(model.origin_latitude), longitud=float(model.origin_longitude)
            ),
            destino=(
                Coordinate(
                    latitud=float(model.destination_latitude),
                    longitud=float(model.destination_longitude),
                )
                if model.destination_latitude is not None
                and model.destination_longitude is not None
                else None
            ),
            distancia_recorrida_km=(
                float(model.distance_traveled_km)
                if model.distance_traveled_km is not None
                else None
            ),
        )

    def add(self, route: Route) -> Route:
        """Agrega una nueva ruta a `routes` dentro de la transacción activa."""
        try:
            self.session.add(
                RouteModel(
                    id=route.id,
                    assignment_id=route.asignacion_id,
                    vehicle_id=route.vehiculo_id,
                    driver_id=route.conductor_id,
                    status=to_db_status(route.estado),
                    started_at=route.hora_inicio,
                    ended_at=route.hora_fin,
                    origin_latitude=route.origen.latitud,
                    origin_longitude=route.origen.longitud,
                )
            )
            self.session.flush()
            return route
        except IntegrityError as e:
            self.session.rollback()
            raise DuplicateEntityError(
                f"Ruta con asignacion_id {route.asignacion_id} ya existe."
            ) from e
        except SQLAlchemyError as e:
            self.session.rollback()
            raise DatabaseUnavailableError(f"Error al agregar ruta: {e}") from e

    def get_by_id(self, route_id: str) -> Route | None:
        """Busca una ruta por su clave primaria UUID."""
        try:
            model = self.session.get(RouteModel, route_id)
            return self._to_domain(model) if model else None
        except Exception as e:
            raise DatabaseUnavailableError(f"Fallo al consultar ruta por id: {e}") from e

    def get_by_asignacion_id(self, asignacion_id: str) -> Route | None:
        """Busca una ruta por `assignment_id` (índice único)."""
        try:
            stmt = select(RouteModel).where(RouteModel.assignment_id == asignacion_id)
            model = self.session.execute(stmt).scalar_one_or_none()
            return self._to_domain(model) if model else None
        except Exception as e:
            raise DatabaseUnavailableError(f"Fallo al consultar ruta por asignacion: {e}") from e

    def get_active_route_by_asignacion(self, asignacion_id: str) -> Route | None:
        """Busca ruta activa (`IN_PROGRESS`) optimizada por índice compuesto."""
        try:
            stmt = select(RouteModel).where(
                RouteModel.assignment_id == asignacion_id,
                RouteModel.status == to_db_status(RouteStatus.EN_CURSO),
            )
            model = self.session.execute(stmt).scalar_one_or_none()
            return self._to_domain(model) if model else None
        except Exception as e:
            raise DatabaseUnavailableError(f"Fallo al consultar ruta activa: {e}") from e

    def finish(self, route: Route) -> bool:
        """UPDATE condicional (`WHERE status = 'IN_PROGRESS'`): evita doble cierre concurrente."""
        if route.destino is None:
            raise ValueError("La ruta cerrada debe tener destino")
        try:
            stmt = (
                update(RouteModel)
                .where(
                    RouteModel.id == route.id,
                    RouteModel.status == to_db_status(RouteStatus.EN_CURSO),
                )
                .values(
                    status=to_db_status(route.estado),
                    ended_at=route.hora_fin,
                    destination_latitude=route.destino.latitud,
                    destination_longitude=route.destino.longitud,
                    distance_traveled_km=route.distancia_recorrida_km,
                )
                .returning(RouteModel.id)
            )
            return self.session.execute(stmt).scalar_one_or_none() is not None
        except SQLAlchemyError as e:
            self.session.rollback()
            raise DatabaseUnavailableError(f"Error al finalizar ruta: {e}") from e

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
    ) -> tuple[list[Route], int]:
        """Consulta paginada ordenada descendente por `started_at`."""
        try:
            stmt = select(RouteModel)

            if asignacion_id:
                stmt = stmt.where(RouteModel.assignment_id == asignacion_id)
            if vehiculo_id:
                stmt = stmt.where(RouteModel.vehicle_id == vehiculo_id)
            if conductor_id:
                stmt = stmt.where(RouteModel.driver_id == conductor_id)
            if estado:
                stmt = stmt.where(RouteModel.status == to_db_status(estado))
            if fecha_desde:
                dt_desde = datetime.strptime(fecha_desde, "%Y-%m-%d").replace(tzinfo=UTC)
                stmt = stmt.where(RouteModel.started_at >= dt_desde)
            if fecha_hasta:
                dt_hasta = datetime.strptime(
                    f"{fecha_hasta} 23:59:59", "%Y-%m-%d %H:%M:%S"
                ).replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=UTC)
                stmt = stmt.where(RouteModel.started_at <= dt_hasta)

            count_stmt = select(func.count()).select_from(stmt.subquery())
            total = self.session.execute(count_stmt).scalar() or 0

            stmt = (
                stmt.order_by(desc(RouteModel.started_at), desc(RouteModel.id))
                .offset(page * size)
                .limit(size)
            )
            models = self.session.execute(stmt).scalars().all()

            routes = [self._to_domain(m) for m in models]
            return routes, total
        except Exception as e:
            raise DatabaseUnavailableError(f"Fallo al listar rutas: {e}") from e
