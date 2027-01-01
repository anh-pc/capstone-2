from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.errors import AppError
from app.api.routers.runs_events import (
    _get_visible_run_or_404,
    escape_like,
    visible_run_ids_stmt,
)
from app.api.security import get_current_user, require_roles
from app.domain.enums import Role
from app.domain.schemas import AuditLogOut, PaginatedResponse
from app.experiments.pareto_audit import run_pareto_audit
from app.experiments.report import build_markdown_report_from_db
from app.experiments.runner import (
    persist_experiment_summary,
    run_abc_suite,
    run_arch_suite,
    run_forgetting_suite,
)
from app.persistence.db import get_db
from app.persistence.models import AuditLog, ExperimentRun, Run, StepRecord, User
from app.settings import get_settings, scrub_object, scrub_secrets

router = APIRouter(tags=["experiments-audit-exports"])

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Any) -> str:
    """Protect exported CSV cells against spreadsheet formula injection (AC31)."""
    text = scrub_secrets("" if value is None else str(value))
    if text and text[0] in _CSV_FORMULA_PREFIXES:
        return "'" + text
    return text


class ExperimentRunRequest(BaseModel):
    suite: str = Field(default="abc", pattern="^(abc|arch|forgetting|pareto)$")
    profile: str = Field(default="smoke", pattern="^(smoke|research)$")
    timesteps: int | None = Field(default=None, ge=256, le=50_000)
    eval_episodes: int | None = Field(default=None, ge=2, le=200)
    cooldown_penalty: float = Field(default=0.0, ge=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_penalty(self) -> ExperimentRunRequest:
        if self.cooldown_penalty and self.suite != "forgetting":
            raise ValueError("cooldown_penalty requires forgetting")
        return self


@router.get("/experiments")
def list_experiments(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(select(ExperimentRun).order_by(ExperimentRun.created_at.desc()).limit(30)).scalars().all()
    return [
        {
            "id": r.id,
            "suite": r.suite,
            "profile": r.profile,
            "status": r.status,
            "seeds": r.seeds,
            "episodes_completed": r.episodes_completed,
            "config_hashes": r.config_hashes,
            "summary": r.summary,
            "artifact_dir": r.artifact_dir,
            "created_by": r.created_by,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/experiments/run", status_code=201)
def run_experiment_endpoint(
    body: ExperimentRunRequest,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if body.suite == "abc":
        summary = run_abc_suite(
            profile_name=body.profile,
            train_timesteps_override=body.timesteps,
            eval_episodes_override=body.eval_episodes,
        )
        db_suite = "abc"
    elif body.suite == "arch":
        summary = run_arch_suite(
            profile_name=body.profile,
            train_timesteps_override=body.timesteps,
            eval_episodes_override=body.eval_episodes,
        )
        db_suite = "arch"
    elif body.suite == "pareto":
        summary = run_pareto_audit(
            profile_name=body.profile,
            train_timesteps_override=body.timesteps,
            eval_episodes_override=body.eval_episodes,
        )
        db_suite = "pareto_audit"
    else:
        summary = run_forgetting_suite(
            cooldown_penalty=body.cooldown_penalty,
            profile_name=body.profile,
            train_timesteps_override=body.timesteps,
        )
        db_suite = "forgetting"

    persist_experiment_summary(
        summary, suite=db_suite, profile=body.profile, created_by=user.username, db=db
    )
    return summary


@router.get("/experiments/{exp_id}/figure")
def get_experiment_figure(
    exp_id: str,
    index: int = Query(default=0, ge=0, le=9),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    row = db.get(ExperimentRun, exp_id)
    if row is None:
        raise AppError("EXPERIMENT_NOT_FOUND", f"Không tìm thấy thí nghiệm {exp_id}", status_code=404)
    figs = (row.summary or {}).get("figures") or []
    if not figs or index >= len(figs):
        raise AppError("FIGURE_NOT_FOUND", "Thí nghiệm này không có biểu đồ SVG", status_code=404)
    p = Path(str(figs[index])).resolve()
    allowed_roots = [get_settings().experiments_dir.resolve()]
    if row.artifact_dir:
        allowed_roots.append(Path(row.artifact_dir).resolve())
    in_allowed_root = any(p.is_relative_to(root) for root in allowed_roots)
    if p.suffix.lower() != ".svg" or not in_allowed_root or not p.is_file():
        raise AppError("FIGURE_NOT_FOUND", "File SVG không hợp lệ hoặc không tồn tại", status_code=404)
    return Response(content=p.read_text(encoding="utf-8"), media_type="image/svg+xml")


@router.get("/audit", response_model=PaginatedResponse[AuditLogOut])
def list_audit_logs(
    actor: str | None = None,
    action_type: str | None = None,
    resource_type: str | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[AuditLogOut]:
    stmt = select(AuditLog)
    if actor:
        stmt = stmt.where(AuditLog.actor == actor)
    if action_type:
        stmt = stmt.where(AuditLog.action_type == action_type)
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
    if search:
        stmt = stmt.where(AuditLog.reason.ilike(f"%{escape_like(search)}%", escape="\\"))

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(
            stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return PaginatedResponse(
        items=[AuditLogOut.model_validate(r) for r in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


@router.get("/exports/json")
def export_json(
    run_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if run_id:
        run_obj = _get_visible_run_or_404(db, user, run_id)
        runs = [run_obj]
        events_q = select(StepRecord).where(StepRecord.run_id == run_obj.id).order_by(StepRecord.seq.asc())
    else:
        visible_ids = visible_run_ids_stmt(user)
        runs = list(
            db.execute(select(Run).where(Run.id.in_(visible_ids)).order_by(Run.created_at.desc()).limit(20))
            .scalars()
            .all()
        )
        events_q = (
            select(StepRecord)
            .where(StepRecord.run_id.in_(visible_ids))
            .order_by(StepRecord.created_at.desc())
            .limit(200)
        )
    events = db.execute(events_q).scalars().all()

    payload = {
        "mode_label": "Simulation",
        "runs": [
            {
                "id": r.id,
                "name": r.name,
                "status": r.status,
                "seed": r.seed,
                "current_tick": r.current_tick,
                "max_ticks": r.max_ticks,
                "summary_metrics": r.summary_metrics,
                "config_snapshot": r.config_snapshot,
            }
            for r in runs
        ],
        "events": [
            {
                "id": e.id,
                "run_id": e.run_id,
                "tick": e.tick,
                "seq": e.seq,
                "event_id": e.event_id,
                "trace_id": e.trace_id,
                "severity": e.severity,
                "asset_id": e.asset_id,
                "payload": e.payload,
            }
            for e in events
        ],
    }
    return dict(scrub_object(payload))


@router.get("/exports/csv")
def export_csv(
    run_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    if run_id:
        run_obj = _get_visible_run_or_404(db, user, run_id)
        stmt = select(StepRecord).where(StepRecord.run_id == run_obj.id).order_by(StepRecord.seq.asc())
    else:
        visible_ids = visible_run_ids_stmt(user)
        stmt = (
            select(StepRecord)
            .where(StepRecord.run_id.in_(visible_ids))
            .order_by(StepRecord.created_at.desc())
            .limit(500)
        )
    rows = db.execute(stmt).scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["run_id", "seq", "tick", "event_id", "trace_id", "asset_id", "severity", "proposed_action", "control_decision", "availability", "summary"]
    )
    for r in rows:
        p = r.payload or {}
        writer.writerow(
            [
                sanitize_csv_cell(r.run_id),
                sanitize_csv_cell(r.seq),
                sanitize_csv_cell(r.tick),
                sanitize_csv_cell(r.event_id),
                sanitize_csv_cell(r.trace_id),
                sanitize_csv_cell(r.asset_id),
                sanitize_csv_cell(r.severity),
                sanitize_csv_cell((p.get("blue_proposal") or {}).get("action", "")),
                sanitize_csv_cell((p.get("control_outcome") or {}).get("decision", "")),
                sanitize_csv_cell((p.get("service_impact") or {}).get("availability", "")),
                sanitize_csv_cell((p.get("event") or {}).get("summary", "")),
            ]
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cyberimmune_events.csv"'},
    )


@router.get("/exports/report.md")
def export_markdown_report(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    md = build_markdown_report_from_db(db, user=user)
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cyberimmune_report.md"'},
    )
