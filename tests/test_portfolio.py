from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.dividends import Dividend, DividendIn
from app.portfolio import Transaction, TransactionIn

TODAY = date.today()


def buy(**overrides):
    payload = {
        "symbol": "AAPL",
        "quantity": "10",
        "price_per_share": "150",
        "trade_date": (TODAY - timedelta(days=1)).isoformat(),
    }
    payload.update(overrides)
    return payload


def test_list_starts_empty(client):
    resp = client.get("/transactions")
    assert resp.status_code == 200
    assert resp.json() == []


def test_create_with_defaults(client):
    resp = client.post("/transactions", json=buy())
    assert resp.status_code == 201
    assert resp.json() == {
        "id": 1,
        "type": "buy",
        "symbol": "AAPL",
        "quantity": "10",
        "price_per_share": "150.00",
        "fees": "0.00",
        "trade_date": (TODAY - timedelta(days=1)).isoformat(),
        "note": None,
    }


def test_create_with_all_fields(client):
    resp = client.post(
        "/transactions",
        json=buy(quantity="2.5", price_per_share=12.5, fees="1.2", note="first buy"),
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["quantity"] == "2.5"
    assert body["price_per_share"] == "12.50"
    assert body["fees"] == "1.20"
    assert body["note"] == "first buy"


def test_money_formatting_and_rounding(client):
    body = client.post("/transactions", json=buy(price_per_share=10, fees="0.005")).json()
    assert body["price_per_share"] == "10.00"
    assert body["fees"] == "0.01"
    body = client.post("/transactions", json=buy(price_per_share="1.234")).json()
    assert body["price_per_share"] == "1.23"


def test_models_use_decimal():
    for model in (TransactionIn, Transaction):
        for name in ("quantity", "price_per_share", "fees"):
            assert model.model_fields[name].annotation is Decimal
    tx = TransactionIn(**buy())
    assert isinstance(tx.quantity, Decimal)
    assert isinstance(tx.price_per_share, Decimal)
    assert isinstance(tx.fees, Decimal)


def test_lowercase_symbol_is_uppercased(client):
    resp = client.post("/transactions", json=buy(symbol=" brk.b "))
    assert resp.status_code == 201
    assert resp.json()["symbol"] == "BRK.B"


@pytest.mark.parametrize("symbol", ["", "   ", "ABCDEFGHIJK", "AA PL", "AAPL$", 123])
def test_invalid_symbol_returns_422(client, symbol):
    assert client.post("/transactions", json=buy(symbol=symbol)).status_code == 422


def test_ten_char_symbol_accepted(client):
    resp = client.post("/transactions", json=buy(symbol="ABCDEFGHIJ"))
    assert resp.status_code == 201


@pytest.mark.parametrize("quantity", ["0", "-1", -0.5])
def test_non_positive_quantity_returns_422(client, quantity):
    assert client.post("/transactions", json=buy(quantity=quantity)).status_code == 422


@pytest.mark.parametrize("price", ["0", "-10"])
def test_non_positive_price_returns_422(client, price):
    assert client.post("/transactions", json=buy(price_per_share=price)).status_code == 422


def test_negative_fees_returns_422(client):
    assert client.post("/transactions", json=buy(fees="-0.01")).status_code == 422


def test_zero_fees_accepted(client):
    resp = client.post("/transactions", json=buy(fees=0))
    assert resp.status_code == 201
    assert resp.json()["fees"] == "0.00"


def test_huge_price_returns_422(client):
    assert client.post("/transactions", json=buy(price_per_share="1e40")).status_code == 422


def test_future_trade_date_returns_422(client):
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    assert client.post("/transactions", json=buy(trade_date=tomorrow)).status_code == 422


def test_today_trade_date_accepted(client):
    resp = client.post("/transactions", json=buy(trade_date=TODAY.isoformat()))
    assert resp.status_code == 201
    assert resp.json()["trade_date"] == TODAY.isoformat()


def test_missing_trade_date_returns_422(client):
    payload = buy()
    del payload["trade_date"]
    assert client.post("/transactions", json=payload).status_code == 422


def test_note_too_long_returns_422(client):
    assert client.post("/transactions", json=buy(note="x" * 501)).status_code == 422


def test_list_sorted_newest_trade_date_first_with_id_tiebreak(client):
    d = lambda days: (TODAY - timedelta(days=days)).isoformat()  # noqa: E731
    client.post("/transactions", json=buy(trade_date=d(10)))  # id 1
    client.post("/transactions", json=buy(trade_date=d(1)))  # id 2
    client.post("/transactions", json=buy(trade_date=d(5)))  # id 3
    client.post("/transactions", json=buy(trade_date=d(1)))  # id 4
    resp = client.get("/transactions")
    assert resp.status_code == 200
    assert [t["id"] for t in resp.json()] == [4, 2, 3, 1]


def test_list_filter_by_symbol(client):
    client.post("/transactions", json=buy(symbol="AAPL"))
    client.post("/transactions", json=buy(symbol="MSFT"))
    client.post("/transactions", json=buy(symbol="AAPL"))
    resp = client.get("/transactions", params={"symbol": "AAPL"})
    assert [t["id"] for t in resp.json()] == [3, 1]
    resp = client.get("/transactions", params={"symbol": "msft"})
    assert [t["id"] for t in resp.json()] == [2]
    assert client.get("/transactions", params={"symbol": "XYZ"}).json() == []


def test_get_transaction(client):
    created = client.post("/transactions", json=buy()).json()
    resp = client.get("/transactions/1")
    assert resp.status_code == 200
    assert resp.json() == created


def test_get_missing_transaction_returns_404(client):
    assert client.get("/transactions/99").status_code == 404


def test_delete_transaction(client):
    client.post("/transactions", json=buy())
    assert client.delete("/transactions/1").status_code == 204
    assert client.get("/transactions/1").status_code == 404
    assert client.get("/transactions").json() == []
    assert client.delete("/transactions/1").status_code == 404


def test_delete_missing_transaction_returns_404(client):
    assert client.delete("/transactions/42").status_code == 404


def sell(**overrides):
    return buy(type="sell", **overrides)


def days_ago(days):
    return (TODAY - timedelta(days=days)).isoformat()


def realized(client):
    resp = client.get("/holdings/realized")
    assert resp.status_code == 200
    return resp.json()


def test_type_defaults_to_buy_and_is_returned_everywhere(client):
    assert client.post("/transactions", json=buy()).json()["type"] == "buy"
    resp = client.post("/transactions", json=sell(quantity="1"))
    assert resp.status_code == 201
    assert resp.json()["type"] == "sell"
    assert client.get("/transactions/2").json()["type"] == "sell"
    assert [t["type"] for t in client.get("/transactions").json()] == ["sell", "buy"]


@pytest.mark.parametrize("tx_type", ["short", "BUY", "", None, 1])
def test_invalid_type_returns_422(client, tx_type):
    assert client.post("/transactions", json=buy(type=tx_type)).status_code == 422


def test_oversell_returns_409_and_stores_nothing(client):
    client.post("/transactions", json=buy(quantity="10"))
    resp = client.post("/transactions", json=sell(quantity="10.5"))
    assert resp.status_code == 409
    assert [t["id"] for t in client.get("/transactions").json()] == [1]
    # The rejected sell did not consume an id.
    assert client.post("/transactions", json=sell(quantity="1")).json()["id"] == 2


def test_sell_exact_quantity_held(client):
    client.post("/transactions", json=buy(quantity="10"))
    client.post("/transactions", json=sell(quantity="4"))
    assert client.post("/transactions", json=sell(quantity="6")).status_code == 201
    assert client.post("/transactions", json=sell(quantity="0.01")).status_code == 409


def test_sell_unknown_symbol_returns_409(client):
    client.post("/transactions", json=buy(symbol="AAPL"))
    assert client.post("/transactions", json=sell(symbol="MSFT")).status_code == 409
    assert client.get("/transactions", params={"symbol": "MSFT"}).json() == []


def test_backdated_sell_before_buy_returns_409(client):
    client.post("/transactions", json=buy(quantity="10", trade_date=days_ago(5)))
    resp = client.post("/transactions", json=sell(quantity="5", trade_date=days_ago(10)))
    assert resp.status_code == 409
    resp = client.post("/transactions", json=sell(quantity="5", trade_date=days_ago(5)))
    assert resp.status_code == 201


def test_backdated_sell_that_breaks_later_sell_returns_409(client):
    client.post("/transactions", json=buy(quantity="10", trade_date=days_ago(10)))
    client.post("/transactions", json=sell(quantity="8", trade_date=days_ago(2)))
    resp = client.post("/transactions", json=sell(quantity="5", trade_date=days_ago(5)))
    assert resp.status_code == 409


def test_realized_empty(client):
    assert realized(client) == {"symbols": [], "total": "0.00"}
    client.post("/transactions", json=buy())
    assert realized(client) == {"symbols": [], "total": "0.00"}


def test_realized_average_cost_with_fees(client):
    client.post("/transactions", json=buy(quantity="10", price_per_share="100", fees="10"))
    client.post("/transactions", json=sell(quantity="5", price_per_share="120", fees="5"))
    assert realized(client) == {
        "symbols": [{"symbol": "AAPL", "realized_pl": "90.00"}],
        "total": "90.00",
    }


def test_average_cost_kept_after_partial_sell_then_averaged_with_new_buy(client):
    client.post(
        "/transactions", json=buy(quantity="10", price_per_share="100", trade_date=days_ago(4))
    )
    # Partial sell at cost: avg stays 100, no P/L.
    client.post(
        "/transactions", json=sell(quantity="5", price_per_share="100", trade_date=days_ago(3))
    )
    # 5 @ 100 remaining + 5 @ 200 -> avg 150.
    client.post(
        "/transactions", json=buy(quantity="5", price_per_share="200", trade_date=days_ago(2))
    )
    client.post(
        "/transactions", json=sell(quantity="10", price_per_share="160", trade_date=days_ago(1))
    )
    assert realized(client)["symbols"] == [{"symbol": "AAPL", "realized_pl": "100.00"}]


def test_realized_full_precision_and_rounding(client):
    client.post("/transactions", json=buy(quantity="3", price_per_share="10", fees="1"))
    # avg cost = 31/3; sell 1 @ 20 -> 20 - 10.3333... = 9.666... -> 9.67
    client.post("/transactions", json=sell(quantity="1", price_per_share="20"))
    # second sell 1 @ 20 -> another 9.666...; total 19.333... -> 19.33
    client.post("/transactions", json=sell(quantity="1", price_per_share="20"))
    assert realized(client) == {
        "symbols": [{"symbol": "AAPL", "realized_pl": "19.33"}],
        "total": "19.33",
    }


def test_cost_basis_resets_after_selling_everything(client):
    client.post(
        "/transactions", json=buy(quantity="2", price_per_share="100", trade_date=days_ago(4))
    )
    client.post(
        "/transactions", json=sell(quantity="2", price_per_share="100", trade_date=days_ago(3))
    )
    client.post(
        "/transactions", json=buy(quantity="1", price_per_share="50", trade_date=days_ago(2))
    )
    client.post(
        "/transactions", json=sell(quantity="1", price_per_share="60", trade_date=days_ago(1))
    )
    assert realized(client)["total"] == "10.00"


def test_realized_multiple_symbols_with_loss(client):
    client.post("/transactions", json=buy(symbol="MSFT", quantity="10", price_per_share="50"))
    client.post(
        "/transactions", json=sell(symbol="MSFT", quantity="10", price_per_share="40", fees="2.5")
    )
    client.post("/transactions", json=buy(symbol="AAPL", quantity="4", price_per_share="100"))
    client.post("/transactions", json=sell(symbol="AAPL", quantity="2", price_per_share="130"))
    client.post("/transactions", json=buy(symbol="TSLA", quantity="1", price_per_share="100"))
    assert realized(client) == {
        "symbols": [
            {"symbol": "AAPL", "realized_pl": "60.00"},
            {"symbol": "MSFT", "realized_pl": "-102.50"},
        ],
        "total": "-42.50",
    }


def test_delete_buy_that_sells_depend_on_returns_409(client):
    client.post("/transactions", json=buy(quantity="10"))
    client.post("/transactions", json=buy(quantity="5"))
    client.post("/transactions", json=sell(quantity="12"))
    assert client.delete("/transactions/1").status_code == 409
    assert client.get("/transactions/1").status_code == 200
    assert client.delete("/transactions/2").status_code == 409
    assert client.get("/transactions/2").status_code == 200


def test_delete_buy_not_needed_by_sells(client):
    client.post("/transactions", json=buy(quantity="10"))
    client.post("/transactions", json=buy(quantity="5"))
    client.post("/transactions", json=sell(quantity="10"))
    assert client.delete("/transactions/2").status_code == 204


def test_delete_sell_returns_204(client):
    client.post("/transactions", json=buy(quantity="10"))
    client.post("/transactions", json=sell(quantity="10"))
    assert client.delete("/transactions/2").status_code == 204
    assert client.get("/transactions/2").status_code == 404
    assert client.delete("/transactions/1").status_code == 204
    assert realized(client) == {"symbols": [], "total": "0.00"}


def test_holdings_empty(client):
    resp = client.get("/holdings")
    assert resp.status_code == 200
    assert resp.json() == {
        "holdings": [],
        "total_invested": "0.00",
        "total_market_value": "0.00",
        "total_unrealized_pl": "0.00",
        "total_dividends": "0.00",
    }


def test_holdings_single_buy(client):
    client.post("/transactions", json=buy())
    resp = client.get("/holdings")
    assert resp.status_code == 200
    assert resp.json() == {
        "holdings": [
            {
                "symbol": "AAPL",
                "quantity": "10",
                "average_cost": "150.00",
                "total_cost": "1500.00",
                "total_dividends": "0.00",
                "current_price": None,
                "market_value": None,
                "unrealized_pl": None,
                "unrealized_pl_percent": None,
            }
        ],
        "total_invested": "1500.00",
        "total_market_value": "0.00",
        "total_unrealized_pl": "0.00",
        "total_dividends": "0.00",
    }


def test_holdings_multiple_buys_include_fees(client):
    client.post("/transactions", json=buy(quantity="10", price_per_share="150.00", fees="5.00"))
    client.post("/transactions", json=buy(quantity="10", price_per_share="160.00", fees="5.00"))
    body = client.get("/holdings").json()
    assert body["holdings"] == [
        {
            "symbol": "AAPL",
            "quantity": "20",
            "average_cost": "155.50",
            "total_cost": "3110.00",
            "total_dividends": "0.00",
            "current_price": None,
            "market_value": None,
            "unrealized_pl": None,
            "unrealized_pl_percent": None,
        }
    ]
    assert body["total_invested"] == "3110.00"


def test_holdings_separate_rows_sorted_by_symbol(client):
    client.post("/transactions", json=buy(symbol="MSFT", quantity="2", price_per_share="300"))
    client.post("/transactions", json=buy(symbol="AAPL", quantity="1", price_per_share="100"))
    client.post("/transactions", json=buy(symbol="GOOG", quantity="3", price_per_share="50"))
    body = client.get("/holdings").json()
    assert [h["symbol"] for h in body["holdings"]] == ["AAPL", "GOOG", "MSFT"]
    assert [h["total_cost"] for h in body["holdings"]] == ["100.00", "150.00", "600.00"]


def test_holdings_total_invested_sums_rows(client):
    client.post("/transactions", json=buy(symbol="AAPL", quantity="1", price_per_share="10.10"))
    client.post(
        "/transactions",
        json=buy(symbol="MSFT", quantity="2", price_per_share="20.20", fees="0.99"),
    )
    body = client.get("/holdings").json()
    assert body["total_invested"] == "51.49"
    total = sum(Decimal(h["total_cost"]) for h in body["holdings"])
    assert Decimal(body["total_invested"]) == total


def test_holdings_symbol_hidden_after_all_transactions_deleted(client):
    client.post("/transactions", json=buy(symbol="AAPL"))  # id 1
    client.post("/transactions", json=buy(symbol="MSFT", price_per_share="20"))  # id 2
    client.post("/transactions", json=buy(symbol="AAPL"))  # id 3
    client.delete("/transactions/1")
    client.delete("/transactions/3")
    body = client.get("/holdings").json()
    assert [h["symbol"] for h in body["holdings"]] == ["MSFT"]
    assert body["total_invested"] == "200.00"


def test_holdings_average_cost_rounds_half_up(client):
    # 3 shares costing 10.00 total -> 3.3333... per share
    client.post("/transactions", json=buy(quantity="3", price_per_share="3.33", fees="0.01"))
    holding = client.get("/holdings").json()["holdings"][0]
    assert holding["total_cost"] == "10.00"
    assert holding["average_cost"] == "3.33"
    # 8 shares costing 1.00 total -> 0.125 per share, rounds up to 0.13
    client.post(
        "/transactions", json=buy(symbol="XYZ", quantity="8", price_per_share="0.12", fees="0.04")
    )
    xyz = client.get("/holdings").json()["holdings"][1]
    assert xyz["total_cost"] == "1.00"
    assert xyz["average_cost"] == "0.13"


def test_holdings_average_cost_not_double_rounded(client):
    # total cost 0.125 * 2 = 0.25 unrounded; avg from unrounded cost = 0.125 -> 0.13
    client.post("/transactions", json=buy(quantity="0.5", price_per_share="0.25"))
    holding = client.get("/holdings").json()["holdings"][0]
    assert holding["total_cost"] == "0.13"
    assert holding["average_cost"] == "0.25"


def test_holdings_fractional_quantities(client):
    client.post("/transactions", json=buy(quantity="2.5", price_per_share="100"))
    client.post("/transactions", json=buy(quantity="2.5", price_per_share="200", fees="1"))
    holding = client.get("/holdings").json()["holdings"][0]
    assert Decimal(holding["quantity"]) == Decimal("5")
    assert holding["total_cost"] == "751.00"
    assert holding["average_cost"] == "150.20"


def dividend(**overrides):
    payload = {
        "symbol": "AAPL",
        "amount": "12.5",
        "pay_date": (TODAY - timedelta(days=1)).isoformat(),
    }
    payload.update(overrides)
    return payload


def test_dividends_list_starts_empty(client):
    resp = client.get("/dividends")
    assert resp.status_code == 200
    assert resp.json() == []


def test_create_dividend_without_note(client):
    resp = client.post("/dividends", json=dividend())
    assert resp.status_code == 201
    assert resp.json() == {
        "id": 1,
        "symbol": "AAPL",
        "amount": "12.50",
        "pay_date": (TODAY - timedelta(days=1)).isoformat(),
        "note": None,
    }


def test_create_dividend_with_note_and_lowercase_symbol(client):
    resp = client.post("/dividends", json=dividend(symbol=" brk.b ", note="Q3 payout"))
    assert resp.status_code == 201
    body = resp.json()
    assert body["symbol"] == "BRK.B"
    assert body["note"] == "Q3 payout"


def test_dividend_amount_rounding_and_formatting(client):
    assert client.post("/dividends", json=dividend(amount=10)).json()["amount"] == "10.00"
    assert client.post("/dividends", json=dividend(amount="0.005")).json()["amount"] == "0.01"
    assert client.post("/dividends", json=dividend(amount="1.234")).json()["amount"] == "1.23"


def test_dividend_models_use_decimal():
    for model in (DividendIn, Dividend):
        assert model.model_fields["amount"].annotation is Decimal
    assert isinstance(DividendIn(**dividend()).amount, Decimal)


@pytest.mark.parametrize("amount", ["0", 0, "-1", -0.5])
def test_dividend_non_positive_amount_returns_422(client, amount):
    assert client.post("/dividends", json=dividend(amount=amount)).status_code == 422


def test_dividend_huge_amount_returns_422(client):
    assert client.post("/dividends", json=dividend(amount="1e40")).status_code == 422


@pytest.mark.parametrize("symbol", ["", "   ", "ABCDEFGHIJK", "AA PL", "AAPL$", 123])
def test_dividend_invalid_symbol_returns_422(client, symbol):
    assert client.post("/dividends", json=dividend(symbol=symbol)).status_code == 422


@pytest.mark.parametrize("field", ["symbol", "amount", "pay_date"])
def test_dividend_missing_required_field_returns_422(client, field):
    payload = dividend()
    del payload[field]
    assert client.post("/dividends", json=payload).status_code == 422


def test_dividend_future_pay_date_returns_422(client):
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    assert client.post("/dividends", json=dividend(pay_date=tomorrow)).status_code == 422


def test_dividend_today_pay_date_accepted(client):
    resp = client.post("/dividends", json=dividend(pay_date=TODAY.isoformat()))
    assert resp.status_code == 201


def test_dividend_note_too_long_returns_422(client):
    assert client.post("/dividends", json=dividend(note="x" * 501)).status_code == 422
    assert client.post("/dividends", json=dividend(note="x" * 500)).status_code == 201


def test_dividends_sorted_newest_pay_date_first_with_id_tiebreak(client):
    d = lambda days: (TODAY - timedelta(days=days)).isoformat()  # noqa: E731
    client.post("/dividends", json=dividend(pay_date=d(10)))  # id 1
    client.post("/dividends", json=dividend(pay_date=d(1)))  # id 2
    client.post("/dividends", json=dividend(pay_date=d(5)))  # id 3
    client.post("/dividends", json=dividend(pay_date=d(1)))  # id 4
    assert [x["id"] for x in client.get("/dividends").json()] == [4, 2, 3, 1]


def test_dividends_filter_by_symbol(client):
    client.post("/dividends", json=dividend(symbol="AAPL"))
    client.post("/dividends", json=dividend(symbol="MSFT"))
    client.post("/dividends", json=dividend(symbol="AAPL"))
    resp = client.get("/dividends", params={"symbol": "AAPL"})
    assert [x["id"] for x in resp.json()] == [3, 1]
    resp = client.get("/dividends", params={"symbol": " msft "})
    assert [x["id"] for x in resp.json()] == [2]
    assert client.get("/dividends", params={"symbol": "XYZ"}).json() == []


def test_holdings_total_dividends_per_symbol(client):
    client.post("/transactions", json=buy(symbol="AAPL"))
    client.post("/transactions", json=buy(symbol="MSFT"))
    client.post("/dividends", json=dividend(symbol="AAPL", amount="1.10"))
    client.post("/dividends", json=dividend(symbol="aapl", amount="2.255"))
    body = client.get("/holdings").json()
    rows = {h["symbol"]: h["total_dividends"] for h in body["holdings"]}
    assert rows == {"AAPL": "3.36", "MSFT": "0.00"}
    assert body["total_dividends"] == "3.36"
    assert body["total_invested"] == "3000.00"


def test_holdings_total_dividends_includes_symbols_without_holding(client):
    client.post("/transactions", json=buy(symbol="AAPL"))
    client.post("/dividends", json=dividend(symbol="AAPL", amount="5"))
    client.post("/dividends", json=dividend(symbol="KO", amount="2.50"))
    body = client.get("/holdings").json()
    assert [h["symbol"] for h in body["holdings"]] == ["AAPL"]
    assert body["holdings"][0]["total_dividends"] == "5.00"
    assert body["total_dividends"] == "7.50"


def test_holdings_dividends_only_portfolio(client):
    client.post("/dividends", json=dividend(symbol="KO", amount="0.4"))
    assert client.get("/holdings").json() == {
        "holdings": [],
        "total_invested": "0.00",
        "total_market_value": "0.00",
        "total_unrealized_pl": "0.00",
        "total_dividends": "0.40",
    }


def test_holdings_dividends_and_prices_together(client):
    client.post("/transactions", json=buy())
    client.put("/prices/AAPL", json={"price": "165"})
    client.post("/dividends", json=dividend(amount="3"))
    body = client.get("/holdings").json()
    holding = body["holdings"][0]
    assert holding["total_dividends"] == "3.00"
    assert holding["unrealized_pl"] == "150.00"
    assert body["total_dividends"] == "3.00"
    assert body["total_unrealized_pl"] == "150.00"


def test_put_price(client):
    resp = client.put("/prices/AAPL", json={"price": "155"})
    assert resp.status_code == 200
    assert resp.json() == {"symbol": "AAPL", "price": "155.00"}


def test_put_price_normalizes_symbol_and_rounds_half_up(client):
    resp = client.put("/prices/%20brk.b%20", json={"price": "1.005"})
    assert resp.status_code == 200
    assert resp.json() == {"symbol": "BRK.B", "price": "1.01"}


def test_put_price_for_symbol_without_holdings(client):
    assert client.put("/prices/XYZ", json={"price": "10"}).status_code == 200
    body = client.get("/holdings").json()
    assert body["holdings"] == []
    assert body["total_market_value"] == "0.00"


@pytest.mark.parametrize("payload", [{"price": "0"}, {"price": "-1"}, {"price": "abc"}, {}])
def test_put_invalid_price_returns_422(client, payload):
    assert client.put("/prices/AAPL", json=payload).status_code == 422


def test_put_huge_price_returns_422(client):
    assert client.put("/prices/AAPL", json={"price": "1e40"}).status_code == 422


@pytest.mark.parametrize("symbol", ["ABCDEFGHIJK", "AAPL$", "AA%20PL", "%20%20"])
def test_put_price_invalid_symbol_returns_422(client, symbol):
    assert client.put(f"/prices/{symbol}", json={"price": "10"}).status_code == 422


def test_put_price_overwrites(client):
    client.post("/transactions", json=buy())
    client.put("/prices/AAPL", json={"price": "155"})
    resp = client.put("/prices/aapl", json={"price": "170"})
    assert resp.json() == {"symbol": "AAPL", "price": "170.00"}
    holding = client.get("/holdings").json()["holdings"][0]
    assert holding["current_price"] == "170.00"


def test_holdings_unpriced_fields_are_null(client):
    client.post("/transactions", json=buy())
    resp = client.get("/holdings")
    assert resp.status_code == 200
    holding = resp.json()["holdings"][0]
    for field in ("current_price", "market_value", "unrealized_pl", "unrealized_pl_percent"):
        assert holding[field] is None


def test_holdings_unrealized_gain(client):
    client.post("/transactions", json=buy())
    client.put("/prices/AAPL", json={"price": "165"})
    body = client.get("/holdings").json()
    holding = body["holdings"][0]
    assert holding["current_price"] == "165.00"
    assert holding["market_value"] == "1650.00"
    assert holding["unrealized_pl"] == "150.00"
    assert holding["unrealized_pl_percent"] == "10.00"
    assert body["total_market_value"] == "1650.00"
    assert body["total_unrealized_pl"] == "150.00"


def test_holdings_unrealized_loss(client):
    client.post("/transactions", json=buy())
    client.put("/prices/AAPL", json={"price": "135"})
    holding = client.get("/holdings").json()["holdings"][0]
    assert holding["market_value"] == "1350.00"
    assert holding["unrealized_pl"] == "-150.00"
    assert holding["unrealized_pl_percent"] == "-10.00"


def test_holdings_unrealized_pl_includes_fees(client):
    client.post("/transactions", json=buy(fees="5"))
    client.put("/prices/AAPL", json={"price": "150"})
    holding = client.get("/holdings").json()["holdings"][0]
    assert holding["market_value"] == "1500.00"
    assert holding["unrealized_pl"] == "-5.00"
    assert holding["unrealized_pl_percent"] == "-0.33"


def test_holdings_percent_rounds_half_up(client):
    # cost 8.00, price gives pl 0.01 -> 0.125% -> 0.13
    client.post("/transactions", json=buy(quantity="1", price_per_share="8"))
    client.put("/prices/AAPL", json={"price": "8.01"})
    holding = client.get("/holdings").json()["holdings"][0]
    assert holding["unrealized_pl"] == "0.01"
    assert holding["unrealized_pl_percent"] == "0.13"


def test_holdings_pl_uses_unrounded_cost(client):
    # unrounded cost 0.125 (shown as 0.13); price 0.25 -> value 0.125, pl 0.00
    client.post("/transactions", json=buy(quantity="0.5", price_per_share="0.25"))
    client.put("/prices/AAPL", json={"price": "0.25"})
    holding = client.get("/holdings").json()["holdings"][0]
    assert holding["total_cost"] == "0.13"
    assert holding["market_value"] == "0.13"
    assert holding["unrealized_pl"] == "0.00"
    assert holding["unrealized_pl_percent"] == "0.00"


def test_holdings_totals_only_sum_priced_holdings(client):
    client.post("/transactions", json=buy(symbol="AAPL"))
    client.post("/transactions", json=buy(symbol="MSFT", quantity="2", price_per_share="300"))
    client.post("/transactions", json=buy(symbol="GOOG", quantity="1", price_per_share="100"))
    client.put("/prices/AAPL", json={"price": "160"})
    client.put("/prices/MSFT", json={"price": "250"})
    body = client.get("/holdings").json()
    goog = next(h for h in body["holdings"] if h["symbol"] == "GOOG")
    assert goog["market_value"] is None
    assert body["total_invested"] == "2200.00"
    assert body["total_market_value"] == "2100.00"
    assert body["total_unrealized_pl"] == "0.00"


def test_holdings_totals_zero_when_no_prices(client):
    client.post("/transactions", json=buy())
    body = client.get("/holdings").json()
    assert body["total_market_value"] == "0.00"
    assert body["total_unrealized_pl"] == "0.00"


def test_prices_reset_between_tests_part_one(client):
    client.put("/prices/AAPL", json={"price": "999"})


def test_prices_reset_between_tests_part_two(client):
    client.post("/transactions", json=buy())
    assert client.get("/holdings").json()["holdings"][0]["current_price"] is None


def test_reset_store_clears_prices(client):
    from app import portfolio

    client.put("/prices/AAPL", json={"price": "10"})
    assert portfolio._prices
    portfolio.reset_store()
    assert portfolio._prices == {}


def test_holdings_reflect_sells_at_average_cost(client):
    client.post("/transactions", json=buy(quantity="10", price_per_share="100", fees="10"))
    client.post("/transactions", json=sell(quantity="4", price_per_share="120", fees="5"))
    client.post("/transactions", json=buy(symbol="MSFT", quantity="1", price_per_share="50"))
    client.post("/transactions", json=sell(symbol="MSFT", quantity="1", price_per_share="60"))
    body = client.get("/holdings").json()
    assert body["holdings"] == [
        {
            "symbol": "AAPL",
            "quantity": "6",
            "average_cost": "101.00",
            "total_cost": "606.00",
            "total_dividends": "0.00",
            "current_price": None,
            "market_value": None,
            "unrealized_pl": None,
            "unrealized_pl_percent": None,
        }
    ]
    assert body["total_invested"] == "606.00"
    assert body["total_dividends"] == "0.00"


def test_holdings_unrealized_pl_after_sell_uses_remaining_cost(client):
    client.post("/transactions", json=buy(quantity="10", price_per_share="100", fees="10"))
    client.post("/transactions", json=sell(quantity="4", price_per_share="120", fees="5"))
    client.put("/prices/AAPL", json={"price": "111.10"})
    body = client.get("/holdings").json()
    holding = body["holdings"][0]
    assert holding["market_value"] == "666.60"
    assert holding["unrealized_pl"] == "60.60"
    assert holding["unrealized_pl_percent"] == "10.00"
    assert body["total_market_value"] == "666.60"
    assert body["total_unrealized_pl"] == "60.60"
