from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.validation_service import validate_configuration_yaml


def test_case_a_valid_yaml():
    yaml_text = """environment: development
application:
  name: ecommerce
  port: 8000
database:
  host: localhost
  port: 5432
"""
    res = validate_configuration_yaml(yaml_text, "development")
    assert res.valid is True
    assert res.error_count == 0
    assert res.layers_passed == {"syntax": True, "schema": True, "policy": True}


def test_case_b_invalid_yaml_syntax():
    bad_syntax = """environment: development
application:
  name: ecommerce
  port: [8000
"""
    res = validate_configuration_yaml(bad_syntax, "development")
    assert res.valid is False
    assert res.layers_passed["syntax"] is False
    assert res.issues[0].layer == "syntax"
    assert res.issues[0].line is not None


def test_case_c_missing_required_field():
    missing_env = """application:
  name: ecommerce
  port: 8000
database:
  host: localhost
  port: 5432
"""
    res = validate_configuration_yaml(missing_env)
    assert res.valid is False
    assert res.layers_passed["syntax"] is True
    assert res.layers_passed["schema"] is False
    assert any("environment" in i.message for i in res.issues)


def test_case_d_incorrect_data_type():
    bad_type = """environment: development
application:
  name: ecommerce
  port: "eight thousand"
database:
  host: localhost
  port: 5432
"""
    res = validate_configuration_yaml(bad_type, "development")
    assert res.valid is False
    assert res.layers_passed["schema"] is False
    assert any(i.layer == "schema" and "application.port" in i.path for i in res.issues)


def test_case_e_production_policy_violation():
    unsafe_prod = """environment: production
application:
  name: ecommerce
  port: 8080
  debug: true
database:
  host: localhost
  port: 5432
  password: PlaintextPassword123
payment:
  mode: sandbox
logging:
  level: DEBUG
security:
  tls_enabled: false
"""
    res = validate_configuration_yaml(unsafe_prod, "production")
    assert res.valid is False
    assert res.layers_passed["syntax"] is True
    assert res.layers_passed["schema"] is True
    assert res.layers_passed["policy"] is False
    paths = {i.path for i in res.issues}
    assert {"logging.level", "payment.mode", "database.host", "security.tls_enabled", "database.password"} <= paths


def test_case_f_empty_yaml_handled_safely():
    for empty_input in ("", "   \n  "):
        res = validate_configuration_yaml(empty_input, "development")
        assert res.valid is False
        assert res.layers_passed["syntax"] is False
        assert res.issues[0].layer == "syntax"


def test_duplicate_key_rejected_at_syntax_layer():
    dup = """environment: development
application:
  name: ecommerce
  port: 8080
  port: 9090
database:
  host: localhost
  port: 5432
"""
    res = validate_configuration_yaml(dup, "development")
    assert res.valid is False
    assert res.layers_passed["syntax"] is False
    assert "duplicate key" in res.issues[0].message
