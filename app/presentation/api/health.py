"""Endpoint de salud y diagnóstico de dependencias para probes de balanceadores y orquestadores."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.infrastructure.db.session import get_db
from app.infrastructure.messaging.connection import check_messaging

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    summary="Diagnóstico de salud del servicio y dependencias (HU-06)",
    response_description="Estado de operatividad del microservicio, BD y broker",
)
def health_check(response: Response, db: Session = Depends(get_db)) -> dict[str, str]:
    """
    Endpoint público (sin autenticación JWT) para probes de AWS ALB y Docker.

    - Sondeo activo a Base de Datos (SELECT 1 con timeout de 1.0 s).
    - Sondeo a AWS SNS/SQS (tópico y cola accesibles; resultado en caché 30 s).
    - Retorna 200 OK si ambos están UP; 503 Service Unavailable (`SERVICIO_DEGRADADO`) si fallan.
    - Fuera de producción, la mensajería sin configurar se reporta DISABLED sin fallar.
    """
    db_status = "DOWN"
    try:
        db.execute(text("SELECT 1"))
        db_status = "UP"
    except Exception:
        db_status = "DOWN"

    broker_status = check_messaging()
    broker_ok = broker_status == "UP" or (
        broker_status == "DISABLED" and settings.environment != "production"
    )

    is_healthy = (db_status == "UP") and broker_ok
    payload: dict[str, str] = {
        "status": "UP" if is_healthy else "DOWN",
        "database": db_status,
        "broker": broker_status,
        "timestamp": datetime.now(UTC).isoformat(),
    }

    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        payload["codigo"] = "SERVICIO_DEGRADADO"

    return payload
