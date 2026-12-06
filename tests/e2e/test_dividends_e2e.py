"""End-to-end checks of the dividends API, with screenshot evidence."""

from datetime import date, timedelta

TODAY = date.today()


def dividend(symbol="AAPL", amount="12.50", pay_date=None, note=None):
    payload = {"symbol": symbol, "amount": amount, "pay_date": (pay_date or TODAY).isoformat()}
    if note is not None:
        payload["note"] = note
    return payload


def buy(symbol="AAPL"):
    return {
        "type": "buy",
        "symbol": symbol,
        "quantity": "10",
        "price_per_share": "150.00",
        "trade_date": TODAY.isoformat(),
    }


CREATE = (
    "POST /dividends with a valid {symbol, amount, pay_date, note} returns 201 and the stored "
    "dividend: id, the uppercase-normalised symbol, amount as a 2-decimal string (rounded "
    "half-up), pay_date and note. note is optional and defaults to null."
)
INVALID = (
    "POST /dividends returns 422 when amount is 0 or negative, when symbol is missing or "
    "invalid, when pay_date is missing or in the future, or when note is longer than 500 "
    "characters."
)
LIST = (
    "GET /dividends lists all recorded dividends, newest pay_date first with ties broken by id "
    "descending, and returns [] when there are none."
)
FILTER = (
    "GET /dividends?symbol=XYZ returns only dividends for that symbol, ignoring case. An "
    "unknown symbol returns []."
)
ROW_TOTAL = (
    "Each row in GET /holdings has a total_dividends field: the sum of that symbol's dividends "
    'as a 2-decimal string, or "0.00" if there are none.'
)
OVERALL_TOTAL = (
    "The GET /holdings response has a top-level total_dividends field: the sum of all recorded "
    'dividends as a 2-decimal string. An empty portfolio returns total_dividends "0.00".'
)


def test_create_dividend(page, evidence):
    resp = evidence.api(
        page, CREATE, "POST", "/dividends", json=dividend(symbol="aapl", amount="1.005", note="Q3")
    )
    assert resp.status_code == 201
    assert resp.json() == {
        "id": 1,
        "symbol": "AAPL",
        "amount": "1.01",
        "pay_date": TODAY.isoformat(),
        "note": "Q3",
    }
    resp = evidence.api(page, CREATE, "POST", "/dividends", json=dividend(symbol="msft"))
    assert resp.status_code == 201
    assert resp.json()["note"] is None
    assert resp.json()["amount"] == "12.50"


def test_invalid_dividends_are_rejected(page, evidence):
    cases = [
        dividend(amount="0"),
        dividend(amount="-5"),
        {"amount": "1.00", "pay_date": TODAY.isoformat()},
        dividend(symbol="AA PL"),
        {"symbol": "AAPL", "amount": "1.00"},
        dividend(pay_date=TODAY + timedelta(days=1)),
        dividend(note="x" * 501),
    ]
    for payload in cases:
        resp = evidence.api(page, INVALID, "POST", "/dividends", json=payload)
        assert resp.status_code == 422


def test_list_dividends_sorted(page, evidence):
    resp = evidence.api(page, LIST, "GET", "/dividends")
    assert resp.json() == []
    older = TODAY - timedelta(days=10)
    for pay_date in (older, TODAY, older):
        evidence.api(
            page, "Setup: record a dividend", "POST", "/dividends", json=dividend(pay_date=pay_date)
        )
    resp = evidence.api(page, LIST, "GET", "/dividends")
    assert resp.status_code == 200
    assert [d["id"] for d in resp.json()] == [2, 3, 1]


def test_filter_dividends_by_symbol(page, evidence):
    evidence.api(page, "Setup: AAPL dividend", "POST", "/dividends", json=dividend("AAPL"))
    evidence.api(page, "Setup: MSFT dividend", "POST", "/dividends", json=dividend("MSFT"))
    resp = evidence.api(page, FILTER, "GET", "/dividends?symbol=aapl")
    assert [d["symbol"] for d in resp.json()] == ["AAPL"]
    resp = evidence.api(page, FILTER, "GET", "/dividends?symbol=XYZ")
    assert resp.json() == []


def test_holdings_show_dividend_totals(page, evidence):
    resp = evidence.api(page, OVERALL_TOTAL, "GET", "/holdings")
    assert resp.json()["total_dividends"] == "0.00"
    for symbol in ("AAPL", "MSFT"):
        evidence.api(page, f"Setup: buy {symbol}", "POST", "/transactions", json=buy(symbol))
    evidence.api(page, "Setup: dividend", "POST", "/dividends", json=dividend("AAPL", "10.10"))
    evidence.api(page, "Setup: dividend", "POST", "/dividends", json=dividend("AAPL", "0.40"))
    evidence.api(page, "Setup: dividend", "POST", "/dividends", json=dividend("KO", "2.25"))
    resp = evidence.api(page, ROW_TOTAL, "GET", "/holdings")
    body = resp.json()
    by_symbol = {h["symbol"]: h["total_dividends"] for h in body["holdings"]}
    assert by_symbol == {"AAPL": "10.50", "MSFT": "0.00"}
    resp = evidence.api(page, OVERALL_TOTAL, "GET", "/holdings")
    assert resp.json()["total_dividends"] == "12.75"
