"""Contrato de G5: solo entran incidentes graves con una asignación válida."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.application.dtos.incident_reported import SevereIncidentReportedEventDTO


@pytest.fixture
def envelope() -> dict[str, Any]:
    return {
        "event_id": "4edb78c6-dd82-45dc-b187-00a89abf519a",
        "event_type": "severe_incident_reported_event",
        "occurred_at": "2026-10-05T09:15:00-05:00",
        "source": "incident",
        "data": {"assignment_id": "asig-8472", "incident_id": "inc-1", "severity": "severe"},
    }


def test_event_ignores_unused_incident_fields(envelope: dict[str, Any]) -> None:
    event = SevereIncidentReportedEventDTO.model_validate_json(json.dumps(envelope))
    assert str(event.event_id) == envelope["event_id"]
    assert event.data.assignment_id == "asig-8472"
    assert "incident_id" not in event.data.model_dump()


@pytest.mark.parametrize("field", ["event_type", "event_id", "occurred_at", "source", "data"])
def test_requires_envelope_fields(envelope: dict[str, Any], field: str) -> None:
    del envelope[field]
    with pytest.raises(ValidationError) as exc:
        SevereIncidentReportedEventDTO.model_validate_json(json.dumps(envelope))
    assert exc.value.errors()[0]["loc"] == (field,)


@pytest.mark.parametrize("assignment_id", [None, 123, "", "   "])
def test_rejects_invalid_assignment_id(envelope: dict[str, Any], assignment_id: object) -> None:
    envelope["data"]["assignment_id"] = assignment_id
    with pytest.raises(ValidationError) as exc:
        SevereIncidentReportedEventDTO.model_validate_json(json.dumps(envelope))
    assert exc.value.errors()[0]["loc"] == ("data", "assignment_id")


def test_rejects_missing_assignment_id(envelope: dict[str, Any]) -> None:
    del envelope["data"]["assignment_id"]
    with pytest.raises(ValidationError) as exc:
        SevereIncidentReportedEventDTO.model_validate_json(json.dumps(envelope))
    assert exc.value.errors()[0]["loc"] == ("data", "assignment_id")


def test_rejects_inconsistent_severity(envelope: dict[str, Any]) -> None:
    envelope["data"]["severity"] = "minor"
    with pytest.raises(ValidationError) as exc:
        SevereIncidentReportedEventDTO.model_validate_json(json.dumps(envelope))
    assert exc.value.errors()[0]["loc"] == ("data", "severity")


def test_rejects_invalid_json() -> None:
    with pytest.raises(ValidationError) as exc:
        SevereIncidentReportedEventDTO.model_validate_json(b'{"event_id":')
    assert exc.value.errors()[0]["type"] == "json_invalid"
