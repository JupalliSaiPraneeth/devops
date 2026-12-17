from __future__ import annotations


def _login(client, username: str, password: str):
    return client.post("/auth/login", json={"username": username, "password": password})


def test_valid_login_and_profile(test_client):
    resp = _login(test_client, "admin", "admin123")
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert data["user"]["username"] == "admin"
    assert "hashed_password" not in data["user"]

    me = test_client.get("/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200
    assert me.json()["role"] == "admin"


def test_invalid_credentials_rejected(test_client):
    resp = _login(test_client, "admin", "wrong-password")
    assert resp.status_code == 401


def test_admin_can_register_new_user_but_developer_cannot(test_client):
    admin_tok = _login(test_client, "admin", "admin123").json()["access_token"]
    dev_tok = _login(test_client, "developer", "dev123").json()["access_token"]

    denied = test_client.post(
        "/auth/register",
        headers={"Authorization": f"Bearer {dev_tok}"},
        json={"username": "qa_user", "email": "qa@devops.local", "password": "secret123", "role": "viewer"},
    )
    assert denied.status_code == 403

    created = test_client.post(
        "/auth/register",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"username": "qa_user", "email": "qa@devops.local", "password": "secret123", "role": "viewer"},
    )
    assert created.status_code == 201
    assert created.json()["username"] == "qa_user"
