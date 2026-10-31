"""Shared test fixtures. Uses a dedicated Postgres test database."""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

# Base test DB URL (points at the compose Postgres on the host).
# Override via TEST_DATABASE_URL in CI/other environments.
BASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://app:app@localhost:5434/app",
)
TEST_DB_NAME = "app_test"


def _admin_engine():
    """Engine connected to the default 'app' db for admin (create/drop) ops."""
    return create_engine(BASE_URL, isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="session")
def test_engine():
    """Create a clean test database, build schema from metadata, drop at end."""
    admin = _admin_engine()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}"'))
        conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    admin.dispose()

    test_url = BASE_URL.rsplit("/", 1)[0] + f"/{TEST_DB_NAME}"
    engine = create_engine(test_url)

    # Import models and build schema, then seed resource types.
    import app.models  # noqa: F401
    from app.db import Base
    from app.services.seed import seed_resource_types

    Base.metadata.create_all(engine)
    seeder_session = sessionmaker(bind=engine)()
    seed_resource_types(seeder_session)
    seeder_session.close()

    yield engine

    engine.dispose()
    admin = _admin_engine()
    with admin.connect() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                f"WHERE datname = '{TEST_DB_NAME}' AND pid <> pg_backend_pid()"
            )
        )
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}"'))
    admin.dispose()


@pytest.fixture
def db(test_engine) -> Session:
    """A session wrapped in a transaction that rolls back after each test."""
    connection = test_engine.connect()
    trans = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        connection.close()


@pytest.fixture(autouse=True)
def _reset_rate_limiters():
    """Clear per-instance rate-limit state so counts don't leak across tests."""
    from app.services.rate_limit import _auth_limiter, _sync_limiter

    _auth_limiter.reset()
    _sync_limiter.reset()
    yield


@pytest.fixture
def client(db):
    """TestClient with get_db overridden to the rolled-back test session."""
    from fastapi.testclient import TestClient

    from app.db import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def register_and_login(
    client, email: str, password: str = "supersecret1", timezone: str | None = None
) -> None:
    """Register a user (optionally in an IANA zone) and set the auth cookie on the client."""
    payload = {"email": email, "password": password}
    if timezone is not None:
        payload["timezone"] = timezone
    client.post("/auth/register", json=payload)
    client.post("/auth/login", json={"email": email, "password": password})


@pytest.fixture
def auth_client(client):
    """A client already authenticated as the default test user."""
    register_and_login(client, "owner@example.com")
    return client


@pytest.fixture
def sydney_client(client):
    """A client authenticated as a user whose zone is Australia/Sydney."""
    register_and_login(client, "sydney@example.com", timezone="Australia/Sydney")
    return client
