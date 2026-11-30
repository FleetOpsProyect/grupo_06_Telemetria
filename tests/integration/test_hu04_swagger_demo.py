"""La demostración se puede invocar desde OpenAPI sin tocar AWS."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import create_app

DEMO_PATH = "/api/v1/demo/route-interruption"


def test_swagger_demo_closes_route_and_deduplicates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "hu04_demo_enabled", True)
    client = TestClient(create_app())

    assert DEMO_PATH in client.get("/openapi.json").json()["paths"]
    response = client.post(DEMO_PATH, json={"elapsed_minutes": 15, "include_plan": True})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["route"]["estado"] == "INTERRUMPIDA"
    assert result["route"]["distancia_recorrida_km"] == pytest.approx(11.12)
    assert result["outbox_count"] == 1
    assert result["outbound_event"]["event_type"] == "route_completed_event"
    assert result["outbound_event"]["data"]["route_id"] == result["route"]["id"]


def test_demo_is_never_registered_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "hu04_demo_enabled", True)
    client = TestClient(create_app())

    assert DEMO_PATH not in client.get("/openapi.json").json()["paths"]
    assert client.post(DEMO_PATH, json={}).status_code == 404
