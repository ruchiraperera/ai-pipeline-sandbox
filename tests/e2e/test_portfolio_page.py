"""End-to-end tests for the portfolio page; each saves a screenshot via the evidence fixture."""

from datetime import date, timedelta

from playwright.sync_api import expect

YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


def add_trade(page, base, symbol, quantity, price, type_="buy", fees="0"):
    resp = page.request.post(
        f"{base}/transactions",
        data={
            "type": type_,
            "symbol": symbol,
            "quantity": quantity,
            "price_per_share": price,
            "fees": fees,
            "trade_date": YESTERDAY,
        },
    )
    assert resp.ok, resp.text()


def set_price(page, base, symbol, price):
    assert page.request.put(f"{base}/prices/{symbol}", data={"price": price}).ok


def row(page, symbol):
    return page.locator(f'#holdings-body tr[data-symbol="{symbol}"]')


def test_holdings_table(page, live_server, evidence):
    add_trade(page, live_server, "AAPL", "10", "150")
    add_trade(page, live_server, "MSFT", "5", "300")
    set_price(page, live_server, "AAPL", "170")
    page.goto(live_server)
    expect(page.locator("#holdings-table")).to_be_visible()
    headers = page.locator("#holdings-table th").all_text_contents()
    assert headers == [
        "Symbol",
        "Quantity",
        "Average cost",
        "Current price",
        "Market value",
        "Unrealized P/L",
    ]
    expect(page.locator("#holdings-body tr")).to_have_count(2)
    expect(row(page, "AAPL").locator("td")).to_have_text(
        ["AAPL", "10", "150.00", "170.00", "1700.00", "200.00"]
    )
    expect(row(page, "MSFT").locator("td")).to_have_text(["MSFT", "5", "300.00", "—", "—", "—"])
    evidence.page(
        page,
        (
            "Opening / shows a holdings table with columns for symbol, quantity, average "
            "cost, current price, market value and unrealized P/L, and one row per position "
            "from GET /holdings."
        ),
    )


def test_totals(page, live_server, evidence):
    add_trade(page, live_server, "AAPL", "10", "150")
    add_trade(page, live_server, "MSFT", "5", "300")
    set_price(page, live_server, "AAPL", "140")
    page.goto(live_server)
    expect(page.locator("#total-invested")).to_have_text("3000.00")
    expect(page.locator("#total-market-value")).to_have_text("1400.00")
    expect(page.locator("#total-unrealized-pl")).to_have_text("-100.00")
    evidence.page(
        page,
        (
            "The page shows total invested, total market value and total unrealized P/L, "
            "taken from GET /holdings."
        ),
    )


def test_empty_state(page, live_server, evidence):
    page.goto(live_server)
    expect(page.locator("#holdings-empty")).to_be_visible()
    expect(page.locator("#holdings-table")).to_be_hidden()
    evidence.page(
        page,
        (
            "With no transactions, the page shows an empty-state message and no holdings "
            "table, or a hidden one."
        ),
    )


def test_record_trade_updates_without_reload(page, live_server, evidence):
    page.goto(live_server)
    expect(page.locator("#holdings-empty")).to_be_visible()
    page.evaluate("window.__noReload = true")
    page.select_option("#trade-type", "buy")
    page.fill("#trade-symbol", "aapl")
    page.fill("#trade-quantity", "10")
    page.fill("#trade-price", "150")
    page.fill("#trade-fees", "5")
    page.fill("#trade-date", YESTERDAY)
    page.click("#trade-form button[type=submit]")
    expect(row(page, "AAPL").locator("td").nth(2)).to_have_text("150.50")
    expect(page.locator("#total-invested")).to_have_text("1505.00")
    assert page.evaluate("window.__noReload") is True
    evidence.page(
        page,
        (
            "A record-trade form with type (buy/sell), symbol, quantity, price, fees and date"
            " posts to POST /transactions. On success the holdings table, totals and realized"
            " P/L refresh without a full page reload."
        ),
    )


def test_invalid_trade_shows_error(page, live_server, evidence):
    add_trade(page, live_server, "AAPL", "10", "150")
    page.goto(live_server)
    expect(row(page, "AAPL")).to_be_visible()
    page.select_option("#trade-type", "sell")
    page.fill("#trade-symbol", "AAPL")
    page.fill("#trade-quantity", "20")
    page.fill("#trade-price", "160")
    page.fill("#trade-date", YESTERDAY)
    page.click("#trade-form button[type=submit]")
    expect(page.locator("#message")).to_have_text("Cannot sell 20 AAPL: only 10 held")
    expect(page.locator("#message")).to_have_class("message")
    expect(row(page, "AAPL").locator("td").nth(1)).to_have_text("10")
    expect(page.locator("#holdings-body tr")).to_have_count(1)
    evidence.page(
        page,
        (
            "An invalid trade, such as selling more shares than are held (409), shows the "
            "API's error detail text on the page, and the holdings table is unchanged."
        ),
    )


def test_set_price_updates_values(page, live_server, evidence):
    add_trade(page, live_server, "AAPL", "10", "150")
    page.goto(live_server)
    expect(row(page, "AAPL").locator("td").nth(3)).to_have_text("—")
    page.fill("#price-symbol", "AAPL")
    page.fill("#price-value", "175.5")
    page.click("#price-form button[type=submit]")
    cells = row(page, "AAPL").locator("td")
    expect(cells.nth(3)).to_have_text("175.50")
    expect(cells.nth(4)).to_have_text("1755.00")
    expect(cells.nth(5)).to_have_text("255.00")
    expect(page.locator("#total-market-value")).to_have_text("1755.00")
    evidence.page(
        page,
        (
            "A set-price control for a symbol calls PUT /prices/{symbol}. Afterwards that "
            "symbol's current price, market value and unrealized P/L update on the page "
            "without a reload."
        ),
    )


def test_realized_pl(page, live_server, evidence):
    add_trade(page, live_server, "AAPL", "10", "100")
    add_trade(page, live_server, "AAPL", "4", "125", type_="sell")
    add_trade(page, live_server, "MSFT", "5", "300")
    add_trade(page, live_server, "MSFT", "5", "290", type_="sell")
    page.goto(live_server)
    expect(page.locator("#realized-table")).to_be_visible()
    expect(page.locator('#realized-body tr[data-symbol="AAPL"] td')).to_have_text(
        ["AAPL", "100.00"]
    )
    expect(page.locator('#realized-body tr[data-symbol="MSFT"] td')).to_have_text(
        ["MSFT", "-50.00"]
    )
    expect(page.locator("#realized-total")).to_have_text("50.00")
    evidence.page(
        page,
        "The page shows realized P/L per symbol and in total, from GET /holdings/realized.",
    )


def test_profit_green_loss_red_two_decimals(page, live_server, evidence):
    add_trade(page, live_server, "AAPL", "10", "150")
    add_trade(page, live_server, "MSFT", "3", "100.1")
    set_price(page, live_server, "AAPL", "160")
    set_price(page, live_server, "MSFT", "90")
    page.goto(live_server)
    profit = row(page, "AAPL").locator("td").nth(5)
    loss = row(page, "MSFT").locator("td").nth(5)
    expect(profit).to_have_text("100.00")
    expect(profit).to_have_class("profit")
    expect(loss).to_have_text("-30.30")
    expect(loss).to_have_class("loss")
    assert profit.evaluate("el => getComputedStyle(el).color") == "rgb(46, 125, 50)"
    assert loss.evaluate("el => getComputedStyle(el).color") == "rgb(198, 40, 40)"
    expect(page.locator("#total-unrealized-pl")).to_have_class("profit")
    evidence.page(
        page,
        (
            "Money values are shown with exactly 2 decimals. Positive P/L values are styled "
            "green and negative ones red, using CSS classes such as .profit and .loss."
        ),
    )
