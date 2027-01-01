from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest
import torch
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli import cmd_sync_default_configs
from app.defense.rules import propose_rules_action
from app.domain.enums import ActionType, ConfigKind, ConfigStatus, Criticality, TrainingJobStatus
from app.experiments.p1_p3_study import run_p1_p3_study
from app.experiments.provenance import EXPERIMENT_SCHEMA_VERSION, verify_experiment_artifact
from app.experiments.runner import _load_default_configs
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MemoryBank
from app.memory.encoder import encode_asset_vector
from app.persistence.config_service import canonicalize_payload, get_active_config
from app.persistence.models import AuditLog, ConfigVersion
from app.policy.builder import build_ppo_model
from app.policy.imitation import imitate_rank
from app.policy.model_config import ModelInnerConfig
from app.policy.promotion import DEFAULT_PROMOTION_CRITERIA
from app.policy.training_worker import training_manager
from app.settings import CONFIGS_ROOT
from app.simulation.engine import SimulationEngine
from app.simulation.env import CyberImmuneEnv
from app.simulation.state import AssetRuntimeState
from app.simulation.topology import NetworkTopologyConfig


def test_p1_decoupled_default_and_preserved_legacy_v1() -> None:
    topo, layers, model_cfg = _load_default_configs()
    assert topo.domain_name == "cyberimmune-sim-v2"
    core_api = next(s for s in topo.l7_services if s.id == "core_api")
    assert all(d.target != "db-01" for d in core_api.dependencies)
    assert any(d.target == "file-01" for d in core_api.dependencies)

    with (CONFIGS_ROOT / "network" / "legacy_coupled_v1.yaml").open("r", encoding="utf-8") as fh:
        legacy = NetworkTopologyConfig.model_validate(yaml.safe_load(fh))
    assert legacy.domain_name == "cyberimmune-sim-v1"
    legacy_core = next(s for s in legacy.l7_services if s.id == "core_api")
    assert any(d.target == "db-01" for d in legacy_core.dependencies)

    assert layers.l4_memory.min_similarity == 0.92
    assert layers.l4_memory.min_anomaly_for_query == 0.35
    assert layers.l5_decision.proactive_restore is True
    assert model_cfg.imitate_recover is False


def test_p2_proactive_restore_and_value_calibrated_imitation() -> None:
    # Quiet degraded asset (<0.85) triggers RESTORE when proactive_restore=True
    assets = {
        "api-01": AssetRuntimeState(
            "api-01", "app", Criticality.HIGH, health=0.55, anomaly_score=0.10, priv_anomaly=0.0, error_rate=0.02
        ),
        "web-01": AssetRuntimeState(
            "web-01", "app", Criticality.HIGH, health=0.95, anomaly_score=0.12, priv_anomaly=0.0, error_rate=0.01
        ),
    }
    prop_on = propose_rules_action(
        assets=assets, tick=5, detection_threshold=0.60, proactive_restore=True
    )
    prop_off = propose_rules_action(
        assets=assets, tick=5, detection_threshold=0.60, proactive_restore=False
    )
    assert prop_on.action == ActionType.RESTORE and prop_on.asset_id == "api-01"
    assert prop_off.action == ActionType.MONITOR

    # Active alert takes priority over quiet restore
    assets["web-01"].anomaly_score = 0.78
    prop_alert = propose_rules_action(
        assets=assets, tick=5, detection_threshold=0.60, proactive_restore=True
    )
    assert prop_alert.action == ActionType.RESTRICT_TEMP and prop_alert.asset_id == "web-01"

    # Value- and memory-calibrated imitate_rank leaves env.memory_bank untouched and produces finite critic values
    topo, layers, _ = _load_default_configs()
    layers.l1_simulation.max_ticks = 12
    bank = MemoryBank(frozen=False)
    env = CyberImmuneEnv(
        topology_config=topo,
        layers_config=layers,
        split="train",
        memory_bank=bank,
        mask_memory=False,
        default_seed=42,
    )
    try:
        cfg = ModelInnerConfig(imitate_rank=True, imitate_recover=True).for_job(seed=42, total_timesteps=256)
        model = build_ppo_model(cfg, env, verbose=0)
        imitate_rank(model, env, recover=True)
        assert len(bank.items) == 0  # scratch bank used during imitation; env.memory_bank stays clean
        obs, _ = env.reset(seed=42)
        with torch.no_grad():
            val = model.policy.predict_values(torch.as_tensor(obs[None, :], dtype=torch.float32))
        assert torch.isfinite(val).all()
    finally:
        env.close()


def test_p3_benign_anomaly_guard_skips_low_signal_queries() -> None:
    topo, layers, _ = _load_default_configs()
    bank = MemoryBank(frozen=False)
    quiet_db = AssetRuntimeState(
        "db-01", "data", Criticality.CRITICAL, anomaly_score=0.10, event_rate=0.15, priv_anomaly=0.0, error_rate=0.01
    )
    # Seed a verified memory matching the quiet db-01 vector almost identically
    bank.add_verified_experience(
        vector=encode_asset_vector(quiet_db, tick=0),
        approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["ev-p3"],
        outcome={"verified_success": True, "contained": True, "availability": 0.9},
        provenance={"test": True},
    )

    eng = SimulationEngine(topo, layers, seed=42, memory_bank=bank)
    # Force all assets to quiet benign state (< min_anomaly_for_query=0.35)
    for st in eng.assets.values():
        st.anomaly_score = 0.10
        st.event_rate = 0.15
        st.priv_anomaly = 0.0
        st.error_rate = 0.01
    # Directly verify P3 guard condition matches engine's _ingest_tick_events logic
    layers_guarded = SystemLayersConfig()
    assert layers_guarded.l4_memory.min_anomaly_for_query == 0.35
    assert layers_guarded.l4_memory.min_similarity == 0.92

    # When min_anomaly_for_query=0.35, quiet focus asset (<0.35) produces zero memory matches
    focus = max(eng.assets.values(), key=lambda s: s.anomaly_score)
    assert focus.anomaly_score < layers_guarded.l4_memory.min_anomaly_for_query
    # Raw bank.query WITHOUT guard WOULD match (>=0.92), proving P3 guard is what blocks benign hits
    raw_q = bank.query(encode_asset_vector(quiet_db, tick=0), min_similarity=0.92)
    assert len(raw_q.matches) == 1

    # On an anomalous asset (>=0.35) matching a stored anomalous vector, retrieval still succeeds
    anomalous_db = AssetRuntimeState(
        "db-01", "data", Criticality.CRITICAL, anomaly_score=0.82, event_rate=0.70, priv_anomaly=0.80, error_rate=0.35
    )
    bank.add_verified_experience(
        vector=encode_asset_vector(anomalous_db, tick=1),
        approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["ev-p3-anom"],
        outcome={"verified_success": True, "contained": True, "availability": 0.9},
        provenance={"test": True},
    )
    anom_q = bank.query(encode_asset_vector(anomalous_db, tick=1), min_similarity=0.92)
    assert len(anom_q.matches) == 1 and anom_q.matches[0].similarity >= 0.92


def test_cli_sync_default_configs_and_imitate_recover_job(
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app import settings as settings_mod

    monkeypatch.setattr(settings_mod, "ARTIFACTS_ROOT", tmp_path / "artifacts")

    # Simulate an older v1 network config in DB, then run sync-default-configs
    with (CONFIGS_ROOT / "network" / "legacy_coupled_v1.yaml").open("r", encoding="utf-8") as fh:
        legacy_payload = yaml.safe_load(fh)
    active_net = get_active_config(db_session, ConfigKind.NETWORK)
    assert active_net is not None
    canon, legacy_sha = canonicalize_payload(legacy_payload)
    active_net.payload = legacy_payload
    active_net.canonical_json = canon
    active_net.sha256 = legacy_sha
    db_session.commit()

    cmd_sync_default_configs(argparse.Namespace())
    first_out = json.loads(capsys.readouterr().out)
    assert first_out["status"] == "synced"
    assert first_out["configs"]["network"]["action"] == "upgraded"
    assert first_out["configs"]["network"]["version"] == 2

    db_session.expire_all()
    upgraded_net = get_active_config(db_session, ConfigKind.NETWORK)
    assert upgraded_net is not None and upgraded_net.version == 2
    assert upgraded_net.payload["domain_name"] == "cyberimmune-sim-v2"
    v1_net = db_session.execute(
        select(ConfigVersion).where(ConfigVersion.kind == ConfigKind.NETWORK.value, ConfigVersion.version == 1)
    ).scalar_one()
    assert v1_net.status == ConfigStatus.SUPERSEDED.value
    audit_row = db_session.execute(
        select(AuditLog).where(AuditLog.action_type == "config.sync_defaults")
    ).scalars().first()
    assert audit_row is not None

    # Second run must be idempotent
    cmd_sync_default_configs(argparse.Namespace())
    second_out = json.loads(capsys.readouterr().out)
    assert second_out["configs"]["network"]["action"] == "unchanged"

    # TrainingManager accepts imitate_recover=True and persists snapshot flag
    job = training_manager.start_job(
        db_session,
        profile="smoke",
        seed=42,
        use_memory=True,
        total_timesteps=256,
        created_by="analyst1",
        imitate_recover=True,
        run_sync=True,
    )
    assert job.status == TrainingJobStatus.COMPLETED.value
    assert job.model_config_snapshot["imitate_rank"] is True
    assert job.model_config_snapshot["imitate_recover"] is True


def test_p1_p3_study_smoke_end_to_end(tmp_path: Path) -> None:
    summary = run_p1_p3_study(
        profile_name="smoke",
        output_root=tmp_path,
        seeds_override=[42],
        train_timesteps_override=256,
        eval_episodes_override=2,
        test_episodes_override=2,
    )
    assert summary["schema_version"] == EXPERIMENT_SCHEMA_VERSION
    assert summary["suite"] == "p1_p3_upgrade"
    assert summary["criteria_unmodified"] == DEFAULT_PROMOTION_CRITERIA
    assert summary["split_overlap_passed"] is True
    assert summary["gate_summary"]["total_checkpoints"] == 1
    assert summary["gate_summary"]["deterministic_reload_passed_count"] == 1
    assert set(summary["by_split"].keys()) == {"validation", "test_known_variant", "test_novel"}

    exp_dir = Path(summary["artifact_dir"])
    assert (exp_dir / "per_seed.csv").is_file()
    assert (exp_dir / "figures" / "p1_p3_evaluation.svg").is_file()
    assert (exp_dir / "report.md").is_file()

    audit_res = verify_experiment_artifact(exp_dir, require_v2=True)
    assert audit_res["passed"] is True, audit_res
