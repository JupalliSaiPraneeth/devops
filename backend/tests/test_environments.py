from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.drift_service import detect_environment_drift


def _login(client, username: str, password: str) -> str:
    return client.post("/auth/login", json={"username": username, "password": password}).json()["access_token"]


def test_create_environment_and_list(test_client):
    tok = _login(test_client, "devops", "devops123")
    headers = {"Authorization": f"Bearer {tok}"}

    created = test_client.post(
        "/environments",
        headers=headers,
        json={"name": "staging", "description": "Pre-production staging", "is_protected": True},
    )
    assert created.status_code == 201
    envs = test_client.get("/environments", headers=headers).json()
    assert any(e["name"] == "staging" and e["is_protected"] is True for e in envs)


def test_drift_scenarios_across_dev_testing_and_prod():
    dev_yaml = """environment: development
application:
  name: ecommerce
  port: 8080
  replicas: 1
database:
  host: localhost
  port: 5432
  pool_size: 10
logging:
  level: DEBUG
payment:
  mode: sandbox
security:
  tls_enabled: false
"""
    testing_yaml = """environment: testing
application:
  name: ecommerce
  port: 8080
  replicas: 2
logging:
  level: INFO
payment:
  mode: sandbox
security:
  tls_enabled: true
"""
    prod_yaml = """environment: production
application:
  name: ecommerce
  port: 9090
  replicas: 4
database:
  host: prod-db.internal
  port: 5432
logging:
  level: WARNING
payment:
  mode: live
security:
  tls_enabled: true
"""

    # Testing missing entire database block compared to Development
    dev_vs_test = detect_environment_drift(1, "ecommerce", "development", "testing", "config.yaml", dev_yaml, testing_yaml)
    assert dev_vs_test.drift_detected is True
    assert any(i.path == "database" and i.change_type == "missing_in_target" for i in dev_vs_test.items)

    # Production changed application.port (critical) & removed database.pool_size (unintended) + intentional overrides
    dev_vs_prod = detect_environment_drift(1, "ecommerce", "development", "production", "config.yaml", dev_yaml, prod_yaml)
    assert dev_vs_prod.drift_detected is True
    assert dev_vs_prod.intentional_overrides >= 5
    assert dev_vs_prod.critical_drift_count >= 1
    assert dev_vs_prod.unintended_drift_count >= 1
