# Testing & Experimental Evaluation Report

**System:** ConfigGuard — DevOps-Based Configuration Management System  
**Test Environment:** Python `3.9.6`, OS `Darwin 25.6.0` (`arm64`), Node `v22.23.5`, FastAPI + SQLAlchemy (SQLite local harness) + Uvicorn, Playwright Chromium `160.0.8195.19`

---

## 1. Automated Software Quality & Security Test Suite (`pytest`)

All **24 automated tests** across 7 modules in `backend/tests/` passed:

| Module | Scope Covered | Result |
| :--- | :--- | :--- |
| `test_auth.py` | Valid login (`200`), invalid login (`401`), RBAC user registration (`403`/`201`) | 3 / 3 Passed |
| `test_yaml_validation.py` | Test Cases A–F (valid, syntax error, missing field, wrong type, prod policy, empty YAML, duplicate keys) | 7 / 7 Passed |
| `test_environments.py` | Environment creation (`201`) & multi-env drift classification (dev/testing/production) | 2 / 2 Passed |
| `test_configurations.py` | Full CRUD lifecycle (`201`/`200`/`422`/`200 delete`/`404`) | 1 / 1 Passed |
| `test_versions.py` | Version lineage (`v1 -> v2 -> rollback v3`), Git commit hashes, audit log trail | 1 / 1 Passed |
| `test_security.py` | Unauthenticated blocks (`401`), RBAC + Prod approval gate (`403`/`200`), `!!python/object` YAML rejection, path traversal rejection (`422` + `ValueError`), optimistic concurrency `409 Conflict`, secret non-exposure | 6 / 6 Passed |
| `test_security_extended.py` | Malformed/expired/`alg=none` JWTs (`401`), CORS origin enforcement, oversized (>1 MB) & 60-level nested YAML handling, SQLi & control-char fuzzing | 4 / 4 Passed |

Frontend production bundle (`cd frontend && npm run build`) also passed (`1651 modules transformed`).

---

## 2. Functional & Integration Test Matrix (`TC01`–`TC10`)

| Test ID | Test Scenario | Expected Result | Actual Observed Result | Status |
| :--- | :--- | :--- | :--- | :--- |
| `TC01` | Valid YAML upload/validation | Accepted | `valid=True`, `layers_passed={syntax: True, schema: True, policy: True}` | Passed |
| `TC02` | Invalid YAML upload | Rejected | Rejected at Layer 1 with line/column error; `PUT`/`POST` returns `422` | Passed |
| `TC03` | Missing mandatory field | Error identified | Layer 2 JSON Schema flagged missing `environment` / `database` | Passed |
| `TC04` | Environment comparison | Differences identified | Intentional overrides vs unintended/critical drift classified accurately | Passed |
| `TC05` | Configuration rollback | Previous version restored | Rolled back `v2 -> v1` as new `v3` in `59.13 ms`–`59.68 ms` | Passed |
| `TC06` | Unauthorized API request | Access denied | `401` when unauthenticated/malformed JWT; `403` when `developer`/`viewer` targets protected actions | Passed |
| `TC07` | Concurrent API requests | Stable responses | `0.0%` failures across 1–50 concurrent users (up to `1,500` requests/run) | Passed |
| `TC08` | Docker restart persistence | Data persists | `docker-compose.yml` configured with named volumes (`postgres_data`, `config_repo`) | Not Executed Locally (`docker` CLI absent) |
| `TC09` | Prometheus metrics | Metrics collected | Live `/metrics` verified exposing HTTP & validation counters; `prometheus.yml` configured | Partially Verified (`/metrics` live; container scrape unexecuted) |
| `TC10` | Grafana dashboard | Metrics visualized | Provisioned datasource & 6-panel dashboard JSON configured in `monitoring/grafana/` | Not Executed Locally (`docker` CLI absent) |

---

## 3. Experimental Evaluation Results

### Experiment 1: 200-Sample YAML Validation (`scripts/evaluate_system.py`)
- **Dataset:** 100 valid multi-environment YAML configurations + 100 fault-injected configurations (`20` syntax, `30` schema, `50` policy violations).
- **Fault Detection Rate:** **100.0%** (`100 / 100`: `20/20` syntax, `30/30` schema, `50/50` policy)
- **False Positive Rate:** **0.0%** (`0 / 100` valid configurations flagged)
- **Validation Latency:** Mean `1.028 ms`, Median `1.120 ms`, p95 `1.165 ms`

### Experiment 2: Policy-Aware Environment Drift Detection (`scripts/evaluate_system.py`)
- **Clean Policy-Aligned Pairs (`development` vs `production`):** `20` pairs tested, **0 false positives** (avg `10.0` intentional overrides per pair).
- **Seeded Drift Pairs:** `20` pairs tested, **20 / 20 detected (100.0%)** (`40` drift anomalies flagged).

### Experiment 5: Scripted Traditional Baseline vs. ConfigGuard (`scripts/run_advanced_experiments.py`)
*(Human participant timing is kept separate per `docs/HUMAN_EVALUATION_PROTOCOL.md`.)*

| Evaluation Dimension | Scripted Baseline (`yaml.safe_load` + `unified_diff` + `shutil.copy2`) | ConfigGuard (Proposed System) |
| :--- | :---: | :---: |
| Validation Fault Detection (`100` faults) | **10.0%** (`10 / 100`) | **100.0%** (`100 / 100`) |
| Validation False Positives (`100` valid) | `0` | `0` |
| Avg Validation Time | `1.068 ms` | `1.187 ms` |
| Drift True Positive Rate (`20` seeded pairs) | `100.0%` | `100.0%` |
| Drift False Positive Rate (`20` clean aligned pairs) | **100.0%** (`20 / 20` false alarms) | **0.0%** (`0 / 20`) |
| Rollback Time | `0.227 ms` (no RBAC, validation, or audit) | `59.13 ms` (RBAC + SHA-256 + Git + audit) |

### Experiment 6: Extended Concurrent Load Benchmark (`scripts/run_advanced_experiments.py`)
Workload: Alternating `GET /configs` and `POST /configs/validate` against live Uvicorn (`2,850` total requests across 4 stages) with `ps` CPU/RSS sampling.

| Concurrent Users | Total Requests | Avg (ms) | Median (ms) | p95 (ms) | p99 (ms) | RPS | Failure Rate | Peak CPU (%) | Avg / Peak RSS (MB) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | 50 | 6.05 | 6.10 | 7.84 | 8.51 | 164.44 | 0.0% | 57.7% | 72.4 / 72.6 |
| 10 | 300 | 33.72 | 29.59 | 64.04 | 90.66 | 286.05 | 0.0% | 110.6% | 75.3 / 76.6 |
| 25 | 1,000 | 92.80 | 70.03 | 200.29 | 611.97 | 260.39 | 0.0% | 119.4% | 79.5 / 80.2 |
| 50 | 1,500 | 170.30 | 155.29 | 283.16 | 487.83 | 287.48 | 0.0% | 118.5% | 84.5 / 86.1 |

### Experiment 7: Security Testing (`backend/tests/test_security*.py`)
- Malformed, tampered, expired, wrong-secret, and `alg=none` JWT tokens: all rejected (`401`).
- Untrusted CORS origin (`https://evil.attacker.example`): `Access-Control-Allow-Origin` withheld; trusted origin allowed.
- Oversized (>1 MB) YAML payload: rejected cleanly (`422`); 60-level deeply nested YAML handled without server crash (`200`).
- SQL injection & null-byte/control-char fuzzing: rejected cleanly (`401`/`422`), zero `500` errors.
- Path traversal (`../../etc/passwd.yaml`): blocked at schema (`422`) and storage confinement (`ValueError`).
- Concurrent update race (`expected_version` mismatch): blocked with `409 Conflict`.

### Experiment 8: Frontend E2E Browser Testing (`frontend/e2e/configguard.spec.mjs`)
Executed headless Playwright Chromium against live Uvicorn + Vite (`scripts/run_playwright_e2e.sh`):
- Verified complete flow: Login -> App registration (`e2e-service`) -> 3-layer YAML validation -> Save `v2` -> Create & Delete config with confirmation dialog -> Drift Detection view -> Version History & Rollback (`v3`) + Audit Log verification (`CONFIG_ROLLBACK`).
- Result: **1 / 1 Passed** (`1.8s` test execution).
