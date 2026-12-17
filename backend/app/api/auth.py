from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import User
from app.schemas.dto import LoginRequest, RegisterRequest, TokenOut, UserOut
from app.security.auth import (
    VALID_ROLES,
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.services.audit_service import record_audit

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenOut)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenOut:
    user = db.query(User).filter(User.username == payload.username).first()
    if user is None or not verify_password(payload.password, user.hashed_password):
        record_audit(
            db,
            None,
            action="LOGIN_FAILED",
            resource_type="user",
            resource_id=payload.username,
            details=f"Failed login attempt for '{payload.username}'",
            status="failure",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    token = create_access_token(user)
    record_audit(
        db,
        user,
        action="LOGIN",
        resource_type="user",
        resource_id=str(user.id),
        details=f"User '{user.username}' authenticated with role '{user.role}'",
    )
    db.commit()
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserOut:
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admins can register users")
    if payload.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Must be one of {sorted(VALID_ROLES)}")

    existing = (
        db.query(User)
        .filter((User.username == payload.username) | (User.email == payload.email))
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Username or email already exists")

    new_user = User(
        username=payload.username,
        email=payload.email,
        hashed_password=hash_password(payload.password),
        role=payload.role,
    )
    db.add(new_user)
    db.flush()
    record_audit(
        db,
        current_user,
        action="USER_CREATED",
        resource_type="user",
        resource_id=str(new_user.id),
        details=f"Created user '{new_user.username}' with role '{new_user.role}'",
    )
    db.commit()
    db.refresh(new_user)
    return UserOut.model_validate(new_user)


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)
