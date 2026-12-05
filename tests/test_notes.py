def test_list_starts_empty(client):
    assert client.get("/notes").json() == []


def test_create_and_get_note(client):
    resp = client.post("/notes", json={"title": "First", "body": "hello"})
    assert resp.status_code == 201
    note = resp.json()
    assert note == {"id": 1, "title": "First", "body": "hello"}
    assert client.get("/notes/1").json() == note


def test_create_requires_title(client):
    assert client.post("/notes", json={"title": ""}).status_code == 422


def test_get_missing_note_returns_404(client):
    assert client.get("/notes/99").status_code == 404


def test_delete_note(client):
    client.post("/notes", json={"title": "Temp"})
    assert client.delete("/notes/1").status_code == 204
    assert client.get("/notes/1").status_code == 404
    assert client.delete("/notes/1").status_code == 404
