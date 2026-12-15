"""The Customer domain's side of the Ticket Assignment Saga: publishing ticket.created.

One persistent, lock-guarded pika connection named after the service, re-opened on failure. The
exchange, the queue and the binding are declared idempotently here as well as by the Java
consumer, so a ticket created before assignment-service has ever started is still queued.
Because the pika channel is instrumented (see observability.py), a publish made inside the
request span carries that span's traceparent in the message headers."""

import json
import logging
import threading
import time

import pika
import pika.exceptions

from . import config

log = logging.getLogger(__name__)

EXCHANGE = "sysops.tickets"
TICKET_CREATED = "ticket.created"
EXPERT_ASSIGNED = "expert.assigned"
HEARTBEAT_SECONDS = 60
KEEPALIVE_SECONDS = 15


class Publisher:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._conn: pika.BlockingConnection | None = None
        self._channel = None
        self._keepalive = threading.Thread(target=self._keepalive_loop, name="broker-keepalive", daemon=True)

    def start(self) -> None:
        self._keepalive.start()

    def _connect(self) -> None:
        params = pika.ConnectionParameters(
            host=config.RABBITMQ_HOST,
            port=config.RABBITMQ_PORT,
            credentials=pika.PlainCredentials(config.RABBITMQ_USER, config.RABBITMQ_PASSWORD),
            heartbeat=HEARTBEAT_SECONDS,
            blocked_connection_timeout=30,
            connection_attempts=3,
            retry_delay=1,
            client_properties={"connection_name": config.SERVICE_NAME},
        )
        conn = pika.BlockingConnection(params)
        channel = conn.channel()
        channel.exchange_declare(exchange=EXCHANGE, exchange_type="topic", durable=True)
        channel.queue_declare(queue=TICKET_CREATED, durable=True)
        channel.queue_bind(queue=TICKET_CREATED, exchange=EXCHANGE, routing_key=TICKET_CREATED)
        self._conn, self._channel = conn, channel
        log.info("Connected to the broker at %s:%s as %s", config.RABBITMQ_HOST, config.RABBITMQ_PORT, config.SERVICE_NAME)

    def _close(self) -> None:
        try:
            if self._conn is not None and self._conn.is_open:
                self._conn.close()
        except Exception:  # noqa: BLE001
            pass
        self._conn, self._channel = None, None

    def _keepalive_loop(self) -> None:
        """A BlockingConnection only services heartbeats while it is doing I/O; nudge it."""
        while True:
            time.sleep(KEEPALIVE_SECONDS)
            with self._lock:
                if self._conn is not None:
                    try:
                        self._conn.process_data_events(0)
                    except Exception as exc:  # noqa: BLE001
                        log.warning("Broker connection dropped (%s); it will be re-opened on the next publish", exc)
                        self._close()

    def publish(self, routing_key: str, payload: dict, message_id: str) -> None:
        body = json.dumps(payload).encode("utf-8")
        properties = pika.BasicProperties(
            content_type="application/json",
            content_encoding="utf-8",
            delivery_mode=2,
            message_id=message_id,
            type=routing_key,
        )
        with self._lock:
            last_error: Exception | None = None
            for attempt in (1, 2):
                try:
                    if self._channel is None:
                        self._connect()
                    self._channel.basic_publish(exchange=EXCHANGE, routing_key=routing_key, body=body,
                                                properties=properties)
                    return
                except (pika.exceptions.AMQPError, OSError) as exc:
                    last_error = exc
                    log.warning("Publish attempt %d failed: %s", attempt, exc)
                    self._close()
            raise RuntimeError(f"could not publish {routing_key}: {last_error}")

    def is_connected(self) -> bool:
        return self._conn is not None and self._conn.is_open


def ticket_created_payload(ticket: dict, customer: dict) -> dict:
    """The ticket.created message. Field names match the Java TicketCreatedMessage record."""
    return {
        "ticketKey": ticket["ticket_key"],
        "customerId": ticket["customer_id"],
        "customerName": customer["name"],
        "customerEmail": customer["email"],
        "description": ticket["description"],
        "location": ticket["location"],
        "createdAt": ticket["created_at"],
    }
