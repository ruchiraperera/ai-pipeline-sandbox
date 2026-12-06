"""End-to-end evidence that portfolio data is stored in SQLite and survives a restart."""

import html
import json
import os
import sqlite3
import subprocess
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from app import db

REPO_ROOT = Path(__file__).resolve().parents[2]

STORED = (
    "Transactions (all fields: id, type, symbol, quantity, price_per_share, fees, trade_date, "
    "note) and prices are stored in a SQLite database using only the standard library sqlite3 "
    "module."
)
DB_PATH = (
    "The database file path comes from the PORTFOLIO_DB_PATH environment variable and defaults "
    "to ./data.db when it is unset."
)
RESTART = (
    "Data survives an app restart. A test shows that transactions and prices written through "
    "the API are returned again after a fresh app/module instance (or a separate process) opens "
    "the same database file."
)
DELETE_UPDATE = (
    "Deleting a transaction removes it from the database. Updating a price with PUT "
    "/prices/{symbol} overwrites the stored price for that symbol."
)
DECIMALS = (
    "Decimal values round-trip without losing precision. For example, quantity 0.123456 and "
    "price 10.05 come back exactly as before, and holdings/realized P/L results match the "
    "in-memory implementation."
)
TEMP_DB = (
    "Unit and e2e tests use a temporary database (for example under pytest's tmp_path or "
    "tmp_path_factory) and never create or modify ./data.db. After a test run, no ./data.db "
    "exists in the repo root."
)
GITIGNORE = "data.db is added to .gitignore."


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


def query(sql: str) -> list[tuple]:
    """Read straight from the SQLite file the app is configured to use."""
    with sqlite3.connect(db.db_path()) as conn:
        return conn.execute(sql).fetchall()


def show(page, evidence, criterion: str, title: str, sections: list[tuple[str, str]]) -> None:
    """Render labelled text blocks (e.g. SQLite rows) and screenshot them as evidence."""
    body = "".join(
        f'<div class="sec"><div class="label">{html.escape(label)}</div>'
        f"<pre>{html.escape(text)}</pre></div>"
        for label, text in sections
    )
    page.set_content(
        "<!doctype html><html><head><style>"
        "body{font:14px sans-serif;background:#f6f8fa;margin:0}"
        ".card{margin:16px;background:#fff;border:1px solid #d0d7de;border-radius:8px}"
        ".head{padding:10px 14px;border-bottom:1px solid #d0d7de;font-weight:600}"
        ".sec{padding:10px 14px;border-bottom:1px solid #eaeef2}"
        ".label{font-size:12px;font-weight:600;color:#59636e;text-transform:uppercase}"
        "pre{margin:4px 0 0;padding:8px;background:#f6f8fa;border-radius:6px;"
        "font:12px/1.4 monospace;white-space:pre-wrap}"
        f'</style></head><body><div class="card"><div class="head">{html.escape(criterion)}'
        f"</div>{body}</div></body></html>"
    )
    evidence.page(page, criterion, title)


def rows_text(rows: list[tuple]) -> str:
    return "\n".join(repr(row) for row in rows) or "(no rows)"


def test_transactions_and_prices_are_stored_in_sqlite(page, evidence):
    resp = evidence.api(
        page, STORED, "POST", "/transactions", json=buy(fees="1.25", note="long term")
    )
    assert resp.status_code == 201
    resp = evidence.api(page, STORED, "PUT", "/prices/AAPL", json={"price": "175.50"})
    assert resp.status_code == 200

    transactions = query(
        "SELECT id, type, symbol, quantity, price_per_share, fees, trade_date, note "
        "FROM transactions"
    )
    prices = query("SELECT symbol, price FROM prices")
    assert transactions == [
        (1, "buy", "AAPL", "10", "150.00", "1.25", date.today().isoformat(), "long term")
    ]
    assert prices == [("AAPL", "175.50")]
    imports = [
        line
        for line in (REPO_ROOT / "app" / "db.py").read_text().splitlines()
        if line.startswith(("import ", "from "))
    ]
    show(
        page,
        evidence,
        STORED,
        "SQLite rows",
        [
            ("SQLite file", db.db_path()),
            (
                "SELECT id, type, symbol, quantity, price_per_share, fees, trade_date, note "
                "FROM transactions",
                rows_text(transactions),
            ),
            ("SELECT symbol, price FROM prices", rows_text(prices)),
            ("app/db.py imports (standard library only)", "\n".join(imports)),
        ],
    )


def test_database_path_comes_from_env_var(page, evidence):
    code = "import app.db as d; print(d.db_path())"
    env_unset = {k: v for k, v in os.environ.items() if k != "PORTFOLIO_DB_PATH"}
    default = subprocess.run(
        [sys.executable, "-c", code], cwd=REPO_ROOT, env=env_unset, capture_output=True, text=True
    ).stdout.strip()
    custom_path = "/tmp/custom-portfolio.db"
    custom = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env={**env_unset, "PORTFOLIO_DB_PATH": custom_path},
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert default == "./data.db"
    assert custom == custom_path
    show(
        page,
        evidence,
        DB_PATH,
        "db_path() with and without PORTFOLIO_DB_PATH",
        [
            ("PORTFOLIO_DB_PATH unset -> db_path()", default),
            (f"PORTFOLIO_DB_PATH={custom_path} -> db_path()", custom),
            ("This test run: PORTFOLIO_DB_PATH -> db_path()", db.db_path()),
        ],
    )


RESTART_SCRIPT = """
import json
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
print(json.dumps({"GET /transactions": c.get("/transactions").json(),
                  "GET /holdings": c.get("/holdings").json()}, indent=2))
"""


def test_data_survives_restart(page, evidence):
    resp = evidence.api(page, RESTART, "POST", "/transactions", json=buy(note="kept"))
    assert resp.status_code == 201
    created = resp.json()
    assert evidence.api(page, RESTART, "PUT", "/prices/AAPL", json={"price": "200"}).is_success

    # A separate Python process is a fresh app instance with no shared memory.
    result = subprocess.run(
        [sys.executable, "-c", RESTART_SCRIPT],
        cwd=REPO_ROOT,
        env={**os.environ, "PORTFOLIO_DB_PATH": db.db_path()},
        capture_output=True,
        text=True,
        check=True,
    )
    body = json.loads(result.stdout)
    assert body["GET /transactions"] == [created]
    assert body["GET /holdings"]["holdings"][0]["current_price"] == "200.00"
    show(
        page,
        evidence,
        RESTART,
        "Fresh process reads the same database",
        [
            ("New process opened", db.db_path()),
            ("Responses from the restarted app", result.stdout.strip()),
        ],
    )


def test_delete_and_price_update_change_the_database(page, evidence):
    keep = evidence.api(page, DELETE_UPDATE, "POST", "/transactions", json=buy()).json()
    gone = evidence.api(page, DELETE_UPDATE, "POST", "/transactions", json=buy()).json()
    resp = evidence.api(page, DELETE_UPDATE, "DELETE", f"/transactions/{gone['id']}")
    assert resp.status_code == 204
    evidence.api(page, DELETE_UPDATE, "PUT", "/prices/AAPL", json={"price": "100"})
    resp = evidence.api(page, DELETE_UPDATE, "PUT", "/prices/AAPL", json={"price": "123.45"})
    assert resp.json() == {"symbol": "AAPL", "price": "123.45"}

    ids = query("SELECT id FROM transactions")
    prices = query("SELECT symbol, price FROM prices")
    assert ids == [(keep["id"],)]
    assert prices == [("AAPL", "123.45")]
    show(
        page,
        evidence,
        DELETE_UPDATE,
        "SQLite rows after delete and price update",
        [
            (f"SELECT id FROM transactions (deleted id {gone['id']})", rows_text(ids)),
            ("SELECT symbol, price FROM prices", rows_text(prices)),
        ],
    )


def test_decimal_values_round_trip(page, evidence):
    resp = evidence.api(
        page,
        DECIMALS,
        "POST",
        "/transactions",
        json=buy(quantity="0.123456", price_per_share="10.05"),
    )
    created = resp.json()
    resp = evidence.api(page, DECIMALS, "GET", f"/transactions/{created['id']}")
    assert resp.json()["quantity"] == "0.123456"
    assert resp.json()["price_per_share"] == "10.05"

    evidence.api(page, DECIMALS, "POST", "/transactions", json=buy(quantity="3", fees="0.01"))
    sell = buy(type="sell", quantity="1", price_per_share="160.10")
    evidence.api(page, DECIMALS, "POST", "/transactions", json=sell)
    resp = evidence.api(page, DECIMALS, "GET", "/holdings/realized")
    # Same result as computing at full Decimal precision in memory.
    cost = Decimal("0.123456") * Decimal("10.05") + 3 * Decimal("150.00") + Decimal("0.01")
    expected = Decimal("160.10") - cost / Decimal("3.123456")
    assert resp.json()["total"] == f"{expected.quantize(Decimal('0.01'), ROUND_HALF_UP):.2f}"
    resp = evidence.api(page, DECIMALS, "GET", "/holdings")
    assert resp.json()["holdings"][0]["quantity"] == "2.123456"


def test_tests_use_a_temporary_database(page, evidence):
    configured = Path(db.db_path()).resolve()
    default = (REPO_ROOT / "data.db").resolve()
    assert configured != default
    assert configured.exists()
    assert not default.exists()
    show(
        page,
        evidence,
        TEMP_DB,
        "Database used by the test run",
        [
            ("PORTFOLIO_DB_PATH during tests", str(configured)),
            ("./data.db in repo root exists?", str(default.exists())),
        ],
    )


def test_data_db_is_gitignored(page, evidence):
    lines = (REPO_ROOT / ".gitignore").read_text().splitlines()
    assert "data.db" in lines
    show(page, evidence, GITIGNORE, ".gitignore", [(".gitignore", "\n".join(lines))])
