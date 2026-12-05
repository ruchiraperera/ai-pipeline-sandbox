"""Share purchase transactions: record, list, fetch and delete buys; prices; holdings summary."""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, field_serializer, field_validator

router = APIRouter(prefix="/transactions", tags=["portfolio"])
holdings_router = APIRouter(prefix="/holdings", tags=["portfolio"])
prices_router = APIRouter(prefix="/prices", tags=["portfolio"])

_CENT = Decimal("0.01")
_SYMBOL_PATTERN = r"^[A-Z0-9.-]{1,10}$"


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


class TransactionIn(BaseModel):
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

    @field_serializer(
        "average_cost",
        "total_cost",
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

    @field_serializer("total_invested", "total_market_value", "total_unrealized_pl")
    def serialize_money(self, value: Decimal) -> str:
        return f"{value:.2f}"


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
    if _transactions.pop(transaction_id, None) is None:
        raise HTTPException(status_code=404, detail="Transaction not found")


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


def _build_holding(symbol: str, quantity: Decimal, cost: Decimal) -> Holding:
    holding = Holding(
        symbol=symbol,
        quantity=quantity,
        average_cost=_round_money(cost / quantity),
        total_cost=_round_money(cost),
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
    for t in _transactions.values():
        quantity, cost = totals.get(t.symbol, (Decimal("0"), Decimal("0")))
        totals[t.symbol] = (
            quantity + t.quantity,
            cost + t.quantity * t.price_per_share + t.fees,
        )
    holdings = [
        _build_holding(symbol, quantity, cost)
        for symbol, (quantity, cost) in sorted(totals.items())
        if quantity != 0
    ]
    zero = Decimal("0")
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
    )
