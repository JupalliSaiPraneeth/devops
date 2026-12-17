from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import (
    Application,
    Configuration,
    ConfigurationVersion,
    Environment,
    User,
    ValidationEvent,
)
from app.monitoring.metrics import CONFIG_ROLLBACKS_TOTAL, CONFIG_SAVES_TOTAL
from app.schemas.dto import (
    ApprovalDecisionRequest,
    ConfigurationCreate,
    ConfigurationOut,
    ConfigurationUpdate,
    ConfigurationVersionOut,
    RollbackRequest,
    ValidationRequest,
    ValidationResponse,
)
from app.security.auth import (
    can_direct_modify_environment,
    get_current_user,
    require_roles,
)
from app.services.audit_service import record_audit
from app.services.validation_service import validate_configuration_yaml
from app.services.version_service import create_configuration_version

router = APIRouter(prefix="/configs", tags=["Configurations"])


def _to_config_out(cfg: Configuration) -> ConfigurationOut:
    return ConfigurationOut(
        id=cfg.id,
        application_id=cfg.application_id,
        environment_id=cfg.environment_id,
        application_name=cfg.application.name if cfg.application else "",
        environment_name=cfg.environment.name if cfg.environment else "",
        is_protected=cfg.environment.is_protected if cfg.environment else False,
        file_name=cfg.file_name,
        current_version=cfg.current_version,
        content_yaml=cfg.content_yaml,
        content_hash=cfg.content_hash,
        status=cfg.status,
        pending_yaml=cfg.pending_yaml,
        pending_change_description=cfg.pending_change_description,
        created_at=cfg.created_at,
        updated_at=cfg.updated_at,
    )


def _record_validation_event(
    db: Session,
    result: ValidationResponse,
    configuration_id: Optional[int] = None,
) -> None:
    failed_layer = None
    if not result.layers_passed.get("syntax", True):
        failed_layer = "syntax"
    elif not result.layers_passed.get("schema", True):
        failed_layer = "schema"
    elif not result.layers_passed.get("policy", True):
        failed_layer = "policy"

    db.add(
        ValidationEvent(
            configuration_id=configuration_id,
            environment_name=result.environment,
            passed=result.valid,
            layer_failed=failed_layer,
            error_count=result.error_count,
            duration_ms=result.duration_ms,
        )
    )


@router.get("", response_model=List[ConfigurationOut])
def list_configurations(
    application_id: Optional[int] = Query(default=None),
    environment_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[ConfigurationOut]:
    query = db.query(Configuration)
    if application_id is not None:
        query = query.filter(Configuration.application_id == application_id)
    if environment_id is not None:
        query = query.filter(Configuration.environment_id == environment_id)
    configs = query.order_by(Configuration.application_id.asc(), Configuration.environment_id.asc()).all()
    return [_to_config_out(c) for c in configs]


@router.post("/validate", response_model=ValidationResponse)
def validate_adhoc_yaml(
    payload: ValidationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ValidationResponse:
    result = validate_configuration_yaml(payload.content_yaml, payload.environment_name)
    _record_validation_event(db, result, configuration_id=None)
    record_audit(
        db,
        current_user,
        action="CONFIG_VALIDATED",
        resource_type="configuration",
        resource_id="adhoc",
        details=f"Ad-hoc validation for env='{result.environment}' valid={result.valid} errors={result.error_count}",
        status="success" if result.valid else "failure",
    )
    db.commit()
    return result


@router.get("/{config_id}", response_model=ConfigurationOut)
def get_configuration(
    config_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> ConfigurationOut:
    cfg = db.query(Configuration).filter(Configuration.id == config_id).first()
    if cfg is None:
        raise HTTPException(status_code=404, detail="Configuration not found")
    return _to_config_out(cfg)


@router.post("", response_model=ConfigurationOut, status_code=status.HTTP_201_CREATED)
def create_configuration(
    payload: ConfigurationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "devops", "developer")),
) -> ConfigurationOut:
    app_obj = db.query(Application).filter(Application.id == payload.application_id).first()
    if not app_obj:
        raise HTTPException(status_code=404, detail="Application not found")
    env_obj = db.query(Environment).filter(Environment.id == payload.environment_id).first()
    if not env_obj:
        raise HTTPException(status_code=404, detail="Environment not found")

    if not can_direct_modify_environment(current_user.role, env_obj.name, env_obj.is_protected):
        record_audit(
            db,
            current_user,
            action="CONFIG_CREATE_DENIED",
            resource_type="configuration",
            resource_id=f"{app_obj.name}/{env_obj.name}",
            details=f"Role '{current_user.role}' cannot create config in protected env '{env_obj.name}'",
            status="denied",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{current_user.role}' is not allowed to create configurations in '{env_obj.name}'",
        )

    existing = (
        db.query(Configuration)
        .filter(
            Configuration.application_id == payload.application_id,
            Configuration.environment_id == payload.environment_id,
            Configuration.file_name == payload.file_name,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Configuration already exists for this app/env/file")

    validation = validate_configuration_yaml(payload.content_yaml, env_obj.name)
    _record_validation_event(db, validation, configuration_id=None)
    if not validation.valid:
        record_audit(
            db,
            current_user,
            action="CONFIG_CREATE_INVALID",
            resource_type="configuration",
            resource_id=f"{app_obj.name}/{env_obj.name}",
            details=f"Validation failed with {validation.error_count} errors",
            status="failure",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "Configuration validation failed", "validation": validation.model_dump()},
        )

    cfg = Configuration(
        application_id=app_obj.id,
        environment_id=env_obj.id,
        file_name=payload.file_name,
        current_version=0,
        content_yaml=payload.content_yaml,
        content_hash="",
        status="valid",
        updated_by_id=current_user.id,
    )
    db.add(cfg)
    db.flush()

    create_configuration_version(
        db=db,
        config=cfg,
        env_name=env_obj.name,
        app_name=app_obj.name,
        content_yaml=payload.content_yaml,
        change_description=payload.change_description,
        user=current_user,
        validation_status="passed",
    )
    CONFIG_SAVES_TOTAL.labels(environment=env_obj.name, mode="create").inc()
    record_audit(
        db,
        current_user,
        action="CONFIG_CREATED",
        resource_type="configuration",
        resource_id=str(cfg.id),
        details=f"Created {app_obj.name}/{env_obj.name}/{cfg.file_name} v1",
    )
    db.commit()
    db.refresh(cfg)
    return _to_config_out(cfg)


@router.put("/{config_id}", response_model=ConfigurationOut)
def update_configuration(
    config_id: int,
    payload: ConfigurationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "devops", "developer")),
) -> ConfigurationOut:
    cfg = db.query(Configuration).filter(Configuration.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="Configuration not found")

    env_name = cfg.environment.name
    app_name = cfg.application.name
    is_protected = cfg.environment.is_protected
    can_direct = can_direct_modify_environment(current_user.role, env_name, is_protected)

    if not can_direct and not (current_user.role == "developer" and payload.request_approval):
        record_audit(
            db,
            current_user,
            action="CONFIG_UPDATE_DENIED",
            resource_type="configuration",
            resource_id=str(cfg.id),
            details=f"Role '{current_user.role}' denied direct update on '{env_name}'",
            status="denied",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Role '{current_user.role}' cannot directly modify '{env_name}'. "
                "Submit with request_approval=true for DevOps/Admin review."
            ),
        )

    if payload.expected_version is not None and payload.expected_version != cfg.current_version:
        record_audit(
            db,
            current_user,
            action="CONFIG_CONFLICT",
            resource_type="configuration",
            resource_id=str(cfg.id),
            details=(
                f"Optimistic lock conflict on {app_name}/{env_name}: "
                f"expected v{payload.expected_version}, current v{cfg.current_version}"
            ),
            status="failure",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Concurrent update conflict: expected version v{payload.expected_version}, "
                f"but active version is v{cfg.current_version}. Reload before saving."
            ),
        )

    validation = validate_configuration_yaml(payload.content_yaml, env_name)
    _record_validation_event(db, validation, configuration_id=cfg.id)
    if not validation.valid:
        record_audit(
            db,
            current_user,
            action="CONFIG_UPDATE_INVALID",
            resource_type="configuration",
            resource_id=str(cfg.id),
            details=f"Rejected invalid update for {app_name}/{env_name} ({validation.error_count} errors)",
            status="failure",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "Configuration validation failed", "validation": validation.model_dump()},
        )

    if not can_direct and payload.request_approval:
        cfg.pending_yaml = payload.content_yaml
        cfg.pending_change_description = payload.change_description
        cfg.pending_requested_by_id = current_user.id
        cfg.status = "pending_approval"
        record_audit(
            db,
            current_user,
            action="CONFIG_APPROVAL_REQUESTED",
            resource_type="configuration",
            resource_id=str(cfg.id),
            details=f"Requested production approval for {app_name}/{env_name}: {payload.change_description}",
        )
        db.commit()
        db.refresh(cfg)
        return _to_config_out(cfg)

    version = create_configuration_version(
        db=db,
        config=cfg,
        env_name=env_name,
        app_name=app_name,
        content_yaml=payload.content_yaml,
        change_description=payload.change_description,
        user=current_user,
        validation_status="passed",
    )
    cfg.pending_yaml = None
    cfg.pending_change_description = None
    cfg.pending_requested_by_id = None
    CONFIG_SAVES_TOTAL.labels(environment=env_name, mode="update").inc()
    record_audit(
        db,
        current_user,
        action="CONFIG_UPDATED",
        resource_type="configuration",
        resource_id=str(cfg.id),
        details=f"Updated {app_name}/{env_name}/{cfg.file_name} to v{version.version_number}",
    )
    db.commit()
    db.refresh(cfg)
    return _to_config_out(cfg)


@router.post("/{config_id}/approve", response_model=ConfigurationOut)
def approve_or_reject_pending_change(
    config_id: int,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "devops")),
) -> ConfigurationOut:
    cfg = db.query(Configuration).filter(Configuration.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="Configuration not found")
    if cfg.status != "pending_approval" or not cfg.pending_yaml:
        raise HTTPException(status_code=400, detail="No pending approval request for this configuration")

    env_name = cfg.environment.name
    app_name = cfg.application.name

    if not payload.approve:
        cfg.pending_yaml = None
        cfg.pending_change_description = None
        cfg.pending_requested_by_id = None
        cfg.status = "valid"
        record_audit(
            db,
            current_user,
            action="CONFIG_APPROVAL_REJECTED",
            resource_type="configuration",
            resource_id=str(cfg.id),
            details=f"Rejected pending change for {app_name}/{env_name}: {payload.comment}",
        )
        db.commit()
        db.refresh(cfg)
        return _to_config_out(cfg)

    desc = cfg.pending_change_description or "Approved pending change"
    if payload.comment:
        desc = f"{desc} (Approved: {payload.comment})"

    version = create_configuration_version(
        db=db,
        config=cfg,
        env_name=env_name,
        app_name=app_name,
        content_yaml=cfg.pending_yaml,
        change_description=desc,
        user=current_user,
        validation_status="passed",
    )
    cfg.pending_yaml = None
    cfg.pending_change_description = None
    cfg.pending_requested_by_id = None
    CONFIG_SAVES_TOTAL.labels(environment=env_name, mode="approved").inc()
    record_audit(
        db,
        current_user,
        action="CONFIG_APPROVED",
        resource_type="configuration",
        resource_id=str(cfg.id),
        details=f"Approved pending change for {app_name}/{env_name} as v{version.version_number}",
    )
    db.commit()
    db.refresh(cfg)
    return _to_config_out(cfg)


@router.post("/{config_id}/validate", response_model=ValidationResponse)
def validate_configuration_by_id(
    config_id: int,
    payload: Optional[ValidationRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ValidationResponse:
    cfg = db.query(Configuration).filter(Configuration.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="Configuration not found")

    yaml_text = payload.content_yaml if payload else cfg.content_yaml
    env_name = (payload.environment_name if payload and payload.environment_name else cfg.environment.name)
    result = validate_configuration_yaml(yaml_text, env_name)
    _record_validation_event(db, result, configuration_id=cfg.id)
    record_audit(
        db,
        current_user,
        action="CONFIG_VALIDATED",
        resource_type="configuration",
        resource_id=str(cfg.id),
        details=f"Validated {cfg.application.name}/{env_name}: valid={result.valid}, errors={result.error_count}",
        status="success" if result.valid else "failure",
    )
    db.commit()
    return result


@router.get("/{config_id}/versions", response_model=List[ConfigurationVersionOut])
def get_configuration_versions(
    config_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[ConfigurationVersionOut]:
    cfg = db.query(Configuration).filter(Configuration.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="Configuration not found")
    versions = (
        db.query(ConfigurationVersion)
        .filter(ConfigurationVersion.configuration_id == config_id)
        .order_by(ConfigurationVersion.version_number.desc())
        .all()
    )
    return [ConfigurationVersionOut.model_validate(v) for v in versions]


@router.post("/{config_id}/rollback", response_model=ConfigurationOut)
def rollback_configuration(
    config_id: int,
    payload: RollbackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "devops", "developer")),
) -> ConfigurationOut:
    cfg = db.query(Configuration).filter(Configuration.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="Configuration not found")

    env_name = cfg.environment.name
    app_name = cfg.application.name
    if not can_direct_modify_environment(current_user.role, env_name, cfg.environment.is_protected):
        record_audit(
            db,
            current_user,
            action="CONFIG_ROLLBACK_DENIED",
            resource_type="configuration",
            resource_id=str(cfg.id),
            details=f"Role '{current_user.role}' denied rollback in '{env_name}'",
            status="denied",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{current_user.role}' cannot rollback protected environment '{env_name}'",
        )

    target = (
        db.query(ConfigurationVersion)
        .filter(
            ConfigurationVersion.configuration_id == config_id,
            ConfigurationVersion.version_number == payload.target_version,
        )
        .first()
    )
    if not target:
        raise HTTPException(status_code=404, detail=f"Version v{payload.target_version} not found")

    new_version = create_configuration_version(
        db=db,
        config=cfg,
        env_name=env_name,
        app_name=app_name,
        content_yaml=target.content_yaml,
        change_description=f"Rollback to v{target.version_number}: {payload.reason}",
        user=current_user,
        validation_status="passed",
    )
    CONFIG_ROLLBACKS_TOTAL.labels(environment=env_name).inc()
    record_audit(
        db,
        current_user,
        action="CONFIG_ROLLBACK",
        resource_type="configuration",
        resource_id=str(cfg.id),
        details=f"Rolled back {app_name}/{env_name} to v{target.version_number} (new v{new_version.version_number})",
    )
    db.commit()
    db.refresh(cfg)
    return _to_config_out(cfg)


@router.delete("/{config_id}")
def delete_configuration(
    config_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "devops", "developer")),
) -> dict[str, str]:
    cfg = db.query(Configuration).filter(Configuration.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="Configuration not found")

    env_name = cfg.environment.name
    app_name = cfg.application.name
    file_name = cfg.file_name
    if not can_direct_modify_environment(current_user.role, env_name, cfg.environment.is_protected):
        record_audit(
            db,
            current_user,
            action="CONFIG_DELETE_DENIED",
            resource_type="configuration",
            resource_id=str(cfg.id),
            details=f"Role '{current_user.role}' denied delete in '{env_name}'",
            status="denied",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{current_user.role}' cannot delete protected environment '{env_name}' configuration",
        )

    db.delete(cfg)
    record_audit(
        db,
        current_user,
        action="CONFIG_DELETED",
        resource_type="configuration",
        resource_id=str(config_id),
        details=f"Deleted configuration {app_name}/{env_name}/{file_name}",
    )
    db.commit()
    return {"status": "deleted", "resource": f"{app_name}/{env_name}/{file_name}"}
