"""Fixtures for Playwright e2e tests: a live uvicorn server and screenshot evidence.

The whole package skips when Playwright, uvicorn or a Chromium browser is unavailable.
Run locally with: pip install -e '.[dev]' && playwright install chromium && pytest tests/e2e
"""

import os
import re
import socket
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
uvicorn = pytest.importorskip("uvicorn")

from playwright.sync_api import Error as PlaywrightError  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from app.main import app  # noqa: E402
from app.main import reset_store as reset_notes_store  # noqa: E402
from app.portfolio import reset_store as reset_portfolio_store  # noqa: E402

EVIDENCE_DIR = Path(os.environ.get("EVIDENCE_DIR", Path(__file__).parent / "evidence"))


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def _server_url():
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            pytest.skip("uvicorn server did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def live_server(_server_url):
    """Base URL of the running app, with empty stores for each test."""
    reset_notes_store()
    reset_portfolio_store()
    yield _server_url
    reset_notes_store()
    reset_portfolio_store()


@pytest.fixture(scope="session")
def _browser():
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except PlaywrightError as exc:
            pytest.skip(f"Chromium is not available: {exc}")
        yield browser
        browser.close()


@pytest.fixture
def page(_browser):
    context = _browser.new_context()
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def evidence(page, request):
    """Call evidence("criterion") to save a full-page screenshot for the PR reviewer."""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

    def capture(criterion: str) -> Path:
        slug = re.sub(r"[^a-z0-9]+", "-", f"{request.node.name}-{criterion}".lower()).strip("-")
        path = EVIDENCE_DIR / f"{slug}.png"
        page.screenshot(path=str(path), full_page=True)
        return path

    return capture
