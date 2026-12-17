from __future__ import annotations

from typing import Any, Dict

from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, Counter, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "config_manager_http_requests_total",
    "Total HTTP requests handled by FastAPI",
    ["method", "path", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "config_manager_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
)

CONFIG_VALIDATIONS_TOTAL = Counter(
    "config_validations_total",
    "Total YAML configuration validations executed",
    ["environment", "status", "failed_layer"],
)

CONFIG_VALIDATION_DURATION_SECONDS = Histogram(
    "config_validation_duration_seconds",
    "Duration of 3-layer YAML validation in seconds",
    ["environment"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25),
)

CONFIG_DRIFT_CHECKS_TOTAL = Counter(
    "config_drift_checks_total",
    "Total environment drift checks executed",
    ["source_env", "target_env", "drift_found"],
)

CONFIG_SAVES_TOTAL = Counter(
    "config_saves_total",
    "Total configuration versions saved",
    ["environment", "mode"],
)

CONFIG_ROLLBACKS_TOTAL = Counter(
    "config_rollbacks_total",
    "Total configuration rollbacks executed",
    ["environment"],
)


def render_prometheus_metrics() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST


def get_metrics_summary() -> Dict[str, Any]:
    """Aggregate live Prometheus counters and histograms into JSON for in-app observability."""
    total_requests = 0
    error_requests = 0
    endpoints: Dict[str, Dict[str, Any]] = {}
    validations = {"passed": 0, "failed": 0, "by_layer": {"syntax": 0, "schema": 0, "policy": 0}, "by_env": {}}
    drift_checks = {"total": 0, "drift_found": 0, "clean": 0}
    saves_total = 0
    rollbacks_total = 0

    for metric in REGISTRY.collect():
        if metric.name == "config_manager_http_requests":
            for s in metric.samples:
                if s.name != "config_manager_http_requests_total":
                    continue
                val = int(s.value)
                method = s.labels.get("method", "")
                path = s.labels.get("path", "")
                code = s.labels.get("status_code", "200")
                total_requests += val
                if code.startswith(("4", "5")):
                    error_requests += val
                key = f"{method} {path}"
                ep = endpoints.setdefault(
                    key,
                    {"endpoint": key, "requests": 0, "errors": 0, "avg_latency_ms": 0.0},
                )
                ep["requests"] += val
                if code.startswith(("4", "5")):
                    ep["errors"] += val

        elif metric.name == "config_manager_http_request_duration_seconds":
            counts: Dict[str, float] = {}
            sums: Dict[str, float] = {}
            for s in metric.samples:
                key = f"{s.labels.get('method', '')} {s.labels.get('path', '')}"
                if s.name == "config_manager_http_request_duration_seconds_count":
                    counts[key] = s.value
                elif s.name == "config_manager_http_request_duration_seconds_sum":
                    sums[key] = s.value
            for key, cnt in counts.items():
                if cnt > 0 and key in endpoints:
                    endpoints[key]["avg_latency_ms"] = round((sums.get(key, 0.0) / cnt) * 1000, 2)

        elif metric.name == "config_validations":
            for s in metric.samples:
                if s.name != "config_validations_total":
                    continue
                val = int(s.value)
                env = s.labels.get("environment", "unknown")
                status = s.labels.get("status", "passed")
                layer = s.labels.get("failed_layer", "none")
                validations[status] = validations.get(status, 0) + val
                if layer in validations["by_layer"]:
                    validations["by_layer"][layer] += val
                env_bucket = validations["by_env"].setdefault(env, {"passed": 0, "failed": 0})
                env_bucket[status] = env_bucket.get(status, 0) + val

        elif metric.name == "config_drift_checks":
            for s in metric.samples:
                if s.name != "config_drift_checks_total":
                    continue
                val = int(s.value)
                drift_checks["total"] += val
                if s.labels.get("drift_found") == "true":
                    drift_checks["drift_found"] += val
                else:
                    drift_checks["clean"] += val

        elif metric.name == "config_saves":
            for s in metric.samples:
                if s.name == "config_saves_total":
                    saves_total += int(s.value)

        elif metric.name == "config_rollbacks":
            for s in metric.samples:
                if s.name == "config_rollbacks_total":
                    rollbacks_total += int(s.value)

    sorted_endpoints = sorted(endpoints.values(), key=lambda x: x["requests"], reverse=True)
    return {
        "total_requests": total_requests,
        "error_requests": error_requests,
        "error_rate_pct": round((error_requests / total_requests) * 100, 2) if total_requests else 0.0,
        "validations": validations,
        "drift_checks": drift_checks,
        "saves_total": saves_total,
        "rollbacks_total": rollbacks_total,
        "endpoints": sorted_endpoints,
        "raw_prometheus_text": generate_latest().decode("utf-8"),
    }
