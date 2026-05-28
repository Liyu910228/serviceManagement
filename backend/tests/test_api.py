import importlib

from fastapi.testclient import TestClient


def test_login_and_server_crud(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongPass123!")
    monkeypatch.setenv("APP_SECRET_KEY", "test-secret-key-for-api")

    main = importlib.import_module("app.main")
    main.init_db()

    client = TestClient(main.app)
    login = client.post("/api/auth/login", json={"username": "admin", "password": "StrongPass123!"})
    assert login.status_code == 200
    token = login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/api/servers",
        headers=headers,
        json={
            "name": "Demo",
            "host": "127.0.0.1",
            "port": 22,
            "username": "root",
            "auth_type": "password",
            "tags": ["local"],
            "description": "Test server",
            "sync_interval_minutes": None,
        },
    )
    assert created.status_code == 200
    server = created.json()
    assert server["has_credentials"] is False

    saved = client.post(f"/api/servers/{server['id']}/credentials", headers=headers, json={"password": "ssh-secret"})
    assert saved.status_code == 200

    listed = client.get("/api/servers", headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["has_credentials"] is True

    services = client.get(f"/api/servers/{server['id']}/services", headers=headers)
    assert services.status_code == 200
    assert services.json()["services"] == []


def test_auth_required(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("APP_SECRET_KEY", "test-secret-key-for-auth")
    main = importlib.import_module("app.main")
    main.init_db()

    client = TestClient(main.app)
    response = client.get("/api/servers")
    assert response.status_code == 401
