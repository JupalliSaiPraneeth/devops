"""Reproducible experimental evaluation harness for the DevOps Configuration Management System.

Executes four controlled experiments using real code paths and a live FastAPI/Uvicorn server:
  Experiment 1: 200-Configuration Validation Benchmark (100 valid + 100 fault-injected across Syntax, Schema, Policy)
  Experiment 2: Environment Drift Detection Benchmark (intentional overrides vs unintended/critical drift)
  Experiment 3: Concurrent User Performance Benchmark (1, 5, 10, 25, 50 concurrent HTTP clients against live uvicorn)
  Experiment 4: Version Rollback & Recovery Latency Benchmark
"""
from __future__ import annotations

import os
import platform
import random
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.drift_service import detect_environment_drift
from app.services.validation_service import validate_configuration_yaml


def _make_valid_yaml(app_idx: int, env: str) -> str:
    port = 8000 + (app_idx % 500)
    db_host = "localhost" if env == "development" else f"{env}-db-{app_idx}.internal"
    ssl_mode = "prefer" if env == "development" else "verify-full"
    pay_mode = "live" if env == "production" else "sandbox"
    log_level = "WARNING" if env == "production" else ("INFO" if env == "testing" else "DEBUG")
    tls = "true" if env == "production" else "false"
    secret_ref = f"vault:secret/app-{app_idx}/{env}/db_pass"
    return f"""environment: {env}
application:
  name: service-{app_idx}
  port: {port}
  replicas: {3 if env == 'production' else 1}
  debug: {str(env == 'development').lower()}
database:
  host: {db_host}
  port: 5432
  name: svc_{app_idx}_{env}
  ssl_mode: {ssl_mode}
  password: {secret_ref}
payment:
  mode: {pay_mode}
  provider: stripe
  timeout_ms: 3000
logging:
  level: {log_level}
  format: json
security:
  tls_enabled: {tls}
  auth_required: true
"""


def run_experiment_1_validation_200() -> dict:
    """100 valid YAML configs + 100 fault-injected YAML configs across all 3 layers."""
    envs = ["development", "testing", "production"]
    latencies_ms = []

    # 100 Valid configurations
    false_positives = 0
    for i in range(100):
        env = envs[i % 3]
        yaml_text = _make_valid_yaml(i, env)
        res = validate_configuration_yaml(yaml_text, env)
        latencies_ms.append(res.duration_ms)
        if not res.valid:
            false_positives += 1

    # 100 Fault-injected configurations (20 syntax, 30 schema, 50 policy)
    fault_detected = 0
    layer_hits = {"syntax": 0, "schema": 0, "policy": 0}
    layer_totals = {"syntax": 0, "schema": 0, "policy": 0}

    for i in range(100):
        if i < 10:
            # Unclosed bracket / indentation syntax error
            env = envs[i % 3]
            bad_yaml = _make_valid_yaml(i, env).replace("port: 5432", "port: [5432")
            expected = "syntax"
        elif i < 20:
            # Duplicate key syntax error
            env = envs[i % 3]
            bad_yaml = _make_valid_yaml(i, env) + "  extra_dup: 1\n  extra_dup: 2\n"
            expected = "syntax"
        elif i < 35:
            # Schema type mismatch (port as string)
            env = envs[i % 3]
            bad_yaml = _make_valid_yaml(i, env).replace(f"port: {8000 + (i % 500)}", 'port: "eight-thousand"')
            expected = "schema"
        elif i < 50:
            # Missing required database block
            env = envs[i % 3]
            bad_yaml = f"environment: {env}\napplication:\n  name: svc-{i}\n  port: 8080\n"
            expected = "schema"
        elif i < 65:
            # Production DEBUG logging violation
            env = "production"
            bad_yaml = _make_valid_yaml(i, "production").replace("level: WARNING", "level: DEBUG")
            expected = "policy"
        elif i < 80:
            # Production sandbox payment violation
            env = "production"
            bad_yaml = _make_valid_yaml(i, "production").replace("mode: live", "mode: sandbox")
            expected = "policy"
        elif i < 90:
            # Production TLS disabled violation
            env = "production"
            bad_yaml = _make_valid_yaml(i, "production").replace("tls_enabled: true", "tls_enabled: false")
            expected = "policy"
        else:
            # Production plaintext secret exposure
            env = "production"
            bad_yaml = _make_valid_yaml(i, "production").replace(
                f"vault:secret/app-{i}/production/db_pass", "PlaintextSecret999!"
            )
            expected = "policy"

        layer_totals[expected] += 1
        res = validate_configuration_yaml(bad_yaml, env)
        latencies_ms.append(res.duration_ms)
        if not res.valid and any(issue.layer == expected for issue in res.issues):
            fault_detected += 1
            layer_hits[expected] += 1

    return {
        "valid_samples": 100,
        "fault_samples": 100,
        "faults_detected": fault_detected,
        "detection_rate_pct": round((fault_detected / 100) * 100, 2),
        "false_positives": false_positives,
        "false_positive_rate_pct": round((false_positives / 100) * 100, 2),
        "layer_breakdown": {
            k: f"{layer_hits[k]}/{layer_totals[k]}" for k in ("syntax", "schema", "policy")
        },
        "avg_validation_ms": round(statistics.mean(latencies_ms), 3),
        "median_validation_ms": round(statistics.median(latencies_ms), 3),
        "p95_validation_ms": round(sorted(latencies_ms)[int(0.95 * len(latencies_ms)) - 1], 3),
    }


def run_experiment_2_drift() -> dict:
    """20 clean policy-aligned env pairs + 20 pairs with seeded unintended/critical drift."""
    clean_false_positives = 0
    seeded_true_positives = 0
    total_intentional = 0
    total_drift_items = 0

    for i in range(20):
        dev_y = _make_valid_yaml(i, "development")
        prod_y = _make_valid_yaml(i, "production")
        clean_rep = detect_environment_drift(i + 1, f"service-{i}", "development", "production", "config.yaml", dev_y, prod_y)
        total_intentional += clean_rep.intentional_overrides
        if clean_rep.drift_detected:
            clean_false_positives += 1

        # Seeded drift: port divergence + missing/added key
        drifted_prod = prod_y.replace(f"port: {8000 + (i % 500)}", "port: 9999") + "untracked_flag: true\n"
        drift_rep = detect_environment_drift(i + 1, f"service-{i}", "development", "production", "config.yaml", dev_y, drifted_prod)
        if drift_rep.drift_detected and drift_rep.critical_drift_count >= 1 and drift_rep.unintended_drift_count >= 1:
            seeded_true_positives += 1
            total_drift_items += drift_rep.critical_drift_count + drift_rep.unintended_drift_count

    return {
        "clean_pairs_tested": 20,
        "clean_false_positives": clean_false_positives,
        "avg_intentional_overrides_per_pair": round(total_intentional / 20, 2),
        "seeded_drift_pairs_tested": 20,
        "seeded_drift_detected": seeded_true_positives,
        "drift_detection_rate_pct": round((seeded_true_positives / 20) * 100, 2),
        "total_drift_anomalies_flagged": total_drift_items,
    }


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def run_experiment_3_and_4_live_concurrency_and_rollback() -> tuple[list[dict], dict]:
    """Spin up live uvicorn server and test 1, 5, 10, 25, 50 concurrent users + rollback."""
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    concurrency_levels = [1, 5, 10, 25, 50]
    requests_per_user = 4
    concurrency_results = []

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "perf_eval.db"
        repo_path = Path(tmp) / "configs"
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        env["CONFIG_REPO_DIR"] = str(repo_path)

        proc = subprocess.Popen(
            [
                str(BACKEND_DIR / ".venv" / "bin" / "uvicorn"),
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        try:
            # Wait for /health
            for _ in range(30):
                try:
                    r = httpx.get(f"{base_url}/health", timeout=1.0)
                    if r.status_code == 200:
                        break
                except Exception:
                    time.sleep(0.25)

            token = httpx.post(
                f"{base_url}/auth/login",
                json={"username": "admin", "password": "admin123"},
                timeout=5.0,
            ).json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            configs = httpx.get(f"{base_url}/configs", headers=headers, timeout=5.0).json()
            dev_cfg = next(
                c for c in configs if c["application_name"] == "ecommerce" and c["environment_name"] == "development"
            )
            sample_yaml = dev_cfg["content_yaml"]

            def worker_task(req_idx: int) -> tuple[bool, float]:
                t0 = time.perf_counter()
                try:
                    with httpx.Client(base_url=base_url, headers=headers, timeout=10.0) as client:
                        if req_idx % 2 == 0:
                            resp = client.get("/configs")
                        else:
                            resp = client.post(
                                "/configs/validate",
                                json={"content_yaml": sample_yaml, "environment_name": "development"},
                            )
                        elapsed_ms = (time.perf_counter() - t0) * 1000
                        return resp.status_code == 200, elapsed_ms
                except Exception:
                    elapsed_ms = (time.perf_counter() - t0) * 1000
                    return False, elapsed_ms

            for users in concurrency_levels:
                total_reqs = users * requests_per_user
                latencies = []
                failures = 0
                wall_start = time.perf_counter()
                with ThreadPoolExecutor(max_workers=users) as pool:
                    futures = [pool.submit(worker_task, idx) for idx in range(total_reqs)]
                    for fut in as_completed(futures):
                        ok, ms = fut.result()
                        latencies.append(ms)
                        if not ok:
                            failures += 1
                wall_sec = time.perf_counter() - wall_start
                sorted_lat = sorted(latencies)
                p95_idx = max(0, int(0.95 * len(sorted_lat)) - 1)
                concurrency_results.append(
                    {
                        "concurrent_users": users,
                        "total_requests": total_reqs,
                        "avg_ms": round(statistics.mean(latencies), 2),
                        "median_ms": round(statistics.median(latencies), 2),
                        "p95_ms": round(sorted_lat[p95_idx], 2),
                        "rps": round(total_reqs / wall_sec, 2),
                        "failure_rate_pct": round((failures / total_reqs) * 100, 2),
                    }
                )

            # Experiment 4: Update + Rollback recovery timing
            upd = httpx.put(
                f"{base_url}/configs/{dev_cfg['id']}",
                headers=headers,
                json={
                    "content_yaml": sample_yaml.replace("replicas: 1", "replicas: 5"),
                    "change_description": "Experiment update v2",
                    "expected_version": 1,
                },
                timeout=5.0,
            )
            assert upd.status_code == 200

            t_rb = time.perf_counter()
            rb = httpx.post(
                f"{base_url}/configs/{dev_cfg['id']}/rollback",
                headers=headers,
                json={"target_version": 1, "reason": "Experiment recovery check"},
                timeout=5.0,
            )
            rollback_ms = round((time.perf_counter() - t_rb) * 1000, 2)
            assert rb.status_code == 200
            rb_body = rb.json()
            rollback_metrics = {
                "rollback_success": "replicas: 1" in rb_body["content_yaml"],
                "new_version_created": rb_body["current_version"],
                "rollback_duration_ms": rollback_ms,
            }
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    return concurrency_results, rollback_metrics


if __name__ == "__main__":
    random.seed(42)
    exp1 = run_experiment_1_validation_200()
    exp2 = run_experiment_2_drift()
    exp3, exp4 = run_experiment_3_and_4_live_concurrency_and_rollback()

    print("=== Environment Metadata ===")
    print(f"Python: {platform.python_version()} | OS: {platform.system()} {platform.release()} | Machine: {platform.machine()}")
    print("\n=== Experiment 1: 200-Sample YAML Validation ===")
    for k, v in exp1.items():
        print(f"  {k}: {v}")
    print("\n=== Experiment 2: Policy-Aware Environment Drift Detection ===")
    for k, v in exp2.items():
        print(f"  {k}: {v}")
    print("\n=== Experiment 3: Concurrent Load Benchmark (Live Uvicorn) ===")
    for row in exp3:
        print(f"  {row}")
    print("\n=== Experiment 4: Configuration Recovery & Rollback ===")
    for k, v in exp4.items():
        print(f"  {k}: {v}")
