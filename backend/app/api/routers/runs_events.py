from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.errors import AppError, get_trace_id
from app.api.security import get_current_user, require_roles
from app.domain.enums import ConfigKind, DecisionSource, Role, RunStatus
from app.domain.schemas import PaginatedResponse, RunCreateRequest, RunOut, StepRecordOut
from app.experiments.svg import render_comparison_bar_svg
from app.layers.schemas import SystemLayersConfig
from app.persistence.audit import record_audit
from app.persistence.config_service import (
    compute_json_diff,
    get_active_config,
    snapshot_active_configs,
)
from app.persistence.db import get_db
from app.persistence.models import ApprovalRequest, ModelCheckpoint, Run, StepRecord, User
from app.simulation.run_manager import run_manager

router = APIRouter(tags=["runs-events"])


def escape_like(term: str) -> str:
    """Escape SQL LIKE wildcards so user search terms match literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def visible_run_ids_stmt(user: User) -> Any:
    stmt = select(Run.id)
    if user.role == Role.VIEWER.value:
        return stmt.where(Run.shared.is_(True))
    if user.role == Role.ANALYST.value:
        return stmt.where(or_(Run.owner_username == user.username, Run.shared.is_(True)))
    return stmt


def _can_view_run(user: User, run: Run) -> bool:
    if user.role == Role.ADMIN.value:
        return True
    if user.role == Role.ANALYST.value:
        return run.owner_username == user.username or bool(run.shared)
    # Viewer sees shared runs only
    return bool(run.shared)


def _can_control_run(user: User, run: Run) -> bool:
    if user.role == Role.ADMIN.value:
        return True
    if user.role == Role.ANALYST.value:
        return run.owner_username == user.username
    return False


def _get_visible_run_or_404(db: Session, user: User, run_id: str) -> Run:
    run = db.get(Run, run_id)
    if run is None or not _can_view_run(user, run):
        raise AppError("RUN_NOT_FOUND", f"Không tìm thấy phiên mô phỏng {run_id}", status_code=404)
    return run


@router.get("/runs", response_model=PaginatedResponse[RunOut])
def list_runs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = None,
    search: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[RunOut]:
    stmt = select(Run)
    if user.role == Role.VIEWER.value:
        stmt = stmt.where(Run.shared.is_(True))
    elif user.role == Role.ANALYST.value:
        stmt = stmt.where(or_(Run.owner_username == user.username, Run.shared.is_(True)))

    if status:
        stmt = stmt.where(Run.status == status)
    if search:
        stmt = stmt.where(Run.name.ilike(f"%{escape_like(search)}%", escape="\\"))

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = (
        db.execute(
            stmt.order_by(Run.created_at.desc(), Run.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return PaginatedResponse(
        items=[RunOut.model_validate(r) for r in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


@router.post("/runs", response_model=RunOut, status_code=201)
def create_run(
    body: RunCreateRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> RunOut:
    snapshot = snapshot_active_configs(db)
    if body.strategy != "active":
        snapshot["blue_strategy"] = body.strategy
    sys_payload = (snapshot.get("system_layers") or {}).get("payload")
    if sys_payload is None:
        active_sys = get_active_config(db, ConfigKind.SYSTEM_LAYERS)
        sys_payload = active_sys.payload if active_sys is not None else None
    sys_cfg = (
        SystemLayersConfig.model_validate(sys_payload)
        if sys_payload is not None
        else SystemLayersConfig()
    )

    seed = body.seed if body.seed is not None else sys_cfg.l1_simulation.seed
    max_ticks = body.max_ticks if body.max_ticks is not None else sys_cfg.l1_simulation.max_ticks
    scenario = body.scenario or sys_cfg.l1_simulation.scenario

    run = Run(
        name=body.name,
        owner_username=user.username,
        shared=body.shared,
        status=RunStatus.CREATED.value,
        mode_label="Simulation",
        seed=seed,
        scenario=scenario,
        max_ticks=max_ticks,
        current_tick=0,
        episode=1,
        tick_interval_ms=body.tick_interval_ms,
        config_snapshot=snapshot,
        summary_metrics={},
    )
    db.add(run)
    db.flush()
    record_audit(
        db,
        actor=user.username,
        action_type="run.create",
        resource_type="run",
        resource_id=run.id,
        decision_source=DecisionSource.HUMAN.value,
        reason=f"Khởi tạo phiên mô phỏng '{run.name}' với seed={seed}",
        before_state=None,
        after_state={"seed": seed, "max_ticks": max_ticks, "shared": run.shared, "strategy": body.strategy},
        trace_id=get_trace_id(request),
    )
    db.commit()
    db.refresh(run)
    return RunOut.model_validate(run)


@router.get("/runs/compare")
def compare_two_runs(
    run_a: str = Query(...),
    run_b: str = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Compare two runs side by side: layer config diff, seed, model, and metrics (AC42)."""
    ra = _get_visible_run_or_404(db, user, run_a)
    rb = _get_visible_run_or_404(db, user, run_b)
    layer_diff = compute_json_diff(
        (ra.config_snapshot or {}).get("system_layers", {}).get("payload", {}),
        (rb.config_snapshot or {}).get("system_layers", {}).get("payload", {}),
    )
    model_diff = compute_json_diff(
        (ra.config_snapshot or {}).get("model", {}).get("payload", {}),
        (rb.config_snapshot or {}).get("model", {}).get("payload", {}),
    )
    strategy_diff = compute_json_diff(
        {"blue_strategy": (ra.config_snapshot or {}).get("blue_strategy", "active")},
        {"blue_strategy": (rb.config_snapshot or {}).get("blue_strategy", "active")},
    )
    return {
        "run_a": RunOut.model_validate(ra).model_dump(mode="json"),
        "run_b": RunOut.model_validate(rb).model_dump(mode="json"),
        "strategy_diff": strategy_diff,
        "layer_config_diff": layer_diff,
        "model_config_diff": model_diff,
    }


@router.get("/runs/compare.svg")
def compare_two_runs_svg(
    run_a: str = Query(...),
    run_b: str = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    ra = _get_visible_run_or_404(db, user, run_a)
    rb = _get_visible_run_or_404(db, user, run_b)
    ma = ra.summary_metrics or {}
    mb = rb.summary_metrics or {}
    svg = render_comparison_bar_svg(
        title="So sánh hai phiên mô phỏng CyberImmune",
        subtitle=f"Run A ({ra.name}, seed={ra.seed}) vs Run B ({rb.name}, seed={rb.seed})",
        groups=[
            {
                "label": f"A: {ra.name[:18]}",
                "avail": ma.get("mean_availability", 0.0),
                "mem_hit": ma.get("memory_hit_rate", 0.0),
            },
            {
                "label": f"B: {rb.name[:18]}",
                "avail": mb.get("mean_availability", 0.0),
                "mem_hit": mb.get("memory_hit_rate", 0.0),
            },
        ],
        metric_keys=[
            ("avail", "Availability TB", "#4ade80"),
            ("mem_hit", "Memory Hit Rate", "#38bdf8"),
        ],
    )
    return Response(content=svg, media_type="image/svg+xml")


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(
    run_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RunOut:
    return RunOut.model_validate(_get_visible_run_or_404(db, user, run_id))


def _ensure_control_permission(user: User, run: Run) -> None:
    if not _can_control_run(user, run):
        raise AppError("FORBIDDEN", "Bạn không có quyền điều khiển phiên mô phỏng này", status_code=403)


@router.post("/runs/{run_id}/start", response_model=RunOut)
async def start_run(
    run_id: str,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> RunOut:
    run = _get_visible_run_or_404(db, user, run_id)
    _ensure_control_permission(user, run)
    updated = await run_manager.start_run(db, run)
    return RunOut.model_validate(updated)


@router.post("/runs/{run_id}/pause", response_model=RunOut)
async def pause_run(
    run_id: str,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> RunOut:
    run = _get_visible_run_or_404(db, user, run_id)
    _ensure_control_permission(user, run)
    updated = await run_manager.pause_run(db, run)
    return RunOut.model_validate(updated)


@router.post("/runs/{run_id}/resume", response_model=RunOut)
async def resume_run(
    run_id: str,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> RunOut:
    run = _get_visible_run_or_404(db, user, run_id)
    _ensure_control_permission(user, run)
    updated = await run_manager.resume_run(db, run)
    return RunOut.model_validate(updated)


@router.post("/runs/{run_id}/stop", response_model=RunOut)
async def stop_run(
    run_id: str,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> RunOut:
    run = _get_visible_run_or_404(db, user, run_id)
    _ensure_control_permission(user, run)
    updated = await run_manager.stop_run(db, run)
    return RunOut.model_validate(updated)


@router.post("/runs/{run_id}/reset", response_model=RunOut)
async def reset_run(
    run_id: str,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> RunOut:
    run = _get_visible_run_or_404(db, user, run_id)
    _ensure_control_permission(user, run)
    updated = await run_manager.reset_run(db, run)
    return RunOut.model_validate(updated)


@router.post("/runs/{run_id}/step", response_model=StepRecordOut | None)
def step_run_once(
    run_id: str,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> StepRecordOut | None:
    run = _get_visible_run_or_404(db, user, run_id)
    _ensure_control_permission(user, run)
    rec = run_manager.step_once_sync(db, run)
    return StepRecordOut.model_validate(rec) if rec is not None else None


@router.get("/runs/{run_id}/replay")
def replay_run_records(
    run_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only replay of persisted StepRecords (AC14, AC43). Never invokes AI or executes actions."""
    run = _get_visible_run_or_404(db, user, run_id)
    steps = (
        db.execute(
            select(StepRecord).where(StepRecord.run_id == run.id).order_by(StepRecord.seq.asc())
        )
        .scalars()
        .all()
    )
    return {
        "replay_mode": True,
        "label": "Phát lại",
        "mode_label": "Simulation",
        "run": RunOut.model_validate(run).model_dump(mode="json"),
        "total_steps": len(steps),
        "steps": [StepRecordOut.model_validate(s).model_dump(mode="json") for s in steps],
    }


@router.get("/runs/{run_id}/events", response_model=list[StepRecordOut])
def get_run_events_after_seq(
    run_id: str,
    after_seq: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StepRecordOut]:
    """Backfill endpoint for WebSocket reconnect/polling (AC28)."""
    run = _get_visible_run_or_404(db, user, run_id)
    rows = (
        db.execute(
            select(StepRecord)
            .where(StepRecord.run_id == run.id, StepRecord.seq > after_seq)
            .order_by(StepRecord.seq.asc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [StepRecordOut.model_validate(r) for r in rows]


@router.get("/events", response_model=PaginatedResponse[StepRecordOut])
def list_events(
    run_id: str | None = None,
    severity: str | None = None,
    asset_id: str | None = None,
    search: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[StepRecordOut]:
    # Determine visible run_ids according to RBAC
    visible_runs_q = visible_run_ids_stmt(user)

    stmt = select(StepRecord).where(StepRecord.run_id.in_(visible_runs_q))
    if run_id:
        _get_visible_run_or_404(db, user, run_id)
        stmt = stmt.where(StepRecord.run_id == run_id)
    if severity:
        stmt = stmt.where(StepRecord.severity == severity)
    if asset_id:
        stmt = stmt.where(StepRecord.asset_id == asset_id)
    if start_time:
        stmt = stmt.where(StepRecord.created_at >= start_time)
    if end_time:
        stmt = stmt.where(StepRecord.created_at <= end_time)
    if search:
        pat = f"%{escape_like(search)}%"
        stmt = stmt.where(
            or_(
                StepRecord.event_id.ilike(pat, escape="\\"),
                StepRecord.asset_id.ilike(pat, escape="\\"),
                StepRecord.family.ilike(pat, escape="\\"),
                StepRecord.trace_id.ilike(pat, escape="\\"),
            )
        )

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    order_clause = (
        (StepRecord.created_at.asc(), StepRecord.seq.asc(), StepRecord.id.asc())
        if sort_dir == "asc"
        else (StepRecord.created_at.desc(), StepRecord.seq.desc(), StepRecord.id.desc())
    )
    rows = (
        db.execute(stmt.order_by(*order_clause).offset((page - 1) * page_size).limit(page_size))
        .scalars()
        .all()
    )
    return PaginatedResponse(
        items=[StepRecordOut.model_validate(r) for r in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


@router.get("/events/{step_id}/trace")
def get_event_trace(
    step_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Full end-to-end trace chain for a selected event with exact config version links (AC30)."""
    rec = db.get(StepRecord, step_id)
    if rec is None:
        raise AppError("EVENT_NOT_FOUND", f"Không tìm thấy sự kiện {step_id}", status_code=404)
    run = _get_visible_run_or_404(db, user, rec.run_id)
    payload = rec.payload or {}
    approval_id = payload.get("approval_id")
    approval_row = db.get(ApprovalRequest, approval_id) if approval_id else None

    prev_rec = (
        db.execute(
            select(StepRecord).where(StepRecord.run_id == rec.run_id, StepRecord.seq == rec.seq - 1)
        )
        .scalars()
        .first()
        if rec.seq > 1
        else None
    )
    curr_impact = payload.get("service_impact") or {}
    prev_impact = (prev_rec.payload or {}).get("service_impact") or {} if prev_rec is not None else {}
    curr_avail = curr_impact.get("availability")
    prev_avail = prev_impact.get("availability")
    avail_delta = (
        round(float(curr_avail) - float(prev_avail), 4)
        if isinstance(curr_avail, (int, float)) and isinstance(prev_avail, (int, float))
        else None
    )
    curr_services = curr_impact.get("services") or {}
    non_up_services = [
        {
            "service_id": svc.get("service_id", sid),
            "name": svc.get("name", sid),
            "status": svc.get("status"),
            "capacity": svc.get("capacity"),
            "reasons": svc.get("reasons", []),
        }
        for sid, svc in curr_services.items()
        if isinstance(svc, dict) and svc.get("status") != "up"
    ]

    snap = run.config_snapshot or {}
    sys_l5 = (snap.get("system_layers") or {}).get("payload", {}).get("l5_decision", {})
    proposal = payload.get("blue_proposal") or {}
    l5_mode = sys_l5.get("mode", "rules")
    ckpt_id = proposal.get("model_id") or (sys_l5.get("model_id") if l5_mode == "ppo" else None)
    ckpt_row = db.get(ModelCheckpoint, ckpt_id) if ckpt_id else None

    config_versions = payload.get("layer_config_versions", {})
    config_snapshot_hashes = {
        k: v.get("sha256")
        for k, v in snap.items()
        if isinstance(v, dict)
    }

    return {
        "mode_label": "Simulation / Mô phỏng",
        "step": StepRecordOut.model_validate(rec).model_dump(mode="json"),
        "run_id": run.id,
        "run_name": run.name,
        "seed": run.seed,
        "trace_id": rec.trace_id,
        "provenance": {
            "scenario": run.scenario,
            "blue_strategy": snap.get("blue_strategy", "active"),
            "l5_mode": l5_mode,
            "checkpoint_id": ckpt_id,
            "checkpoint_sha256": ckpt_row.checksum if ckpt_row is not None else None,
            "checkpoint_status": ckpt_row.status if ckpt_row is not None else None,
            "config_versions": config_versions,
            "config_snapshot_hashes": config_snapshot_hashes,
        },
        "service_delta": {
            "previous_availability": prev_avail,
            "current_availability": curr_avail,
            "availability_delta": avail_delta,
            "non_up_services": non_up_services,
        },
        "chain": {
            "l1_l2_input": payload.get("event"),
            "l3_features_detection": {
                "features": payload.get("features"),
                "detections": payload.get("detections"),
            },
            "l4_memory_match": payload.get("memory_match"),
            "l5_blue_proposal": payload.get("blue_proposal"),
            "l6_control_policy": payload.get("control_outcome"),
            "approval": (
                {
                    "id": approval_row.id,
                    "status": approval_row.status,
                    "decided_by": approval_row.decided_by,
                    "decision_reason": approval_row.decision_reason,
                    "decision_source": approval_row.decision_source,
                }
                if approval_row is not None
                else None
            ),
            "l7_response": payload.get("response"),
            "l8_service_impact": payload.get("service_impact"),
            "reward": payload.get("reward"),
        },
        "config_versions": config_versions,
        "config_snapshot_hashes": config_snapshot_hashes,
    }
