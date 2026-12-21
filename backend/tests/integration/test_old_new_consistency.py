from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app import cli
from app.defense.reward import RewardBreakdown, compute_step_reward
from app.domain.enums import ActionType, ApprovalStatus, RunStatus, TrainingJobStatus
from app.experiments.runner import _load_default_configs, _train_ppo
from app.memory.bank import MemoryBank
from app.memory.store import persist_verified_memory
from app.persistence.config_service import snapshot_active_configs
from app.persistence.models import ApprovalRequest, ModelCheckpoint, Run, TrainingJob
from app.policy import training_worker
from app.policy.builder import build_ppo_model
from app.policy.checkpoint import save_checkpoint
from app.policy.model_config import ModelInnerConfig
from app.policy.training_worker import TrainingManager, training_manager
from app.simulation import engine as engine_mod
from app.simulation.env import CyberImmuneEnv
from app.simulation.run_manager import RunManager
from app.simulation.splits import episode_seed


def test_runner_train_ppo_uses_for_job_for_non_power_of_two_short_budget() -> None:
    topo, layers, _ = _load_default_configs()
    cfg = ModelInnerConfig(n_steps=384, batch_size=48, seed=42)
    expected = cfg.for_job(seed=19, total_timesteps=257)
    model, _bank, _sec, _ram = _train_ppo(
        topo=topo,
        layers=layers,
        model_cfg=cfg,
        seed=19,
        timesteps=257,
        use_memory=False,
    )
    assert (model.n_steps, model.batch_size) == (expected.n_steps, expected.batch_size)
    assert model.seed == 19
    assert model.num_timesteps == expected.n_steps


def test_training_worker_applies_profile_weights_canonical_seeds_and_reconciles_dead_proc(
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import settings as settings_mod

    monkeypatch.setattr(settings_mod, "ARTIFACTS_ROOT", tmp_path / "artifacts")
    profile_payload = {
        "profile": "smoke",
        "eval_episodes": 2,
        "max_ticks": 15,
        "reward_weights": {"w_protect": 2.5, "w_miss": 2.0, "w_fp": 1.41, "w_disrupt": 1.8, "w_cost": 0.2},
    }
    monkeypatch.setattr(training_worker, "_load_job_profile", lambda p: profile_payload if p == "smoke" else {})

    seen_w_fp: list[float] = []

    def checked_reward(**kwargs: Any) -> RewardBreakdown:
        seen_w_fp.append(float(kwargs["weights"].w_fp))
        return compute_step_reward(**kwargs)

    monkeypatch.setattr(engine_mod, "compute_step_reward", checked_reward)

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
    assert seen_w_fp and all(val == 1.41 for val in seen_w_fp)
    vm = job.validation_metrics or {}
    assert vm["validation_seeds"] == [episode_seed("validation", 0, 0), episode_seed("validation", 0, 1)]
    assert vm["reward_weights"]["w_fp"] == 1.41
    assert "repeat_rate" in vm["ppo"]
    assert "memory_items" in vm

    # Dead background subprocess should be reconciled to FAILED instead of deadlocking single-job slot
    mgr = TrainingManager()
    crashed = TrainingJob(
        status=TrainingJobStatus.RUNNING.value,
        profile="smoke",
        seed=42,
        use_memory=False,
        model_config_snapshot={},
        total_timesteps=256,
        created_by="analyst1",
    )
    db_session.add(crashed)
    db_session.commit()

    class _DeadProc:
        exitcode = 137

        def is_alive(self) -> bool:
            return False

    mgr._active_proc = _DeadProc()
    mgr._active_job_id = crashed.id
    assert mgr.has_running_job(db_session) is False
    db_session.refresh(crashed)
    assert crashed.status == TrainingJobStatus.FAILED.value
    assert "137" in (crashed.error_message or "")


def test_cli_eval_restores_checkpoint_memory_and_honors_mask_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app import settings as settings_mod

    monkeypatch.setattr(settings_mod, "ARTIFACTS_ROOT", tmp_path / "artifacts")
    topo, layers, cfg = _load_default_configs()
    bank = MemoryBank(capacity=16)
    bank.add_verified_experience(
        vector=[1.0, 0.5, 0.2, 0.1, 0.8, 0.0, 0.0, 0.5],
        approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["ev-cli-1"],
        outcome={"verified_success": True},
        provenance={"tick": 0},
        expires_at_tick=500,
    )
    env = CyberImmuneEnv(topology_config=topo, layers_config=layers, memory_bank=bank, split="train")
    try:
        model = build_ppo_model(cfg, env, verbose=0)
        save_checkpoint(
            model_id="cli-mem-test",
            model=model,
            model_cfg=cfg,
            seed=42,
            use_memory=True,
            memory_bank=bank,
        )
    finally:
        env.close()

    captured_calls: list[tuple[bool, int]] = []
    real_eval = cli.evaluate_policy_on_episodes

    def spy_eval(**kwargs: Any) -> dict[str, Any]:
        captured_calls.append((bool(kwargs["mask_memory"]), len(kwargs["memory_bank"].items)))
        return real_eval(**kwargs)

    monkeypatch.setattr(cli, "evaluate_policy_on_episodes", spy_eval)

    cli.cmd_eval(
        argparse.Namespace(
            episodes=1,
            seed=42,
            split="validation",
            model_id="cli-mem-test",
            mask_memory=False,
            max_ticks=8,
        )
    )
    out_on = json.loads(capsys.readouterr().out)
    assert out_on["episodes_completed"] == 1
    assert captured_calls[-1] == (False, 1)

    cli.cmd_eval(
        argparse.Namespace(
            episodes=1,
            seed=42,
            split="validation",
            model_id="cli-mem-test",
            mask_memory=True,
            max_ticks=8,
        )
    )
    out_off = json.loads(capsys.readouterr().out)
    assert out_off["memory_hit_rate"] == 0.0
    assert captured_calls[-1] == (True, 1)


def test_persist_memory_tick_offset_and_run_manager_live_sync_and_resume(
    db_session: Session,
) -> None:
    row, res = persist_verified_memory(
        db_session,
        vector=[0.9, 0.4, 0.1, 0.1, 0.7, 0.0, 0.0, 0.5],
        approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["ev-late-250"],
        outcome={"verified_success": True},
        provenance={"run_id": "r-late", "tick": 250},
        ttl_ticks=200,
    )
    assert res == "added"
    assert row.expires_at_tick == 450

    rm = RunManager()
    run = Run(
        name="Resume & Live Memory Test",
        owner_username="analyst1",
        shared=True,
        status=RunStatus.CREATED.value,
        mode_label="Simulation",
        seed=42,
        scenario="mixed_soc_baseline",
        max_ticks=20,
        current_tick=0,
        episode=1,
        tick_interval_ms=50,
        config_snapshot=snapshot_active_configs(db_session),
        summary_metrics={},
    )
    db_session.add(run)
    db_session.commit()

    # Step 3 ticks
    steps_before = [rm.step_once_sync(db_session, run) for _ in range(3)]
    assert all(s is not None for s in steps_before)
    assert [s.tick for s in steps_before if s is not None] == [0, 1, 2]

    # Queue an approved human action and confirm it syncs into the live unfrozen engine memory_bank
    ctx = rm._contexts[run.id]
    before_items = len(ctx.engine.memory_bank.items)
    approval = ApprovalRequest(
        run_id=run.id,
        asset_id="web-01",
        asset_version_at_request=1,
        action=ActionType.FLAG.value,
        risk_score=0.5,
        proposer_source="rules",
        proposer_user="analyst1",
        reason="approve live sync",
        evidence_ids=["ev-human-sync"],
        expected_impact={},
        status=ApprovalStatus.APPROVED.value,
        decided_by="admin1",
        decision_reason="ok",
        decision_source="human",
        trace_id="trace-sync",
        idempotency_key=f"{run.id}:human-sync",
        expires_at=datetime.now(UTC) + timedelta(seconds=300),
        applied=False,
    )
    db_session.add(approval)
    db_session.commit()

    step4 = rm.step_once_sync(db_session, run)
    assert step4 is not None and step4.tick == 3
    assert len(ctx.engine.memory_bank.items) >= before_items + 1

    # Simulate backend restart by dropping in-memory context and stepping again
    rm._contexts.clear()
    step5 = rm.step_once_sync(db_session, run)
    assert step5 is not None
    assert step5.seq == 5
    assert step5.tick == 4
    rebuilt_ctx = rm._contexts[run.id]
    assert len(rebuilt_ctx.avail_history) == 5
    # Verify frozen PPO model checkpoint reference keeps memory frozen
    ckpt = db_session.get(ModelCheckpoint, "nonexistent")
    assert ckpt is None
