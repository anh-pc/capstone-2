from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import torch
from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.defense.rules import BlueProposal
from app.defense.signals import SignalPolicy
from app.domain.enums import (
    ActionType,
    ApprovalStatus,
    ControlDecision,
    DecisionSource,
    RunStatus,
)
from app.layers.runtime import layer_runtime_monitor
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MEMORY_BLOCK_DIM
from app.memory.store import load_memory_bank_from_db, persist_verified_memory
from app.persistence.audit import record_audit
from app.persistence.db import get_session_factory
from app.persistence.models import ApprovalRequest, Asset, ModelCheckpoint, Run, StepRecord, utcnow
from app.policy.checkpoint import load_verified_checkpoint
from app.policy.promotion import eligible_for_simulation
from app.simulation.engine import SimulationEngine
from app.simulation.topology import NetworkTopologyConfig

logger = logging.getLogger(__name__)


def explain_policy(model: Any, engine: SimulationEngine, obs: Any) -> dict[str, Any]:
    """Report the trained categorical policy, preserving padded slots in the distribution."""
    model.policy.set_training_mode(False)
    with torch.no_grad():
        tensor, _ = model.policy.obs_to_tensor(obs)
        distribution = model.policy.get_distribution(tensor).distribution
        probs = distribution.probs[0].cpu().tolist()
        entropy = float(distribution.entropy().item())
    ranked = sorted(range(len(probs)), key=lambda i: -probs[i])
    choices = []
    for index in ranked[:3]:
        asset, action = engine.decode_gym_action(index)
        choices.append({"index": index, "asset": asset, "action": action.value, "probability": probs[index]})
    return {"top": choices, "entropy_nats": entropy, "padding": choices[0]["asset"] is None}


class RunEventHub:
    """In-memory WebSocket subscriber hub keyed by run_id (AC28)."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[WebSocket]] = {}

    async def subscribe(self, run_id: str, ws: WebSocket) -> None:
        self._subscribers.setdefault(run_id, set()).add(ws)

    def unsubscribe(self, run_id: str, ws: WebSocket) -> None:
        subs = self._subscribers.get(run_id)
        if subs is not None:
            subs.discard(ws)
            if not subs:
                self._subscribers.pop(run_id, None)

    async def broadcast(self, run_id: str, message: dict[str, Any]) -> None:
        subs = list(self._subscribers.get(run_id, set()))
        dead: list[WebSocket] = []
        for ws in subs:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.unsubscribe(run_id, ws)


class _ActiveRunContext:
    def __init__(
        self,
        run_id: str,
        engine: SimulationEngine,
        layers_cfg: SystemLayersConfig,
        snapshot: dict[str, Any],
        ppo_model: Any | None,
        owner_username: str,
        tick_interval_ms: int,
    ) -> None:
        self.run_id = run_id
        self.engine = engine
        self.layers_cfg = layers_cfg
        self.snapshot = snapshot
        self.ppo_model = ppo_model
        self.fallback: str | None = None
        self.ppo_checksum: str | None = None
        self.owner_username = owner_username
        self.tick_interval_ms = tick_interval_ms
        self.seq = 0
        self.paused = False
        self.stop_requested = False
        self.task: asyncio.Task[None] | None = None
        self.avail_history: list[float] = []
        self.alert_count: int = 0
        self.approval_count: int = 0
        self.memory_hits: int = 0


class RunManager:
    """Manages interactive simulation runs, controls (Start/Pause/Resume/Stop/Reset), and WS broadcasts."""

    def __init__(self) -> None:
        self.hub = RunEventHub()
        self._contexts: dict[str, _ActiveRunContext] = {}

    def _build_context(self, db: Session, run: Run) -> _ActiveRunContext:
        snap = run.config_snapshot or {}
        layers_payload = (snap.get("system_layers") or {}).get("payload") or {}
        net_payload = (snap.get("network") or {}).get("payload") or {}

        layers_cfg = SystemLayersConfig.model_validate(layers_payload)
        layers_cfg.l1_simulation.seed = run.seed
        layers_cfg.l1_simulation.max_ticks = run.max_ticks
        topo_cfg = NetworkTopologyConfig.model_validate(net_payload)

        mem_bank = load_memory_bank_from_db(db, frozen=False)
        strategy = snap.get("blue_strategy", "active")
        if strategy in ("rank", "selective", "idle", "recover"):
            layers_cfg.l5_decision.mode = "rules"
            layers_cfg.l4_memory.enabled = layers_cfg.l4_memory.enabled and strategy == "selective"
            mem_bank.selective = strategy == "selective"
        # Load verified PPO model if L5 mode == ppo and model_id is set
        ppo_model = None
        checksum = None
        fallback = "Thiếu mã checkpoint" if layers_cfg.l5_decision.mode == "ppo" else None
        if layers_cfg.l5_decision.mode == "ppo" and layers_cfg.l5_decision.model_id:
            ckpt = db.get(ModelCheckpoint, layers_cfg.l5_decision.model_id)
            if ckpt is None or not eligible_for_simulation(ckpt):
                fallback = "Checkpoint chưa được duyệt, đã ngừng hoạt động hoặc thiếu bằng chứng validation"
            else:
                try:
                    ppo_model, checkpoint_info = load_verified_checkpoint(
                        ckpt.id, expected_checksum=ckpt.checksum, restore_memory=mem_bank,
                    )
                    if not checkpoint_info["use_memory"]:
                        layers_cfg.l4_memory.enabled = False
                    elif checkpoint_info.get("memory_sha256"):
                        mem_bank.frozen = True
                    checksum = ckpt.checksum
                    fallback = None
                except Exception as exc:
                    fallback = "Không thể xác minh hoặc nạp checkpoint"
                    logger.warning("Không nạp được PPO checkpoint %s, dùng baseline rules: %s", ckpt.id, exc)
                    ppo_model = None

        engine = SimulationEngine(
            topology_config=topo_cfg,
            layers_config=layers_cfg,
            seed=run.seed,
            split="mixed",
            memory_bank=mem_bank,
            use_simulated_approver=False,
            episode=run.episode,
        )

        # Rehydrate sequence, summary counters, and engine tick if resuming an existing run
        existing_steps = (
            db.execute(
                select(StepRecord)
                .where(StepRecord.run_id == run.id)
                .order_by(StepRecord.seq.asc())
            )
            .scalars()
            .all()
        )

        ctx = _ActiveRunContext(
            run_id=run.id,
            engine=engine,
            layers_cfg=layers_cfg,
            snapshot=snap,
            ppo_model=ppo_model,
            owner_username=run.owner_username,
            tick_interval_ms=run.tick_interval_ms,
        )
        ctx.fallback = fallback
        ctx.ppo_checksum = checksum
        if existing_steps:
            ctx.seq = int(existing_steps[-1].seq)
            ctx.avail_history = [
                float(((s.payload or {}).get("service_impact") or {}).get("availability", 1.0))
                for s in existing_steps
            ]
            ctx.alert_count = sum(
                1
                for s in existing_steps
                if any(
                    isinstance(d, dict) and d.get("is_alert")
                    for d in ((s.payload or {}).get("detections") or [])
                )
            )
            ctx.approval_count = sum(
                1
                for s in existing_steps
                if ((s.payload or {}).get("control_outcome") or {}).get("decision")
                == ControlDecision.PENDING_APPROVAL.value
            )
            ctx.memory_hits = sum(
                1
                for s in existing_steps
                if ((s.payload or {}).get("memory_match") or {}).get("matches")
            )
            last_assets = (existing_steps[-1].payload or {}).get("assets_snapshot") or {}
            for aid, snap_a in last_assets.items():
                if aid in engine.assets and isinstance(snap_a, dict) and "health" in snap_a:
                    engine.assets[aid].health = float(snap_a["health"])
            resume_tick = max(int(run.current_tick), int(existing_steps[-1].tick) + 1)
            engine.tick = resume_tick
            if 0 < resume_tick < run.max_ticks:
                engine._ingest_tick_events(tick=resume_tick)
        else:
            ctx.seq = 0
        return ctx

    def get_live_assets(self, run_id: str) -> dict[str, dict[str, Any]] | None:
        ctx = self._contexts.get(run_id)
        if ctx is None:
            return None
        return {aid: st.public_snapshot(ctx.engine.tick) for aid, st in ctx.engine.assets.items()}

    def step_once_sync(self, db: Session, run: Run) -> StepRecord | None:
        """Execute a single deterministic tick synchronously (used by tests & API step)."""
        ctx = self._contexts.get(run.id)
        if ctx is None:
            ctx = self._build_context(db, run)
            self._contexts[run.id] = ctx
        return self._execute_one_tick(db, run, ctx)

    def _apply_approved_human_actions(self, db: Session, ctx: _ActiveRunContext) -> list[dict[str, Any]]:
        """Apply human-approved actions for this run on the next tick and verify outcomes."""
        applied_list: list[dict[str, Any]] = []
        rows = db.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.run_id == ctx.run_id,
                ApprovalRequest.status == ApprovalStatus.APPROVED.value,
                ApprovalRequest.applied.is_(False),
            )
        ).scalars().all()

        for req in rows:
            act_type = ActionType(req.action)
            had_active_incident = any(
                inc.active and inc.asset_id == req.asset_id
                for inc in ctx.engine.incidents.values()
            )
            pre_vec = None
            if req.asset_id in ctx.engine.assets:
                from app.memory.encoder import encode_asset_vector

                pre_vec = encode_asset_vector(ctx.engine.assets[req.asset_id], ctx.engine.tick)
            res = ctx.engine.apply_external_approved_action(req.asset_id, act_type)
            req.applied = True
            if res is not None and res.executed:
                db_asset = db.get(Asset, req.asset_id)
                if db_asset is not None:
                    db_asset.version += 1
                    db_asset.status = res.after_status["status"]
                    db_asset.health = res.after_status["health"]
                applied_list.append(
                    {
                        "approval_id": req.id,
                        "asset_id": req.asset_id,
                        "action": req.action,
                        "after_status": res.after_status,
                    }
                )
                # Store verified memory if availability remains healthy
                avail = ctx.engine.current_availability()["availability"]
                if avail >= 0.5 and pre_vec is not None:
                    contained_now = bool(
                        had_active_incident
                        and act_type in (ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL)
                    )
                    outcome = {
                        "verified_success": True,
                        "contained": contained_now,
                        "availability": avail,
                        "approval_id": req.id,
                    }
                    with contextlib.suppress(Exception):
                        persist_verified_memory(
                            db,
                            vector=pre_vec,
                            approved_action=act_type,
                            evidence_ids=list(req.evidence_ids or []),
                            outcome=outcome,
                            provenance={"run_id": ctx.run_id, "tick": ctx.engine.tick, "actor": req.decided_by},
                            ttl_ticks=ctx.layers_cfg.l4_memory.ttl_ticks,
                        )
                        if not ctx.engine.memory_bank.frozen:
                            ctx.engine.memory_bank.add_verified_experience(
                                vector=pre_vec,
                                approved_action=act_type,
                                evidence_ids=list(req.evidence_ids or []),
                                outcome=outcome,
                                provenance={"run_id": ctx.run_id, "tick": ctx.engine.tick, "actor": req.decided_by},
                                current_tick=ctx.engine._memory_offset + ctx.engine.tick,
                                expires_at_tick=(
                                    ctx.engine._memory_offset
                                    + ctx.engine.tick
                                    + ctx.layers_cfg.l4_memory.ttl_ticks
                                ),
                            )
        db.flush()
        return applied_list

    def _execute_one_tick(self, db: Session, run: Run, ctx: _ActiveRunContext) -> StepRecord | None:
        if ctx.engine.tick >= run.max_ticks:
            run.status = RunStatus.COMPLETED.value
            run.updated_at = utcnow()
            db.commit()
            return None

        applied_approvals = self._apply_approved_human_actions(db, ctx)

        # Build PPO proposal if configured and loaded
        policy_info = None
        override_proposal: BlueProposal | None = None
        if ctx.ppo_model is not None:
            current = db.get(ModelCheckpoint, ctx.layers_cfg.l5_decision.model_id, populate_existing=True)
            if current is None or current.checksum != ctx.ppo_checksum or not eligible_for_simulation(current):
                ctx.ppo_model = None
                ctx.fallback = "Checkpoint không còn hoạt động hoặc đã thay đổi"
        if ctx.layers_cfg.l5_decision.mode == "ppo" and ctx.ppo_model is not None:
            obs = ctx.engine.build_observation(mask_memory=(not ctx.layers_cfg.l4_memory.enabled))
            policy_info = explain_policy(ctx.ppo_model, ctx.engine, obs)
            act_int = policy_info["top"][0]["index"]
            aid, act_enum = ctx.engine.decode_gym_action(int(act_int))
            if aid is None:
                aid = ctx.engine.topology.asset_ids[0]
                act_enum = ActionType.MONITOR
            override_proposal = BlueProposal(
                asset_id=aid,
                action=act_enum,
                confidence=0.0 if policy_info["padding"] else policy_info["top"][0]["probability"],
                source=DecisionSource.PPO,
                reason=f"Chính sách PPO ({ctx.layers_cfg.l5_decision.model_id}) đề xuất {act_enum.value} trên {aid}",
            )

        strategy = (run.config_snapshot or {}).get("blue_strategy", "active")
        if strategy in ("rank", "selective", "idle", "recover"):
            policy = SignalPolicy(ranked=True, idle=strategy == "idle", recover=strategy == "recover",
                                  selective=strategy == "selective")
            obs = ctx.engine.build_observation(mask_memory=not ctx.layers_cfg.l4_memory.enabled)
            index, _ = policy.predict(obs)
            asset, action = ctx.engine.decode_gym_action(index)
            if asset is None:
                raise ValueError("Invalid simulated target")
            influenced = False
            if strategy == "selective":
                masked = obs.copy()
                masked[-MEMORY_BLOCK_DIM:] = 0.0
                influenced = policy.predict(masked)[0] != index
            top_mem = (
                ctx.engine._last_memory_result.matches[0].to_dict()
                if influenced and ctx.engine._last_memory_result.matches
                else None
            )
            target_st = ctx.engine.assets[asset]
            if influenced:
                conf = min(0.98, 0.55 + 0.4 * ctx.engine._last_memory_result.best_similarity)
            elif action == ActionType.MONITOR:
                conf = round(1.0 - target_st.anomaly_score, 4)
            else:
                conf = round(min(0.95, max(0.5, target_st.anomaly_score)), 4)
            override_proposal = BlueProposal(
                asset_id=asset, action=action, confidence=conf,
                source=DecisionSource.MEMORY_ASSISTED if influenced else DecisionSource.RULES,
                reason=f"Simulation / Mô phỏng · {strategy} · {asset} · {action.value}"
                       + (" · Memory thay đổi đề xuất" if influenced else ""),
                memory_influence=top_mem,
            )
        before_mem = (
            {it.id: it.support_count for it in ctx.engine.memory_bank.items}
            if not ctx.engine.memory_bank.frozen
            else {}
        )
        out = ctx.engine.step(
            override_proposal=override_proposal,
            mask_memory_in_obs=(not ctx.layers_cfg.l4_memory.enabled),
            record_verified_memory=True,
        )
        if not ctx.engine.memory_bank.frozen:
            for it in ctx.engine.memory_bank.items:
                if it.status.value == "verified" and (
                    it.id not in before_mem or it.support_count > before_mem[it.id]
                ):
                    with contextlib.suppress(Exception):
                        persist_verified_memory(
                            db,
                            vector=it.vector,
                            approved_action=it.approved_action,
                            evidence_ids=list(it.evidence_ids),
                            outcome=dict(it.outcome),
                            provenance={**it.provenance, "run_id": run.id},
                            ttl_ticks=ctx.layers_cfg.l4_memory.ttl_ticks,
                        )
        layer_runtime_monitor.record_step_output(out, ctx.layers_cfg)

        # Sync asset health/status to DB assets table in a single batched query
        needed_asset_ids = set(out.assets_snapshot.keys())
        needed_asset_ids.add(out.proposal.asset_id)
        db_assets_map = {
            a.id: a
            for a in db.execute(select(Asset).where(Asset.id.in_(needed_asset_ids))).scalars().all()
        }
        for aid, snap_a in out.assets_snapshot.items():
            db_asset = db_assets_map.get(aid)
            if db_asset is not None:
                db_asset.health = float(snap_a["health"])
                db_asset.status = str(snap_a["status"])

        primary_ev = out.events[0] if out.events else None
        event_id = primary_ev.event_id if primary_ev else f"ep{out.episode}-t{out.tick}-none"
        severity = primary_ev.severity.value if primary_ev else "info"
        family = out.ground_truths[0].family if out.ground_truths else "normal_activity"
        asset_id = primary_ev.asset_id if primary_ev else out.proposal.asset_id

        # Create pending ApprovalRequest when L6 requires human approval (AC25)
        approval_id: str | None = None
        if out.control.decision == ControlDecision.PENDING_APPROVAL:
            ctx.approval_count += 1
            db_target = db_assets_map.get(out.proposal.asset_id)
            asset_ver = db_target.version if db_target is not None else ctx.engine.assets[out.proposal.asset_id].version
            ttl_sec = ctx.layers_cfg.l6_control.approval_ttl_seconds
            idem_key = f"{run.id}:{out.episode}:{out.tick}:{out.proposal.asset_id}:{out.proposal.action.value}"
            existing_req = db.execute(
                select(ApprovalRequest).where(ApprovalRequest.idempotency_key == idem_key)
            ).scalars().first()
            if existing_req is None:
                req = ApprovalRequest(
                    run_id=run.id,
                    asset_id=out.proposal.asset_id,
                    asset_version_at_request=asset_ver,
                    action=out.proposal.action.value,
                    risk_score=out.control.risk_score,
                    proposer_source=out.proposal.source.value,
                    proposer_user=ctx.owner_username,
                    reason=f"{out.proposal.reason} | {out.control.reason}",
                    evidence_ids=[e.event_id for e in out.events],
                    expected_impact=out.control.expected_impact,
                    status=ApprovalStatus.PENDING.value,
                    trace_id=out.trace_id,
                    idempotency_key=idem_key,
                    expires_at=datetime.now(UTC) + timedelta(seconds=ttl_sec),
                )
                db.add(req)
                db.flush()
                approval_id = req.id
            else:
                approval_id = existing_req.id

        ctx.seq += 1
        ctx.avail_history.append(float(out.availability_info["availability"]))
        if any(d.is_alert for d in out.detections):
            ctx.alert_count += 1
        if out.memory_result.matches:
            ctx.memory_hits += 1

        layer_versions = {
            k: v.get("version")
            for k, v in (ctx.snapshot or {}).items()
            if isinstance(v, dict) and "version" in v
        }

        payload = {
            "event": {
                "event_id": event_id,
                "asset_id": asset_id,
                "severity": severity,
                "summary": primary_ev.summary if primary_ev else "",
                "event_rate": primary_ev.event_rate if primary_ev else 0.0,
                "error_rate": primary_ev.error_rate if primary_ev else 0.0,
                "priv_anomaly": primary_ev.priv_anomaly if primary_ev else 0.0,
            },
            "features": out.assets_snapshot.get(asset_id, {}),
            "detections": [d.to_dict() for d in out.detections],
            "memory_match": out.memory_result.to_dict(),
            "blue_proposal": out.proposal.to_dict(),
            "policy_distribution": policy_info,
            "policy_fallback": ctx.fallback,
            "control_outcome": out.control.to_dict(),
            "approval_id": approval_id,
            "response": out.response.to_dict() if out.response is not None else None,
            "applied_human_approvals": applied_approvals,
            "service_impact": out.availability_info,
            "reward": out.reward.to_dict(),
            "assets_snapshot": out.assets_snapshot,
            "layer_config_versions": layer_versions,
            "mode_label": "Simulation",
        }

        step_rec = StepRecord(
            run_id=run.id,
            episode=out.episode,
            tick=out.tick,
            seq=ctx.seq,
            event_id=event_id,
            trace_id=out.trace_id,
            severity=severity,
            family=family,
            asset_id=asset_id,
            payload=payload,
        )
        db.add(step_rec)
        db.flush()

        if approval_id is not None:
            req_row = db.get(ApprovalRequest, approval_id)
            if req_row is not None:
                req_row.step_record_id = step_rec.id

        # Update run progress & aggregated summary metrics
        run.current_tick = ctx.engine.tick
        run.summary_metrics = {
            "ticks_processed": ctx.seq,
            "mean_availability": round(sum(ctx.avail_history) / len(ctx.avail_history), 4),
            "latest_availability": out.availability_info["availability"],
            "alerts_count": ctx.alert_count,
            "pending_approvals_created": ctx.approval_count,
            "memory_hits": ctx.memory_hits,
            "memory_hit_rate": round(ctx.memory_hits / max(1, ctx.seq), 4),
            "terminated_by_breach": out.terminated,
        }
        if out.terminated or out.truncated:
            run.status = RunStatus.COMPLETED.value
        run.updated_at = utcnow()

        if out.tick % max(1, ctx.layers_cfg.l8_evaluation.aggregate_every_ticks) == 0:
            record_audit(
                db,
                actor="system",
                action_type="run.l8.aggregate",
                resource_type="run",
                resource_id=run.id,
                decision_source=DecisionSource.SYSTEM.value,
                reason=f"Tổng hợp chỉ số L8 tại tick {out.tick}",
                before_state=None,
                after_state=run.summary_metrics,
                trace_id=out.trace_id,
            )

        db.commit()
        db.refresh(step_rec)
        return step_rec

    async def start_run(self, db: Session, run: Run) -> Run:
        ctx = self._contexts.get(run.id)
        if ctx is None:
            ctx = self._build_context(db, run)
            self._contexts[run.id] = ctx

        ctx.paused = False
        ctx.stop_requested = False
        run.status = RunStatus.RUNNING.value
        run.updated_at = utcnow()
        db.commit()
        db.refresh(run)

        if ctx.task is None or ctx.task.done():
            ctx.task = asyncio.create_task(self._run_loop(run.id))
        return run

    async def pause_run(self, db: Session, run: Run) -> Run:
        ctx = self._contexts.get(run.id)
        if ctx is not None:
            ctx.paused = True
        run.status = RunStatus.PAUSED.value
        run.updated_at = utcnow()
        db.commit()
        db.refresh(run)
        await self.hub.broadcast(run.id, {"type": "status", "run_id": run.id, "status": run.status})
        return run

    async def resume_run(self, db: Session, run: Run) -> Run:
        return await self.start_run(db, run)

    async def stop_run(self, db: Session, run: Run) -> Run:
        ctx = self._contexts.get(run.id)
        if ctx is not None:
            ctx.stop_requested = True
            ctx.paused = False
            if ctx.task is not None and not ctx.task.done():
                ctx.task.cancel()
        run.status = RunStatus.STOPPED.value
        run.updated_at = utcnow()
        db.commit()
        db.refresh(run)
        await self.hub.broadcast(run.id, {"type": "status", "run_id": run.id, "status": run.status})
        return run

    async def reset_run(self, db: Session, run: Run) -> Run:
        await self.stop_run(db, run)
        # Delete previous step records and pending approvals for clean deterministic reset
        db.query(StepRecord).filter(StepRecord.run_id == run.id).delete()
        db.query(ApprovalRequest).filter(ApprovalRequest.run_id == run.id).delete()
        run.current_tick = 0
        run.status = RunStatus.CREATED.value
        run.summary_metrics = {}
        run.updated_at = utcnow()
        db.commit()
        db.refresh(run)
        self._contexts.pop(run.id, None)
        await self.hub.broadcast(run.id, {"type": "reset", "run_id": run.id, "status": run.status})
        return run

    async def _run_loop(self, run_id: str) -> None:
        session_factory = get_session_factory()
        try:
            while True:
                ctx = self._contexts.get(run_id)
                if ctx is None or ctx.stop_requested:
                    break
                if ctx.paused:
                    await asyncio.sleep(0.15)
                    continue

                with session_factory() as db:
                    run = db.get(Run, run_id)
                    if run is None or run.status != RunStatus.RUNNING.value:
                        break
                    rec = self._execute_one_tick(db, run, ctx)
                    run_status = run.status
                    run_metrics = run.summary_metrics

                if rec is not None:
                    await self.hub.broadcast(
                        run_id,
                        {
                            "type": "step",
                            "run_id": run_id,
                            "seq": rec.seq,
                            "step": {
                                "id": rec.id,
                                "run_id": rec.run_id,
                                "episode": rec.episode,
                                "tick": rec.tick,
                                "seq": rec.seq,
                                "event_id": rec.event_id,
                                "trace_id": rec.trace_id,
                                "severity": rec.severity,
                                "family": rec.family,
                                "asset_id": rec.asset_id,
                                "payload": rec.payload,
                                "created_at": rec.created_at.isoformat(),
                            },
                            "run_status": run_status,
                            "summary_metrics": run_metrics,
                        },
                    )

                if run_status in (RunStatus.COMPLETED.value, RunStatus.STOPPED.value, RunStatus.FAILED.value):
                    await self.hub.broadcast(
                        run_id,
                        {"type": "status", "run_id": run_id, "status": run_status, "summary_metrics": run_metrics},
                    )
                    break

                await asyncio.sleep(max(0.02, ctx.tick_interval_ms / 1000.0))
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.exception("Run loop error for %s: %s", run_id, exc)
            with session_factory() as db:
                run = db.get(Run, run_id)
                if run is not None:
                    run.status = RunStatus.FAILED.value
                    run.updated_at = utcnow()
                    db.commit()


run_manager = RunManager()
