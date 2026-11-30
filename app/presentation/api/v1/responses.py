"""Constructores compartidos de respuestas OpenAPI para endpoints de rutas."""

from typing import Any

from app.application.dtos.common import ErrorResponse


def route_responses(
    success_status: int,
    success_model: Any,
    success_description: str,
    errors: dict[int, str],
) -> dict[int | str, dict[str, Any]]:
    """Genera el diccionario `responses` de FastAPI evitando repetir ErrorResponse."""
    result: dict[int | str, dict[str, Any]] = {
        success_status: {"model": success_model, "description": success_description},
    }
    for status_code, description in errors.items():
        result[status_code] = {"model": ErrorResponse, "description": description}
    return result
