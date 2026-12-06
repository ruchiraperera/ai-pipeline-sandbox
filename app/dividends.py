"""Dividends received: record them and list them, optionally filtered by symbol."""

import sqlite3
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, status
from pydantic import BaseModel, Field, field_serializer, field_validator

from app.db import connect
from app.portfolio import _SYMBOL_PATTERN, _round_money

router = APIRouter(prefix="/dividends", tags=["dividends"])


class DividendIn(BaseModel):
    symbol: str = Field(pattern=_SYMBOL_PATTERN)
    amount: Decimal = Field(gt=0)
    pay_date: date
    note: str | None = Field(default=None, max_length=500)

    @field_validator("symbol", mode="before")
    @classmethod
    def normalize_symbol(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("pay_date")
    @classmethod
    def pay_date_not_in_future(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("pay_date cannot be in the future")
        return value

    @field_validator("amount")
    @classmethod
    def quantize_money(cls, value: Decimal) -> Decimal:
        try:
            return _round_money(value)
        except InvalidOperation as exc:
            raise ValueError("value is too large") from exc

    @field_serializer("amount")
    def serialize_money(self, value: Decimal) -> str:
        return f"{value:.2f}"


class Dividend(DividendIn):
    id: int


def _row_to_dividend(row: sqlite3.Row) -> Dividend:
    return Dividend.model_construct(
        id=row["id"],
        symbol=row["symbol"],
        amount=Decimal(row["amount"]),
        pay_date=date.fromisoformat(row["pay_date"]),
        note=row["note"],
    )


def _insert_dividend(conn: sqlite3.Connection, dividend: DividendIn) -> Dividend:
    cursor = conn.execute(
        "INSERT INTO dividends (symbol, amount, pay_date, note) VALUES (?, ?, ?, ?)",
        (dividend.symbol, str(dividend.amount), dividend.pay_date.isoformat(), dividend.note),
    )
    return Dividend(id=cursor.lastrowid, **dividend.model_dump())


@router.post("", status_code=status.HTTP_201_CREATED)
def create_dividend(dividend: DividendIn) -> Dividend:
    with connect() as conn:
        return _insert_dividend(conn, dividend)


@router.get("")
def list_dividends(symbol: str | None = None) -> list[Dividend]:
    with connect() as conn:
        if symbol is None:
            rows = conn.execute("SELECT * FROM dividends").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM dividends WHERE symbol = ?", (symbol.strip().upper(),)
            ).fetchall()
    items = [_row_to_dividend(row) for row in rows]
    return sorted(items, key=lambda d: (d.pay_date, d.id), reverse=True)
