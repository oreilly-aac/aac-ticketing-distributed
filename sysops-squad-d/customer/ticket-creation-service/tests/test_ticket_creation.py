"""Offline unit tests for ticket-creation-service: no database, no broker."""

import os
import sys

os.environ.setdefault("OTEL_SERVICE_NAME", "ticket-creation-service-test")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from datetime import datetime, timezone  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from ticket_creation_service import broker, db, main  # noqa: E402

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
CUSTOMER_ROW = ("c1", "Jo Customer", "Austin", "TX", "jo@example.com")


class FakeConn:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        return self

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None

    def fetchall(self):
        rows, self.rows = self.rows, []
        return rows


class FakePool:
    def __init__(self, rows):
        self.conn = FakeConn(rows)

    def connection(self, timeout=None):
        return self.conn


class FakePublisher:
    def __init__(self):
        self.published = []

    def publish(self, routing_key, payload, message_id):
        self.published.append((routing_key, payload, message_id))

    def is_connected(self):
        return True


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(db, "ensure_schema", lambda: None)
    monkeypatch.setattr(db, "ping", lambda: True)
    monkeypatch.setattr(main.publisher, "start", lambda: None)
    with TestClient(main.app) as c:
        yield c


def test_ticket_key_is_short_uuid():
    key = main.new_ticket_key()
    assert len(key) == 8
    int(key, 16)


def test_location_defaults_to_customer_city_state():
    assert main.default_location({"city": "Austin", "state": "TX"}) == "Austin, TX"


def test_ticket_created_payload_matches_java_record_fields():
    ticket = {"ticket_key": "k1", "customer_id": "c1", "description": "d", "location": "Austin, TX",
              "status": "CREATED", "created_at": "2026-01-01T00:00:00+00:00"}
    payload = broker.ticket_created_payload(ticket, {"name": "Jo", "email": "jo@example.com"})
    assert set(payload) == {"ticketKey", "customerId", "customerName", "customerEmail", "description",
                            "location", "createdAt"}
    assert payload["ticketKey"] == "k1"


def test_create_ticket_stores_then_publishes(client, monkeypatch):
    fake = FakePublisher()
    monkeypatch.setattr(main, "publisher", fake)
    pool = FakePool([CUSTOMER_ROW, ("k1", "c1", "Printer on fire", "Austin, TX", "CREATED", NOW)])
    monkeypatch.setattr(db, "pool", lambda: pool)

    r = client.post("/tickets", json={"customer_id": "c1", "description": "Printer on fire"})

    assert r.status_code == 201
    body = r.json()
    assert body["ticket_key"] == "k1"
    assert body["location"] == "Austin, TX"
    assert body["status"] == "CREATED"
    insert_sql, insert_params = pool.conn.calls[1]
    assert insert_sql.startswith("INSERT INTO tickets")
    assert insert_params[3] == "Austin, TX"
    assert len(fake.published) == 1
    routing_key, payload, message_id = fake.published[0]
    assert routing_key == "ticket.created"
    assert payload["customerEmail"] == "jo@example.com"
    assert len(message_id) == 8  # the minted key; the fake row returns "k1" in its place


def test_create_ticket_for_unknown_customer_is_404(client, monkeypatch):
    fake = FakePublisher()
    monkeypatch.setattr(main, "publisher", fake)
    monkeypatch.setattr(db, "pool", lambda: FakePool([]))
    r = client.post("/tickets", json={"customer_id": "zz", "description": "x"})
    assert r.status_code == 404
    assert fake.published == []


def test_list_tickets(client, monkeypatch):
    monkeypatch.setattr(db, "pool", lambda: FakePool([("k1", "c1", "d", "Austin, TX", "CREATED", NOW)]))
    r = client.get("/tickets")
    assert r.status_code == 200
    assert r.json()[0]["ticket_key"] == "k1"
