"""Tests de integración para salud (/health) y contrato de endpoints expuestos en OpenAPI."""

from fastapi.testclient import TestClient


class TestApiContractIntegration:
    """Verifica el endpoint de salud y que OpenAPI exponga únicamente las rutas oficiales."""

    def test_metrics_endpoint_exposes_prometheus_metrics(self, client: TestClient) -> None:
        client.get("/health")

        response = client.get("/metrics")

        assert response.status_code == 200
        assert "http_requests_total" in response.text

    def test_health_check_returns_status(self, client: TestClient) -> None:
        for path in ("/health", "/api/v1/health"):
            response = client.get(path)
            assert response.status_code in (200, 503)
            data = response.json()
            assert "status" in data
            assert "database" in data
            assert "broker" in data

    def test_openapi_expone_unicamente_endpoints_oficiales_de_las_hu(
        self, client: TestClient
    ) -> None:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = response.json()["paths"]

        expected = {
            "/health": {"get"},
            "/route/start": {"post"},
            "/route": {"get", "post"},
            "/route/assignment/{asignacion_id}": {"get"},
            "/route/{route_id}": {"get"},
        }
        actual = {path: set(methods.keys()) for path, methods in paths.items()}
        assert actual == expected

    def test_endpoints_obsoletos_del_arquetipo_no_existen(self, client: TestClient) -> None:
        post_res = client.post(
            "/routes",
            json={"asignacion_id": "a1", "vehiculo_id": "v1", "conductor_id": "c1"},
        )
        get_res = client.get("/routes/route-not-found-999")

        assert post_res.status_code == 404
        assert get_res.status_code == 404
