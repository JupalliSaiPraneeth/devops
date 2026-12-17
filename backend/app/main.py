from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api import applications, audit, auth, configurations, drift, environments
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.monitoring.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
    get_metrics_summary,
    render_prometheus_metrics,
)
from app.services.seed_service import seed_initial_data


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Centralized DevOps YAML Configuration Governance, Validation, Drift Detection & Observability API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def prometheus_http_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration = time.perf_counter() - start
    route = request.scope.get("route")
    path_label = route.path if route else request.url.path
    if path_label not in {"/metrics", "/monitoring/summary"}:
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            path=path_label,
            status_code=str(response.status_code),
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method,
            path=path_label,
        ).observe(duration)
    return response


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "healthy", "service": settings.APP_NAME, "version": settings.APP_VERSION}


@app.get("/metrics", tags=["Monitoring"])
def prometheus_metrics() -> Response:
    payload, content_type = render_prometheus_metrics()
    return Response(content=payload, media_type=content_type)


@app.get("/monitoring/summary", tags=["Monitoring"])
def monitoring_summary() -> dict:
    return get_metrics_summary()


app.include_router(auth.router)
app.include_router(applications.router)
app.include_router(environments.router)
app.include_router(configurations.router)
app.include_router(drift.router)
app.include_router(audit.router)
