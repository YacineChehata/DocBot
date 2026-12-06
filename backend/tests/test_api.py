"""Tests de bout en bout de l'API (LLM simulé)."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

from .conftest import make_zip


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def auth(client, email="etudiant@test.tn"):
    r = client.post("/api/auth/register", json={"email": email, "name": "Étudiant", "password": "motdepasse123"})
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['token']}"}


def upload(client, headers):
    r = client.post("/api/projects/upload", headers=headers,
                    files=[("files", ("demo.zip", make_zip(), "application/zip"))])
    assert r.status_code == 202, r.text
    return r.json()


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_register_login_and_errors(client):
    auth(client)
    r = client.post("/api/auth/register", json={"email": "ETUDIANT@test.tn", "name": "Xy", "password": "motdepasse123"})
    assert r.status_code == 409  # e-mail unique, insensible à la casse
    assert client.post("/api/auth/login", json={"email": "etudiant@test.tn", "password": "faux"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "etudiant@test.tn", "password": "motdepasse123"})
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert me["email"] == "etudiant@test.tn" and "password_hash" not in me


def test_routes_require_authentication(client):
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/projects", headers={"Authorization": "Bearer jeton-invalide"}).status_code == 401


def test_full_flow_documentation_and_chat(client):
    h = auth(client)
    created = upload(client, h)
    assert created["redactions"].get("SECRET") == 1  # API_KEY = "sk-..."
    assert created["redactions"].get("EMAIL") == 1

    p = client.get(f"/api/projects/{created['id']}", headers=h).json()
    assert p["status"] == "done", p.get("error")
    assert p["readme"].startswith("# ")
    assert "graph LR" in p["diagram"]
    paths = {f["path"] for f in p["files"]}
    assert "app/main.py" in paths and ".env" not in paths

    # Le code stocké est filtré : la clé API n'est nulle part en base.
    main = next(f for f in p["files"] if f["path"] == "app/main.py")
    detail = client.get(f"/api/projects/{p['id']}/files/{main['id']}", headers=h).json()
    assert "sk-proj" not in detail["content"] and "[REDACTED_" in detail["content"]
    assert "# `app/main.py`" in detail["doc_markdown"]

    readme = client.get(f"/api/projects/{p['id']}/readme", headers=h)
    assert readme.status_code == 200 and "attachment" in readme.headers["content-disposition"]

    r = client.post(f"/api/chat/{p['id']}", headers=h, json={"question": "Que fait la classe Calculator ?",
                                                             "session_id": "session-test"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["found"] and body["sources"]
    hist = client.get(f"/api/chat/{p['id']}/history/session-test", headers=h).json()
    assert [m["role"] for m in hist] == ["user", "assistant"]


def test_chat_without_relevant_context_does_not_call_llm(client):
    h = auth(client)
    pid = upload(client, h)["id"]
    r = client.post(f"/api/chat/{pid}", headers=h, json={"question": "météo demain ?", "session_id": "abcd"})
    assert r.json()["found"] is False


def test_projects_are_private_and_widget_can_be_public(client):
    owner = auth(client, "a@test.tn")
    other = auth(client, "b@test.tn")
    pid = upload(client, owner)["id"]

    assert client.get(f"/api/projects/{pid}", headers=other).status_code == 404
    assert client.get("/api/projects", headers=other).json() == []
    assert client.post(f"/api/chat/{pid}", json={"question": "add", "session_id": "anon1"}).status_code == 404

    assert client.patch(f"/api/projects/{pid}", headers=owner, json={"is_public": True}).status_code == 200
    r = client.post(f"/api/chat/{pid}", json={"question": "fonction add", "session_id": "anon1"})
    assert r.status_code == 200 and r.json()["found"]

    assert client.delete(f"/api/projects/{pid}", headers=other).status_code == 404
    assert client.delete(f"/api/projects/{pid}", headers=owner).status_code == 204


def test_llm_not_configured_marks_project_in_error(client, monkeypatch):
    h = auth(client)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "")
    pid = upload(client, h)["id"]
    p = client.get(f"/api/projects/{pid}", headers=h).json()
    assert p["status"] == "error" and "LLM_API_KEY" in p["error"]


def test_upload_validation_errors(client):
    h = auth(client)
    r = client.post("/api/projects/upload", headers=h, files=[("files", ("x.zip", b"rien", "application/zip"))])
    assert r.status_code == 400 and r.json()["error"] == "import_error"
    r = client.post(f"/api/chat/inconnu", headers=h, json={"question": "?", "session_id": "abcd"})
    assert r.status_code == 404
