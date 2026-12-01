"""Configuración de logging estructurado con identificador de correlación."""

import logging
import sys
from contextvars import ContextVar

# ContextVar para propagar el correlation_id y el Authorization entrante en la petición
correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="system")
auth_header_ctx: ContextVar[str | None] = ContextVar("auth_header", default=None)


class CorrelationFilter(logging.Filter):
    """Filtro de logging para inyectar correlation_id en cada registro."""

    def filter(self, record: logging.LogRecord) -> bool:
        setattr(record, "correlation_id", correlation_id_ctx.get())  # noqa: B010
        return True


def setup_logging(debug: bool = False) -> logging.Logger:
    """Configura el logger raíz con formato consistente y trazabilidad."""
    log_level = logging.DEBUG if debug else logging.INFO

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] [corr=%(correlation_id)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    handler.addFilter(CorrelationFilter())

    configured_logger = logging.getLogger("fleetops.telemetria")
    configured_logger.setLevel(log_level)
    configured_logger.handlers.clear()
    configured_logger.addHandler(handler)
    configured_logger.propagate = False

    return configured_logger


logger = setup_logging()
