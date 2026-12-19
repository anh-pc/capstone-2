from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import research
from app.ai.service import AIService
from app.api.errors import AppError, get_trace_id
from app.api.routers.runs_events import _get_visible_run_or_404
from app.api.security import get_current_user, require_roles
from app.domain.enums import Role
from app.persistence.db import get_db
from app.persistence.models import AIRequestLog, ExperimentRun, StepRecord, TrainingJob, User

router = APIRouter(prefix="/ai", tags=["ai"])


class ExplainEventRequest(BaseModel):
    step_id: str | None = None
    event_id: str | None = None
    summary: str = Field(default="", max_length=1000)
    asset_id: str = Field(default="web-01", max_length=64)
    severity: str = Field(default="medium", max_length=32)


class ExplainDecisionRequest(BaseModel):
    step_id: str


class SummarizeRunRequest(BaseModel):
    run_id: str


@router.get("/status")
def get_ai_status(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return AIService().get_status(db)


@router.get("/requests")
def list_ai_requests(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(select(AIRequestLog).order_by(AIRequestLog.created_at.desc()).limit(50)).scalars().all()
    return [
        {
            "id": r.id,
            "day_utc": r.day_utc,
            "task": r.task,
            "provider": r.provider,
            "model_name": r.model_name,
            "status": r.status,
            "attempt_count": r.attempt_count,
            "cache_hit": r.cache_hit,
            "latency_ms": r.latency_ms,
            "usage": r.usage,
            "estimated_cost_usd": r.estimated_cost_usd,
            "error_code": r.error_code,
            "actor": r.actor,
            "trace_id": r.trace_id,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/test-connection")
def test_ai_connection(
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only explicit synthetic test connection (AC22). Never accepts URL from client."""
    return AIService().test_connection(db, actor=user.username, trace_id=get_trace_id(request))


@router.post("/explain-event")
def explain_event(
    body: ExplainEventRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if body.step_id:
        rec = db.get(StepRecord, body.step_id)
        if rec is None:
            raise AppError("EVENT_NOT_FOUND", f"Không tìm thấy bước {body.step_id}", status_code=404)
        _get_visible_run_or_404(db, user, rec.run_id)
        ev_data = (rec.payload or {}).get("event", {})
        raw = {
            "event_id": rec.event_id,
            "asset_id": rec.asset_id,
            "severity": rec.severity,
            "summary": ev_data.get("summary", ""),
            "features": (rec.payload or {}).get("features", {}),
            "detections": (rec.payload or {}).get("detections", []),
        }
        allowed = [rec.event_id]
    else:
        eid = body.event_id or "custom-event"
        raw = {
            "event_id": eid,
            "asset_id": body.asset_id,
            "severity": body.severity,
            "summary": body.summary,
        }
        allowed = [eid]

    return AIService().explain(
        db,
        task="explain_event",
        raw_payload=raw,
        allowed_evidence_ids=allowed,
        actor=user.username,
        trace_id=get_trace_id(request),
    )


@router.post("/explain-decision")
def explain_blue_decision(
    body: ExplainDecisionRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rec = db.get(StepRecord, body.step_id)
    if rec is None:
        raise AppError("EVENT_NOT_FOUND", f"Không tìm thấy bước {body.step_id}", status_code=404)
    _get_visible_run_or_404(db, user, rec.run_id)
    p = rec.payload or {}
    raw = {
        "event_id": rec.event_id,
        "asset_id": rec.asset_id,
        "severity": rec.severity,
        "proposal": p.get("blue_proposal", {}),
        "memory_match": p.get("memory_match", {}),
        "control_outcome": p.get("control_outcome", {}),
        "service_impact": p.get("service_impact", {}),
    }
    allowed = [rec.event_id]
    for m in (p.get("memory_match") or {}).get("matches", []):
        if isinstance(m, dict) and m.get("memory_id"):
            allowed.append(str(m["memory_id"]))

    return AIService().explain(
        db,
        task="explain_blue_decision",
        raw_payload=raw,
        allowed_evidence_ids=allowed,
        actor=user.username,
        trace_id=get_trace_id(request),
    )


@router.post("/summarize-run")
def summarize_run(
    body: SummarizeRunRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    run = _get_visible_run_or_404(db, user, body.run_id)
    steps = (
        db.execute(
            select(StepRecord).where(StepRecord.run_id == run.id).order_by(StepRecord.seq.desc()).limit(10)
        )
        .scalars()
        .all()
    )
    allowed = [s.event_id for s in steps] or ["run_metrics"]
    raw = {
        "seed": run.seed,
        "status": run.status,
        "current_tick": run.current_tick,
        "max_ticks": run.max_ticks,
        "summary_metrics": run.summary_metrics,
        "recent_event_ids": allowed,
    }
    return AIService().explain(
        db,
        task="post_run_summary",
        raw_payload=raw,
        allowed_evidence_ids=allowed,
        actor=user.username,
        trace_id=get_trace_id(request),
    )


class ResearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["training", "experiment", "memory"]
    source_id: str | None = Field(default=None, min_length=1, max_length=64)


@router.get("/research-sources")
def research_sources(
    _user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> list[dict[str, str]]:
    jobs = db.scalars(select(TrainingJob).where(
        TrainingJob.status == "completed"
    ).order_by(TrainingJob.created_at.desc()).limit(30))
    options = [
        {"source": "training", "id": job.id,
         "label": f"PPO · {job.profile} · seed {job.seed} · {job.id[:8]}"}
        for job in jobs if (job.validation_metrics or {}).get("ppo")
    ]
    runs = db.scalars(select(ExperimentRun).where(
        ExperimentRun.status == "completed", ExperimentRun.suite == "abc"
    ).order_by(ExperimentRun.created_at.desc()).limit(30))
    options.extend({"source": "experiment", "id": exp.id, "label": exp.id} for exp in runs
                   if exp.summary.get("paired_differences"))
    return options


@router.post("/research")
def review_research(
    body: ResearchRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if body.source == "memory":
        if body.source_id is not None:
            raise AppError("INVALID_SOURCE", "Chỉ hỗ trợ tổng hợp kho bộ nhớ.", status_code=422)
        facts = research.memory(db)
    elif body.source == "training":
        job = db.get(TrainingJob, body.source_id) if body.source_id else None
        if job is None:
            raise AppError("JOB_NOT_FOUND", "Không tìm thấy lần huấn luyện.", status_code=404)
        facts = research.training(job)
    else:
        exp = db.get(ExperimentRun, body.source_id) if body.source_id else None
        if exp is None:
            raise AppError("EXPERIMENT_NOT_FOUND", "Không tìm thấy thí nghiệm.", status_code=404)
        facts = research.experiment(exp)

    task = f"review_{body.source}"
    _, checklist = research.research_advice(task, facts)
    service = AIService()
    answer = service.explain(
        db, task=task, raw_payload=facts, allowed_evidence_ids=list(facts),
        actor=user.username, trace_id=get_trace_id(request),
    )
    return {**answer, "evidence": facts, "checklist": checklist, "advisory_only": True}
