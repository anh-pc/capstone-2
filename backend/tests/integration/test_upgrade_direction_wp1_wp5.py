from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.cli import cmd_backup, cmd_doctor, cmd_restore, cmd_seed_demo
from app.experiments.pareto_audit import run_pareto_audit
from app.experiments.provenance import EXPERIMENT_SCHEMA_VERSION, verify_experiment_artifact
from app.experiments.runner import run_abc_suite
from app.persistence.db import get_session_factory
from app.persistence.models import ExperimentRun, ModelCheckpoint, Run, StepRecord, User
from app.policy.promotion import DEFAULT_PROMOTION_CRITERIA
from tests.conftest import auth_headers


def test_provenance_v2_verification_and_tamper_detection(tmp_path: Path) -> None:
    summary = run_abc_suite(
        profile_name="smoke",
        output_root=tmp_path,
        seeds_override=[42],
        train_timesteps_override=256,
        eval_episodes_override=2,
    )
    assert summary["schema_version"] == EXPERIMENT_SCHEMA_VERSION
    assert summary["provenance"]["schema_version"] == EXPERIMENT_SCHEMA_VERSION
    exp_dir = Path(summary["artifact_dir"])

    ok = verify_experiment_artifact(exp_dir, require_v2=True)
    assert ok["passed"] is True, ok

    # Tamper manifest.json -> SHA-256 mismatch must be detected
    manifest_path = exp_dir / "manifest.json"
    orig_manifest = manifest_path.read_text(encoding="utf-8")
    manifest_data = json.loads(orig_manifest)
    manifest_data["tampered"] = True
    manifest_path.write_text(json.dumps(manifest_data), encoding="utf-8")
    tampered_res = verify_experiment_artifact(exp_dir, require_v2=True)
    assert tampered_res["passed"] is False
    assert any("manifest.json SHA-256" in err for err in tampered_res["errors"])

    # Restore manifest, break overlap_check -> overlap failure must be detected
    manifest_path.write_text(orig_manifest, encoding="utf-8")
    summary_path = exp_dir / "summary.json"
    summary_data = json.loads(summary_path.read_text(encoding="utf-8"))
    summary_data["split_overlap_passed"] = False
    summary_path.write_text(json.dumps(summary_data), encoding="utf-8")
    overlap_res = verify_experiment_artifact(exp_dir, require_v2=True)
    assert overlap_res["passed"] is False
    assert any("overlap" in err.lower() for err in overlap_res["errors"])


def test_ready_models_trace_and_report_upgrade_fields(
    client: TestClient,
    seeded_users: dict[str, User],
) -> None:
    # 1. /ready includes storage, gate_state, and data_warnings while keeping mode_label=="Simulation"
    r_ready = client.get("/ready")
    assert r_ready.status_code == 200
    body = r_ready.json()
    assert body["mode_label"] == "Simulation"
    assert body["storage"]["checkpoints_dir_ok"] is True
    assert body["storage"]["experiments_dir_ok"] is True
    assert body["gate_state"]["criteria"] == DEFAULT_PROMOTION_CRITERIA
    assert body["gate_state"]["active_model_id"] is None
    assert isinstance(body["data_warnings"], list)

    # 2. /api/v1/models exposes unmodified promotion_criteria
    analyst_h = auth_headers(seeded_users["analyst1"])
    r_models = client.get("/api/v1/models", headers=analyst_h)
    assert r_models.status_code == 200
    assert r_models.json()["promotion_criteria"] == DEFAULT_PROMOTION_CRITERIA

    # 3. Create run, execute 2 ticks, inspect /events/{step_id}/trace provenance + service_delta
    r_create = client.post(
        "/api/v1/runs",
        headers=analyst_h,
        json={"name": "Trace Upgrade Check", "seed": 42, "max_ticks": 10, "shared": True},
    )
    assert r_create.status_code == 201
    run_id = r_create.json()["id"]

    s1 = client.post(f"/api/v1/runs/{run_id}/step", headers=analyst_h)
    s2 = client.post(f"/api/v1/runs/{run_id}/step", headers=analyst_h)
    assert s1.status_code == 200 and s2.status_code == 200
    step2_id = s2.json()["id"]

    r_trace = client.get(f"/api/v1/events/{step2_id}/trace", headers=analyst_h)
    assert r_trace.status_code == 200
    t = r_trace.json()
    assert t["mode_label"] == "Simulation / Mô phỏng"
    assert t["provenance"]["blue_strategy"] == "active"
    assert t["provenance"]["l5_mode"] in {"rules", "ppo"}
    assert "system_layers" in t["provenance"]["config_snapshot_hashes"]
    assert isinstance(t["service_delta"]["current_availability"], (int, float))
    assert isinstance(t["service_delta"]["previous_availability"], (int, float))
    assert isinstance(t["service_delta"]["availability_delta"], (int, float))
    assert isinstance(t["service_delta"]["non_up_services"], list)

    # 4. /exports/report.md includes AC20 criteria section
    r_md = client.get("/api/v1/exports/report.md", headers=analyst_h)
    assert r_md.status_code == 200
    assert "min_f1 >= 0.15" in r_md.text
    assert "min_availability >= 0.65" in r_md.text
    assert "max_f1_drop_vs_baseline <= 0.35" in r_md.text


def test_cli_doctor_backup_restore_and_seed_demo(
    temp_db_url: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _ = temp_db_url

    # doctor passes cleanly
    cmd_doctor(argparse.Namespace())
    doc_out = json.loads(capsys.readouterr().out)
    assert doc_out["healthy"] is True
    assert doc_out["promotion_criteria"] == DEFAULT_PROMOTION_CRITERIA
    assert doc_out["checks"]["database"] == "ok"

    # seed-demo populates deterministic run, evaluated PPO candidate, and smoke ABC experiment
    cmd_seed_demo(argparse.Namespace())
    seed_out = json.loads(capsys.readouterr().out)
    assert seed_out["status"] == "demo_seeded"
    assert seed_out["demo_run_id"]
    assert seed_out["demo_model_id"]
    assert seed_out["demo_abc_exp_id"]

    with get_session_factory()() as db:
        runs_before = db.execute(select(func.count()).select_from(Run)).scalar_one()
        steps_before = db.execute(select(func.count()).select_from(StepRecord)).scalar_one()
        models_before = db.execute(select(func.count()).select_from(ModelCheckpoint)).scalar_one()
        exps_before = db.execute(select(func.count()).select_from(ExperimentRun)).scalar_one()
        assert runs_before >= 1
        assert steps_before >= 10
        assert models_before >= 1
        assert exps_before >= 1

    # backup creates manifest + db copy
    bak_dir = tmp_path / "bak"
    cmd_backup(argparse.Namespace(output=str(bak_dir)))
    bak_out = json.loads(capsys.readouterr().out)
    assert bak_out["status"] == "backed_up"
    assert (bak_dir / "backup_manifest.json").is_file()
    assert (bak_dir / "cyberimmune.db").is_file()

    # Mutate DB, then restore from backup -> row count recovers
    with get_session_factory()() as db:
        db.add(
            Run(
                name="Ephemeral Post-Backup Run",
                owner_username="tester",
                shared=True,
                status="created",
                mode_label="Simulation",
                seed=99,
                scenario="mixed_soc_baseline",
                max_ticks=10,
                current_tick=0,
                episode=1,
                config_snapshot={},
                summary_metrics={},
            )
        )
        db.commit()
        assert db.execute(select(func.count()).select_from(Run)).scalar_one() == runs_before + 1

    cmd_restore(argparse.Namespace(input=str(bak_dir)))
    rest_out = json.loads(capsys.readouterr().out)
    assert rest_out["status"] == "restored"

    with get_session_factory()() as db:
        assert db.execute(select(func.count()).select_from(Run)).scalar_one() == runs_before

    # Tampered backup SHA-256 must be rejected with SystemExit(1)
    manifest_p = bak_dir / "backup_manifest.json"
    m = json.loads(manifest_p.read_text(encoding="utf-8"))
    m["db_sha256"] = "0" * 64
    manifest_p.write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        cmd_restore(argparse.Namespace(input=str(bak_dir)))
    assert excinfo.value.code == 1


def test_pareto_audit_smoke_end_to_end(tmp_path: Path) -> None:
    summary = run_pareto_audit(
        profile_name="smoke",
        output_root=tmp_path,
        seeds_override=[42],
        train_timesteps_override=256,
        eval_episodes_override=2,
    )
    assert summary["schema_version"] == EXPERIMENT_SCHEMA_VERSION
    assert summary["split_overlap_passed"] is True
    assert summary["criteria_unmodified"] == DEFAULT_PROMOTION_CRITERIA

    expected_cfs = {
        "cf_passive_monitor",
        "cf_rules_default",
        "cf_rank_default",
        "cf_rank_recover",
        "cf_short_restriction",
        "cf_decoupled_core_api",
    }
    assert {row["id"] for row in summary["counterfactual_ceiling"]} == expected_cfs
    assert {row["candidate"] for row in summary["pareto_summary"]} == {
        "rules_baseline",
        "ppo_cold_no_mem",
        "ppo_cold_with_mem",
        "ppo_warm_rank",
        "ppo_warm_recover_H1",
    }
    assert summary["hypothesis_H1_verdict"]["outcome"] in {
        "passed_gate",
        "improved_availability_still_below_gate",
        "no_meaningful_availability_gain_reject_H1",
    }

    sens_rows = summary["memory_sensitivity"]
    assert len(sens_rows) == 8  # 4 similarity thresholds x 2 top_k values
    for row in sens_rows:
        assert 0.0 <= row["retrieved_rate"] <= 1.0
        assert 0.0 <= row["action_changed_rate"] <= 1.0
        assert 0.0 <= row["outcome_improved_rate"] <= 1.0
        assert 0.0 <= row["outcome_degraded_rate"] <= 1.0
    assert set(summary["memory_stratum_conclusions"].keys()) == {
        "repeated_anomaly",
        "known_variant",
        "benign_only",
        "novel",
    }

    exp_dir = Path(summary["artifact_dir"])
    manifest_data = json.loads((exp_dir / "manifest.json").read_text(encoding="utf-8"))
    assert "test_known_variant" not in manifest_data.get("splits", {})
    assert "test_novel" not in manifest_data.get("splits", {})
    assert (exp_dir / "pareto_table.csv").is_file()
    assert (exp_dir / "memory_sensitivity.csv").is_file()
    assert (exp_dir / "figures" / "pareto_validation.svg").is_file()
    assert (exp_dir / "figures" / "memory_threshold_curve.svg").is_file()
    assert (exp_dir / "report.md").is_file()

    audit_res = verify_experiment_artifact(exp_dir, require_v2=True)
    assert audit_res["passed"] is True, audit_res
