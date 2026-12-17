from __future__ import annotations


def _login(client, username: str, password: str) -> str:
    return client.post("/auth/login", json={"username": username, "password": password}).json()["access_token"]


def test_version_history_rollback_and_audit_trail(test_client):
    tok = _login(test_client, "admin", "admin123")
    headers = {"Authorization": f"Bearer {tok}"}

    configs = test_client.get("/configs", headers=headers).json()
    dev_cfg = next(c for c in configs if c["application_name"] == "ecommerce" and c["environment_name"] == "development")

    # Save v2
    v2 = test_client.put(
        f"/configs/{dev_cfg['id']}",
        headers=headers,
        json={
            "content_yaml": dev_cfg["content_yaml"].replace("replicas: 1", "replicas: 3"),
            "change_description": "Bump replicas to 3",
            "expected_version": 1,
        },
    )
    assert v2.status_code == 200
    assert v2.json()["current_version"] == 2

    # Rollback to v1 -> produces v3
    rb = test_client.post(
        f"/configs/{dev_cfg['id']}/rollback",
        headers=headers,
        json={"target_version": 1, "reason": "Revert spike test"},
    )
    assert rb.status_code == 200
    assert rb.json()["current_version"] == 3
    assert "replicas: 1" in rb.json()["content_yaml"]

    versions = test_client.get(f"/configs/{dev_cfg['id']}/versions", headers=headers).json()
    assert [v["version_number"] for v in versions] == [3, 2, 1]
    assert all(v["git_commit_hash"] for v in versions)

    logs = test_client.get("/audit-logs?limit=20", headers=headers).json()
    assert any(l["action"] == "CONFIG_ROLLBACK" for l in logs)
