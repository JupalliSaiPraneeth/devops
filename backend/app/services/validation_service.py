from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from jsonschema import Draft7Validator

from app.monitoring.metrics import (
    CONFIG_VALIDATION_DURATION_SECONDS,
    CONFIG_VALIDATIONS_TOTAL,
)
from app.schemas.dto import ValidationIssue, ValidationResponse
from app.services.yaml_service import parse_yaml_safe

CONFIG_JSON_SCHEMA: Dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "required": ["environment", "application", "database"],
    "properties": {
        "environment": {
            "type": "string",
            "enum": ["development", "testing", "production"],
        },
        "application": {
            "type": "object",
            "required": ["name", "port"],
            "properties": {
                "name": {"type": "string", "minLength": 1},
                "port": {"type": "integer", "minimum": 1, "maximum": 65535},
                "replicas": {"type": "integer", "minimum": 1, "maximum": 100},
                "debug": {"type": "boolean"},
            },
        },
        "database": {
            "type": "object",
            "required": ["host", "port"],
            "properties": {
                "host": {"type": "string", "minLength": 1},
                "port": {"type": "integer", "minimum": 1, "maximum": 65535},
                "name": {"type": "string", "minLength": 1},
                "ssl_mode": {
                    "type": "string",
                    "enum": ["disable", "allow", "prefer", "require", "verify-full"],
                },
            },
        },
        "payment": {
            "type": "object",
            "required": ["mode"],
            "properties": {
                "mode": {"type": "string", "enum": ["sandbox", "test", "live"]},
                "provider": {"type": "string", "minLength": 1},
                "timeout_ms": {"type": "integer", "minimum": 100, "maximum": 60000},
            },
        },
        "logging": {
            "type": "object",
            "required": ["level"],
            "properties": {
                "level": {
                    "type": "string",
                    "enum": ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
                },
                "format": {"type": "string", "enum": ["json", "text"]},
            },
        },
        "security": {
            "type": "object",
            "properties": {
                "tls_enabled": {"type": "boolean"},
                "auth_required": {"type": "boolean"},
                "rate_limit_rpm": {"type": "integer", "minimum": 10},
            },
        },
    },
}

_SCHEMA_VALIDATOR = Draft7Validator(CONFIG_JSON_SCHEMA)

SECRET_KEY_PATTERN = re.compile(r"(password|secret|api_key|token|private_key)", re.IGNORECASE)
SAFE_SECRET_REF_PATTERN = re.compile(r"^(\$\{[A-Z0-9_]+\}|vault:|ssm:|env:|<.+>|CHANGE_ME)", re.IGNORECASE)


def _scan_secrets(
    node: Any,
    prefix: str,
    env_name: str,
    issues: List[ValidationIssue],
) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, str) and SECRET_KEY_PATTERN.search(str(key)):
                if value.strip() and not SAFE_SECRET_REF_PATTERN.match(value.strip()):
                    severity = "error" if env_name == "production" else "warning"
                    issues.append(
                        ValidationIssue(
                            layer="policy",
                            severity=severity,
                            path=path,
                            message=(
                                f"Plaintext credential detected at '{path}'. "
                                "Use a secret reference such as '${SECRET_NAME}' or 'vault:path'."
                            ),
                        )
                    )
            elif isinstance(value, (dict, list)):
                _scan_secrets(value, path, env_name, issues)
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _scan_secrets(item, f"{prefix}[{idx}]", env_name, issues)


def _run_policy_rules(
    data: Dict[str, Any],
    expected_env: Optional[str],
) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []
    doc_env = str(data.get("environment", "")).lower()
    effective_env = (expected_env or doc_env or "unknown").lower()

    if expected_env and doc_env and doc_env != expected_env.lower():
        issues.append(
            ValidationIssue(
                layer="policy",
                severity="error",
                path="environment",
                message=(
                    f"Environment mismatch: file declares '{doc_env}' "
                    f"but target environment is '{expected_env}'."
                ),
            )
        )

    app_cfg = data.get("application") or {}
    if isinstance(app_cfg, dict):
        app_port = app_cfg.get("port")
        if isinstance(app_port, int) and not isinstance(app_port, bool):
            if app_port not in {80, 443} and not (1024 <= app_port <= 65535):
                issues.append(
                    ValidationIssue(
                        layer="policy",
                        severity="error",
                        path="application.port",
                        message=f"Application port {app_port} must be 80, 443, or in range 1024-65535.",
                    )
                )
        if effective_env == "production" and app_cfg.get("debug") is True:
            issues.append(
                ValidationIssue(
                    layer="policy",
                    severity="error",
                    path="application.debug",
                    message="Production environment forbids 'application.debug: true'.",
                )
            )

    db_cfg = data.get("database") or {}
    if isinstance(db_cfg, dict):
        db_host = str(db_cfg.get("host", "")).lower()
        if effective_env == "production" and db_host in {"localhost", "127.0.0.1", "0.0.0.0"}:
            issues.append(
                ValidationIssue(
                    layer="policy",
                    severity="error",
                    path="database.host",
                    message="Production database.host cannot point to localhost/loopback.",
                )
            )
        if effective_env == "production" and db_cfg.get("ssl_mode") == "disable":
            issues.append(
                ValidationIssue(
                    layer="policy",
                    severity="error",
                    path="database.ssl_mode",
                    message="Production database.ssl_mode cannot be 'disable'.",
                )
            )

    logging_cfg = data.get("logging") or {}
    if isinstance(logging_cfg, dict):
        log_level = str(logging_cfg.get("level", "")).upper()
        if effective_env == "production" and log_level == "DEBUG":
            issues.append(
                ValidationIssue(
                    layer="policy",
                    severity="error",
                    path="logging.level",
                    message="Production environment forbids DEBUG logging level; use INFO, WARNING, or ERROR.",
                )
            )

    payment_cfg = data.get("payment") or {}
    if isinstance(payment_cfg, dict):
        pay_mode = str(payment_cfg.get("mode", "")).lower()
        if effective_env == "production" and pay_mode in {"sandbox", "test"}:
            issues.append(
                ValidationIssue(
                    layer="policy",
                    severity="error",
                    path="payment.mode",
                    message=f"Production environment forbids payment.mode='{pay_mode}'; must be 'live'.",
                )
            )

    sec_cfg = data.get("security") or {}
    if effective_env == "production":
        if not isinstance(sec_cfg, dict) or sec_cfg.get("tls_enabled") is not True:
            issues.append(
                ValidationIssue(
                    layer="policy",
                    severity="error",
                    path="security.tls_enabled",
                    message="Production environment requires 'security.tls_enabled: true'.",
                )
            )

    _scan_secrets(data, "", effective_env, issues)
    return issues


def validate_configuration_yaml(
    content_yaml: str,
    environment_name: Optional[str] = None,
) -> ValidationResponse:
    """Execute the 3-layer YAML validation pipeline (Syntax -> Schema -> Policy)."""
    start = time.perf_counter()
    issues: List[ValidationIssue] = []
    layers_passed = {"syntax": False, "schema": False, "policy": False}
    parsed_summary: Optional[Dict[str, Any]] = None

    # Layer 1: Syntax validation
    data, syntax_err, line, column = parse_yaml_safe(content_yaml)
    if syntax_err is not None or data is None:
        issues.append(
            ValidationIssue(
                layer="syntax",
                severity="error",
                path="$",
                message=syntax_err or "Invalid YAML syntax",
                line=line,
                column=column,
            )
        )
        duration_ms = round((time.perf_counter() - start) * 1000, 3)
        env_label = (environment_name or "unknown").lower()
        CONFIG_VALIDATIONS_TOTAL.labels(
            environment=env_label, status="failed", failed_layer="syntax"
        ).inc()
        CONFIG_VALIDATION_DURATION_SECONDS.labels(environment=env_label).observe(duration_ms / 1000.0)
        return ValidationResponse(
            valid=False,
            environment=env_label,
            duration_ms=duration_ms,
            error_count=1,
            warning_count=0,
            layers_passed=layers_passed,
            issues=issues,
            parsed_summary=None,
        )

    layers_passed["syntax"] = True
    effective_env = (environment_name or str(data.get("environment", "unknown"))).lower()
    parsed_summary = {
        "environment": data.get("environment"),
        "application": data.get("application", {}).get("name")
        if isinstance(data.get("application"), dict)
        else None,
        "top_level_keys": list(data.keys()),
    }

    # Layer 2: Schema validation
    schema_errors = sorted(_SCHEMA_VALIDATOR.iter_errors(data), key=lambda e: list(e.path))
    for err in schema_errors:
        path = ".".join(str(p) for p in err.path) if err.path else "$"
        issues.append(
            ValidationIssue(
                layer="schema",
                severity="error",
                path=path,
                message=err.message,
            )
        )
    layers_passed["schema"] = len(schema_errors) == 0

    # Layer 3: Business & Security Policy validation
    policy_issues = _run_policy_rules(data, environment_name)
    issues.extend(policy_issues)
    policy_errors = [i for i in policy_issues if i.severity == "error"]
    layers_passed["policy"] = len(policy_errors) == 0

    error_count = sum(1 for i in issues if i.severity == "error")
    warning_count = sum(1 for i in issues if i.severity == "warning")
    valid = error_count == 0

    failed_layer = "none"
    if not layers_passed["schema"]:
        failed_layer = "schema"
    elif not layers_passed["policy"]:
        failed_layer = "policy"

    duration_ms = round((time.perf_counter() - start) * 1000, 3)
    CONFIG_VALIDATIONS_TOTAL.labels(
        environment=effective_env,
        status="passed" if valid else "failed",
        failed_layer=failed_layer,
    ).inc()
    CONFIG_VALIDATION_DURATION_SECONDS.labels(environment=effective_env).observe(duration_ms / 1000.0)

    return ValidationResponse(
        valid=valid,
        environment=effective_env,
        duration_ms=duration_ms,
        error_count=error_count,
        warning_count=warning_count,
        layers_passed=layers_passed,
        issues=issues,
        parsed_summary=parsed_summary,
    )
