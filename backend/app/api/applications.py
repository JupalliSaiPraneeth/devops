from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Application, User
from app.schemas.dto import ApplicationCreate, ApplicationOut
from app.security.auth import get_current_user, require_roles
from app.services.audit_service import record_audit

router = APIRouter(prefix="/applications", tags=["Applications"])


@router.get("", response_model=List[ApplicationOut])
def list_applications(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[ApplicationOut]:
    apps = db.query(Application).order_by(Application.name.asc()).all()
    return [ApplicationOut.model_validate(a) for a in apps]


@router.post("", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def create_application(
    payload: ApplicationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "devops", "developer")),
) -> ApplicationOut:
    slug = payload.name.strip().lower()
    if db.query(Application).filter(Application.name == slug).first():
        raise HTTPException(status_code=409, detail=f"Application '{slug}' already exists")

    app_obj = Application(
        name=slug,
        description=payload.description.strip(),
        owner_id=current_user.id,
    )
    db.add(app_obj)
    db.flush()
    record_audit(
        db,
        current_user,
        action="APPLICATION_CREATED",
        resource_type="application",
        resource_id=str(app_obj.id),
        details=f"Created application '{app_obj.name}'",
    )
    db.commit()
    db.refresh(app_obj)
    return ApplicationOut.model_validate(app_obj)
