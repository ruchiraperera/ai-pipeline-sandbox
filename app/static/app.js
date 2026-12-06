"use strict";

(function () {
  const $ = (id) => document.getElementById(id);

  // Format a money string from the API to 2 decimals without float rounding.
  function formatMoney(value) {
    if (value === null || value === undefined || value === "") {
      return "—";
    }
    const text = String(value);
    const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(text);
    if (!match) {
      return text;
    }
    const decimals = ((match[3] || "") + "00").slice(0, 2);
    return match[1] + match[2] + "." + decimals;
  }

  function signClass(value) {
    if (value === null || value === undefined) {
      return "";
    }
    const text = String(value);
    if (/^-/.test(text) && /[1-9]/.test(text)) {
      return "loss";
    }
    if (/[1-9]/.test(text)) {
      return "profit";
    }
    return "";
  }

  function setMoney(el, value, colored) {
    el.textContent = formatMoney(value);
    el.classList.remove("profit", "loss");
    if (colored) {
      const cls = signClass(value);
      if (cls) {
        el.classList.add(cls);
      }
    }
  }

  function cell(row, value, options) {
    const td = document.createElement("td");
    const opts = options || {};
    if (opts.num) {
      td.className = "num";
    }
    if (opts.money) {
      setMoney(td, value, opts.colored);
    } else {
      td.textContent = value;
    }
    if (opts.field) {
      td.dataset.field = opts.field;
    }
    row.appendChild(td);
    return td;
  }

  function showMessage(text) {
    const box = $("message");
    box.textContent = text;
    box.hidden = false;
  }

  function clearMessage() {
    const box = $("message");
    box.textContent = "";
    box.hidden = true;
  }

  async function errorText(response) {
    try {
      const body = await response.json();
      const detail = body && body.detail;
      if (typeof detail === "string") {
        return detail;
      }
      if (Array.isArray(detail)) {
        return detail.map((d) => (d && d.msg) || String(d)).join("; ");
      }
    } catch (e) {
      // fall through to the generic message
    }
    return "Request failed (" + response.status + ")";
  }

  function renderHoldings(data) {
    const body = $("holdings-body");
    body.replaceChildren();
    const holdings = data.holdings || [];
    for (const h of holdings) {
      const tr = document.createElement("tr");
      tr.dataset.symbol = h.symbol;
      cell(tr, h.symbol, { field: "symbol" });
      cell(tr, h.quantity, { num: true, field: "quantity" });
      cell(tr, h.average_cost, { num: true, money: true, field: "average_cost" });
      cell(tr, h.current_price, { num: true, money: true, field: "current_price" });
      cell(tr, h.market_value, { num: true, money: true, field: "market_value" });
      cell(tr, h.unrealized_pl, {
        num: true,
        money: true,
        colored: true,
        field: "unrealized_pl",
      });
      body.appendChild(tr);
    }
    const empty = holdings.length === 0;
    $("holdings-table").hidden = empty;
    $("holdings-empty").hidden = !empty;

    setMoney($("total-invested"), data.total_invested, false);
    setMoney($("total-market-value"), data.total_market_value, false);
    setMoney($("total-unrealized-pl"), data.total_unrealized_pl, true);
  }

  function renderRealized(data) {
    const body = $("realized-body");
    body.replaceChildren();
    const rows = data.symbols || [];
    for (const r of rows) {
      const tr = document.createElement("tr");
      tr.dataset.symbol = r.symbol;
      cell(tr, r.symbol, { field: "symbol" });
      cell(tr, r.realized_pl, { num: true, money: true, colored: true, field: "realized_pl" });
      body.appendChild(tr);
    }
    const empty = rows.length === 0;
    $("realized-table").hidden = empty;
    $("realized-empty").hidden = !empty;
    setMoney($("realized-total"), data.total, true);
  }

  async function refresh() {
    const [holdingsResp, realizedResp] = await Promise.all([
      fetch("/holdings"),
      fetch("/holdings/realized"),
    ]);
    if (!holdingsResp.ok) {
      showMessage(await errorText(holdingsResp));
      return;
    }
    if (!realizedResp.ok) {
      showMessage(await errorText(realizedResp));
      return;
    }
    renderHoldings(await holdingsResp.json());
    renderRealized(await realizedResp.json());
    document.body.dataset.loaded = "true";
  }

  function localToday() {
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return now.getFullYear() + "-" + pad(now.getMonth() + 1) + "-" + pad(now.getDate());
  }

  async function submitTrade(event) {
    event.preventDefault();
    const payload = {
      type: $("trade-type").value,
      symbol: $("trade-symbol").value.trim(),
      quantity: $("trade-quantity").value.trim(),
      price_per_share: $("trade-price").value.trim(),
      fees: $("trade-fees").value.trim() || "0",
      trade_date: $("trade-date").value,
    };
    let response;
    try {
      response = await fetch("/transactions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } catch (e) {
      showMessage("Network error: could not record the trade");
      return;
    }
    if (!response.ok) {
      showMessage(await errorText(response));
      return;
    }
    clearMessage();
    await refresh();
  }

  async function submitPrice(event) {
    event.preventDefault();
    const symbol = $("price-symbol").value.trim();
    let response;
    try {
      response = await fetch("/prices/" + encodeURIComponent(symbol), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ price: $("price-value").value.trim() }),
      });
    } catch (e) {
      showMessage("Network error: could not set the price");
      return;
    }
    if (!response.ok) {
      showMessage(await errorText(response));
      return;
    }
    clearMessage();
    await refresh();
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("trade-date").value = localToday();
    $("trade-form").addEventListener("submit", submitTrade);
    $("price-form").addEventListener("submit", submitPrice);
    refresh();
  });
})();
