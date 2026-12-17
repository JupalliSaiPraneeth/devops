# ConfigGuard — DevOps-Based Configuration Management System

Centralized, web-based application configuration governance, 3-layer automated YAML validation, policy-aware environment drift detection, Git/DB version lineage with rollback, RBAC & audit logging, and Prometheus/Grafana observability.

## Architecture

- **Frontend (`frontend/`)**: React 18 + Vite + Monaco Editor (`@monaco-editor/react`) for YAML editing, 3-layer validation diagnostics, side-by-side environment diffing, version lineage, and audit logs.
- **Backend (`backend/`)**: Python FastAPI with SQLAlchemy (PostgreSQL in Docker Compose / SQLite in local dev), `PyYAML` (`UniqueKeySafeLoader`), `jsonschema`, Git-backed YAML persistence, JWT + bcrypt RBAC, and Prometheus `/metrics`.
- **Monitoring (`monitoring/`)**: Prometheus scrape config (`prometheus.yml`) and pre-provisioned Grafana dashboard (`config_manager_dashboard.json`).
- **Evaluation (`scripts/evaluate_system.py`)**: Reproducible benchmark measuring validation latency, fault-detection rate across 10 injected fault classes, drift classification accuracy, and rollback time.

## Seeded Demo Accounts

| Role | Username | Password | Capabilities |
| :--- | :--- | :--- | :--- |
| `admin` | `admin` | `admin123` | Full access across all environments, approvals, rollbacks |
| `devops` | `devops` | `devops123` | Direct production edits, rollbacks, approve/reject requests |
| `developer` | `developer` | `dev123` | Direct edit on `development`/`testing`; submit approval requests for `production` |
| `viewer` | `viewer` | `viewer123` | Read-only configuration, drift, and audit inspection |

## Running with Docker Compose (Recommended for Full Stack)

```bash
docker compose up --build -d
```

- **Web Dashboard**: `http://localhost:3000`
- **FastAPI Swagger Docs**: `http://localhost:8000/docs`
- **Prometheus**: `http://localhost:9090`
- **Grafana**: `http://localhost:3001` (`admin` / `admin123`)

## Running Locally (Without Docker)

### 1. Backend
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

## Running Tests & Research Evaluation Benchmark

```bash
cd backend
.venv/bin/pytest -v
```

```bash
backend/.venv/bin/python scripts/evaluate_system.py
```
