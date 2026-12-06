"""Share transactions (buys and sells), current prices, holdings summary and profit/loss."""

import re
import sqlite3
from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, field_serializer, field_validator

from app.db import connect

router = APIRouter(prefix="/transactions", tags=["portfolio"])
holdings_router = APIRouter(prefix="/holdings", tags=["portfolio"])
prices_router = APIRouter(prefix="/prices", tags=["portfolio"])

_CENT = Decimal("0.01")
_SYMBOL_PATTERN = r"^[A-Z0-9.-]{1,10}$"


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


class TransactionIn(BaseModel):
    type: Literal["buy", "sell"] = "buy"
    symbol: str = Field(pattern=_SYMBOL_PATTERN)
    quantity: Decimal = Field(gt=0)
    price_per_share: Decimal = Field(gt=0)
    fees: Decimal = Field(default=Decimal("0"), ge=0)
    trade_date: date
    note: str | None = Field(default=None, max_length=500)

    @field_validator("symbol", mode="before")
    @classmethod
    def normalize_symbol(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("trade_date")
    @classmethod
    def trade_date_not_in_future(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("trade_date cannot be in the future")
        return value

    @field_validator("price_per_share", "fees")
    @classmethod
    def quantize_money(cls, value: Decimal) -> Decimal:
        try:
            return value.quantize(_CENT, rounding=ROUND_HALF_UP)
        except InvalidOperation as exc:
            raise ValueError("value is too large") from exc

    @field_serializer("price_per_share", "fees")
    def serialize_money(self, value: Decimal) -> str:
        return f"{value:.2f}"


class Transaction(TransactionIn):
    id: int


class PriceIn(BaseModel):
    price: Decimal = Field(gt=0)

    @field_validator("price")
    @classmethod
    def quantize_money(cls, value: Decimal) -> Decimal:
        try:
            return _round_money(value)
        except InvalidOperation as exc:
            raise ValueError("value is too large") from exc


class Price(BaseModel):
    symbol: str
    price: Decimal

    @field_serializer("price")
    def serialize_money(self, value: Decimal) -> str:
        return f"{value:.2f}"


class Holding(BaseModel):
    symbol: str
    quantity: Decimal
    average_cost: Decimal
    total_cost: Decimal
    current_price: Decimal | None = None
    market_value: Decimal | None = None
    unrealized_pl: Decimal | None = None
    unrealized_pl_percent: Decimal | None = None
    total_dividends: Decimal = Decimal("0")

    @field_serializer(
        "average_cost",
        "total_cost",
        "current_price",
        "market_value",
        "unrealized_pl",
        "unrealized_pl_percent",
        "total_dividends",
    )
    def serialize_money(self, value: Decimal | None) -> str | None:
        return None if value is None else f"{value:.2f}"


class HoldingsSummary(BaseModel):
    holdings: list[Holding]
    total_invested: Decimal
    total_market_value: Decimal
    total_unrealized_pl: Decimal
    total_dividends: Decimal = Decimal("0")

    @field_serializer(
        "total_invested", "total_market_value", "total_unrealized_pl", "total_dividends"
    )
    def serialize_money(self, value: Decimal) -> str:
        return f"{value:.2f}"


class SymbolRealized(BaseModel):
    symbol: str
    realized_pl: Decimal

    @field_serializer("realized_pl")
    def serialize_money(self, value: Decimal) -> str:
        return _money(value)


class RealizedSummary(BaseModel):
    symbols: list[SymbolRealized]
    total: Decimal

    @field_serializer("total")
    def serialize_money(self, value: Decimal) -> str:
        return _money(value)


def _money(value: Decimal) -> str:
    return f"{value.quantize(_CENT, rounding=ROUND_HALF_UP):.2f}"


class OversellError(ValueError):
    """Raised when a replay would make the quantity held go negative."""


def _replay(transactions: Iterable[Transaction]) -> Decimal | None:
    """Return one symbol's total realized P/L (None if there were no sells)."""
    return _position(transactions)[2]


def _position(
    transactions: Iterable[Transaction],
) -> tuple[Decimal, Decimal, Decimal | None]:
    """Replay one symbol's transactions in (trade_date, id) order using average cost.

    Returns (quantity held, remaining cost basis, total realized P/L or None if there
    were no sells), at full precision.
    Raises OversellError if the quantity held ever drops below zero.
    """
    held = Decimal("0")
    cost_basis = Decimal("0")
    realized: Decimal | None = None
    for tx in sorted(transactions, key=lambda t: (t.trade_date, t.id)):
        if tx.type == "buy":
            held += tx.quantity
            cost_basis += tx.quantity * tx.price_per_share + tx.fees
            continue
        if tx.quantity > held:
            raise OversellError(f"Cannot sell {tx.quantity} {tx.symbol}: only {held} held")
        average_cost = cost_basis / held
        proceeds = tx.quantity * tx.price_per_share - tx.fees
        realized = (realized or Decimal("0")) + proceeds - tx.quantity * average_cost
        held -= tx.quantity
        cost_basis = Decimal("0") if held == 0 else cost_basis - tx.quantity * average_cost
    return held, cost_basis, realized


def _row_to_transaction(row: sqlite3.Row) -> Transaction:
    return Transaction.model_construct(
        id=row["id"],
        type=row["type"],
        symbol=row["symbol"],
        quantity=Decimal(row["quantity"]),
        price_per_share=Decimal(row["price_per_share"]),
        fees=Decimal(row["fees"]),
        trade_date=date.fromisoformat(row["trade_date"]),
        note=row["note"],
    )


def _all_transactions(conn: sqlite3.Connection) -> list[Transaction]:
    rows = conn.execute("SELECT * FROM transactions ORDER BY id").fetchall()
    return [_row_to_transaction(row) for row in rows]


def _get_transaction(conn: sqlite3.Connection, transaction_id: int) -> Transaction | None:
    row = conn.execute("SELECT * FROM transactions WHERE id = ?", (transaction_id,)).fetchone()
    return None if row is None else _row_to_transaction(row)


def _for_symbol(conn: sqlite3.Connection, symbol: str) -> list[Transaction]:
    rows = conn.execute(
        "SELECT * FROM transactions WHERE symbol = ? ORDER BY id", (symbol,)
    ).fetchall()
    return [_row_to_transaction(row) for row in rows]


def _insert_transaction(conn: sqlite3.Connection, transaction: TransactionIn) -> Transaction:
    cursor = conn.execute(
        "INSERT INTO transactions"
        " (type, symbol, quantity, price_per_share, fees, trade_date, note)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            transaction.type,
            transaction.symbol,
            str(transaction.quantity),
            str(transaction.price_per_share),
            str(transaction.fees),
            transaction.trade_date.isoformat(),
            transaction.note,
        ),
    )
    return Transaction(id=cursor.lastrowid, **transaction.model_dump())


def _delete_transaction(conn: sqlite3.Connection, transaction_id: int) -> None:
    conn.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))


def _get_price(conn: sqlite3.Connection, symbol: str) -> Decimal | None:
    row = conn.execute("SELECT price FROM prices WHERE symbol = ?", (symbol,)).fetchone()
    return None if row is None else Decimal(row["price"])


def _set_price(conn: sqlite3.Connection, symbol: str, price: Decimal) -> None:
    conn.execute(
        "INSERT INTO prices (symbol, price) VALUES (?, ?)"
        " ON CONFLICT(symbol) DO UPDATE SET price = excluded.price",
        (symbol, str(price)),
    )


def reset_store() -> None:
    """Delete all transactions, prices and dividends and restart ids at 1. Used by tests."""
    with connect() as conn:
        conn.execute("DELETE FROM transactions")
        conn.execute("DELETE FROM prices")
        conn.execute("DELETE FROM dividends")
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('transactions', 'dividends')")


@router.post("", status_code=status.HTTP_201_CREATED)
def create_transaction(transaction: TransactionIn) -> Transaction:
    try:
        with connect() as conn:
            created = _insert_transaction(conn, transaction)
            if created.type == "sell":
                # Validate inside the same DB transaction; an OversellError rolls back the insert.
                _replay(_for_symbol(conn, created.symbol))
    except OversellError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return created


@router.get("")
def list_transactions(symbol: str | None = None) -> list[Transaction]:
    with connect() as conn:
        if symbol is None:
            items = _all_transactions(conn)
        else:
            items = _for_symbol(conn, symbol.strip().upper())
    return sorted(items, key=lambda t: (t.trade_date, t.id), reverse=True)


@router.get("/{transaction_id}")
def get_transaction(transaction_id: int) -> Transaction:
    with connect() as conn:
        existing = _get_transaction(conn, transaction_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return existing


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(transaction_id: int) -> None:
    with connect() as conn:
        existing = _get_transaction(conn, transaction_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Transaction not found")
        if existing.type == "buy":
            remaining = [t for t in _for_symbol(conn, existing.symbol) if t.id != transaction_id]
            try:
                _replay(remaining)
            except OversellError as exc:
                raise HTTPException(
                    status_code=409, detail="Cannot delete a buy that later sells depend on"
                ) from exc
        _delete_transaction(conn, transaction_id)


@holdings_router.get("/realized")
def realized_holdings() -> RealizedSummary:
    with connect() as conn:
        transactions = _all_transactions(conn)
    symbols = sorted({t.symbol for t in transactions})
    rows: list[SymbolRealized] = []
    for symbol in symbols:
        realized = _replay(t for t in transactions if t.symbol == symbol)
        if realized is not None:
            rows.append(SymbolRealized(symbol=symbol, realized_pl=realized))
    total = sum((row.realized_pl for row in rows), Decimal("0"))
    return RealizedSummary(symbols=rows, total=total)


@prices_router.put("/{symbol}")
def set_price(symbol: str, body: PriceIn) -> Price:
    normalized = symbol.strip().upper()
    if not re.fullmatch(_SYMBOL_PATTERN, normalized):
        raise HTTPException(
            status_code=422,
            detail="symbol must be 1-10 characters of A-Z, 0-9, '.' or '-'",
        )
    with connect() as conn:
        _set_price(conn, normalized, body.price)
    return Price(symbol=normalized, price=body.price)


def _build_holding(symbol: str, quantity: Decimal, cost: Decimal, price: Decimal | None) -> Holding:
    holding = Holding(
        symbol=symbol,
        quantity=quantity,
        average_cost=_round_money(cost / quantity),
        total_cost=_round_money(cost),
    )
    if price is not None:
        market_value = quantity * price
        unrealized_pl = market_value - cost
        holding.current_price = price
        holding.market_value = _round_money(market_value)
        holding.unrealized_pl = _round_money(unrealized_pl)
        holding.unrealized_pl_percent = _round_money(unrealized_pl / cost * 100)
    return holding


@holdings_router.get("")
def get_holdings() -> HoldingsSummary:
    with connect() as conn:
        transactions = _all_transactions(conn)
        prices = {symbol: _get_price(conn, symbol) for symbol in {t.symbol for t in transactions}}
        dividend_rows = conn.execute("SELECT symbol, amount FROM dividends").fetchall()
    zero = Decimal("0")
    dividends_by_symbol: dict[str, Decimal] = {}
    for row in dividend_rows:
        dividends_by_symbol[row["symbol"]] = dividends_by_symbol.get(row["symbol"], zero) + Decimal(
            row["amount"]
        )
    total_dividends = sum(dividends_by_symbol.values(), zero)
    totals: dict[str, tuple[Decimal, Decimal]] = {}
    for symbol in {t.symbol for t in transactions}:
        quantity, cost, _ = _position(t for t in transactions if t.symbol == symbol)
        totals[symbol] = (quantity, cost)
    holdings = [
        _build_holding(symbol, quantity, cost, prices.get(symbol))
        for symbol, (quantity, cost) in sorted(totals.items())
        if quantity != 0
    ]
    for holding in holdings:
        holding.total_dividends = _round_money(dividends_by_symbol.get(holding.symbol, zero))
    total_invested = sum((h.total_cost for h in holdings), zero)
    total_market_value = sum((h.market_value for h in holdings if h.market_value is not None), zero)
    total_unrealized_pl = sum(
        (h.unrealized_pl for h in holdings if h.unrealized_pl is not None), zero
    )
    return HoldingsSummary(
        holdings=holdings,
        total_invested=_round_money(total_invested),
        total_market_value=_round_money(total_market_value),
        total_unrealized_pl=_round_money(total_unrealized_pl),
        total_dividends=_round_money(total_dividends),
    )
