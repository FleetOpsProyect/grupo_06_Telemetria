"""Mecanismo de seguridad, validación JWT y extracción de identidad del usuario."""

from dataclasses import dataclass
from typing import Any

import jwt
from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.core.exceptions import ForbiddenError, UnauthorizedError

DRIVER_ROLE = "CONDUCTOR"
_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    """Identidad autenticada extraída del token JWT."""

    user_id: str
    role: str
    conductor_id: str | None = None


def _decode_jwt_token(token: str) -> dict[str, Any]:
    """Decodifica y valida firma/expiración de un JWT usando la clave configurada."""
    if not token.strip():
        raise UnauthorizedError("Token JWT vacío o ausente")
    try:
        payload = jwt.decode(
            token.strip(),
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise UnauthorizedError(f"Token JWT inválido o expirado: {exc}") from exc

    if not isinstance(payload, dict):
        raise UnauthorizedError("El payload del token JWT es inválido")
    return payload


def _extract_role(payload: dict[str, Any]) -> str:
    """Extrae y normaliza el rol desde los claims estándar (`role` o `rol`)."""
    raw_role = payload.get("role") or payload.get("rol") or ""
    return str(raw_role).strip().upper()


def _extract_driver_id(payload: dict[str, Any]) -> str:
    """Extrae el identificador del conductor desde `conductor_id` o `sub` del token."""
    raw_id = payload.get("conductor_id") or payload.get("sub")
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise UnauthorizedError("El token JWT no contiene identificador de conductor válido")
    return raw_id.strip()


def resolve_driver_filter(auth: dict[str, Any]) -> str | None:
    """
    Si el usuario autenticado tiene rol CONDUCTOR, retorna su `conductor_id` desde el token
    para restringir consultas (HU-02 criterio 4). Para otros roles retorna None (HU-05).
    """
    if _extract_role(auth) == DRIVER_ROLE:
        return _extract_driver_id(auth)
    return None


def verify_authorization(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> dict[str, Any]:
    """
    Verifica credenciales Bearer JWT o identidad delegada por el API Gateway (`X-User-Id`).

    Si se envía un token Bearer, siempre se valida estrictamente su firma y vigencia.
    """
    if credentials is not None:
        return _decode_jwt_token(credentials.credentials)

    if x_user_id:
        return {"sub": x_user_id, "role": "OPERATOR"}

    if settings.environment == "development" or settings.debug:
        return {"sub": "dev-user-001", "role": "ADMIN"}

    raise UnauthorizedError("Cabecera Authorization obligatoria")


def require_driver_authorization(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedUser:
    """
    Dependencia estricta de autorización para HU-02: exige JWT válido con rol CONDUCTOR
    y extrae `conductor_id` directamente del token (nunca del cliente).
    """
    if credentials is None:
        raise UnauthorizedError("Se requiere un token JWT válido para acceder a esta ruta")

    payload = _decode_jwt_token(credentials.credentials)
    role = _extract_role(payload)
    if role != DRIVER_ROLE:
        raise ForbiddenError("Se requiere rol CONDUCTOR para consultar esta ruta")

    driver_id = _extract_driver_id(payload)
    raw_sub = payload.get("sub")
    user_id = raw_sub.strip() if isinstance(raw_sub, str) and raw_sub.strip() else driver_id
    return AuthenticatedUser(user_id=user_id, role=role, conductor_id=driver_id)
