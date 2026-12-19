from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.api.routers.experiments_audit_exports import sanitize_csv_cell
from app.domain.enums import ModelStatus, TrainingJobStatus
from app.persistence.models import AuditLog, ModelCheckpoint, StepRecord, TrainingJob, User
from app.policy.promotion import promote_model_checkpoint, rollback_model_checkpoint
from app.policy.training_worker import training_manager
from tests.conftest import auth_headers


def test_csv_formula_injection_sanitization_unit_and_export(
    client: TestClient,
    seeded_users: dict[str, User],
    db_session: Session,
) -> None:
    """AC31: Formula-starting cells are prefixed with single quote both in helper and CSV export."""
    for raw in ("=CMD()", "+1", "-2", "@SUM(A1:A2)", "\t=1", "\r+2"):
        sanitized = sanitize_csv_cell(raw)
        assert sanitized.startswith("'"), f"Expected leading quote for {raw!r}, got {sanitized!r}"
    assert sanitize_csv_cell("normal text") == "normal text"

    analyst_h = auth_headers(seeded_users["analyst1"])
    run = client.post("/api/v1/runs", headers=analyst_h, json={"name": "CSV Formula Test", "seed": 42, "max_ticks": 8}).json()
    run_id = run["id"]

    # Insert a StepRecord whose summary starts with '='
    rec = StepRecord(
        run_id=run_id,
        episode=1,
        tick=0,
        seq=1,
        event_id="ev-formula-1",
        trace_id="trace-formula-1",
        severity="high",
        family="privilege_drift",
        asset_id="api-01",
        payload={
            "event": {"summary": "=HYPERLINK(\"http://evil.local\",\"click\")"},
            "blue_proposal": {"action": "FLAG"},
            "control_outcome": {"decision": "allow"},
            "service_impact": {"availability": 1.0},
        },
    )
    db_session.add(rec)
    db_session.commit()

    resp = client.get(f"/api/v1/exports/csv?run_id={run_id}", headers=analyst_h)
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert len(rows) == 2
    for cell in rows[1]:
        assert not cell.startswith("="), f"Bare formula cell leaked: {cell!r}"
    assert rows[1][-1].startswith("'=")


def test_model_promotion_validation_gate_rollback_and_audit(db_session: Session) -> None:
    """AC20: Rejected models cannot be promoted; validated->active archives previous; rollback reactivates; audited."""
    def _mk(mid: str, status: ModelStatus) -> ModelCheckpoint:
        row = ModelCheckpoint(
            id=mid,
            name=mid,
            status=status.value,
            algorithm="PPO",
            seed=42,
            use_memory=True,
            checksum="a" * 64,
            feature_schema_hash="b" * 64,
            obs_signature={"shape": [96]},
            action_signature={"n": 40},
            model_config_payload={},
            library_versions={},
            validation_metrics={
                "passed": status != ModelStatus.REJECTED_VALIDATION,
                "ppo": {"f1": 0.4, "mean_availability": 0.8},
                "baseline_rules": {"f1": 0.5, "mean_availability": 0.9},
            },
        )
        db_session.add(row)
        return row

    _mk("mdl-rejected", ModelStatus.REJECTED_VALIDATION)
    _mk("mdl-v1", ModelStatus.VALIDATED)
    _mk("mdl-v2", ModelStatus.VALIDATED)
    db_session.commit()

    # Rejected model must raise
    with pytest.raises(ValueError, match="suy giảm"):
        promote_model_checkpoint(
            db_session, model_id="mdl-rejected", actor="admin1", reason="try bad", trace_id="t-rej"
        )

    from app.policy.promotion import eligible_for_simulation

    assert not eligible_for_simulation(db_session.get(ModelCheckpoint, "mdl-v1"))
    # Promote v1 -> active
    p1 = promote_model_checkpoint(
        db_session, model_id="mdl-v1", actor="admin1", reason="promote v1", trace_id="t-p1"
    )
    assert p1.status == ModelStatus.ACTIVE.value
    assert eligible_for_simulation(p1)

    incomplete = _mk("mdl-incomplete", ModelStatus.VALIDATED)
    incomplete.validation_metrics = {"passed": True}
    db_session.commit()
    with pytest.raises(ValueError, match="validation"):
        promote_model_checkpoint(
            db_session, model_id=incomplete.id, actor="admin1", reason="missing", trace_id="missing"
        )
    assert p1.status == ModelStatus.ACTIVE.value

    # Promote v2 -> active, v1 becomes archived
    p2 = promote_model_checkpoint(
        db_session, model_id="mdl-v2", actor="admin1", reason="promote v2", trace_id="t-p2"
    )
    assert p2.status == ModelStatus.ACTIVE.value
    v1_after = db_session.get(ModelCheckpoint, "mdl-v1")
    assert v1_after is not None and v1_after.status == ModelStatus.ARCHIVED.value
    assert not eligible_for_simulation(v1_after)

    # Rollback to v1 reactivates v1 and archives v2
    rb = rollback_model_checkpoint(
        db_session, target_model_id="mdl-v1", actor="admin1", reason="revert to v1", trace_id="t-rb"
    )
    assert rb.id == "mdl-v1" and rb.status == ModelStatus.ACTIVE.value
    v2_after = db_session.get(ModelCheckpoint, "mdl-v2")
    assert v2_after is not None and v2_after.status == ModelStatus.ARCHIVED.value

    # Audit rows written for all 3 transitions
    audits = db_session.execute(
        select(AuditLog).where(AuditLog.action_type == "model.promote")
    ).scalars().all()
    assert len(audits) == 3


def test_training_job_sync_completion_and_single_job_lock(
    db_session: Session,
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC19: Smoke training job completes with timesteps/updates/checkpoint; concurrent second job raises RuntimeError."""
    # Point checkpoints to tmp_path so test stays self-contained
    from app import settings as settings_mod

    monkeypatch.setattr(settings_mod, "ARTIFACTS_ROOT", tmp_path / "artifacts")

    job = training_manager.start_job(
        db_session,
        profile="smoke",
        seed=42,
        use_memory=True,
        total_timesteps=256,
        created_by="analyst1",
        run_sync=True,
    )
    assert job.status == TrainingJobStatus.COMPLETED.value
    assert job.current_timesteps >= 256
    assert job.model_updates >= 1
    assert job.model_id is not None
    ckpt = db_session.get(ModelCheckpoint, job.model_id)
    assert ckpt is not None
    summary = ckpt.validation_metrics
    assert summary["learning_curve"][-1]["steps"] == job.current_timesteps
    assert summary["learning_curve"][-1]["loss"] is not None
    assert summary["passed"] == all(summary["checks"].values())

    # Insert a queued job to verify single-slot lock raises RuntimeError
    blocking = TrainingJob(
        status=TrainingJobStatus.QUEUED.value,
        profile="smoke",
        seed=42,
        use_memory=True,
        model_config_snapshot={},
        total_timesteps=256,
        created_by="analyst1",
    )
    db_session.add(blocking)
    db_session.commit()

    with pytest.raises(RuntimeError, match="1 job"):
        training_manager.start_job(
            db_session,
            profile="smoke",
            seed=43,
            use_memory=True,
            total_timesteps=256,
            created_by="analyst1",
            run_sync=True,
        )


def test_websocket_ticket_rejection_single_use_and_after_seq_backfill(
    client: TestClient,
    seeded_users: dict[str, User],
) -> None:
    """AC04 & AC28: WS rejects missing/bogus/reused ticket; after_seq returns only newer events."""
    analyst_h = auth_headers(seeded_users["analyst1"])
    run = client.post(
        "/api/v1/runs", headers=analyst_h, json={"name": "WS Test Run", "seed": 42, "max_ticks": 10}
    ).json()
    run_id = run["id"]

    # No ticket -> closed
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(f"/ws/runs/{run_id}") as ws,
    ):
        ws.receive_json()

    # Bogus ticket -> closed
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(f"/ws/runs/{run_id}?ticket=bogus-invalid-ticket") as ws,
    ):
        ws.receive_json()

    # Valid ticket works ONCE, reusing it fails
    ticket = client.post("/api/v1/auth/ws-ticket", headers=analyst_h).json()["ticket"]
    with client.websocket_connect(f"/ws/runs/{run_id}?ticket={ticket}") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "connected"

    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(f"/ws/runs/{run_id}?ticket={ticket}") as ws,
    ):
        ws.receive_json()

    # Step 6 times, then query after_seq=3 -> returns only seq 4, 5, 6
    for _ in range(6):
        r = client.post(f"/api/v1/runs/{run_id}/step", headers=analyst_h)
        assert r.status_code == 200

    backfill = client.get(f"/api/v1/runs/{run_id}/events?after_seq=3", headers=analyst_h)
    assert backfill.status_code == 200
    seqs = [item["seq"] for item in backfill.json()]
    assert seqs == [4, 5, 6]


@pytest.mark.parametrize("score,base,avail,passed", [
    (None, 0.1, 1, False), (0.9, None, 1, False), (0.0, 0.1, 1, False),
    (0.2, 0.8, 1, False), (0.9, 1, 0.64, False), (0.15, 0.5, 0.65, True),
])
def test_validation_thresholds(score, base, avail, passed) -> None:
    from app.policy.promotion import validation_gate

    result = validation_gate({"f1": score, "mean_availability": avail}, {"f1": base})
    assert result["passed"] is passed
    if score is None or base is None:
        assert result["f1_delta_vs_baseline"] is None


def test_policy_evidence_matches_deterministic_ppo() -> None:
    from app.experiments.runner import _load_default_configs
    from app.policy.builder import build_ppo_model
    from app.simulation.env import CyberImmuneEnv
    from app.simulation.run_manager import explain_policy

    topo, layers, cfg = _load_default_configs()
    env = CyberImmuneEnv(topology_config=topo, layers_config=layers)
    model = build_ppo_model(cfg, env, verbose=0)
    obs, _ = env.reset(seed=42)
    for _ in range(4):
        info = explain_policy(model, env.engine, obs)
        expected = int(model.predict(obs, deterministic=True)[0])
        assert info["top"][0]["index"] == expected
        assert info["entropy_nats"] >= 0
        probs = [x["probability"] for x in info["top"]]
        assert len(probs) == 3 and probs == sorted(probs, reverse=True) and sum(probs) <= 1.000001
        obs, _, done, truncated, _ = env.step(expected)
        if done or truncated:
            break
    env.close()
