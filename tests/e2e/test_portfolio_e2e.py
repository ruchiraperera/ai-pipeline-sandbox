"""End-to-end checks of the portfolio API, with screenshot evidence (example to copy)."""

from datetime import date


def buy(symbol="AAPL", quantity="10", price="150.00"):
    return {
        "type": "buy",
        "symbol": symbol,
        "quantity": quantity,
        "price_per_share": price,
        "trade_date": date.today().isoformat(),
    }


def test_recording_a_purchase_shows_up_in_holdings(page, evidence):
    resp = evidence.api(
        page, "POST /transactions records a share purchase", "POST", "/transactions", json=buy()
    )
    assert resp.status_code == 201

    resp = evidence.api(
        page, "GET /holdings lists the position with its average cost", "GET", "/holdings"
    )
    assert resp.status_code == 200
    holding = resp.json()["holdings"][0]
    assert holding["symbol"] == "AAPL"
    assert holding["average_cost"] == "150.00"


def test_selling_more_than_held_is_rejected(page, evidence):
    evidence.api(page, "Setup: buy 5 shares", "POST", "/transactions", json=buy(quantity="5"))
    sell = buy(quantity="6") | {"type": "sell"}
    resp = evidence.api(
        page, "Selling more shares than held returns 409", "POST", "/transactions", json=sell
    )
    assert resp.status_code == 409
