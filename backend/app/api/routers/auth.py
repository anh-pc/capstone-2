from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import AppError, get_trace_id
from app.api.security import (
    create_access_token,
    get_current_user,
    verify_password,
    ws_ticket_store,
)
from app.domain.enums import DecisionSource
from app.domain.schemas import LoginRequest, TokenResponse, UserOut, WsTicketResponse
from app.persistence.audit import record_audit
from app.persistence.db import get_db
from app.persistence.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.execute(select(User).where(User.username == body.username)).scalars().first()
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise AppError("INVALID_CREDENTIALS", "Tên đăng nhập hoặc mật khẩu không đúng", status_code=401)
    token, expires_in = create_access_token(user)
    record_audit(
        db,
        actor=user.username,
        action_type="auth.login",
        resource_type="user",
        resource_id=user.id,
        decision_source=DecisionSource.HUMAN.value,
        reason="Đăng nhập hệ thống CyberImmune",
        before_state=None,
        after_state={"role": user.role},
        trace_id=get_trace_id(request),
    )
    db.commit()
    return TokenResponse(access_token=token, expires_in=expires_in, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)


@router.post("/ws-ticket", response_model=WsTicketResponse)
def issue_ws_ticket(current_user: User = Depends(get_current_user)) -> WsTicketResponse:
    ticket, ttl = ws_ticket_store.issue(current_user.username, current_user.role)
    return WsTicketResponse(ticket=ticket, expires_in=ttl)
