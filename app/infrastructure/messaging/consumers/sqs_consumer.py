"""Consumidor de la cola SQS de Telemetría (incidentes graves vía SNS)."""

import json
from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as SqlAlchemyTimeoutError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import DatabaseUnavailableError
from app.core.logging import logger
from app.infrastructure.messaging.assignment_handler import handle_incident_message
from app.infrastructure.messaging.connection import get_sqs_client

RETRY_VISIBILITY_SECONDS = (2, 4, 8)


def unwrap_sns_envelope(body: str) -> str:
    """
    Devuelve el JSON de dominio.

    Si la suscripción SNS→SQS no usa "raw message delivery", SNS envuelve el evento
    en {"Type": "Notification", "Message": "<json>"}; aquí se extrae ese Message.
    """
    try:
        data = json.loads(body)
    except ValueError:
        return body
    if isinstance(data, dict) and data.get("Type") == "Notification" and "Message" in data:
        return str(data["Message"])
    return body


def domain_event_id(body: str) -> str:
    """Identificador seguro para logs: no copia datos personales del mensaje."""
    try:
        payload = json.loads(body)
        if isinstance(payload, dict):
            return str(UUID(str(payload.get("event_id") or payload.get("evento_id"))))
    except ValueError:
        pass
    return "desconocido"


class SqsAssignmentConsumer:
    """Lee la cola, procesa cada mensaje y lo borra solo si el commit fue exitoso."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        queue_url: str | None = None,
        client: Any | None = None,
        handler: Callable[[Callable[[], Session], str], None] | None = None,
        dlq_url: str | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.queue_url = queue_url or settings.sqs_queue_url
        self.dlq_url = settings.sqs_dlq_url if dlq_url is None else dlq_url
        self._client = client
        self.handler = handler or (lambda factory, body: handle_incident_message(factory, body))

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = get_sqs_client()
        return self._client

    def poll_once(self, wait_time_seconds: int | None = None) -> int:
        """
        Hace una lectura (long polling) y procesa los mensajes recibidos.

        Un inválido va directo a la DLQ. Un fallo transitorio de BD se reentrega
        tres veces con espera creciente; después se desvía a la DLQ.
        Retorna cuántos mensajes se procesaron y borraron.
        """
        response = self.client.receive_message(
            QueueUrl=self.queue_url,
            MaxNumberOfMessages=settings.sqs_max_messages,
            WaitTimeSeconds=(
                settings.sqs_wait_time_seconds if wait_time_seconds is None else wait_time_seconds
            ),
            MessageAttributeNames=["All"],
            MessageSystemAttributeNames=["ApproximateReceiveCount"],
        )
        processed = 0
        for message in response.get("Messages", []):
            message_id = message.get("MessageId", "?")
            body = unwrap_sns_envelope(message["Body"])
            try:
                self.handler(self.session_factory, body)
            except ValidationError as error:
                fields = [
                    ".".join(map(str, item["loc"])) or item["type"]
                    for item in error.errors(include_input=False)
                ]
                logger.error(
                    "Mensaje SQS inválido; evento_id=%s campos=%s message_id=%s",
                    domain_event_id(body),
                    ",".join(fields),
                    message_id,
                )
                self._move_to_dlq(message)
                continue
            except (
                DatabaseUnavailableError,
                OperationalError,
                InterfaceError,
                DisconnectionError,
                SqlAlchemyTimeoutError,
            ):
                logger.error(
                    "Base de datos no disponible; evento_id=%s message_id=%s",
                    domain_event_id(body),
                    message_id,
                )
                self._retry_database_failure(message)
                continue
            except Exception as error:
                logger.error(
                    "Fallo inesperado procesando SQS %s (%s); se conserva el mensaje",
                    message_id,
                    type(error).__name__,
                )
                continue
            self.client.delete_message(
                QueueUrl=self.queue_url, ReceiptHandle=message["ReceiptHandle"]
            )
            processed += 1
        return processed

    def _retry_database_failure(self, message: dict[str, Any]) -> None:
        attempt = max(1, int(message.get("Attributes", {}).get("ApproximateReceiveCount", 1)))
        if attempt > len(RETRY_VISIBILITY_SECONDS):
            self._move_to_dlq(message)
            return
        self.client.change_message_visibility(
            QueueUrl=self.queue_url,
            ReceiptHandle=message["ReceiptHandle"],
            VisibilityTimeout=RETRY_VISIBILITY_SECONDS[attempt - 1],
        )

    def _move_to_dlq(self, message: dict[str, Any]) -> None:
        if not self.dlq_url:
            logger.error("SQS_DLQ_URL no está configurada; se conserva el mensaje de origen")
            return
        # SQS no mueve un mensaje individual atómicamente: primero copiar, después borrar.
        self.client.send_message(
            QueueUrl=self.dlq_url,
            MessageBody=message["Body"],
            MessageAttributes=message.get("MessageAttributes", {}),
        )
        self.client.delete_message(QueueUrl=self.queue_url, ReceiptHandle=message["ReceiptHandle"])
