"""Dividends received: record and list dividend payments."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from fastapi import APIRouter, status
from pydantic import BaseModel, Field, field_serializer, field_validator

router = APIRouter(prefix="/dividends", tags=["portfolio"])

_CENT = Decimal("0.01")


class DividendIn(BaseModel):
    symbol: str = Field(pattern=r"^[A-Z0-9.-]{1,10}$")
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
            return value.quantize(_CENT, rounding=ROUND_HALF_UP)
        except InvalidOperation as exc:
            raise ValueError("value is too large") from exc

    @field_serializer("amount")
    def serialize_money(self, value: Decimal) -> str:
        return f"{value:.2f}"


class Dividend(DividendIn):
    id: int


_dividends: dict[int, Dividend] = {}
_next_id = 1


def reset_store() -> None:
    """Clear all dividends. Used by tests."""
    global _next_id
    _dividends.clear()
    _next_id = 1


def dividends_by_symbol() -> dict[str, Decimal]:
    """Return the total dividend amount received per symbol."""
    totals: dict[str, Decimal] = {}
    for d in _dividends.values():
        totals[d.symbol] = totals.get(d.symbol, Decimal("0")) + d.amount
    return totals


@router.post("", status_code=status.HTTP_201_CREATED)
def create_dividend(dividend: DividendIn) -> Dividend:
    global _next_id
    created = Dividend(id=_next_id, **dividend.model_dump())
    _dividends[created.id] = created
    _next_id += 1
    return created


@router.get("")
def list_dividends(symbol: str | None = None) -> list[Dividend]:
    items = list(_dividends.values())
    if symbol is not None:
        wanted = symbol.strip().upper()
        items = [d for d in items if d.symbol == wanted]
    return sorted(items, key=lambda d: (d.pay_date, d.id), reverse=True)
