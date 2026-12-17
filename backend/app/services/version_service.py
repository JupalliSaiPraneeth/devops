from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.models.entities import Configuration, ConfigurationVersion, User
from app.services.yaml_service import compute_sha256

SAFE_SEGMENT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")


def _safe_resolve_config_path(repo_dir: Path, env_name: str, app_name: str, file_name: str) -> Path:
    for segment in (env_name, app_name, file_name):
        if not SAFE_SEGMENT_RE.match(segment) or ".." in segment:
            raise ValueError(f"Unsafe path segment rejected: '{segment}'")
    base = repo_dir.resolve()
    target = (base / env_name / app_name / file_name).resolve()
    if target.parent.parent.parent != base:
        raise ValueError("Resolved configuration path escapes authorized storage root")
    return target


def _ensure_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    git_dir = repo_dir / ".git"
    if not git_dir.exists():
        subprocess.run(["git", "init"], cwd=str(repo_dir), check=False, capture_output=True)
        subprocess.run(
            ["git", "config", "user.name", "DevOps Config Manager"],
            cwd=str(repo_dir),
            check=False,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.email", "config-manager@devops.local"],
            cwd=str(repo_dir),
            check=False,
            capture_output=True,
        )


def persist_yaml_to_git(
    env_name: str,
    app_name: str,
    file_name: str,
    content_yaml: str,
    commit_message: str,
) -> Optional[str]:
    """Write YAML artifact to the configuration directory and commit it to local Git history."""
    repo_dir = Path(settings.CONFIG_REPO_DIR)
    target_file = _safe_resolve_config_path(repo_dir, env_name, app_name, file_name)
    try:
        _ensure_git_repo(repo_dir)
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(content_yaml, encoding="utf-8")

        rel_path = target_file.relative_to(repo_dir.resolve())
        subprocess.run(["git", "add", str(rel_path)], cwd=str(repo_dir), check=False, capture_output=True)
        commit_res = subprocess.run(
            ["git", "commit", "-m", commit_message],
            cwd=str(repo_dir),
            check=False,
            capture_output=True,
            text=True,
        )
        if commit_res.returncode == 0:
            rev = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=str(repo_dir),
                check=False,
                capture_output=True,
                text=True,
            )
            if rev.returncode == 0:
                return rev.stdout.strip()
        rev = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_dir),
            check=False,
            capture_output=True,
            text=True,
        )
        return rev.stdout.strip() if rev.returncode == 0 else None
    except Exception:
        return None


def create_configuration_version(
    db: Session,
    config: Configuration,
    env_name: str,
    app_name: str,
    content_yaml: str,
    change_description: str,
    user: Optional[User],
    validation_status: str = "passed",
) -> ConfigurationVersion:
    new_version_num = config.current_version + 1 if config.versions else 1
    content_hash = compute_sha256(content_yaml)
    commit_msg = f"[{env_name}/{app_name}] v{new_version_num}: {change_description}"
    git_hash = persist_yaml_to_git(env_name, app_name, config.file_name, content_yaml, commit_msg)

    config.current_version = new_version_num
    config.content_yaml = content_yaml
    config.content_hash = content_hash
    config.status = "valid" if validation_status == "passed" else "invalid"
    config.updated_by_id = user.id if user else None

    version = ConfigurationVersion(
        configuration_id=config.id,
        version_number=new_version_num,
        content_yaml=content_yaml,
        content_hash=content_hash,
        git_commit_hash=git_hash,
        change_description=change_description,
        validation_status=validation_status,
        created_by_id=user.id if user else None,
        created_by_username=user.username if user else "system",
    )
    db.add(version)
    return version
