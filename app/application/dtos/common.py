"""DTOs transversales para paginación y respuestas de error estandarizadas."""

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ErrorDetail(BaseModel):
    """Detalle de fallo en un campo de entrada."""

    campo: str
    detalle: str


class ErrorResponse(BaseModel):
    """Esquema estándar para todas las respuestas de error JSON de la API."""

    codigo: str
    mensaje: str
    errores: list[ErrorDetail] = Field(default_factory=list)


class PaginatedResponse(BaseModel, Generic[T]):
    """Envoltura estándar para respuestas paginadas de la API."""

    contenido: list[T]
    page: int
    size: int
    total: int
