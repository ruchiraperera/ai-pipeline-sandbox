import pytest
from fastapi.testclient import TestClient

from app.dividends import reset_store as reset_dividend_store
from app.main import app, reset_store
from app.portfolio import reset_store as reset_portfolio_store


@pytest.fixture
def client():
    reset_store()
    reset_portfolio_store()
    reset_dividend_store()
    return TestClient(app)
