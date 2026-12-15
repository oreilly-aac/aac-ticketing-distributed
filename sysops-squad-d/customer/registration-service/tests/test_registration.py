"""Offline unit tests for registration-service: no database, no broker."""

import os
import sys

os.environ.setdefault("OTEL_SERVICE_NAME", "registration-service-test")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from datetime import datetime, timezone  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from registration_service import config, db, main  # noqa: E402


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


class FakePool:
    def __init__(self, rows):
        self.conn = FakeConn(rows)

    def connection(self, timeout=None):
        return self.conn


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(db, "ensure_schema", lambda: None)
    monkeypatch.setattr(db, "ping", lambda: True)
    with TestClient(main.app) as c:
        yield c


def test_customer_id_is_short_uuid():
    cid = main.new_customer_id()
    assert len(cid) == 8
    int(cid, 16)


def test_conninfo_carries_credentials_and_db_url(monkeypatch):
    monkeypatch.setattr(config, "DB_URL", "postgresql://customer-db:5432/customer")
    monkeypatch.setattr(config, "DB_USER", "customer")
    monkeypatch.setattr(config, "DB_PASSWORD", "secret")
    assert config.conninfo().startswith("postgresql://customer:secret@customer-db:5432/customer")


def test_register_returns_created_customer(client, monkeypatch):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(db, "pool", lambda: FakePool([("abcd1234", "Jo", "Austin", "TX", "jo@example.com", now, now)]))
    r = client.post("/customers", json={"name": "Jo", "city": "Austin", "state": "TX", "email": "jo@example.com"})
    assert r.status_code == 201
    body = r.json()
    assert body["id"] == "abcd1234"
    assert body["city"] == "Austin"


def test_register_rejects_bad_email(client):
    r = client.post("/customers", json={"name": "Jo", "city": "Austin", "state": "TX", "email": "nope"})
    assert r.status_code == 422


def test_unknown_customer_is_404(client, monkeypatch):
    monkeypatch.setattr(db, "pool", lambda: FakePool([]))
    assert client.get("/customers/zzzz").status_code == 404


def test_metrics_use_route_template_and_skip_actuator(client, monkeypatch):
    monkeypatch.setattr(db, "pool", lambda: FakePool([]))
    client.get("/customers/zzzz")
    client.get("/actuator/health")
    text = client.get("/actuator/prometheus").text
    assert 'http_server_requests_seconds_count{method="GET",status="404",uri="/customers/{customer_id}"}' in text
    assert "/actuator/health" not in text


def test_readiness_reports_db(client, monkeypatch):
    assert client.get("/actuator/health/readiness").status_code == 200
    monkeypatch.setattr(db, "ping", lambda: False)
    assert client.get("/actuator/health/readiness").status_code == 503
