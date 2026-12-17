from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt


def _login(client, username: str, password: str) -> str:
    return client.post("/auth/login", json={"username": username, "password": password}).json()["access_token"]


def test_malformed_and_expired_jwt_tokens_rejected(test_client):
    from app.config import settings

    expired_token = jwt.encode(
        {
            "sub": "1",
            "username": "admin",
            "role": "admin",
            "exp": datetime.now(timezone.utc) - timedelta(minutes=10),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    wrong_secret_token = jwt.encode(
        {"sub": "1", "username": "admin", "role": "admin", "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        "completely-wrong-secret-key",
        algorithm="HS256",
    )
    alg_none_token = jwt.encode(
        {"sub": "1", "username": "admin", "role": "admin"},
        "",
        algorithm="none",
    )
    missing_user_token = jwt.encode(
        {"sub": "999999", "username": "ghost", "role": "admin", "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    for bad_token in (
        "not.a.jwt",
        "eyJhbGciOiJIUzI1NiJ9.tampered.sig",
        expired_token,
        wrong_secret_token,
        alg_none_token,
        missing_user_token,
    ):
        resp = test_client.get("/configs", headers={"Authorization": f"Bearer {bad_token}"})
        assert resp.status_code == 401


def test_cors_enforcement_allows_trusted_and_blocks_untrusted_origin(test_client):
    allowed = test_client.options(
        "/configs",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = test_client.options(
        "/configs",
        headers={
            "Origin": "https://evil.attacker.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None


def test_oversized_and_deeply_nested_yaml_handled_safely(test_client):
    tok = _login(test_client, "admin", "admin123")
    headers = {"Authorization": f"Bearer {tok}"}

    # ~1.2 MB oversized YAML payload (>1,000,000 bytes) rejected cleanly with 422
    huge_lines = [
        "environment: development",
        "application:",
        "  name: ecommerce",
        "  port: 8080",
        "database:",
        "  host: localhost",
        "  port: 5432",
        "extra_keys:",
    ]
    huge_lines.extend([f"  key_{i}: value_{i}" for i in range(50000)])
    huge_yaml = "\n".join(huge_lines)
    assert len(huge_yaml) > 1_000_000

    resp = test_client.post(
        "/configs/validate",
        headers=headers,
        json={"content_yaml": huge_yaml, "environment_name": "development"},
    )
    assert resp.status_code == 422

    # Deeply nested YAML (60 levels)
    nested = "environment: development\napplication:\n  name: app\n  port: 8080\ndatabase:\n  host: localhost\n  port: 5432\ndeep:\n"
    for depth in range(1, 60):
        nested += ("  " * depth) + f"lvl{depth}:\n"
    nested += ("  " * 60) + "leaf: ok\n"
    resp_nested = test_client.post(
        "/configs/validate",
        headers=headers,
        json={"content_yaml": nested, "environment_name": "development"},
    )
    assert resp_nested.status_code == 200


def test_input_fuzzing_and_sqli_resilience(test_client):
    # SQLi login attempts must fail cleanly with 401
    for sqli in ("admin' OR '1'='1", "admin\"; DROP TABLE users; --", "' UNION SELECT 1,2,3--"):
        resp = test_client.post("/auth/login", json={"username": sqli, "password": "x"})
        assert resp.status_code == 401

    tok = _login(test_client, "admin", "admin123")
    headers = {"Authorization": f"Bearer {tok}"}

    # SQLi in query param rejected by FastAPI int typing -> 422
    bad_query = test_client.get("/configs?application_id=1%20OR%201=1", headers=headers)
    assert bad_query.status_code == 422

    # SQLi / special characters in application name rejected by slug regex -> 422
    bad_app = test_client.post(
        "/applications",
        headers=headers,
        json={"name": "app'; DROP TABLE applications;--", "description": "fuzz"},
    )
    assert bad_app.status_code == 422

    # Control chars / null byte in YAML handled cleanly without 500
    ctrl_yaml = "environment: development\x00\napplication:\n  name: app\n  port: 8080\n"
    resp_ctrl = test_client.post(
        "/configs/validate",
        headers=headers,
        json={"content_yaml": ctrl_yaml, "environment_name": "development"},
    )
    assert resp_ctrl.status_code == 200
    assert resp_ctrl.json()["valid"] is False
