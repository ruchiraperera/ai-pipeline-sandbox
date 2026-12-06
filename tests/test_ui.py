import re


def test_index_serves_html(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    html = resp.text
    for element_id in (
        "holdings-table",
        "holdings-empty",
        "total-invested",
        "total-market-value",
        "total-unrealized-pl",
        "realized-table",
        "realized-total",
        "trade-form",
        "price-form",
        "message",
    ):
        assert f'id="{element_id}"' in html


def test_index_uses_only_same_origin_assets(client):
    html = client.get("/").text
    assert not re.search(r"https?://", html)
    assets = re.findall(r'(?:src|href)="([^"]+)"', html)
    assert assets
    assert all(asset.startswith("/static/") for asset in assets)


def test_index_not_in_openapi_schema(client):
    assert "/" not in client.get("/openapi.json").json()["paths"]


def test_static_assets_served(client):
    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "javascript" in js.headers["content-type"]
    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert css.headers["content-type"].startswith("text/css")
    assert ".profit" in css.text and ".loss" in css.text


def test_static_assets_have_no_external_urls(client):
    for path in ("/static/app.js", "/static/styles.css"):
        assert not re.search(r"https?://", client.get(path).text)


def test_unknown_static_asset_404(client):
    assert client.get("/static/missing.js").status_code == 404
