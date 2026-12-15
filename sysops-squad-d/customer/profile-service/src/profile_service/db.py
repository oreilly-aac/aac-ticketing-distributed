"""customer-db access: a small connection pool and the Customer domain schema.

Every Customer service creates the schema idempotently on boot. The three services can boot at
the same time against a fresh database, so the DDL runs under a Postgres advisory lock: CREATE
TABLE IF NOT EXISTS alone is not safe under concurrent creation."""

import logging
import time

import psycopg
from opentelemetry.instrumentation.utils import suppress_instrumentation
from psycopg_pool import ConnectionPool

from . import config

log = logging.getLogger(__name__)

SCHEMA_LOCK_ID = 7401  # arbitrary, shared by the three Customer services

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id          VARCHAR(32)  PRIMARY KEY,
    name        VARCHAR(120) NOT NULL,
    city        VARCHAR(80)  NOT NULL,
    state       VARCHAR(40)  NOT NULL,
    email       VARCHAR(200) NOT NULL,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS tickets (
    ticket_key   VARCHAR(32)  PRIMARY KEY,
    customer_id  VARCHAR(32)  NOT NULL,
    description  TEXT         NOT NULL,
    location     VARCHAR(120) NOT NULL,
    status       VARCHAR(20)  NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS tickets_customer_id_idx ON tickets (customer_id);
"""

_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(config.conninfo(), min_size=1, max_size=8, open=False, timeout=10)
        _pool.open(wait=False)
    return _pool


def ensure_schema(attempts: int = 30, delay: float = 2.0) -> None:
    """Create the Customer domain tables if absent, retrying while the database comes up."""
    for attempt in range(1, attempts + 1):
        try:
            with suppress_instrumentation(), psycopg.connect(config.conninfo()) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_lock(%s)", (SCHEMA_LOCK_ID,))
                    cur.execute(SCHEMA)
                    cur.execute("SELECT pg_advisory_unlock(%s)", (SCHEMA_LOCK_ID,))
                conn.commit()
            log.info("customer-db schema is present")
            return
        except psycopg.OperationalError as exc:
            log.warning("customer-db not reachable yet (attempt %d/%d): %s", attempt, attempts, exc)
            time.sleep(delay)
    raise RuntimeError("customer-db never became reachable")


def ping() -> bool:
    """Readiness check: one round trip on a pooled connection."""
    try:
        # Probe traffic: no span for this query, or the readiness probes would flood Tempo.
        with suppress_instrumentation(), pool().connection(timeout=3) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception as exc:  # noqa: BLE001 - readiness must never raise
        log.warning("customer-db readiness check failed: %s", exc)
        return False
