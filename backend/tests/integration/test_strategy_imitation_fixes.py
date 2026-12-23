from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import research
from app.domain.enums import ActionType, ApprovalStatus, RunStatus
from app.experiments.runner import _load_default_configs
from app.memory.bank import MemoryBank
from app.memory.encoder import ENCODER_VERSION, encode_asset_vector
from app.memory.store import load_memory_bank_from_db
from app.persistence.config_service import snapshot_active_configs
from app.persistence.models import ApprovalRequest, MemoryRecord, Run, TrainingJob, User
from app.policy.builder import build_ppo_model
from app.policy.imitation import imitate_rank
from app.simulation.env import CyberImmuneEnv
from app.simulation.run_manager import RunManager
from app.simulation.splits import EpisodeManifest
from app.simulation.state import IncidentState
from tests.conftest import auth_headers


def test_human_approved_action_contains_incident_and_enables_selective_memory(
    db_session: Session,
) -> None:
    rm = RunManager()
    snap = snapshot_active_configs(db_session)
    run = Run(
        name="Human Approval Containment Test",
        owner_username="analyst1",
        shared=True,
        status=RunStatus.CREATED.value,
        mode_label="Simulation",
        seed=42,
        scenario="mixed_soc_baseline",
        max_ticks=25,
        current_tick=0,
        episode=1,
        tick_interval_ms=50,
        config_snapshot=snap,
        summary_metrics={},
    )
    db_session.add(run)
    db_session.commit()

    # Step once to initialize context, then verify human-approved containment on critical db-01
    assert rm.step_once_sync(db_session, run) is not None
    ctx = rm._contexts[run.id]
    db_asset = ctx.engine.assets["db-01"]
    db_asset.compromise_level = 2
    ctx.engine.incidents["inc-db-critical"] = IncidentState(
        incident_id="inc-db-critical",
        asset_id="db-01",
        family="repeated_anomaly",
        start_tick=0,
        escalate_after_ticks=3,
        active=True,
    )
    db_session.add(
        ApprovalRequest(
            run_id=run.id,
            asset_id="db-01",
            asset_version_at_request=db_asset.version,
            action=ActionType.RESTRICT_TEMP.value,
            risk_score=0.9,
            proposer_source="rules",
            proposer_user="analyst1",
            reason="contain db-01 incident",
            evidence_ids=["ev-db-contain-1"],
            expected_impact={},
            status=ApprovalStatus.APPROVED.value,
            decided_by="admin1",
            decision_reason="approved by admin",
            decision_source="human",
            trace_id="trace-db-contain",
            idempotency_key=f"{run.id}:db-contain-1",
            expires_at=datetime.now(UTC) + timedelta(seconds=300),
            applied=False,
        )
    )
    db_session.commit()

    step2 = rm.step_once_sync(db_session, run)
    assert step2 is not None
    assert ctx.engine.incidents["inc-db-critical"].active is False
    assert ctx.engine.incidents["inc-db-critical"].contained_tick is not None
    assert db_asset.compromise_level == 1

    # Restore db-01 and record a high-availability (>=0.75) human-approved containment on siem-01
    ctx.engine.apply_external_approved_action("db-01", ActionType.RESTORE)
    for st in ctx.engine.assets.values():
        st.health = 1.0
    siem_asset = ctx.engine.assets["siem-01"]
    siem_asset.anomaly_score = 0.82
    siem_asset.priv_anomaly = 0.36
    siem_asset.error_rate = 0.25
    siem_asset.compromise_level = 1
    ctx.engine.incidents["inc-siem-high"] = IncidentState(
        incident_id="inc-siem-high",
        asset_id="siem-01",
        family="repeated_anomaly",
        start_tick=ctx.engine.tick,
        escalate_after_ticks=3,
        active=True,
    )
    expected_pre_vec = encode_asset_vector(siem_asset, ctx.engine.tick)
    db_session.add(
        ApprovalRequest(
            run_id=run.id,
            asset_id="siem-01",
            asset_version_at_request=siem_asset.version,
            action=ActionType.RESTRICT_TEMP.value,
            risk_score=0.8,
            proposer_source="rules",
            proposer_user="analyst1",
            reason="contain siem-01 with high availability",
            evidence_ids=["ev-siem-high-avail"],
            expected_impact={},
            status=ApprovalStatus.APPROVED.value,
            decided_by="admin1",
            decision_reason="approved",
            decision_source="human",
            trace_id="trace-siem-2",
            idempotency_key=f"{run.id}:siem-contain-2",
            expires_at=datetime.now(UTC) + timedelta(seconds=300),
            applied=False,
        )
    )
    db_session.commit()
    assert rm.step_once_sync(db_session, run) is not None
    assert ctx.engine.incidents["inc-siem-high"].active is False

    # DB memory bank now holds a selective-useful record (contained=True, availability >= 0.75)
    bank = load_memory_bank_from_db(db_session, frozen=True)
    bank.selective = True
    res = bank.query(expected_pre_vec, top_k=3, min_similarity=0.90)
    assert res.matches
    assert res.matches[0].approved_action == ActionType.RESTRICT_TEMP

    # Add a second distinct agreeing verified record so selective strategy triggers memory_assisted
    second_vec = expected_pre_vec.copy()
    second_vec[1] = min(1.0, second_vec[1] + 0.08)
    db_session.add(
        MemoryRecord(
            encoder_version=ENCODER_VERSION,
            vector=second_vec.tolist(),
            evidence_ids=["ev-siem-contain-3"],
            approved_action=ActionType.RESTRICT_TEMP.value,
            outcome={"verified_success": True, "contained": True, "availability": 0.92},
            status="verified",
            support_count=2,
            provenance={"run_id": run.id, "tick": 2},
            expires_at_tick=300,
        )
    )
    db_session.commit()

    # Build a new selective run context and verify memory_influence is populated when memory changes proposal
    sel_snap = snapshot_active_configs(db_session)
    sel_snap["blue_strategy"] = "selective"
    sel_run = Run(
        name="Selective Strategy Run",
        owner_username="analyst1",
        shared=True,
        status=RunStatus.CREATED.value,
        mode_label="Simulation",
        seed=42,
        scenario="mixed_soc_baseline",
        max_ticks=15,
        current_tick=0,
        episode=1,
        tick_interval_ms=50,
        config_snapshot=sel_snap,
        summary_metrics={},
    )
    db_session.add(sel_run)
    db_session.commit()

    sel_ctx = rm._build_context(db_session, sel_run)
    rm._contexts[sel_run.id] = sel_ctx
    assert sel_ctx.engine.memory_bank.selective is True
    for st in sel_ctx.engine.assets.values():
        st.anomaly_score = 0.1
        st.priv_anomaly = 0.0
        st.error_rate = 0.0
    leader = sel_ctx.engine.assets["siem-01"]
    leader.anomaly_score = 0.35
    leader.priv_anomaly = 0.35
    leader.error_rate = 0.25
    sel_ctx.engine._last_memory_result = sel_ctx.engine.memory_bank.query(
        expected_pre_vec, enabled=True, top_k=3, min_similarity=0.72, current_tick=0
    )
    assert len(sel_ctx.engine._last_memory_result.matches) >= 2
    sel_step = rm.step_once_sync(db_session, sel_run)
    assert sel_step is not None
    proposal = sel_step.payload["blue_proposal"]
    assert proposal["source"] == "memory_assisted"
    assert proposal["confidence"] > 0.0
    assert proposal["memory_influence"] is not None
    assert proposal["memory_influence"]["approved_action"] == "RESTRICT_TEMP"


def test_interactive_automated_containment_persists_to_db(db_session: Session) -> None:
    rm = RunManager()
    snap = snapshot_active_configs(db_session)
    snap["blue_strategy"] = "rank"
    run = Run(
        name="Auto Persist Memory Run",
        owner_username="analyst1",
        shared=True,
        status=RunStatus.CREATED.value,
        mode_label="Simulation",
        seed=42,
        scenario="mixed_soc_baseline",
        max_ticks=25,
        current_tick=0,
        episode=1,
        tick_interval_ms=50,
        config_snapshot=snap,
        summary_metrics={},
    )
    db_session.add(run)
    db_session.commit()

    ctx = rm._build_context(db_session, run)
    rm._contexts[run.id] = ctx
    ws = ctx.engine.assets["ws-01"]
    ws.anomaly_score = 0.85
    ws.priv_anomaly = 0.65
    ws.error_rate = 0.45
    ctx.engine.incidents["inc-ws-auto"] = IncidentState(
        incident_id="inc-ws-auto",
        asset_id="ws-01",
        family="privilege_drift",
        start_tick=0,
        escalate_after_ticks=3,
        active=True,
    )
    before_db = len(db_session.execute(select(MemoryRecord)).scalars().all())
    step = rm.step_once_sync(db_session, run)
    assert step is not None
    after_db = db_session.execute(select(MemoryRecord)).scalars().all()
    assert len(after_db) == before_db + 1
    assert after_db[-1].outcome.get("contained") is True


def test_imitate_rank_handles_unlisted_manifest_seed_and_early_stop(tmp_path: Path) -> None:
    topo, layers, cfg = _load_default_configs()
    manifest = EpisodeManifest(tmp_path / "manifest.json", [999], [a.id for a in topo.assets], 10)
    layers.l1_simulation.max_ticks = 10
    env = CyberImmuneEnv(
        topology_config=topo,
        layers_config=layers,
        split="train",
        default_seed=42,
        manifest=manifest,
        condition="Warm",
    )
    try:
        model = build_ppo_model(cfg.for_job(seed=42, total_timesteps=256), env, verbose=0)
        calls = 0

        def stop_after_one() -> bool:
            nonlocal calls
            calls += 1
            return calls >= 2

        imitate_rank(model, env, should_stop=stop_after_one)
        assert calls == 2
        assert len(manifest.rows) == 1
    finally:
        env.close()


def test_compare_runs_strategy_diff_and_research_imitate_rank(
    client: TestClient,
    seeded_users: dict[str, User],
    db_session: Session,
) -> None:
    headers = auth_headers(seeded_users["analyst1"])
    r_rank = client.post(
        "/api/v1/runs",
        headers=headers,
        json={"name": "Rank Run", "strategy": "rank", "seed": 42, "max_ticks": 10},
    ).json()
    r_sel = client.post(
        "/api/v1/runs",
        headers=headers,
        json={"name": "Selective Run", "strategy": "selective", "seed": 42, "max_ticks": 10},
    ).json()
    cmp = client.get(
        f"/api/v1/runs/compare?run_a={r_rank['id']}&run_b={r_sel['id']}", headers=headers
    )
    assert cmp.status_code == 200
    body = cmp.json()
    assert any(
        d.get("path") == "blue_strategy" and d.get("before") == "rank" and d.get("after") == "selective"
        for d in body["strategy_diff"]
    )

    assert MemoryBank(selective=True).selective is True
    assert MemoryBank().selective is False
    job = TrainingJob(
        status="completed",
        profile="smoke",
        seed=42,
        total_timesteps=256,
        current_timesteps=256,
        model_config_snapshot={"learning_rate": 0.0003, "imitate_rank": True},
        validation_metrics={"ppo": {"f1": 0.2}, "baseline_rules": {"f1": 0.1}},
        created_by="analyst1",
    )
    facts = research.training(job)
    assert facts["config"]["imitate_rank"] is True
