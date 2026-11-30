"""Tests unitarios del módulo de seguridad y autorización JWT (HU-02)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from fastapi.security import HTTPAuthorizationCredentials

from app.core.config import settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import (
    AuthenticatedUser,
    require_driver_authorization,
    resolve_driver_filter,
    verify_authorization,
)


def _make_token(
    payload: dict[str, Any],
    *,
    secret: str | None = None,
    algorithm: str | None = None,
) -> str:
    return jwt.encode(
        payload,
        secret or settings.jwt_secret_key,
        algorithm=algorithm or settings.jwt_algorithm,
    )


def _creds(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


class TestRequireDriverAuthorization:
    """Pruebas unitarias para el guard estricto de rol CONDUCTOR (HU-02 criterio 1)."""

    def test_token_valido_conductor_extrae_identidad_desde_sub(self) -> None:
        token = _make_token({"sub": "cond-101", "role": "CONDUCTOR"})

        user = require_driver_authorization(credentials=_creds(token))

        assert user == AuthenticatedUser(
            user_id="cond-101", role="CONDUCTOR", conductor_id="cond-101"
        )

    def test_token_valido_prioriza_claim_conductor_id_y_acepta_rol_en_espanol(self) -> None:
        token = _make_token({"sub": "usr-999", "conductor_id": "cond-777", "rol": "conductor"})

        user = require_driver_authorization(credentials=_creds(token))

        assert user.user_id == "usr-999"
        assert user.conductor_id == "cond-777"
        assert user.role == "CONDUCTOR"

    def test_sin_token_lanza_401_no_autenticado(self) -> None:
        with pytest.raises(UnauthorizedError) as exc:
            require_driver_authorization(credentials=None)

        assert exc.value.code == "NO_AUTENTICADO"

    def test_token_malformado_lanza_401_no_autenticado(self) -> None:
        with pytest.raises(UnauthorizedError) as exc:
            require_driver_authorization(credentials=_creds("not.a.valid.jwt"))

        assert exc.value.code == "NO_AUTENTICADO"

    def test_token_con_firma_invalida_lanza_401(self) -> None:
        token = _make_token(
            {"sub": "cond-101", "role": "CONDUCTOR"},
            secret="otra-clave-secreta-distinta-de-32-chars!!",
        )

        with pytest.raises(UnauthorizedError) as exc:
            require_driver_authorization(credentials=_creds(token))

        assert exc.value.code == "NO_AUTENTICADO"

    def test_token_expirado_lanza_401(self) -> None:
        expired = datetime.now(UTC) - timedelta(minutes=5)
        token = _make_token({"sub": "cond-101", "role": "CONDUCTOR", "exp": expired})

        with pytest.raises(UnauthorizedError) as exc:
            require_driver_authorization(credentials=_creds(token))

        assert exc.value.code == "NO_AUTENTICADO"

    def test_token_sin_sub_ni_conductor_id_lanza_401(self) -> None:
        token = _make_token({"role": "CONDUCTOR"})

        with pytest.raises(UnauthorizedError) as exc:
            require_driver_authorization(credentials=_creds(token))

        assert exc.value.code == "NO_AUTENTICADO"

    @pytest.mark.parametrize("role", ["ADMIN", "OPERATOR", "REPORTES", ""])
    def test_rol_distinto_a_conductor_lanza_403_acceso_denegado(self, role: str) -> None:
        token = _make_token({"sub": "usr-01", "role": role})

        with pytest.raises(ForbiddenError) as exc:
            require_driver_authorization(credentials=_creds(token))

        assert exc.value.code == "ACCESO_DENEGADO"


class TestVerifyAuthorizationAndDriverFilter:
    """Pruebas unitarias para verify_authorization y resolve_driver_filter."""

    def test_x_user_id_header_retorna_identidad_operador(self) -> None:
        payload = verify_authorization(credentials=None, x_user_id="svc-reportes")

        assert payload == {"sub": "svc-reportes", "role": "OPERATOR"}

    def test_bearer_valido_retorna_claims_decodificados(self) -> None:
        token = _make_token({"sub": "cond-55", "role": "CONDUCTOR"})

        payload = verify_authorization(credentials=_creds(token), x_user_id=None)

        assert payload["sub"] == "cond-55"
        assert payload["role"] == "CONDUCTOR"

    def test_bearer_invalido_lanza_401_no_autenticado(self) -> None:
        with pytest.raises(UnauthorizedError) as exc:
            verify_authorization(credentials=_creds("bad-token"), x_user_id=None)

        assert exc.value.code == "NO_AUTENTICADO"

    def test_sin_header_en_produccion_lanza_401(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "environment", "production")
        monkeypatch.setattr(settings, "debug", False)

        with pytest.raises(UnauthorizedError) as exc:
            verify_authorization(credentials=None, x_user_id=None)

        assert exc.value.code == "NO_AUTENTICADO"

    def test_resolve_driver_filter_restringe_solo_a_rol_conductor(self) -> None:
        assert resolve_driver_filter({"sub": "cond-1", "role": "CONDUCTOR"}) == "cond-1"
        assert (
            resolve_driver_filter({"sub": "u-1", "conductor_id": "cond-2", "rol": "conductor"})
            == "cond-2"
        )
        assert resolve_driver_filter({"sub": "admin-1", "role": "ADMIN"}) is None
        assert resolve_driver_filter({"sub": "svc-1", "role": "OPERATOR"}) is None
