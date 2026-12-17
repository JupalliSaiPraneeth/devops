from __future__ import annotations


def _login(client, username: str, password: str) -> str:
    return client.post("/auth/login", json={"username": username, "password": password}).json()["access_token"]


def test_crud_configuration_and_status_codes(test_client):
    tok = _login(test_client, "admin", "admin123")
    headers = {"Authorization": f"Bearer {tok}"}

    # 201 create application
    app_resp = test_client.post(
        "/applications",
        headers=headers,
        json={"name": "billing-api", "description": "Billing microservice"},
    )
    assert app_resp.status_code == 201
    app_id = app_resp.json()["id"]

    envs = test_client.get("/environments", headers=headers).json()
    dev_env_id = next(e["id"] for e in envs if e["name"] == "development")

    valid_yaml = """environment: development
application:
  name: billing-api
  port: 8090
  replicas: 1
database:
  host: localhost
  port: 5432
  password: ${BILLING_DB_PASS}
logging:
  level: DEBUG
security:
  tls_enabled: false
"""
    # 201 create configuration
    create_resp = test_client.post(
        "/configs",
        headers=headers,
        json={
            "application_id": app_id,
            "environment_id": dev_env_id,
            "file_name": "config.yaml",
            "content_yaml": valid_yaml,
            "change_description": "Initial billing config",
        },
    )
    assert create_resp.status_code == 201
    cfg_id = create_resp.json()["id"]

    # 200 retrieve configuration
    get_resp = test_client.get(f"/configs/{cfg_id}", headers=headers)
    assert get_resp.status_code == 200
    assert "billing-api" in get_resp.json()["content_yaml"]

    # 422 invalid update rejected
    bad_resp = test_client.put(
        f"/configs/{cfg_id}",
        headers=headers,
        json={"content_yaml": valid_yaml.replace("port: 8090", "port: bad"), "change_description": "Bad port"},
    )
    assert bad_resp.status_code == 422

    # 200 valid update
    ok_resp = test_client.put(
        f"/configs/{cfg_id}",
        headers=headers,
        json={
            "content_yaml": valid_yaml.replace("replicas: 1", "replicas: 2"),
            "change_description": "Scale dev",
            "expected_version": 1,
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["current_version"] == 2

    # 200 delete configuration
    del_resp = test_client.delete(f"/configs/{cfg_id}", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "deleted"

    # 404 after deletion
    missing_resp = test_client.get(f"/configs/{cfg_id}", headers=headers)
    assert missing_resp.status_code == 404
