"""End-to-end tests with Playwright, and screenshot evidence for PR reviews.

Fixtures:
- ``live_server``: base URL of the app running on a free localhost port.
  Stores are reset before every test.
- ``evidence``: saves screenshots that the AI pipeline publishes in the PR description,
  one or more per acceptance criterion.

      evidence.page(page, "Holdings page lists each symbol")   # screenshot a UI page
      resp = evidence.api(page, "Selling more than held returns 409",
                          "POST", "/transactions", json={...})  # call the API and
      assert resp.status_code == 409                            # screenshot request/response

UI tests: use the ``page`` fixture against ``live_server`` pages. The pipeline's network only
reaches localhost, so pages must not load assets from external CDNs.

Screenshots are only written when ``EVIDENCE_DIR`` is set (the pipeline sets it). Locally:
``EVIDENCE_DIR=/tmp/evidence pytest tests/e2e`` and open the PNGs.
"""

import html
import json
import os
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
import uvicorn

from app.main import app, reset_store
from app.portfolio import reset_store as reset_portfolio_store

CARD_CSS = """
body { font: 14px/1.45 -apple-system, "Segoe UI", Roboto, sans-serif; margin: 0;
       background: #f6f8fa; color: #1f2328; }
.card { margin: 16px; background: #fff; border: 1px solid #d0d7de; border-radius: 8px; }
.head { padding: 10px 14px; border-bottom: 1px solid #d0d7de; }
.crit { font-weight: 600; }
.test { color: #59636e; font-size: 12px; }
.sec { padding: 10px 14px; border-bottom: 1px solid #eaeef2; }
.sec:last-child { border-bottom: none; }
.label { font-size: 12px; font-weight: 600; color: #59636e; text-transform: uppercase; }
.line { font-family: ui-monospace, Menlo, monospace; margin: 4px 0; }
pre { margin: 4px 0 0; padding: 8px; background: #f6f8fa; border-radius: 6px;
      font: 12px/1.4 ui-monospace, Menlo, monospace; white-space: pre-wrap; }
.status { display: inline-block; padding: 1px 8px; border-radius: 10px; font-weight: 600;
          font-family: ui-monospace, Menlo, monospace; }
.ok { background: #dafbe1; color: #116329; } .err { background: #ffebe9; color: #a40e26; }
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def _server_url():
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("test server did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def live_server(_server_url):
    reset_store()
    reset_portfolio_store()
    return _server_url


def _pretty(body: object) -> str:
    if body is None:
        return ""
    if isinstance(body, str | bytes):
        try:
            body = json.loads(body)
        except ValueError:
            return body.decode() if isinstance(body, bytes) else body
    return json.dumps(body, indent=2, ensure_ascii=False)


@dataclass
class Evidence:
    test_id: str
    base_url: str
    out_dir: Path | None
    _count: int = field(default=0, init=False)

    def _save(self, page, criterion: str, kind: str, title: str) -> None:
        if self.out_dir is None:
            return
        self._count += 1
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", self.test_id.split("::")[-1]).strip("-")[:60]
        name = f"{slug}-{self._count}.png"
        page.screenshot(path=str(self.out_dir / name), full_page=True)
        entry = {
            "criterion": criterion,
            "test": self.test_id,
            "file": name,
            "kind": kind,
            "title": title,
        }
        with (self.out_dir / "manifest.jsonl").open("a") as f:
            f.write(json.dumps(entry) + "\n")

    def page(self, page, criterion: str, title: str = "") -> None:
        """Screenshot the current page as evidence for `criterion`."""
        self._save(page, criterion, "ui", title or page.url)

    def api(
        self, page, criterion: str, method: str, path: str, *, json=None, title: str = ""
    ) -> httpx.Response:
        """Call the API, screenshot the request and response, and return the response."""
        resp = httpx.request(method, self.base_url + path, json=json, timeout=10)
        if self.out_dir is not None:
            ok = "ok" if resp.status_code < 400 else "err"
            req_body = f"<pre>{html.escape(_pretty(json))}</pre>" if json is not None else ""
            page.set_content(f"""<!doctype html><html><head><style>{CARD_CSS}</style></head>
            <body><div class="card">
              <div class="head"><div class="crit">{html.escape(criterion)}</div>
                <div class="test">{html.escape(self.test_id)}</div></div>
              <div class="sec"><div class="label">Request</div>
                <div class="line">{html.escape(method)} {html.escape(path)}</div>{req_body}</div>
              <div class="sec"><div class="label">Response</div>
                <div class="line"><span class="status {ok}">{resp.status_code}</span>
                  {html.escape(resp.reason_phrase)}</div>
                <pre>{html.escape(_pretty(resp.content)) or "(empty)"}</pre></div>
            </div></body></html>""")
            self._save(page, criterion, "api", title or f"{method} {path}")
        return resp


@pytest.fixture
def evidence(request, live_server):
    out = os.environ.get("EVIDENCE_DIR")
    out_dir = Path(out) if out else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
    return Evidence(request.node.nodeid, live_server, out_dir)
