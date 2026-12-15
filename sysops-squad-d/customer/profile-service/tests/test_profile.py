"""Offline unit tests for profile-service: no database."""

import os
import sys

os.environ.setdefault("OTEL_SERVICE_NAME", "profile-service-test")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from datetime import datetime, timezone  # noqa: E402

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from profile_service import db, main  # noqa: E402

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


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


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(db, "ensure_schema", lambda: None)
    monkeypatch.setattr(db, "ping", lambda: True)
    with TestClient(main.app) as c:
        yield c


def test_build_update_only_includes_present_fields():
    set_clause, params = main.build_update(main.ProfileUpdate(city="Boston", state="MA"))
    assert set_clause == "city = %s, state = %s, updated_at = now()"
    assert params == ["Boston", "MA"]


def test_build_update_rejects_empty_update():
    with pytest.raises(HTTPException) as exc:
        main.build_update(main.ProfileUpdate())
    assert exc.value.status_code == 400


def test_list_customers(client, monkeypatch):
    rows = [("a1", "Jo", "Austin", "TX", "jo@example.com", NOW, NOW), ("b2", "Al", "Boston", "MA", "al@example.com", NOW, NOW)]
    monkeypatch.setattr(db, "pool", lambda: FakePool(rows))
    r = client.get("/customers")
    assert r.status_code == 200
    assert [c["id"] for c in r.json()] == ["a1", "b2"]


def test_update_customer(client, monkeypatch):
    pool = FakePool([("a1", "Jo", "Boston", "MA", "jo@example.com", NOW, NOW)])
    monkeypatch.setattr(db, "pool", lambda: pool)
    r = client.put("/customers/a1", json={"city": "Boston", "state": "MA"})
    assert r.status_code == 200
    assert r.json()["city"] == "Boston"
    sql, params = pool.conn.calls[0]
    assert sql.startswith("UPDATE customers SET city = %s, state = %s")
    assert params == ["Boston", "MA", "a1"]


def test_update_unknown_customer_is_404(client, monkeypatch):
    monkeypatch.setattr(db, "pool", lambda: FakePool([]))
    assert client.put("/customers/zz", json={"city": "Boston"}).status_code == 404
