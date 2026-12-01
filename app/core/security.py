"""Mecanismo de seguridad, validación JWT (HS256 local y RS256 Cognito) e identidad."""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import jwt
from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.core.exceptions import ForbiddenError, UnauthorizedError

DRIVER_ROLE = "CONDUCTOR"
_DRIVER_ROLES = {DRIVER_ROLE, "DRIVER"}
_COGNITO_ISS_RE = re.compile(r"^https://cognito-idp\.[a-z0-9-]+\.amazonaws\.com/[A-Za-z0-9_-]+$")
_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    """Identidad autenticada extraída del token JWT."""

    user_id: str
    role: str
    conductor_id: str | None = None


@lru_cache(maxsize=8)
def _jwk_client(issuer: str) -> jwt.PyJWKClient:
    """Cachea el cliente JWKS de Cognito por emisor."""
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json")


def _decode_cognito_rs256(token: str) -> dict[str, Any]:
    """Valida la firma RS256 y expiración de un IdToken/AccessToken emitido por AWS Cognito."""
    unverified = jwt.decode(token, options={"verify_signature": False})
    issuer = unverified.get("iss") if isinstance(unverified, dict) else None
    if not isinstance(issuer, str) or not _COGNITO_ISS_RE.match(issuer):
        raise UnauthorizedError("Emisor Cognito no válido en token RS256")
    signing_key = _jwk_client(issuer).get_signing_key_from_jwt(token)
    payload = jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        issuer=issuer,
        options={"verify_aud": False},
    )
    if not isinstance(payload, dict):
        raise UnauthorizedError("El payload del token JWT es inválido")
    return payload


def _decode_jwt_token(token: str) -> dict[str, Any]:
    """Decodifica y valida firma/expiración de un JWT (RS256 de Cognito o HS256 local)."""
    clean = token.strip()
    if not clean:
        raise UnauthorizedError("Token JWT vacío o ausente")
    try:
        alg = jwt.get_unverified_header(clean).get("alg")
        if alg == "RS256":
            return _decode_cognito_rs256(clean)
        payload = jwt.decode(
            clean,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except UnauthorizedError:
        raise
    except jwt.PyJWTError as exc:
        raise UnauthorizedError(f"Token JWT inválido o expirado: {exc}") from exc

    if not isinstance(payload, dict):
        raise UnauthorizedError("El payload del token JWT es inválido")
    return payload


def _extract_role(payload: dict[str, Any]) -> str:
    """Extrae y normaliza el rol desde claims locales o de Cognito (`cognito:groups`)."""
    raw_role = payload.get("role") or payload.get("rol") or payload.get("custom:role")
    if not raw_role:
        groups = payload.get("cognito:groups")
        if isinstance(groups, list) and groups:
            raw_role = groups[0]
    normalized = str(raw_role or "").strip().upper()
    return DRIVER_ROLE if normalized in _DRIVER_ROLES else normalized


def _extract_driver_id(payload: dict[str, Any]) -> str:
    """Extrae el identificador del conductor desde claims locales o de Cognito."""
    raw_id = (
        payload.get("conductor_id")
        or payload.get("custom:driver_id")
        or payload.get("custom:conductor_id")
        or payload.get("cognito:username")
        or payload.get("sub")
    )
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise UnauthorizedError("El token JWT no contiene identificador de conductor válido")
    return raw_id.strip()


def resolve_driver_filter(auth: dict[str, Any]) -> str | None:
    """
    Si el usuario autenticado tiene rol CONDUCTOR/DRIVER, retorna su `conductor_id` desde el token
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
    Dependencia estricta de autorización para HU-01/02/03: exige JWT válido con rol
    CONDUCTOR/DRIVER y extrae `conductor_id` directamente del token (nunca del cliente).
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
