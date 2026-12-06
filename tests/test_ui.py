import re


def test_index_serves_html_page(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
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
        assert f'id="{element_id}"' in resp.text


def test_index_references_only_same_origin_assets(client):
    html = client.get("/").text
    assert not re.search(r"https?://", html)
    assert 'href="/static/styles.css"' in html
    assert 'src="/static/app.js"' in html


def test_index_is_not_in_openapi_schema(client):
    assert "/" not in client.get("/openapi.json").json()["paths"]


def test_static_assets_are_served(client):
    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "javascript" in js.headers["content-type"]
    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert css.headers["content-type"].startswith("text/css")


def test_static_assets_have_no_external_urls(client):
    for path in ("/static/app.js", "/static/styles.css"):
        assert not re.search(r"https?://", client.get(path).text)


def test_missing_static_file_returns_404(client):
    assert client.get("/static/missing.js").status_code == 404
