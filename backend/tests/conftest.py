from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.security import create_access_token, hash_password
from app.domain.enums import Role
from app.main import create_app
from app.persistence.db import Base, configure_database, get_session_factory
from app.persistence.models import User
from app.persistence.seed import seed_database
from app.settings import reset_settings_cache


@pytest.fixture()
def temp_db_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    db_path = tmp_path / "test_cyberimmune.db"
    url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("JWT_SECRET", "test-only-jwt-secret-key-for-pytest-32bytes")
    monkeypatch.setenv("AI_ENABLED", "false")
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.setenv("AI_API_KEY", "")
    reset_settings_cache()
    engine = configure_database(url)
    Base.metadata.create_all(bind=engine)
    with get_session_factory()() as db:
        seed_database(db)
    yield url
    reset_settings_cache()


@pytest.fixture()
def db_session(temp_db_url: str) -> Generator[Session, None, None]:
    with get_session_factory()() as db:
        yield db


@pytest.fixture()
def seeded_users(db_session: Session) -> dict[str, User]:
    users_spec = [
        ("admin1", Role.ADMIN, "AdminPass!123"),
        ("admin2", Role.ADMIN, "AdminPass!456"),
        ("analyst1", Role.ANALYST, "AnalystPass!123"),
        ("analyst2", Role.ANALYST, "AnalystPass!456"),
        ("viewer1", Role.VIEWER, "ViewerPass!123"),
    ]
    out: dict[str, User] = {}
    for uname, role, pwd in users_spec:
        u = User(username=uname, password_hash=hash_password(pwd), role=role.value, is_active=True)
        db_session.add(u)
        out[uname] = u
    db_session.commit()
    for u in out.values():
        db_session.refresh(u)
    return out


@pytest.fixture()
def client(temp_db_url: str, seeded_users: dict[str, User]) -> Generator[TestClient, None, None]:
    app = create_app()
    with TestClient(app) as tc:
        yield tc


def auth_headers(user: User) -> dict[str, str]:
    token, _ = create_access_token(user)
    return {"Authorization": f"Bearer {token}"}
