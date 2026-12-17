"""Advanced Research Experiments (Experiment 5 & Experiment 6).

Experiment 5: Scripted Traditional Baseline (yaml.safe_load + raw diff + file copy)
              vs. ConfigGuard on identical 200-sample validation, 40-pair drift,
              and rollback datasets.
              (Note: Human participant timing is kept separate per docs/HUMAN_EVALUATION_PROTOCOL.md.)

Experiment 6: Extended Concurrency & Resource Benchmark (up to 1,500 requests per run)
              with avg, median, p95, p99 latency, RPS, failure rate, and CPU/RSS memory sampling.
"""
from __future__ import annotations

import difflib
import os
import platform
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx
import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
SCRIPTS_DIR = ROOT_DIR / "scripts"
for p in (str(BACKEND_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from evaluate_system import _make_valid_yaml
from app.services.drift_service import detect_environment_drift
from app.services.validation_service import validate_configuration_yaml


def _build_200_validation_corpus() -> tuple[list[tuple[str, str]], list[tuple[str, str, str]]]:
    envs = ["development", "testing", "production"]
    valid_samples = [(_make_valid_yaml(i, envs[i % 3]), envs[i % 3]) for i in range(100)]
    fault_samples = []
    for i in range(100):
        if i < 10:
            env = envs[i % 3]
            y = _make_valid_yaml(i, env).replace("port: 5432", "port: [5432")
            fault_samples.append((y, env, "syntax"))
        elif i < 20:
            env = envs[i % 3]
            y = _make_valid_yaml(i, env) + "  extra_dup: 1\n  extra_dup: 2\n"
            fault_samples.append((y, env, "syntax"))
        elif i < 35:
            env = envs[i % 3]
            y = _make_valid_yaml(i, env).replace(f"port: {8000 + (i % 500)}", 'port: "eight-thousand"')
            fault_samples.append((y, env, "schema"))
        elif i < 50:
            env = envs[i % 3]
            y = f"environment: {env}\napplication:\n  name: svc-{i}\n  port: 8080\n"
            fault_samples.append((y, env, "schema"))
        elif i < 65:
            y = _make_valid_yaml(i, "production").replace("level: WARNING", "level: DEBUG")
            fault_samples.append((y, "production", "policy"))
        elif i < 80:
            y = _make_valid_yaml(i, "production").replace("mode: live", "mode: sandbox")
            fault_samples.append((y, "production", "policy"))
        elif i < 90:
            y = _make_valid_yaml(i, "production").replace("tls_enabled: true", "tls_enabled: false")
            fault_samples.append((y, "production", "policy"))
        else:
            y = _make_valid_yaml(i, "production").replace(
                f"vault:secret/app-{i}/production/db_pass", "PlaintextSecret999!"
            )
            fault_samples.append((y, "production", "policy"))
    return valid_samples, fault_samples


def _scripted_baseline_validate(yaml_text: str) -> tuple[bool, float]:
    """Traditional scripted baseline: standard yaml.safe_load without schema or policy checks."""
    t0 = time.perf_counter()
    try:
        loaded = yaml.safe_load(yaml_text)
        valid = isinstance(loaded, dict)
    except yaml.YAMLError:
        valid = False
    return valid, (time.perf_counter() - t0) * 1000


def _scripted_baseline_drift(src_yaml: str, tgt_yaml: str) -> bool:
    """Traditional text diff baseline: flags any textual difference across environments."""
    diff_lines = list(
        difflib.unified_diff(src_yaml.splitlines(), tgt_yaml.splitlines(), lineterm="")
    )
    return len(diff_lines) > 0


def run_experiment_5_baseline_vs_configguard() -> dict:
    valid_samples, fault_samples = _build_200_validation_corpus()

    # 1. Validation comparison
    base_lat, cg_lat = [], []
    base_fp, cg_fp = 0, 0
    base_tp, cg_tp = 0, 0

    for y, env in valid_samples:
        ok_b, ms_b = _scripted_baseline_validate(y)
        base_lat.append(ms_b)
        if not ok_b:
            base_fp += 1

        res_c = validate_configuration_yaml(y, env)
        cg_lat.append(res_c.duration_ms)
        if not res_c.valid:
            cg_fp += 1

    for y, env, expected_layer in fault_samples:
        ok_b, ms_b = _scripted_baseline_validate(y)
        base_lat.append(ms_b)
        if not ok_b:
            base_tp += 1

        res_c = validate_configuration_yaml(y, env)
        cg_lat.append(res_c.duration_ms)
        if not res_c.valid and any(issue.layer == expected_layer for issue in res_c.issues):
            cg_tp += 1

    # 2. Drift comparison (20 clean aligned + 20 seeded drift)
    base_drift_fp, cg_drift_fp = 0, 0
    base_drift_tp, cg_drift_tp = 0, 0

    for i in range(20):
        dev_y = _make_valid_yaml(i, "development")
        prod_y = _make_valid_yaml(i, "production")
        drifted_prod = prod_y.replace(f"port: {8000 + (i % 500)}", "port: 9999") + "untracked_flag: true\n"

        if _scripted_baseline_drift(dev_y, prod_y):
            base_drift_fp += 1
        if _scripted_baseline_drift(dev_y, drifted_prod):
            base_drift_tp += 1

        if detect_environment_drift(i + 1, f"svc-{i}", "development", "production", "config.yaml", dev_y, prod_y).drift_detected:
            cg_drift_fp += 1
        if detect_environment_drift(i + 1, f"svc-{i}", "development", "production", "config.yaml", dev_y, drifted_prod).drift_detected:
            cg_drift_tp += 1

    # 3. Rollback timing comparison (scripted file copy vs ConfigGuard API rollback)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        v1_backup = tmp_path / "config.yaml.v1.bak"
        live_file = tmp_path / "config.yaml"
        v1_backup.write_text(valid_samples[0][0], encoding="utf-8")
        live_file.write_text(valid_samples[0][0].replace("replicas: 1", "replicas: 5"), encoding="utf-8")

        t_copy = time.perf_counter()
        shutil.copy2(v1_backup, live_file)
        scripted_rollback_ms = round((time.perf_counter() - t_copy) * 1000, 3)

    return {
        "validation": {
            "baseline_detection_rate_pct": round((base_tp / 100) * 100, 2),
            "baseline_detected_count": base_tp,
            "baseline_false_positives": base_fp,
            "baseline_avg_ms": round(statistics.mean(base_lat), 3),
            "configguard_detection_rate_pct": round((cg_tp / 100) * 100, 2),
            "configguard_detected_count": cg_tp,
            "configguard_false_positives": cg_fp,
            "configguard_avg_ms": round(statistics.mean(cg_lat), 3),
        },
        "drift": {
            "baseline_true_positive_rate_pct": round((base_drift_tp / 20) * 100, 2),
            "baseline_false_positive_rate_pct": round((base_drift_fp / 20) * 100, 2),
            "configguard_true_positive_rate_pct": round((cg_drift_tp / 20) * 100, 2),
            "configguard_false_positive_rate_pct": round((cg_drift_fp / 20) * 100, 2),
        },
        "rollback_scripted_file_copy_ms": scripted_rollback_ms,
    }


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _sample_process_stats(pid: int, stop_event: threading.Event, samples: list[tuple[float, float]]) -> None:
    while not stop_event.is_set():
        res = subprocess.run(
            ["ps", "-o", "%cpu=,rss=", "-p", str(pid)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            parts = res.stdout.strip().split()
            if len(parts) == 2:
                try:
                    cpu_pct = float(parts[0])
                    rss_mb = float(parts[1]) / 1024.0
                    samples.append((cpu_pct, rss_mb))
                except ValueError:
                    pass
        time.sleep(0.25)


def run_experiment_6_extended_load() -> tuple[list[dict], float]:
    """Run 1,000+ request concurrency benchmark with CPU/RSS sampling + governed rollback."""
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    # (concurrent_users, requests_per_user) -> total requests up to 1,500
    stages = [
        (1, 50),     # 50 requests
        (10, 30),    # 300 requests
        (25, 40),    # 1,000 requests
        (50, 30),    # 1,500 requests
    ]
    results = []

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "ext_load.db"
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
            for _ in range(30):
                try:
                    if httpx.get(f"{base_url}/health", timeout=1.0).status_code == 200:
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

            for users, reqs_per_user in stages:
                total_reqs = users * reqs_per_user
                latencies = []
                failures = 0
                resource_samples: list[tuple[float, float]] = []
                stop_ev = threading.Event()
                sampler = threading.Thread(
                    target=_sample_process_stats,
                    args=(proc.pid, stop_ev, resource_samples),
                    daemon=True,
                )
                sampler.start()

                def worker_fn(idx: int) -> tuple[bool, float]:
                    t0 = time.perf_counter()
                    try:
                        with httpx.Client(base_url=base_url, headers=headers, timeout=15.0) as client:
                            if idx % 2 == 0:
                                r = client.get("/configs")
                            else:
                                r = client.post(
                                    "/configs/validate",
                                    json={"content_yaml": sample_yaml, "environment_name": "development"},
                                )
                            return r.status_code == 200, (time.perf_counter() - t0) * 1000
                    except Exception:
                        return False, (time.perf_counter() - t0) * 1000

                wall_start = time.perf_counter()
                with ThreadPoolExecutor(max_workers=users) as pool:
                    futures = [pool.submit(worker_fn, i) for i in range(total_reqs)]
                    for fut in as_completed(futures):
                        ok, ms = fut.result()
                        latencies.append(ms)
                        if not ok:
                            failures += 1
                wall_sec = time.perf_counter() - wall_start

                stop_ev.set()
                sampler.join(timeout=2.0)

                sorted_lat = sorted(latencies)
                p95_idx = max(0, int(0.95 * len(sorted_lat)) - 1)
                p99_idx = max(0, int(0.99 * len(sorted_lat)) - 1)
                cpus = [s[0] for s in resource_samples] or [0.0]
                mems = [s[1] for s in resource_samples] or [0.0]

                results.append(
                    {
                        "concurrent_users": users,
                        "total_requests": total_reqs,
                        "avg_ms": round(statistics.mean(latencies), 2),
                        "median_ms": round(statistics.median(latencies), 2),
                        "p95_ms": round(sorted_lat[p95_idx], 2),
                        "p99_ms": round(sorted_lat[p99_idx], 2),
                        "rps": round(total_reqs / wall_sec, 2),
                        "failure_rate_pct": round((failures / total_reqs) * 100, 2),
                        "peak_cpu_pct": round(max(cpus), 1),
                        "avg_rss_mb": round(statistics.mean(mems), 1),
                        "peak_rss_mb": round(max(mems), 1),
                    }
                )

            # Governed rollback timing on same live instance
            httpx.put(
                f"{base_url}/configs/{dev_cfg['id']}",
                headers=headers,
                json={
                    "content_yaml": sample_yaml.replace("replicas: 1", "replicas: 4"),
                    "change_description": "Extended benchmark edit",
                    "expected_version": 1,
                },
                timeout=5.0,
            )
            t_rb = time.perf_counter()
            rb = httpx.post(
                f"{base_url}/configs/{dev_cfg['id']}/rollback",
                headers=headers,
                json={"target_version": 1, "reason": "Extended benchmark rollback"},
                timeout=5.0,
            )
            assert rb.status_code == 200
            governed_rollback_ms = round((time.perf_counter() - t_rb) * 1000, 2)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    return results, governed_rollback_ms


if __name__ == "__main__":
    exp5 = run_experiment_5_baseline_vs_configguard()
    exp6, cg_rb_ms = run_experiment_6_extended_load()
    exp5["rollback_configguard_api_ms"] = cg_rb_ms

    print("=== Environment Metadata ===")
    print(f"Python: {platform.python_version()} | OS: {platform.system()} {platform.release()} | Machine: {platform.machine()}")
    print("\n=== Experiment 5: Scripted Baseline vs. ConfigGuard ===")
    print("  Validation:", exp5["validation"])
    print("  Drift:", exp5["drift"])
    print(
        f"  Rollback: scripted_file_copy_ms={exp5['rollback_scripted_file_copy_ms']} "
        f"| configguard_governed_rollback_ms={exp5['rollback_configguard_api_ms']}"
    )
    print("\n=== Experiment 6: Extended Load Benchmark (50 to 1,500 Requests + CPU/Memory) ===")
    for row in exp6:
        print(f"  {row}")
