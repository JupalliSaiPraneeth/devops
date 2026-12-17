from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# --- Auth & User ---
class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=5, max_length=128)
    password: str = Field(..., min_length=6, max_length=128)
    role: str = Field(default="developer")


class UserOut(BaseModel):
    id: int
    username: str
    email: str
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Applications & Environments ---
class ApplicationCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    description: str = Field(default="", max_length=256)


class ApplicationOut(BaseModel):
    id: int
    name: str
    description: str
    owner_id: Optional[int]
    created_at: datetime

    model_config = {"from_attributes": True}


class EnvironmentCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    description: str = Field(default="", max_length=256)
    is_protected: bool = False


class EnvironmentOut(BaseModel):
    id: int
    name: str
    description: str
    is_protected: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Validation ---
class ValidationIssue(BaseModel):
    layer: str  # syntax | schema | policy
    severity: str  # error | warning
    path: str
    message: str
    line: Optional[int] = None
    column: Optional[int] = None


class ValidationRequest(BaseModel):
    content_yaml: str = Field(..., max_length=1_000_000)
    environment_name: Optional[str] = None


class ValidationResponse(BaseModel):
    valid: bool
    environment: str
    duration_ms: float
    error_count: int
    warning_count: int
    layers_passed: Dict[str, bool]
    issues: List[ValidationIssue]
    parsed_summary: Optional[Dict[str, Any]] = None


# --- Configurations & Versions ---
class ConfigurationCreate(BaseModel):
    application_id: int
    environment_id: int
    file_name: str = Field(
        default="config.yaml",
        max_length=128,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*\.(ya?ml)$",
    )
    content_yaml: str = Field(..., max_length=1_000_000)
    change_description: str = Field(default="Initial configuration", max_length=256)


class ConfigurationUpdate(BaseModel):
    content_yaml: str = Field(..., max_length=1_000_000)
    change_description: str = Field(default="Updated configuration", max_length=256)
    request_approval: bool = False
    expected_version: Optional[int] = None


class RollbackRequest(BaseModel):
    target_version: int
    reason: str = Field(default="Manual rollback", max_length=256)


class ApprovalDecisionRequest(BaseModel):
    approve: bool
    comment: str = Field(default="", max_length=256)


class ConfigurationVersionOut(BaseModel):
    id: int
    configuration_id: int
    version_number: int
    content_yaml: str
    content_hash: str
    git_commit_hash: Optional[str]
    change_description: str
    validation_status: str
    created_by_username: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ConfigurationOut(BaseModel):
    id: int
    application_id: int
    environment_id: int
    application_name: str = ""
    environment_name: str = ""
    is_protected: bool = False
    file_name: str
    current_version: int
    content_yaml: str
    content_hash: str
    status: str
    pending_yaml: Optional[str] = None
    pending_change_description: Optional[str] = None
    created_at: datetime
    updated_at: datetime


# --- Drift Detection ---
class DriftItem(BaseModel):
    path: str
    change_type: str  # modified | missing_in_target | extra_in_target | type_mismatch
    classification: str  # intentional_override | unintended_drift | critical_drift
    source_value: Any = None
    target_value: Any = None
    reason: str


class DriftReportOut(BaseModel):
    application_id: int
    application_name: str
    source_environment: str
    target_environment: str
    file_name: str
    drift_detected: bool
    total_differences: int
    intentional_overrides: int
    unintended_drift_count: int
    critical_drift_count: int
    items: List[DriftItem]
    source_yaml: str
    target_yaml: str


# --- Audit & Dashboard ---
class AuditLogOut(BaseModel):
    id: int
    username: str
    action: str
    resource_type: str
    resource_id: Optional[str]
    details: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DashboardStatsOut(BaseModel):
    total_applications: int
    total_environments: int
    total_configurations: int
    total_versions: int
    validations_passed: int
    validations_failed: int
    pending_approvals: int
    recent_audit_logs: List[AuditLogOut]
