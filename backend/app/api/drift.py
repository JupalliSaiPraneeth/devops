from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Application, Configuration, Environment, User
from app.schemas.dto import DriftReportOut
from app.security.auth import get_current_user
from app.services.audit_service import record_audit
from app.services.drift_service import detect_environment_drift

router = APIRouter(prefix="/drift", tags=["Drift Detection"])


@router.get("/compare", response_model=DriftReportOut)
def compare_environments(
    application_id: int = Query(...),
    source_env: str = Query(default="development"),
    target_env: str = Query(default="production"),
    file_name: str = Query(default="config.yaml"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DriftReportOut:
    app_obj = db.query(Application).filter(Application.id == application_id).first()
    if not app_obj:
        raise HTTPException(status_code=404, detail="Application not found")

    src_env_obj = db.query(Environment).filter(Environment.name == source_env.lower()).first()
    tgt_env_obj = db.query(Environment).filter(Environment.name == target_env.lower()).first()
    if not src_env_obj or not tgt_env_obj:
        raise HTTPException(status_code=404, detail="Source or target environment not found")

    src_cfg = (
        db.query(Configuration)
        .filter(
            Configuration.application_id == application_id,
            Configuration.environment_id == src_env_obj.id,
            Configuration.file_name == file_name,
        )
        .first()
    )
    tgt_cfg = (
        db.query(Configuration)
        .filter(
            Configuration.application_id == application_id,
            Configuration.environment_id == tgt_env_obj.id,
            Configuration.file_name == file_name,
        )
        .first()
    )
    if not src_cfg or not tgt_cfg:
        raise HTTPException(
            status_code=404,
            detail=f"Configuration '{file_name}' missing in '{source_env}' or '{target_env}'",
        )

    report = detect_environment_drift(
        application_id=app_obj.id,
        application_name=app_obj.name,
        source_env=src_env_obj.name,
        target_env=tgt_env_obj.name,
        file_name=file_name,
        source_yaml=src_cfg.content_yaml,
        target_yaml=tgt_cfg.content_yaml,
    )
    record_audit(
        db,
        current_user,
        action="DRIFT_CHECKED",
        resource_type="application",
        resource_id=str(app_obj.id),
        details=(
            f"Compared {app_obj.name} ({src_env_obj.name} -> {tgt_env_obj.name}): "
            f"unintended={report.unintended_drift_count}, critical={report.critical_drift_count}"
        ),
    )
    db.commit()
    return report
