"""Share transactions (buys and sells), current prices, holdings summary and profit/loss."""

import re
from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, field_serializer, field_validator

from app import dividends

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
    total_dividends: Decimal
    current_price: Decimal | None = None
    market_value: Decimal | None = None
    unrealized_pl: Decimal | None = None
    unrealized_pl_percent: Decimal | None = None

    @field_serializer(
        "average_cost",
        "total_cost",
        "total_dividends",
        "current_price",
        "market_value",
        "unrealized_pl",
        "unrealized_pl_percent",
    )
    def serialize_money(self, value: Decimal | None) -> str | None:
        return None if value is None else f"{value:.2f}"


class HoldingsSummary(BaseModel):
    holdings: list[Holding]
    total_invested: Decimal
    total_market_value: Decimal
    total_unrealized_pl: Decimal
    total_dividends: Decimal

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


def _for_symbol(symbol: str) -> list[Transaction]:
    return [t for t in _transactions.values() if t.symbol == symbol]


_transactions: dict[int, Transaction] = {}
_prices: dict[str, Decimal] = {}
_next_id = 1


def reset_store() -> None:
    """Clear all transactions and prices. Used by tests."""
    global _next_id
    _transactions.clear()
    _prices.clear()
    _next_id = 1


@router.post("", status_code=status.HTTP_201_CREATED)
def create_transaction(transaction: TransactionIn) -> Transaction:
    global _next_id
    created = Transaction(id=_next_id, **transaction.model_dump())
    if created.type == "sell":
        try:
            _replay([*_for_symbol(created.symbol), created])
        except OversellError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    _transactions[created.id] = created
    _next_id += 1
    return created


@router.get("")
def list_transactions(symbol: str | None = None) -> list[Transaction]:
    items = list(_transactions.values())
    if symbol is not None:
        wanted = symbol.strip().upper()
        items = [t for t in items if t.symbol == wanted]
    return sorted(items, key=lambda t: (t.trade_date, t.id), reverse=True)


@router.get("/{transaction_id}")
def get_transaction(transaction_id: int) -> Transaction:
    if transaction_id not in _transactions:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return _transactions[transaction_id]


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(transaction_id: int) -> None:
    existing = _transactions.get(transaction_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if existing.type == "buy":
        remaining = [t for t in _for_symbol(existing.symbol) if t.id != transaction_id]
        try:
            _replay(remaining)
        except OversellError as exc:
            raise HTTPException(
                status_code=409, detail="Cannot delete a buy that later sells depend on"
            ) from exc
    del _transactions[transaction_id]


@holdings_router.get("/realized")
def realized_holdings() -> RealizedSummary:
    symbols = sorted({t.symbol for t in _transactions.values()})
    rows: list[SymbolRealized] = []
    for symbol in symbols:
        realized = _replay(_for_symbol(symbol))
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
    _prices[normalized] = body.price
    return Price(symbol=normalized, price=body.price)


def _build_holding(
    symbol: str, quantity: Decimal, cost: Decimal, dividends_total: Decimal
) -> Holding:
    holding = Holding(
        symbol=symbol,
        quantity=quantity,
        average_cost=_round_money(cost / quantity),
        total_cost=_round_money(cost),
        total_dividends=_round_money(dividends_total),
    )
    price = _prices.get(symbol)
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
    totals: dict[str, tuple[Decimal, Decimal]] = {}
    for symbol in {t.symbol for t in _transactions.values()}:
        quantity, cost, _ = _position(_for_symbol(symbol))
        totals[symbol] = (quantity, cost)
    dividend_totals = dividends.dividends_by_symbol()
    holdings = [
        _build_holding(symbol, quantity, cost, dividend_totals.get(symbol, Decimal("0")))
        for symbol, (quantity, cost) in sorted(totals.items())
        if quantity != 0
    ]
    zero = Decimal("0")
    total_invested = sum((h.total_cost for h in holdings), zero)
    total_market_value = sum((h.market_value for h in holdings if h.market_value is not None), zero)
    total_unrealized_pl = sum(
        (h.unrealized_pl for h in holdings if h.unrealized_pl is not None), zero
    )
    total_dividends = sum(dividend_totals.values(), zero)
    return HoldingsSummary(
        holdings=holdings,
        total_invested=_round_money(total_invested),
        total_market_value=_round_money(total_market_value),
        total_unrealized_pl=_round_money(total_unrealized_pl),
        total_dividends=_round_money(total_dividends),
    )
