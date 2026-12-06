"""SQLite persistence for portfolio data (standard library sqlite3 only)."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

DEFAULT_DB_PATH = "./data.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    symbol TEXT NOT NULL,
    quantity TEXT NOT NULL,
    price_per_share TEXT NOT NULL,
    fees TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS prices (
    symbol TEXT PRIMARY KEY,
    price TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dividends (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    amount TEXT NOT NULL,
    pay_date TEXT NOT NULL,
    note TEXT
);
"""


def db_path() -> str:
    """Return the database file path, read from PORTFOLIO_DB_PATH on every call."""
    return os.environ.get("PORTFOLIO_DB_PATH", DEFAULT_DB_PATH)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Open a short-lived connection; commit on success, roll back on error, always close."""
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(_SCHEMA)
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
