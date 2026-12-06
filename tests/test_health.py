import sqlite3

import app.db
import app.dividends
import app.portfolio


def test_health_returns_ok(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_health_does_not_touch_database(client, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("/health must not access the database")

    monkeypatch.setattr(app.db, "connect", fail)
    monkeypatch.setattr(app.portfolio, "connect", fail)
    monkeypatch.setattr(app.dividends, "connect", fail)
    monkeypatch.setattr(sqlite3, "connect", fail)

    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
