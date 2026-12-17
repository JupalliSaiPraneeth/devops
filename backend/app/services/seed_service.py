from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.entities import (
    Application,
    Configuration,
    ConfigurationVersion,
    Environment,
    User,
    ValidationEvent,
)
from app.security.auth import hash_password
from app.services.audit_service import record_audit
from app.services.version_service import persist_yaml_to_git
from app.services.yaml_service import compute_sha256

SEED_YAML = {
    "ecommerce": {
        "development": """environment: development
application:
  name: ecommerce
  port: 8080
  replicas: 1
  debug: true
database:
  host: localhost
  port: 5432
  name: ecommerce_dev
  ssl_mode: prefer
  password: ${DEV_DB_PASSWORD}
payment:
  mode: sandbox
  provider: stripe
  timeout_ms: 5000
  api_key: ${STRIPE_SANDBOX_KEY}
logging:
  level: DEBUG
  format: text
security:
  tls_enabled: false
  auth_required: true
  rate_limit_rpm: 1000
""",
        "testing": """environment: testing
application:
  name: ecommerce
  port: 8080
  replicas: 2
  debug: false
database:
  host: test-db.internal
  port: 5432
  name: ecommerce_test
  ssl_mode: require
  password: ${TEST_DB_PASSWORD}
payment:
  mode: sandbox
  provider: stripe
  timeout_ms: 5000
  api_key: ${STRIPE_TEST_KEY}
logging:
  level: INFO
  format: json
security:
  tls_enabled: true
  auth_required: true
  rate_limit_rpm: 600
""",
        "production": """environment: production
application:
  name: ecommerce
  port: 8080
  replicas: 4
  debug: false
database:
  host: prod-db.internal
  port: 5432
  name: ecommerce_prod
  ssl_mode: verify-full
  password: vault:secret/ecommerce/prod/db_password
payment:
  mode: live
  provider: stripe
  timeout_ms: 3500
  api_key: vault:secret/ecommerce/prod/stripe_key
logging:
  level: WARNING
  format: json
security:
  tls_enabled: true
  auth_required: true
  rate_limit_rpm: 300
""",
    },
    "auth-service": {
        "development": """environment: development
application:
  name: auth-service
  port: 8081
  replicas: 1
  debug: true
database:
  host: localhost
  port: 5432
  name: auth_dev
  ssl_mode: prefer
  password: ${AUTH_DEV_DB_PASSWORD}
logging:
  level: DEBUG
  format: text
security:
  tls_enabled: false
  auth_required: true
  rate_limit_rpm: 1200
""",
        "testing": """environment: testing
application:
  name: auth-service
  port: 8081
  replicas: 2
  debug: false
database:
  host: auth-test-db.internal
  port: 5432
  name: auth_test
  ssl_mode: require
  password: ${AUTH_TEST_DB_PASSWORD}
logging:
  level: INFO
  format: json
security:
  tls_enabled: true
  auth_required: true
  rate_limit_rpm: 800
""",
        "production": """environment: production
application:
  name: auth-service
  port: 8081
  replicas: 3
  debug: false
database:
  host: auth-prod-db.internal
  port: 5432
  name: auth_prod
  ssl_mode: verify-full
  password: vault:secret/auth/prod/db_password
logging:
  level: ERROR
  format: json
security:
  tls_enabled: true
  auth_required: true
  rate_limit_rpm: 400
""",
    },
}


def seed_initial_data(db: Session) -> None:
    if db.query(User).count() == 0:
        users = [
            User(
                username="admin",
                email="admin@devops.local",
                hashed_password=hash_password("admin123"),
                role="admin",
            ),
            User(
                username="devops",
                email="devops@devops.local",
                hashed_password=hash_password("devops123"),
                role="devops",
            ),
            User(
                username="developer",
                email="developer@devops.local",
                hashed_password=hash_password("dev123"),
                role="developer",
            ),
            User(
                username="viewer",
                email="viewer@devops.local",
                hashed_password=hash_password("viewer123"),
                role="viewer",
            ),
        ]
        db.add_all(users)
        db.flush()

    admin_user = db.query(User).filter(User.username == "admin").first()

    if db.query(Environment).count() == 0:
        envs = [
            Environment(
                name="development",
                description="Developer sandbox for feature implementation and debugging",
                is_protected=False,
            ),
            Environment(
                name="testing",
                description="QA & staging verification environment",
                is_protected=False,
            ),
            Environment(
                name="production",
                description="Protected live customer environment requiring strict policy compliance",
                is_protected=True,
            ),
        ]
        db.add_all(envs)
        db.flush()

    if db.query(Application).count() == 0:
        apps = [
            Application(
                name="ecommerce",
                description="Core e-commerce checkout, inventory, and payment service",
                owner_id=admin_user.id if admin_user else None,
            ),
            Application(
                name="auth-service",
                description="Centralized identity and token authentication microservice",
                owner_id=admin_user.id if admin_user else None,
            ),
        ]
        db.add_all(apps)
        db.flush()

    if db.query(Configuration).count() == 0:
        envs_by_name = {e.name: e for e in db.query(Environment).all()}
        apps_by_name = {a.name: a for a in db.query(Application).all()}

        for app_name, env_map in SEED_YAML.items():
            app_obj = apps_by_name.get(app_name)
            if not app_obj:
                continue
            for env_name, yaml_text in env_map.items():
                env_obj = envs_by_name.get(env_name)
                if not env_obj:
                    continue
                content_hash = compute_sha256(yaml_text)
                git_hash = persist_yaml_to_git(
                    env_name=env_name,
                    app_name=app_name,
                    file_name="config.yaml",
                    content_yaml=yaml_text,
                    commit_message=f"[{env_name}/{app_name}] v1: Initial seeded configuration",
                )
                cfg = Configuration(
                    application_id=app_obj.id,
                    environment_id=env_obj.id,
                    file_name="config.yaml",
                    current_version=1,
                    content_yaml=yaml_text,
                    content_hash=content_hash,
                    status="valid",
                    updated_by_id=admin_user.id if admin_user else None,
                )
                db.add(cfg)
                db.flush()
                db.add(
                    ConfigurationVersion(
                        configuration_id=cfg.id,
                        version_number=1,
                        content_yaml=yaml_text,
                        content_hash=content_hash,
                        git_commit_hash=git_hash,
                        change_description="Initial seeded baseline configuration",
                        validation_status="passed",
                        created_by_id=admin_user.id if admin_user else None,
                        created_by_username="admin",
                    )
                )
                db.add(
                    ValidationEvent(
                        configuration_id=cfg.id,
                        environment_name=env_name,
                        passed=True,
                        layer_failed=None,
                        error_count=0,
                        duration_ms=1.2,
                    )
                )

        record_audit(
            db,
            admin_user,
            action="SYSTEM_SEEDED",
            resource_type="system",
            resource_id="baseline",
            details="Initialized default users, environments, applications, and YAML baselines",
        )

    db.commit()
