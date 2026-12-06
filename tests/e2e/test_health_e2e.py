"""End-to-end check of the health endpoint, with screenshot evidence."""

HEALTH_OK = 'GET /health returns HTTP 200 with JSON {"status": "ok"}.'


def test_health_ok(page, evidence):
    resp = evidence.api(page, HEALTH_OK, "GET", "/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
