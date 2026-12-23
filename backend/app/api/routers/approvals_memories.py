from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.errors import AppError, get_trace_id
from app.api.security import get_current_user, require_roles
from app.defense.approval_service import (
    ApprovalConflictError,
    ApprovalNotFoundError,
    SelfApprovalForbiddenError,
    decide_approval_request,
)
from app.domain.enums import ActionType, DecisionSource, MemoryStatus, Role
from app.domain.schemas import (
    ApprovalDecisionRequest,
    ApprovalOut,
    MemoryOut,
    PaginatedResponse,
)
from app.memory.encoder import ENCODER_VERSION, encode_raw_features
from app.memory.store import load_memory_bank_from_db, persist_verified_memory
from app.persistence.audit import record_audit
from app.persistence.db import get_db
from app.persistence.models import ApprovalRequest, MemoryRecord, User

router = APIRouter(tags=["approvals-memories"])


@router.get("/approvals", response_model=PaginatedResponse[ApprovalOut])
def list_approvals(
    run_id: str | None = None,
    status: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ApprovalOut]:
    stmt = select(ApprovalRequest)
    if run_id:
        stmt = stmt.where(ApprovalRequest.run_id == run_id)
    if status:
        stmt = stmt.where(ApprovalRequest.status == status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(
            stmt.order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return PaginatedResponse(
        items=[ApprovalOut.model_validate(r) for r in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


@router.post("/approvals/{approval_id}/approve", response_model=ApprovalOut)
def approve_request(
    approval_id: str,
    body: ApprovalDecisionRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ApprovalOut:
    try:
        updated = decide_approval_request(
            db,
            approval_id=approval_id,
            approve=True,
            actor=user.username,
            reason=body.reason,
            trace_id=get_trace_id(request),
        )
    except ApprovalNotFoundError as exc:
        raise AppError("APPROVAL_NOT_FOUND", str(exc), status_code=404) from exc
    except SelfApprovalForbiddenError as exc:
        raise AppError("SELF_APPROVAL_FORBIDDEN", str(exc), status_code=403) from exc
    except ApprovalConflictError as exc:
        raise AppError("APPROVAL_CONFLICT", str(exc), status_code=409) from exc
    return ApprovalOut.model_validate(updated)


@router.post("/approvals/{approval_id}/reject", response_model=ApprovalOut)
def reject_request(
    approval_id: str,
    body: ApprovalDecisionRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ApprovalOut:
    try:
        updated = decide_approval_request(
            db,
            approval_id=approval_id,
            approve=False,
            actor=user.username,
            reason=body.reason,
            trace_id=get_trace_id(request),
        )
    except ApprovalNotFoundError as exc:
        raise AppError("APPROVAL_NOT_FOUND", str(exc), status_code=404) from exc
    except ApprovalConflictError as exc:
        raise AppError("APPROVAL_CONFLICT", str(exc), status_code=409) from exc
    return ApprovalOut.model_validate(updated)


# ---------------- Memories ----------------


class MemoryCreateRequest(BaseModel):
    anomaly_score: float = Field(ge=0.0, le=1.0)
    event_rate: float = Field(ge=0.0, le=1.0)
    priv_anomaly: float = Field(ge=0.0, le=1.0)
    error_rate: float = Field(ge=0.0, le=1.0)
    health: float = Field(default=0.8, ge=0.0, le=1.0)
    approved_action: ActionType
    evidence_ids: list[str] = Field(default_factory=list)
    note: str = Field(default="Kinh nghiệm xác minh thủ công", max_length=300)


class MemoryQueryRequest(BaseModel):
    anomaly_score: float = Field(ge=0.0, le=1.0)
    event_rate: float = Field(ge=0.0, le=1.0)
    priv_anomaly: float = Field(ge=0.0, le=1.0)
    error_rate: float = Field(ge=0.0, le=1.0)
    health: float = Field(default=0.8, ge=0.0, le=1.0)
    top_k: int = Field(default=3, ge=1, le=3)
    min_similarity: float = Field(default=0.72, ge=0.1, le=0.99)
    enabled: bool = True
    selective: bool = False


@router.get("/memories", response_model=list[MemoryOut])
def list_memories(
    status: str | None = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MemoryOut]:
    stmt = select(MemoryRecord).order_by(MemoryRecord.created_at.desc())
    if status:
        stmt = stmt.where(MemoryRecord.status == status)
    rows = db.execute(stmt).scalars().all()
    return [MemoryOut.model_validate(r) for r in rows]


@router.post("/memories", response_model=dict[str, Any], status_code=201)
def create_verified_memory(
    body: MemoryCreateRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    vec = encode_raw_features(
        anomaly_score=body.anomaly_score,
        event_rate=body.event_rate,
        priv_anomaly=body.priv_anomaly,
        error_rate=body.error_rate,
        health=body.health,
    )
    try:
        row, resolution = persist_verified_memory(
            db,
            vector=vec,
            approved_action=body.approved_action,
            evidence_ids=body.evidence_ids,
            outcome={"verified_success": True, "note": body.note},
            provenance={"actor": user.username, "source": "manual_verified"},
            encoder_version=ENCODER_VERSION,
        )
    except ValueError as exc:
        raise AppError("MEMORY_VALIDATION_ERROR", str(exc), status_code=422) from exc

    record_audit(
        db,
        actor=user.username,
        action_type=f"memory.{resolution}",
        resource_type="memory",
        resource_id=row.id,
        decision_source=DecisionSource.HUMAN.value,
        reason=body.note,
        before_state=None,
        after_state={"status": row.status, "approved_action": row.approved_action, "resolution": resolution},
        trace_id=get_trace_id(request),
    )
    db.commit()
    return {"resolution": resolution, "memory": MemoryOut.model_validate(row).model_dump(mode="json")}


@router.post("/memories/query")
def query_memories(
    body: MemoryQueryRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    vec = encode_raw_features(
        anomaly_score=body.anomaly_score,
        event_rate=body.event_rate,
        priv_anomaly=body.priv_anomaly,
        error_rate=body.error_rate,
        health=body.health,
    )
    bank = load_memory_bank_from_db(db, frozen=True)
    bank.selective = body.selective
    res = bank.query(
        vec,
        enabled=body.enabled,
        top_k=body.top_k,
        min_similarity=body.min_similarity,
        encoder_version=ENCODER_VERSION,
    )
    return {
        **res.to_dict(),
        "feature_block_dim": int(res.feature_block.size),
        "feature_block_nonzero": int((res.feature_block != 0).sum()),
    }


@router.post("/memories/{memory_id}/revoke", response_model=MemoryOut)
def revoke_memory(
    memory_id: str,
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> MemoryOut:
    row = db.get(MemoryRecord, memory_id)
    if row is None:
        raise AppError("MEMORY_NOT_FOUND", f"Không tìm thấy bản ghi bộ nhớ {memory_id}", status_code=404)
    prev = row.status
    row.status = MemoryStatus.REVOKED.value
    record_audit(
        db,
        actor=user.username,
        action_type="memory.revoke",
        resource_type="memory",
        resource_id=row.id,
        decision_source=DecisionSource.HUMAN.value,
        reason="Thu hồi kinh nghiệm bộ nhớ miễn dịch",
        before_state={"status": prev},
        after_state={"status": row.status},
        trace_id=get_trace_id(request),
    )
    db.commit()
    db.refresh(row)
    return MemoryOut.model_validate(row)
