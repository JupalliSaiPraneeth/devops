from __future__ import annotations

from typing import Any, Dict, List

from app.monitoring.metrics import CONFIG_DRIFT_CHECKS_TOTAL
from app.schemas.dto import DriftItem, DriftReportOut
from app.services.yaml_service import parse_yaml_safe

# Keys expected to differ across environments under normal operation
INTENTIONAL_OVERRIDE_PATHS = {
    "environment",
    "database.host",
    "database.name",
    "database.ssl_mode",
    "database.password",
    "logging.level",
    "logging.format",
    "payment.mode",
    "payment.api_key",
    "application.replicas",
    "application.debug",
    "security.tls_enabled",
    "security.rate_limit_rpm",
}

CRITICAL_DRIFT_PREFIXES = ("security.", "payment.", "database.port", "application.port")


def _classify_difference(path: str, change_type: str) -> tuple[str, str]:
    if change_type == "type_mismatch":
        return "critical_drift", "Data type differs between environments"

    if change_type == "modified" and path in INTENTIONAL_OVERRIDE_PATHS:
        return "intentional_override", "Expected environment-specific override per baseline policy"

    if path.startswith(CRITICAL_DRIFT_PREFIXES) or path in INTENTIONAL_OVERRIDE_PATHS:
        if change_type in {"missing_in_target", "extra_in_target"}:
            return "critical_drift", f"Structural key mismatch ({change_type}) on sensitive path"
        return "critical_drift", "Unexpected divergence on security/port/payment parameter"

    if change_type in {"missing_in_target", "extra_in_target"}:
        return "unintended_drift", f"Structural key mismatch ({change_type}) across environments"

    return "unintended_drift", "Unallowlisted configuration value difference"


def _diff_trees(source: Any, target: Any, prefix: str, items: List[DriftItem]) -> None:
    if isinstance(source, dict) and isinstance(target, dict):
        all_keys = sorted(set(source.keys()) | set(target.keys()))
        for key in all_keys:
            path = f"{prefix}.{key}" if prefix else str(key)
            if key not in target:
                classification, reason = _classify_difference(path, "missing_in_target")
                items.append(
                    DriftItem(
                        path=path,
                        change_type="missing_in_target",
                        classification=classification,
                        source_value=source[key],
                        target_value=None,
                        reason=reason,
                    )
                )
            elif key not in source:
                classification, reason = _classify_difference(path, "extra_in_target")
                items.append(
                    DriftItem(
                        path=path,
                        change_type="extra_in_target",
                        classification=classification,
                        source_value=None,
                        target_value=target[key],
                        reason=reason,
                    )
                )
            else:
                _diff_trees(source[key], target[key], path, items)
        return

    if type(source) is not type(target):
        classification, reason = _classify_difference(prefix, "type_mismatch")
        items.append(
            DriftItem(
                path=prefix,
                change_type="type_mismatch",
                classification=classification,
                source_value=source,
                target_value=target,
                reason=reason,
            )
        )
        return

    if source != target:
        classification, reason = _classify_difference(prefix, "modified")
        items.append(
            DriftItem(
                path=prefix,
                change_type="modified",
                classification=classification,
                source_value=source,
                target_value=target,
                reason=reason,
            )
        )


def detect_environment_drift(
    application_id: int,
    application_name: str,
    source_env: str,
    target_env: str,
    file_name: str,
    source_yaml: str,
    target_yaml: str,
) -> DriftReportOut:
    src_data, src_err, _, _ = parse_yaml_safe(source_yaml)
    tgt_data, tgt_err, _, _ = parse_yaml_safe(target_yaml)

    items: List[DriftItem] = []
    if src_err or src_data is None:
        items.append(
            DriftItem(
                path="$",
                change_type="type_mismatch",
                classification="critical_drift",
                source_value=src_err,
                target_value=None,
                reason=f"Source YAML in '{source_env}' failed to parse",
            )
        )
    elif tgt_err or tgt_data is None:
        items.append(
            DriftItem(
                path="$",
                change_type="type_mismatch",
                classification="critical_drift",
                source_value=None,
                target_value=tgt_err,
                reason=f"Target YAML in '{target_env}' failed to parse",
            )
        )
    else:
        _diff_trees(src_data, tgt_data, "", items)

    intentional = sum(1 for i in items if i.classification == "intentional_override")
    unintended = sum(1 for i in items if i.classification == "unintended_drift")
    critical = sum(1 for i in items if i.classification == "critical_drift")
    drift_detected = (unintended + critical) > 0

    CONFIG_DRIFT_CHECKS_TOTAL.labels(
        source_env=source_env,
        target_env=target_env,
        drift_found="true" if drift_detected else "false",
    ).inc()

    return DriftReportOut(
        application_id=application_id,
        application_name=application_name,
        source_environment=source_env,
        target_environment=target_env,
        file_name=file_name,
        drift_detected=drift_detected,
        total_differences=len(items),
        intentional_overrides=intentional,
        unintended_drift_count=unintended,
        critical_drift_count=critical,
        items=items,
        source_yaml=source_yaml,
        target_yaml=target_yaml,
    )
