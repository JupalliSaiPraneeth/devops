from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Environment, User
from app.schemas.dto import EnvironmentCreate, EnvironmentOut
from app.security.auth import get_current_user, require_roles
from app.services.audit_service import record_audit

router = APIRouter(prefix="/environments", tags=["Environments"])


@router.get("", response_model=List[EnvironmentOut])
def list_environments(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[EnvironmentOut]:
    envs = db.query(Environment).order_by(Environment.id.asc()).all()
    return [EnvironmentOut.model_validate(e) for e in envs]


@router.post("", response_model=EnvironmentOut, status_code=status.HTTP_201_CREATED)
def create_environment(
    payload: EnvironmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "devops")),
) -> EnvironmentOut:
    env_name = payload.name.strip().lower()
    if db.query(Environment).filter(Environment.name == env_name).first():
        raise HTTPException(status_code=409, detail=f"Environment '{env_name}' already exists")

    env_obj = Environment(
        name=env_name,
        description=payload.description.strip(),
        is_protected=payload.is_protected,
    )
    db.add(env_obj)
    db.flush()
    record_audit(
        db,
        current_user,
        action="ENVIRONMENT_CREATED",
        resource_type="environment",
        resource_id=str(env_obj.id),
        details=f"Created environment '{env_obj.name}' (protected={env_obj.is_protected})",
    )
    db.commit()
    db.refresh(env_obj)
    return EnvironmentOut.model_validate(env_obj)
