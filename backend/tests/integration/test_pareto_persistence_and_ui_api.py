from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.cli import cmd_import_artifact
from app.experiments.pareto_audit import run_pareto_audit
from app.persistence.models import User
from tests.conftest import auth_headers


def test_pareto_import_persistence_figures_and_validation(
    client: TestClient,
    seeded_users: dict[str, User],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Run smoke pareto_audit once
    summary = run_pareto_audit(
        profile_name="smoke",
        output_root=tmp_path,
        seeds_override=[42],
        train_timesteps_override=256,
        eval_episodes_override=2,
    )
    short_cf = next(
        row for row in summary["counterfactual_ceiling"] if row["id"] == "cf_short_restriction"
    )
    assert "isolation 6→2" in short_cf["description"]

    # Import verified v2 artifact into DB via CLI command
    cmd_import_artifact(argparse.Namespace(dir=summary["artifact_dir"], created_by="cli"))
    imp_out = json.loads(capsys.readouterr().out)
    assert imp_out["status"] == "imported"
    assert imp_out["suite"] == "pareto_audit"
    exp_id = imp_out["exp_id"]
    assert exp_id == summary["exp_id"]

    # Verify persisted record via GET /api/v1/experiments
    analyst_h = auth_headers(seeded_users["analyst1"])
    r_list = client.get("/api/v1/experiments", headers=analyst_h)
    assert r_list.status_code == 200
    items = r_list.json()
    matched = [item for item in items if item["id"] == exp_id]
    assert len(matched) == 1
    assert matched[0]["suite"] == "pareto_audit"
    assert matched[0]["episodes_completed"] == 2 * 1 * 5

    # Verify indexed SVG figures (0 = pareto_validation.svg, 1 = memory_threshold_curve.svg, 5 = 404)
    for idx in (0, 1):
        r_fig = client.get(f"/api/v1/experiments/{exp_id}/figure?index={idx}", headers=analyst_h)
        assert r_fig.status_code == 200
        assert r_fig.headers["content-type"].startswith("image/svg+xml")
        body_stripped = r_fig.text.lstrip()
        assert body_stripped.startswith("<svg") or body_stripped.startswith("<?xml")

    r_missing = client.get(f"/api/v1/experiments/{exp_id}/figure?index=5", headers=analyst_h)
    assert r_missing.status_code == 404

    # Tamper manifest.json -> import-artifact must reject with exit code 1
    manifest_path = Path(summary["artifact_dir"]) / "manifest.json"
    manifest_obj = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_obj["tampered"] = True
    manifest_path.write_text(json.dumps(manifest_obj), encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        cmd_import_artifact(argparse.Namespace(dir=summary["artifact_dir"], created_by="cli"))
    assert excinfo.value.code == 1
    capsys.readouterr()

    # Validator rejects cooldown_penalty on non-forgetting pareto suite
    r_bad = client.post(
        "/api/v1/experiments/run",
        headers=analyst_h,
        json={"suite": "pareto", "profile": "smoke", "cooldown_penalty": 0.5},
    )
    assert r_bad.status_code == 422
    assert r_bad.json()["code"] == "VALIDATION_ERROR"
