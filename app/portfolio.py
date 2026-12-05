"""Share purchase transactions: record, list, fetch and delete buys."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, field_serializer, field_validator

router = APIRouter(prefix="/transactions", tags=["portfolio"])

_CENT = Decimal("0.01")


class TransactionIn(BaseModel):
    symbol: str = Field(pattern=r"^[A-Z0-9.-]{1,10}$")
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


_transactions: dict[int, Transaction] = {}
_next_id = 1


def reset_store() -> None:
    """Clear all transactions. Used by tests."""
    global _next_id
    _transactions.clear()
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
