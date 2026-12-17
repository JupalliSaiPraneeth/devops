from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture()
def test_client(tmp_path: Path):
    db_file = tmp_path / "test_config_manager.db"
    repo_dir = tmp_path / "configurations"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["CONFIG_REPO_DIR"] = str(repo_dir)

    from app import config, database
    from app.main import app
    from app.services.seed_service import seed_initial_data

    config.settings.DATABASE_URL = os.environ["DATABASE_URL"]
    config.settings.CONFIG_REPO_DIR = os.environ["CONFIG_REPO_DIR"]

    test_engine = create_engine(
        os.environ["DATABASE_URL"],
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    database.Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[database.get_db] = override_get_db

    db = TestingSessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    test_engine.dispose()
