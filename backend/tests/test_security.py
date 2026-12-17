from __future__ import annotations

import os
from pathlib import Path


def _login(client, username: str, password: str) -> str:
    return client.post("/auth/login", json={"username": username, "password": password}).json()["access_token"]


def test_unauthenticated_access_blocked(test_client):
    assert test_client.get("/configs").status_code == 401
    assert test_client.get("/dashboard/stats").status_code == 401
    assert test_client.get("/audit-logs").status_code == 401


def test_rbac_role_permissions_and_approval_gate(test_client):
    viewer_tok = _login(test_client, "viewer", "viewer123")
    dev_tok = _login(test_client, "developer", "dev123")
    devops_tok = _login(test_client, "devops", "devops123")

    configs = test_client.get("/configs", headers={"Authorization": f"Bearer {dev_tok}"}).json()
    prod_cfg = next(c for c in configs if c["application_name"] == "ecommerce" and c["environment_name"] == "production")
    dev_cfg = next(c for c in configs if c["application_name"] == "ecommerce" and c["environment_name"] == "development")

    # Viewer cannot mutate dev or prod
    assert (
        test_client.put(
            f"/configs/{dev_cfg['id']}",
            headers={"Authorization": f"Bearer {viewer_tok}"},
            json={"content_yaml": dev_cfg["content_yaml"], "change_description": "Viewer edit"},
        ).status_code
        == 403
    )

    # Developer cannot delete or directly edit or rollback production
    assert (
        test_client.delete(
            f"/configs/{prod_cfg['id']}",
            headers={"Authorization": f"Bearer {dev_tok}"},
        ).status_code
        == 403
    )
    assert (
        test_client.post(
            f"/configs/{prod_cfg['id']}/rollback",
            headers={"Authorization": f"Bearer {dev_tok}"},
            json={"target_version": 1, "reason": "Unauthorized rollback"},
        ).status_code
        == 403
    )

    # Developer can submit approval request; DevOps can approve
    updated_prod = prod_cfg["content_yaml"].replace("replicas: 4", "replicas: 5")
    req = test_client.put(
        f"/configs/{prod_cfg['id']}",
        headers={"Authorization": f"Bearer {dev_tok}"},
        json={"content_yaml": updated_prod, "change_description": "Scale prod", "request_approval": True},
    )
    assert req.status_code == 200
    assert req.json()["status"] == "pending_approval"

    app_res = test_client.post(
        f"/configs/{prod_cfg['id']}/approve",
        headers={"Authorization": f"Bearer {devops_tok}"},
        json={"approve": True, "comment": "LGTM"},
    )
    assert app_res.status_code == 200
    assert app_res.json()["current_version"] == 2


def test_malicious_yaml_python_object_blocked(test_client):
    tok = _login(test_client, "admin", "admin123")
    malicious_yaml = """environment: development
application:
  name: !!python/object/apply:os.system ["echo PWNED"]
  port: 8080
database:
  host: localhost
  port: 5432
"""
    resp = test_client.post(
        "/configs/validate",
        headers={"Authorization": f"Bearer {tok}"},
        json={"content_yaml": malicious_yaml, "environment_name": "development"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert body["layers_passed"]["syntax"] is False


def test_path_traversal_rejected(test_client):
    tok = _login(test_client, "admin", "admin123")
    headers = {"Authorization": f"Bearer {tok}"}

    apps = test_client.get("/applications", headers=headers).json()
    envs = test_client.get("/environments", headers=headers).json()

    resp = test_client.post(
        "/configs",
        headers=headers,
        json={
            "application_id": apps[0]["id"],
            "environment_id": envs[0]["id"],
            "file_name": "../../etc/passwd.yaml",
            "content_yaml": "environment: development\napplication:\n  name: x\n  port: 8080\ndatabase:\n  host: localhost\n  port: 5432\n",
            "change_description": "Traversal attempt",
        },
    )
    assert resp.status_code == 422

    # Also test service-level confinement directly
    from app.services.version_service import _safe_resolve_config_path

    try:
        _safe_resolve_config_path(Path(os.environ["CONFIG_REPO_DIR"]), "development", "..", "config.yaml")
        assert False, "Expected ValueError for path traversal"
    except ValueError:
        pass


def test_concurrent_update_optimistic_lock_conflict(test_client):
    tok = _login(test_client, "admin", "admin123")
    headers = {"Authorization": f"Bearer {tok}"}

    configs = test_client.get("/configs", headers=headers).json()
    dev_cfg = next(c for c in configs if c["application_name"] == "ecommerce" and c["environment_name"] == "development")

    # First user updates v1 -> v2
    r1 = test_client.put(
        f"/configs/{dev_cfg['id']}",
        headers=headers,
        json={
            "content_yaml": dev_cfg["content_yaml"].replace("replicas: 1", "replicas: 2"),
            "change_description": "First edit",
            "expected_version": 1,
        },
    )
    assert r1.status_code == 200

    # Second user submits stale expected_version=1 -> 409 Conflict
    r2 = test_client.put(
        f"/configs/{dev_cfg['id']}",
        headers=headers,
        json={
            "content_yaml": dev_cfg["content_yaml"].replace("replicas: 1", "replicas: 9"),
            "change_description": "Stale concurrent edit",
            "expected_version": 1,
        },
    )
    assert r2.status_code == 409


def test_secrets_not_exposed_in_audit_logs_or_user_responses(test_client):
    tok = _login(test_client, "admin", "admin123")
    headers = {"Authorization": f"Bearer {tok}"}

    # Failed login must not leak submitted password in audit log
    test_client.post("/auth/login", json={"username": "admin", "password": "SuperSecretWrongPass!"})
    logs = test_client.get("/audit-logs?limit=20", headers=headers).json()
    assert all("SuperSecretWrongPass!" not in entry["details"] for entry in logs)
    assert "hashed_password" not in test_client.get("/auth/me", headers=headers).json()
