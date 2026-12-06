"""SQLite persistence of portfolio data (transactions and prices)."""

import json
import os
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.portfolio import reset_store

REPO_ROOT = Path(__file__).resolve().parents[1]


def buy(**overrides):
    payload = {
        "type": "buy",
        "symbol": "AAPL",
        "quantity": "10",
        "price_per_share": "150.00",
        "trade_date": date.today().isoformat(),
    }
    payload.update(overrides)
    return payload


def test_db_path_defaults_to_data_db(monkeypatch):
    monkeypatch.delenv("PORTFOLIO_DB_PATH", raising=False)
    assert db.db_path() == "./data.db"


def test_db_path_honours_env_var(monkeypatch, tmp_path):
    target = tmp_path / "custom.db"
    monkeypatch.setenv("PORTFOLIO_DB_PATH", str(target))
    assert db.db_path() == str(target)
    reset_store()
    TestClient(app).post("/transactions", json=buy())
    with sqlite3.connect(target) as conn:
        assert conn.execute("SELECT symbol FROM transactions").fetchall() == [("AAPL",)]


def test_all_transaction_fields_are_stored(client):
    created = client.post(
        "/transactions",
        json=buy(quantity="0.123456", price_per_share="10.05", fees="1.5", note="first"),
    ).json()
    with sqlite3.connect(db.db_path()) as conn:
        row = conn.execute(
            "SELECT id, type, symbol, quantity, price_per_share, fees, trade_date, note"
            " FROM transactions"
        ).fetchone()
    assert row == (
        created["id"],
        "buy",
        "AAPL",
        "0.123456",
        "10.05",
        "1.50",
        date.today().isoformat(),
        "first",
    )


def test_decimal_values_round_trip_exactly(client):
    created = client.post(
        "/transactions", json=buy(quantity="0.123456", price_per_share="10.05")
    ).json()
    fetched = client.get(f"/transactions/{created['id']}").json()
    assert fetched == created
    assert fetched["quantity"] == "0.123456"
    assert fetched["price_per_share"] == "10.05"


def test_realized_pl_precision_survives_storage(client):
    client.post("/transactions", json=buy(quantity="3", price_per_share="10.00", fees="0.01"))
    client.post(
        "/transactions",
        json=buy(type="sell", quantity="1", price_per_share="10.10", fees="0"),
    )
    # (10.10 - 30.01/3) = 0.096666... -> 0.10
    assert client.get("/holdings/realized").json()["total"] == "0.10"
    holding = client.get("/holdings").json()["holdings"][0]
    assert holding["quantity"] == "2"
    assert holding["total_cost"] == "20.01"


def test_delete_removes_row_from_database(client):
    created = client.post("/transactions", json=buy()).json()
    assert client.delete(f"/transactions/{created['id']}").status_code == 204
    with sqlite3.connect(db.db_path()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone() == (0,)


def test_put_price_overwrites_stored_price(client):
    client.put("/prices/AAPL", json={"price": "100"})
    client.put("/prices/AAPL", json={"price": "123.45"})
    with sqlite3.connect(db.db_path()) as conn:
        assert conn.execute("SELECT symbol, price FROM prices").fetchall() == [("AAPL", "123.45")]


def test_rejected_sell_is_not_stored(client):
    client.post("/transactions", json=buy(quantity="1"))
    assert client.post("/transactions", json=buy(type="sell", quantity="2")).status_code == 409
    assert len(client.get("/transactions").json()) == 1


def test_ids_are_not_reused_after_delete(client):
    first = client.post("/transactions", json=buy()).json()
    second = client.post("/transactions", json=buy()).json()
    client.delete(f"/transactions/{second['id']}")
    third = client.post("/transactions", json=buy()).json()
    assert (first["id"], second["id"], third["id"]) == (1, 2, 3)


RESTART_SCRIPT = """
import json
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
print(json.dumps({"transactions": c.get("/transactions").json(),
                  "holdings": c.get("/holdings").json()}))
"""


def test_data_survives_app_restart(client):
    created = client.post("/transactions", json=buy(quantity="0.123456", note="kept")).json()
    client.put("/prices/AAPL", json={"price": "200"})
    # A fresh process is a real restart: no in-memory state is shared with this one.
    result = subprocess.run(
        [sys.executable, "-c", RESTART_SCRIPT],
        cwd=REPO_ROOT,
        env={**os.environ, "PORTFOLIO_DB_PATH": db.db_path()},
        capture_output=True,
        text=True,
        check=True,
    )
    body = json.loads(result.stdout)
    assert body["transactions"] == [created]
    assert body["holdings"]["holdings"][0]["current_price"] == "200.00"


def test_tests_do_not_touch_default_database():
    assert Path(db.db_path()).resolve() != (REPO_ROOT / "data.db").resolve()
    assert not (REPO_ROOT / "data.db").exists()


def test_dividend_is_stored_in_dividends_table(client):
    created = client.post(
        "/dividends",
        json={
            "symbol": "aapl",
            "amount": "1.005",
            "pay_date": date.today().isoformat(),
            "note": "q",
        },
    ).json()
    with sqlite3.connect(db.db_path()) as conn:
        row = conn.execute("SELECT id, symbol, amount, pay_date, note FROM dividends").fetchone()
    assert row == (created["id"], "AAPL", "1.01", date.today().isoformat(), "q")


DIVIDEND_RESTART_SCRIPT = """
import json
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
print(json.dumps({"dividends": c.get("/dividends").json(),
                  "holdings": c.get("/holdings").json()}))
"""


def test_dividends_survive_app_restart(client):
    created = client.post(
        "/dividends", json={"symbol": "KO", "amount": "2.25", "pay_date": date.today().isoformat()}
    ).json()
    result = subprocess.run(
        [sys.executable, "-c", DIVIDEND_RESTART_SCRIPT],
        cwd=REPO_ROOT,
        env={**os.environ, "PORTFOLIO_DB_PATH": db.db_path()},
        capture_output=True,
        text=True,
        check=True,
    )
    body = json.loads(result.stdout)
    assert body["dividends"] == [created]
    assert body["holdings"]["total_dividends"] == "2.25"
