import os
import tempfile
from pathlib import Path

# Point the app at a temporary SQLite file before anything touches the database, so tests
# never create or modify ./data.db. The path is read lazily on each connection.
os.environ["PORTFOLIO_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="portfolio-test-")) / "test.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app, reset_store  # noqa: E402
from app.portfolio import reset_store as reset_portfolio_store  # noqa: E402


@pytest.fixture
def client():
    reset_store()
    reset_portfolio_store()
    return TestClient(app)
