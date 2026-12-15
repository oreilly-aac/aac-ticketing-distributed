"""Configuration from the environment. DB_URL is the one uniform database variable every service
in Sysops Squad D publishes (postgresql://host:5432/db); credentials arrive separately."""

import os

SERVICE_NAME = os.environ.get("OTEL_SERVICE_NAME", "ticket-creation-service")
DB_URL = os.environ.get("DB_URL", "postgresql://localhost:5432/customer")
DB_USER = os.environ.get("DB_USER", "customer")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "customer")
DB_CONNECT_TIMEOUT = int(os.environ.get("DB_CONNECT_TIMEOUT", "5"))
HTTP_PORT = int(os.environ.get("PORT", "8080"))


def conninfo() -> str:
    """Build a psycopg conninfo URL from DB_URL plus the credentials."""
    scheme, rest = DB_URL.split("://", 1)
    return f"{scheme}://{DB_USER}:{DB_PASSWORD}@{rest}?connect_timeout={DB_CONNECT_TIMEOUT}"

RABBITMQ_HOST = os.environ.get("RABBITMQ_HOST", "localhost")
RABBITMQ_PORT = int(os.environ.get("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.environ.get("RABBITMQ_USER", "sysops")
RABBITMQ_PASSWORD = os.environ.get("RABBITMQ_PASSWORD", "sysops")
