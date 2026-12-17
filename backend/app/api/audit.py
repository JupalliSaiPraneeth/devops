from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import (
    Application,
    AuditLog,
    Configuration,
    ConfigurationVersion,
    Environment,
    User,
    ValidationEvent,
)
from app.schemas.dto import AuditLogOut, DashboardStatsOut
from app.security.auth import get_current_user

router = APIRouter(tags=["Audit & Dashboard"])


@router.get("/audit-logs", response_model=List[AuditLogOut])
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=250),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[AuditLogOut]:
    logs = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit).all()
    return [AuditLogOut.model_validate(entry) for entry in logs]


@router.get("/dashboard/stats", response_model=DashboardStatsOut)
def get_dashboard_stats(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> DashboardStatsOut:
    recent_logs = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(10).all()
    return DashboardStatsOut(
        total_applications=db.query(Application).count(),
        total_environments=db.query(Environment).count(),
        total_configurations=db.query(Configuration).count(),
        total_versions=db.query(ConfigurationVersion).count(),
        validations_passed=db.query(ValidationEvent).filter(ValidationEvent.passed.is_(True)).count(),
        validations_failed=db.query(ValidationEvent).filter(ValidationEvent.passed.is_(False)).count(),
        pending_approvals=db.query(Configuration).filter(Configuration.status == "pending_approval").count(),
        recent_audit_logs=[AuditLogOut.model_validate(entry) for entry in recent_logs],
    )
