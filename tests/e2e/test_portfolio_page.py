"""End-to-end tests of the portfolio web page at GET /, with screenshot evidence."""

from datetime import date, timedelta

import httpx
from playwright.sync_api import expect

TRADE_DATE = (date.today() - timedelta(days=7)).isoformat()


def seed_trade(base_url, symbol, quantity, price, type_="buy", fees="0"):
    resp = httpx.post(
        base_url + "/transactions",
        json={
            "type": type_,
            "symbol": symbol,
            "quantity": quantity,
            "price_per_share": price,
            "fees": fees,
            "trade_date": TRADE_DATE,
        },
    )
    assert resp.status_code == 201, resp.text


def seed_price(base_url, symbol, price):
    resp = httpx.put(f"{base_url}/prices/{symbol}", json={"price": price})
    assert resp.status_code == 200, resp.text


def open_page(page, base_url):
    page.goto(base_url + "/")
    page.wait_for_selector("body[data-loaded='true']")


def row(page, symbol):
    return page.locator(f"#holdings-body tr[data-symbol='{symbol}']")


def field(page, symbol, name):
    return row(page, symbol).locator(f"td[data-field='{name}']")


def test_holdings_table_shows_each_position(page, live_server, evidence):
    seed_trade(live_server, "AAPL", "10", "150.00")
    seed_trade(live_server, "MSFT", "5", "300.00")
    seed_price(live_server, "AAPL", "170.00")
    seed_price(live_server, "MSFT", "280.00")

    open_page(page, live_server)

    expect(page.locator("#holdings-table")).to_be_visible()
    headers = page.locator("#holdings-table thead th").all_inner_texts()
    assert [h.lower() for h in headers] == [
        "symbol",
        "quantity",
        "average cost",
        "current price",
        "market value",
        "unrealized p/l",
    ]
    expect(page.locator("#holdings-body tr")).to_have_count(2)
    expect(field(page, "AAPL", "quantity")).to_have_text("10")
    expect(field(page, "AAPL", "average_cost")).to_have_text("150.00")
    expect(field(page, "AAPL", "current_price")).to_have_text("170.00")
    expect(field(page, "AAPL", "market_value")).to_have_text("1700.00")
    expect(field(page, "AAPL", "unrealized_pl")).to_have_text("200.00")
    expect(field(page, "MSFT", "unrealized_pl")).to_have_text("-100.00")
    evidence.page(
        page,
        "Opening / shows a holdings table with symbol, quantity, average cost, current price, "
        "market value and unrealized profit/loss for each position",
    )


def test_page_shows_portfolio_totals(page, live_server, evidence):
    seed_trade(live_server, "AAPL", "10", "150.00")
    seed_trade(live_server, "MSFT", "5", "300.00")
    seed_price(live_server, "AAPL", "170.00")
    seed_price(live_server, "MSFT", "320.00")

    open_page(page, live_server)

    expect(page.locator("#total-invested")).to_have_text("3000.00")
    expect(page.locator("#total-market-value")).to_have_text("3300.00")
    expect(page.locator("#total-unrealized-pl")).to_have_text("300.00")
    evidence.page(
        page,
        "The page shows portfolio totals: total invested, total market value and total "
        "unrealized profit/loss",
    )


def test_empty_state_without_transactions(page, live_server, evidence):
    open_page(page, live_server)

    expect(page.locator("#holdings-empty")).to_be_visible()
    expect(page.locator("#holdings-table")).to_be_hidden()
    evidence.page(
        page,
        "With no transactions, the page shows an empty state message instead of an empty table",
    )


def test_record_trade_form_updates_holdings_without_reload(page, live_server, evidence):
    open_page(page, live_server)
    page.evaluate("window.__noReload = true")

    page.select_option("#trade-type", "buy")
    page.fill("#trade-symbol", "nvda")
    page.fill("#trade-quantity", "4")
    page.fill("#trade-price", "100")
    page.fill("#trade-fees", "2")
    page.fill("#trade-date", TRADE_DATE)
    page.click("#trade-submit")

    expect(row(page, "NVDA")).to_be_visible()
    expect(field(page, "NVDA", "quantity")).to_have_text("4")
    expect(field(page, "NVDA", "average_cost")).to_have_text("100.50")
    expect(page.locator("#total-invested")).to_have_text("402.00")

    page.select_option("#trade-type", "sell")
    page.fill("#trade-quantity", "1")
    page.fill("#trade-price", "120")
    page.fill("#trade-fees", "0")
    page.click("#trade-submit")

    expect(field(page, "NVDA", "quantity")).to_have_text("3")
    expect(page.locator("#realized-total")).to_have_text("19.50")
    expect(page.locator("#message")).to_be_hidden()
    assert page.evaluate("window.__noReload") is True
    evidence.page(
        page,
        "Submitting the record trade form (buy or sell, symbol, quantity, price, fees, date) "
        "adds the trade and the holdings table updates without a page reload",
    )


def test_invalid_trade_shows_api_error(page, live_server, evidence):
    seed_trade(live_server, "AAPL", "5", "150.00")
    open_page(page, live_server)

    page.select_option("#trade-type", "sell")
    page.fill("#trade-symbol", "AAPL")
    page.fill("#trade-quantity", "6")
    page.fill("#trade-price", "160")
    page.fill("#trade-date", TRADE_DATE)
    page.click("#trade-submit")

    expect(page.locator("#message")).to_be_visible()
    expect(page.locator("#message")).to_have_text("Cannot sell 6 AAPL: only 5 held")
    expect(page.locator("#holdings-body tr")).to_have_count(1)
    expect(field(page, "AAPL", "quantity")).to_have_text("5")
    assert httpx.get(live_server + "/holdings").json()["holdings"][0]["quantity"] == "5"
    evidence.page(
        page,
        "An invalid trade (for example selling more shares than held) shows the API's error "
        "message on the page and does not change the holdings",
    )


def test_validation_error_detail_is_shown(page, live_server):
    open_page(page, live_server)

    page.fill("#trade-symbol", "AAPL")
    page.fill("#trade-quantity", "-1")
    page.fill("#trade-price", "10")
    page.fill("#trade-date", TRADE_DATE)
    page.click("#trade-submit")

    expect(page.locator("#message")).to_contain_text("greater than 0")
    expect(page.locator("#holdings-empty")).to_be_visible()


def test_setting_price_updates_market_value(page, live_server, evidence):
    seed_trade(live_server, "AAPL", "10", "150.00")
    open_page(page, live_server)
    expect(field(page, "AAPL", "market_value")).to_have_text("—")

    page.fill("#price-symbol", "AAPL")
    page.fill("#price-value", "140")
    page.click("#price-submit")

    expect(field(page, "AAPL", "current_price")).to_have_text("140.00")
    expect(field(page, "AAPL", "market_value")).to_have_text("1400.00")
    expect(field(page, "AAPL", "unrealized_pl")).to_have_text("-100.00")
    expect(field(page, "AAPL", "unrealized_pl")).to_have_class("num loss")
    evidence.page(
        page,
        "Setting a current price for a symbol from the page updates its market value and "
        "unrealized profit/loss",
    )


def test_page_shows_realized_profit_loss(page, live_server, evidence):
    seed_trade(live_server, "AAPL", "10", "100.00")
    seed_trade(live_server, "AAPL", "4", "130.00", type_="sell")
    seed_trade(live_server, "MSFT", "10", "200.00")
    seed_trade(live_server, "MSFT", "2", "190.00", type_="sell")

    open_page(page, live_server)

    realized = page.locator("#realized-body")
    expect(realized.locator("tr")).to_have_count(2)
    expect(realized.locator("tr[data-symbol='AAPL'] td[data-field='realized_pl']")).to_have_text(
        "120.00"
    )
    expect(realized.locator("tr[data-symbol='MSFT'] td[data-field='realized_pl']")).to_have_text(
        "-20.00"
    )
    expect(page.locator("#realized-total")).to_have_text("100.00")
    evidence.page(page, "The page shows realized profit/loss per symbol and in total")


def test_profits_green_losses_red_two_decimals(page, live_server, evidence):
    seed_trade(live_server, "AAPL", "3", "10.333")
    seed_trade(live_server, "MSFT", "2", "50")
    seed_price(live_server, "AAPL", "12.5")
    seed_price(live_server, "MSFT", "45")

    open_page(page, live_server)

    gain = field(page, "AAPL", "unrealized_pl")
    loss = field(page, "MSFT", "unrealized_pl")
    expect(gain).to_have_text("6.51")
    expect(loss).to_have_text("-10.00")
    expect(field(page, "AAPL", "average_cost")).to_have_text("10.33")
    expect(field(page, "AAPL", "current_price")).to_have_text("12.50")
    assert gain.evaluate("el => getComputedStyle(el).color") == "rgb(0, 128, 0)"
    assert loss.evaluate("el => getComputedStyle(el).color") == "rgb(255, 0, 0)"
    assert "profit" in gain.get_attribute("class")
    assert "loss" in loss.get_attribute("class")
    evidence.page(
        page,
        "Profits are shown in green and losses in red, with money formatted to 2 decimals",
    )
