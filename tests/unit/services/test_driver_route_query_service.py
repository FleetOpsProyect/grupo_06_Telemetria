"""Tests unitarios del caso de uso HU-02: consulta de ruta propia del conductor."""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from app.application.services.route_service import RouteService
from app.core.exceptions import (
    DatabaseUnavailableError,
    EntityNotFoundError,
    ForbiddenError,
    ValidationError,
)
from app.domain.models.route import Coordinate, Route, RouteStatus

ASIGNACION_ID = "f47ac10b-58cc-4372-a567-0e02b2c3d479"
CONDUCTOR_ID = "cond-101"


def _make_route(
    *,
    estado: RouteStatus = RouteStatus.EN_CURSO,
    conductor_id: str = CONDUCTOR_ID,
) -> Route:
    inicio = datetime(2026, 10, 29, 8, 0, tzinfo=UTC)
    if estado == RouteStatus.EN_CURSO:
        return Route(
            id="ruta-001",
            asignacion_id=ASIGNACION_ID,
            vehiculo_id="veh-501",
            conductor_id=conductor_id,
            estado=RouteStatus.EN_CURSO,
            hora_inicio=inicio,
            origen=Coordinate(latitud=3.4516, longitud=-76.5320),
        )
    return Route(
        id="ruta-001",
        asignacion_id=ASIGNACION_ID,
        vehiculo_id="veh-501",
        conductor_id=conductor_id,
        estado=estado,
        hora_inicio=inicio,
        hora_fin=datetime(2026, 10, 29, 10, 30, tzinfo=UTC),
        origen=Coordinate(latitud=3.4516, longitud=-76.5320),
        destino=Coordinate(latitud=3.4372, longitud=-76.5225),
        distancia_recorrida_km=18.45,
    )


class TestDriverRouteQueryHU02:
    """Suite unitaria para HU-02 sobre RouteService."""

    def test_consulta_ruta_en_curso_propia_retorna_dto_completo(self) -> None:
        repo = MagicMock()
        repo.get_by_asignacion_id.return_value = _make_route(estado=RouteStatus.EN_CURSO)
        service = RouteService(route_repo=repo)

        result = service.get_driver_route_by_assignment(ASIGNACION_ID, CONDUCTOR_ID)

        assert result.id == "ruta-001"
        assert result.asignacion_id == ASIGNACION_ID
        assert result.vehiculo_id == "veh-501"
        assert result.conductor_id == CONDUCTOR_ID
        assert result.estado == "EN_CURSO"
        assert result.hora_fin is None
        assert result.distancia_recorrida_km is None
        assert result.origen.latitud == 3.4516
        assert result.origen.longitud == -76.5320
        assert result.destino is None
        # Operación estrictamente de solo lectura
        repo.save.assert_not_called()
        repo.add.assert_not_called()
        repo.finish.assert_not_called()

    @pytest.mark.parametrize("estado", [RouteStatus.FINALIZADA, RouteStatus.INTERRUMPIDA])
    def test_consulta_ruta_historica_propia_incluye_cierre_y_destino(
        self, estado: RouteStatus
    ) -> None:
        repo = MagicMock()
        repo.get_by_asignacion_id.return_value = _make_route(estado=estado)
        service = RouteService(route_repo=repo)

        result = service.get_driver_route_by_assignment(ASIGNACION_ID, CONDUCTOR_ID)

        assert result.estado == estado.value
        assert result.hora_fin is not None
        assert result.distancia_recorrida_km == 18.45
        assert result.destino is not None
        assert (result.destino.latitud, result.destino.longitud) == (3.4372, -76.5225)

    def test_anti_idor_ruta_de_otro_conductor_lanza_403_acceso_denegado(self) -> None:
        repo = MagicMock()
        repo.get_by_asignacion_id.return_value = _make_route(conductor_id="cond-otro")
        service = RouteService(route_repo=repo)

        with pytest.raises(ForbiddenError) as exc:
            service.get_driver_route_by_assignment(ASIGNACION_ID, CONDUCTOR_ID)

        assert exc.value.code == "ACCESO_DENEGADO"
        assert exc.value.message == "No tiene permisos para consultar rutas de otro conductor"

    def test_asignacion_sin_ruta_lanza_404_ruta_no_encontrada(self) -> None:
        repo = MagicMock()
        repo.get_by_asignacion_id.return_value = None
        service = RouteService(route_repo=repo)

        with pytest.raises(EntityNotFoundError) as exc:
            service.get_driver_route_by_assignment(ASIGNACION_ID, CONDUCTOR_ID)

        assert exc.value.code == "RUTA_NO_ENCONTRADA"
        assert exc.value.message == f"No existe una ruta asociada a la asignación {ASIGNACION_ID}"

    @pytest.mark.parametrize(
        "asignacion_invalida",
        ["", "   ", "asig@invalida!", "asig con espacios", "-inicia-con-guion", "a" * 65],
    )
    def test_asignacion_id_invalido_lanza_400_sin_consultar_bd(
        self, asignacion_invalida: str
    ) -> None:
        repo = MagicMock()
        service = RouteService(route_repo=repo)

        with pytest.raises(ValidationError) as exc:
            service.get_driver_route_by_assignment(asignacion_invalida, CONDUCTOR_ID)

        assert exc.value.code == "DATOS_INVALIDOS"
        repo.get_by_asignacion_id.assert_not_called()

    def test_bd_caida_en_consulta_por_asignacion_propaga_503_y_loggea_error(self) -> None:
        repo = MagicMock()
        repo.get_by_asignacion_id.side_effect = DatabaseUnavailableError("BD caída")
        service = RouteService(route_repo=repo)

        with (
            patch("app.application.services.route_service.logger") as log,
            pytest.raises(DatabaseUnavailableError) as exc,
        ):
            service.get_driver_route_by_assignment(ASIGNACION_ID, CONDUCTOR_ID)

        assert exc.value.code == "SERVICIO_NO_DISPONIBLE"
        log.error.assert_called_once()

    def test_list_routes_reenvia_filtro_conductor_id_al_repositorio(self) -> None:
        repo = MagicMock()
        repo.list_routes.return_value = ([_make_route()], 1)
        service = RouteService(route_repo=repo)

        result = service.list_routes(conductor_id=CONDUCTOR_ID, estado=RouteStatus.EN_CURSO)

        assert result.total == 1
        assert len(result.contenido) == 1
        repo.list_routes.assert_called_once_with(
            asignacion_id=None,
            vehiculo_id=None,
            conductor_id=CONDUCTOR_ID,
            estado=RouteStatus.EN_CURSO,
            fecha_desde=None,
            fecha_hasta=None,
            page=0,
            size=20,
        )

    def test_list_routes_bd_caida_propaga_503_y_loggea_error(self) -> None:
        repo = MagicMock()
        repo.list_routes.side_effect = DatabaseUnavailableError("timeout")
        service = RouteService(route_repo=repo)

        with (
            patch("app.application.services.route_service.logger") as log,
            pytest.raises(DatabaseUnavailableError),
        ):
            service.list_routes(conductor_id=CONDUCTOR_ID)

        log.error.assert_called_once()
