from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import AppError
from app.domain.enums import Role
from app.persistence.db import get_db
from app.persistence.models import User
from app.settings import get_settings

_hasher = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_access_token(user: User, expires_minutes: int | None = None) -> tuple[str, int]:
    settings = get_settings()
    ttl_min = expires_minutes if expires_minutes is not None else settings.jwt_expire_minutes
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=ttl_min)
    payload = {
        "sub": user.username,
        "uid": user.id,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    return token, ttl_min * 60


def decode_access_token(token: str) -> dict[str, str]:
    settings = get_settings()
    try:
        decoded = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise AppError("TOKEN_EXPIRED", "Phiên đăng nhập đã hết hạn", status_code=401) from exc
    except jwt.InvalidTokenError as exc:
        raise AppError("INVALID_TOKEN", "Token xác thực không hợp lệ", status_code=401) from exc
    return decoded


class WsTicketStore:
    """Single-use, short-lived WebSocket ticket store (30 seconds)."""

    def __init__(self, ttl_seconds: int = 30) -> None:
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._tickets: dict[str, tuple[str, str, float]] = {}

    def issue(self, username: str, role: str) -> tuple[str, int]:
        token = secrets.token_urlsafe(24)
        expires = time.monotonic() + self._ttl
        with self._lock:
            self._prune_locked()
            self._tickets[token] = (username, role, expires)
        return token, self._ttl

    def consume(self, ticket: str) -> tuple[str, str] | None:
        with self._lock:
            self._prune_locked()
            data = self._tickets.pop(ticket, None)
            if data is None:
                return None
            username, role, expires = data
            if time.monotonic() > expires:
                return None
            return username, role

    def _prune_locked(self) -> None:
        now = time.monotonic()
        expired = [k for k, (_, _, exp) in self._tickets.items() if exp < now]
        for k in expired:
            del self._tickets[k]


ws_ticket_store = WsTicketStore(ttl_seconds=30)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError("UNAUTHORIZED", "Yêu cầu đăng nhập để truy cập tài nguyên này", status_code=401)
    payload = decode_access_token(credentials.credentials)
    username = payload.get("sub")
    if not username:
        raise AppError("INVALID_TOKEN", "Thiếu thông tin người dùng trong token", status_code=401)
    user = db.execute(select(User).where(User.username == username)).scalars().first()
    if user is None or not user.is_active:
        raise AppError("UNAUTHORIZED", "Tài khoản không tồn tại hoặc đã bị khóa", status_code=401)
    return user


def require_roles(*allowed_roles: Role) -> Callable[[User], User]:
    allowed = {r.value for r in allowed_roles}

    def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise AppError(
                "FORBIDDEN",
                f"Vai trò '{user.role}' không có quyền thực hiện thao tác này",
                status_code=403,
            )
        return user

    return _checker
