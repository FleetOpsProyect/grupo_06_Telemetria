"""Punto de entrada principal de la aplicación FastAPI."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from app.core.config import settings
from app.core.logging import logger
from app.infrastructure.db.session import Base, SessionLocal, engine
from app.infrastructure.messaging.workers import MessagingWorkers
from app.presentation.api.health import router as health_router
from app.presentation.api.v1.router import api_v1_router
from app.presentation.api.v1.routes_interrupt_demo import router as interruption_demo_router
from app.presentation.exception_handlers import register_exception_handlers
from app.presentation.middleware import CorrelationIdMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Gestiona el ciclo de vida de la aplicación (inicio y apagado)."""

    workers: MessagingWorkers | None = None
    try:
        logger.info(f"Iniciando {settings.app_name} en entorno [{settings.environment}]...")
        # Crear tablas en desarrollo o pruebas si no existen
        try:
            Base.metadata.create_all(bind=engine)
            logger.info("Verificación de esquema de base de datos completada.")
        except Exception as e:
            logger.warning(f"No fue posible auto-crear tablas de BD al inicio: {e}")

        # Workers de SNS (outbox) y SQS (consumidor) solo si hay tópico y cola configurados
        
        if settings.messaging_workers_enabled and settings.messaging_configured:
            workers = MessagingWorkers(SessionLocal)
            workers.start()
        else:
            logger.info("Mensajería SNS/SQS sin configurar: workers no iniciados.")

        yield
    finally:
        if workers:
            workers.stop()

        logger.info(f"Apagando {settings.app_name}...")


def create_app() -> FastAPI:
    """Fábrica para crear y configurar la instancia de FastAPI."""
    app = FastAPI(
        title="FleetOps — Telemetría y Rutas",
        description=(
            "Microservicio para la gestión de ciclo de vida de recorridos, odómetros de flota, "
            "simulación geoespacial (Haversine) y sincronización con Combustible y Asignaciones."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # Configurar CORS permisivo para desarrollo y API Gateway
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Middleware de trazabilidad con Correlation ID
    app.add_middleware(CorrelationIdMiddleware)

    # Registrar manejadores globales de excepciones estandarizadas
    register_exception_handlers(app)

    # Endpoints oficiales en OpenAPI/Swagger (/health y /route/* según DAS v3 §10.2)
    app.include_router(health_router)
    app.include_router(api_v1_router)
    if settings.environment.lower() == "development" and settings.hu04_demo_enabled:
        app.include_router(interruption_demo_router, prefix=settings.api_v1_prefix)

    Instrumentator().instrument(app).expose(
        app,
        endpoint="/metrics",
        include_in_schema=False,
    )

    # Alias de compatibilidad bajo /api/v1 (oculto en Swagger para evitar duplicados visuales)
    app.include_router(health_router, prefix=settings.api_v1_prefix, include_in_schema=False)
    app.include_router(api_v1_router, prefix=settings.api_v1_prefix, include_in_schema=False)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=settings.debug)
