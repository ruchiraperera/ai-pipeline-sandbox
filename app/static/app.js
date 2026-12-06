"use strict";

const PLACEHOLDER = "—";

// Format a decimal string from the API to exactly 2 decimals, without float arithmetic.
function formatMoney(value) {
  if (value === null || value === undefined) return PLACEHOLDER;
  const text = String(value);
  const negative = text.startsWith("-");
  const [whole, frac = ""] = (negative ? text.slice(1) : text).split(".");
  return (negative ? "-" : "") + (whole || "0") + "." + (frac + "00").slice(0, 2);
}

function signClass(value) {
  if (value === null || value === undefined) return "";
  const text = String(value);
  if (/^-/.test(text) && /[1-9]/.test(text)) return "loss";
  if (/[1-9]/.test(text)) return "profit";
  return "";
}

function errorMessage(body, status) {
  const detail = body && body.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; ");
  return "Request failed (" + status + ")";
}

function showMessage(text, ok) {
  const el = document.getElementById("message");
  el.textContent = text;
  el.className = ok ? "message ok" : "message";
  el.hidden = !text;
}

function cell(text, cls) {
  const td = document.createElement("td");
  td.textContent = text;
  if (cls) td.className = cls;
  return td;
}

function setMoney(id, value, colored = true) {
  const el = document.getElementById(id);
  el.textContent = formatMoney(value);
  el.className = colored ? signClass(value) : "";
}

async function request(method, url, body) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const resp = await fetch(url, options);
  const data = await resp.json().catch(() => null);
  if (!resp.ok) throw new Error(errorMessage(data, resp.status));
  return data;
}

function renderHoldings(summary) {
  const tbody = document.getElementById("holdings-body");
  tbody.replaceChildren();
  for (const h of summary.holdings) {
    const tr = document.createElement("tr");
    tr.dataset.symbol = h.symbol;
    tr.append(
      cell(h.symbol),
      cell(h.quantity),
      cell(formatMoney(h.average_cost)),
      cell(formatMoney(h.current_price)),
      cell(formatMoney(h.market_value)),
      cell(formatMoney(h.unrealized_pl), signClass(h.unrealized_pl)),
    );
    tbody.append(tr);
  }
  const empty = summary.holdings.length === 0;
  document.getElementById("holdings-table").hidden = empty;
  document.getElementById("holdings-empty").hidden = !empty;
  setMoney("total-invested", summary.total_invested, false);
  setMoney("total-market-value", summary.total_market_value, false);
  setMoney("total-unrealized-pl", summary.total_unrealized_pl);
}

function renderRealized(summary) {
  const tbody = document.getElementById("realized-body");
  tbody.replaceChildren();
  for (const row of summary.symbols) {
    const tr = document.createElement("tr");
    tr.dataset.symbol = row.symbol;
    tr.append(cell(row.symbol), cell(formatMoney(row.realized_pl), signClass(row.realized_pl)));
    tbody.append(tr);
  }
  const empty = summary.symbols.length === 0;
  document.getElementById("realized-table").hidden = empty;
  document.getElementById("realized-empty").hidden = !empty;
  setMoney("realized-total", summary.total);
}

async function refresh() {
  const [holdings, realized] = await Promise.all([
    request("GET", "/holdings"),
    request("GET", "/holdings/realized"),
  ]);
  renderHoldings(holdings);
  renderRealized(realized);
}

function localToday() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return now.getFullYear() + "-" + pad(now.getMonth() + 1) + "-" + pad(now.getDate());
}

async function onTradeSubmit(event) {
  event.preventDefault();
  const form = event.target;
  const data = Object.fromEntries(new FormData(form));
  if (!data.fees) data.fees = "0";
  try {
    const tx = await request("POST", "/transactions", data);
    showMessage("Recorded " + tx.type + " of " + tx.quantity + " " + tx.symbol + ".", true);
    await refresh();
  } catch (err) {
    showMessage(err.message, false);
  }
}

async function onPriceSubmit(event) {
  event.preventDefault();
  const symbol = document.getElementById("price-symbol").value.trim();
  const price = document.getElementById("price-value").value.trim();
  try {
    const result = await request("PUT", "/prices/" + encodeURIComponent(symbol), { price });
    showMessage("Price for " + result.symbol + " set to " + formatMoney(result.price) + ".", true);
    await refresh();
  } catch (err) {
    showMessage(err.message, false);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("trade-date").value = localToday();
  document.getElementById("trade-form").addEventListener("submit", onTradeSubmit);
  document.getElementById("price-form").addEventListener("submit", onPriceSubmit);
  refresh().catch((err) => showMessage(err.message, false));
});
