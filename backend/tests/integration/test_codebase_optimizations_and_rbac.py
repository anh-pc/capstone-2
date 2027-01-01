from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domain.enums import ActionType, MemoryStatus
from app.experiments.gate_diagnostic import run_gate_diagnostic
from app.experiments.runner import _load_default_configs
from app.memory.bank import MemoryBank
from app.persistence.audit import record_audit
from app.persistence.models import ExperimentRun, User
from app.settings import PROJECT_ROOT
from app.simulation.topology import TopologyGraph
from tests.conftest import auth_headers


def test_exports_enforce_private_run_rbac(
    client: TestClient,
    seeded_users: dict[str, User],
) -> None:
    """AC04/AC31: Private runs must not leak via JSON, CSV, or Markdown exports."""
    a1_hdr = auth_headers(seeded_users["analyst1"])
    a2_hdr = auth_headers(seeded_users["analyst2"])
    v1_hdr = auth_headers(seeded_users["viewer1"])
    adm_hdr = auth_headers(seeded_users["admin1"])

    priv = client.post(
        "/api/v1/runs",
        json={"name": "SecretPrivateRun_Alpha", "seed": 42, "max_ticks": 10, "shared": False},
        headers=a1_hdr,
    )
    assert priv.status_code == 201
    priv_id = priv.json()["id"]
    step = client.post(f"/api/v1/runs/{priv_id}/step", headers=a1_hdr)
    assert step.status_code == 200

    pub = client.post(
        "/api/v1/runs",
        json={"name": "PublicSharedRun_Beta", "seed": 43, "max_ticks": 10, "shared": True},
        headers=a1_hdr,
    )
    assert pub.status_code == 201
    pub_id = pub.json()["id"]
    assert client.post(f"/api/v1/runs/{pub_id}/step", headers=a1_hdr).status_code == 200

    # Other analyst & viewer get 404 when targeting private run_id directly
    for hdr in (a2_hdr, v1_hdr):
        assert client.get(f"/api/v1/exports/json?run_id={priv_id}", headers=hdr).status_code == 404
        assert client.get(f"/api/v1/exports/csv?run_id={priv_id}", headers=hdr).status_code == 404

        j_all = client.get("/api/v1/exports/json", headers=hdr)
        assert j_all.status_code == 200
        run_ids = {r["id"] for r in j_all.json()["runs"]}
        event_run_ids = {e["run_id"] for e in j_all.json()["events"]}
        assert priv_id not in run_ids
        assert priv_id not in event_run_ids
        assert pub_id in run_ids

        csv_all = client.get("/api/v1/exports/csv", headers=hdr)
        assert csv_all.status_code == 200
        assert priv_id not in csv_all.text
        assert pub_id in csv_all.text

        md_all = client.get("/api/v1/exports/report.md", headers=hdr)
        assert md_all.status_code == 200
        assert "SecretPrivateRun_Alpha" not in md_all.text
        assert "PublicSharedRun_Beta" in md_all.text

    # Owner and Admin CAN export the private run
    for hdr in (a1_hdr, adm_hdr):
        j_priv = client.get(f"/api/v1/exports/json?run_id={priv_id}", headers=hdr)
        assert j_priv.status_code == 200
        assert j_priv.json()["runs"][0]["id"] == priv_id
        csv_priv = client.get(f"/api/v1/exports/csv?run_id={priv_id}", headers=hdr)
        assert csv_priv.status_code == 200
        assert priv_id in csv_priv.text
        md_all = client.get("/api/v1/exports/report.md", headers=hdr)
        assert md_all.status_code == 200
        assert "SecretPrivateRun_Alpha" in md_all.text


def test_search_escapes_sql_like_wildcards_and_figure_blocks_traversal(
    client: TestClient,
    db_session: Session,
    seeded_users: dict[str, User],
) -> None:
    adm_hdr = auth_headers(seeded_users["admin1"])

    r_literal = client.post(
        "/api/v1/runs",
        json={"name": "Load_100%_Literal", "seed": 11, "max_ticks": 10, "shared": True},
        headers=adm_hdr,
    )
    r_other = client.post(
        "/api/v1/runs",
        json={"name": "LoadX100YOther", "seed": 12, "max_ticks": 10, "shared": True},
        headers=adm_hdr,
    )
    assert r_literal.status_code == 201 and r_other.status_code == 201

    res_pct = client.get("/api/v1/runs", params={"search": "100%"}, headers=adm_hdr)
    assert res_pct.status_code == 200
    names_pct = [r["name"] for r in res_pct.json()["items"]]
    assert names_pct == ["Load_100%_Literal"]

    res_us = client.get("/api/v1/runs", params={"search": "Load_100"}, headers=adm_hdr)
    assert res_us.status_code == 200
    names_us = [r["name"] for r in res_us.json()["items"]]
    assert names_us == ["Load_100%_Literal"]

    record_audit(
        db_session,
        actor="admin1",
        action_type="test.wildcard",
        resource_type="test",
        resource_id="t1",
        decision_source="human",
        reason="Threshold_50%_exact",
        before_state=None,
        after_state=None,
        trace_id="trace-wc-1",
    )
    record_audit(
        db_session,
        actor="admin1",
        action_type="test.wildcard",
        resource_type="test",
        resource_id="t2",
        decision_source="human",
        reason="ThresholdX50Yother",
        before_state=None,
        after_state=None,
        trace_id="trace-wc-2",
    )
    db_session.commit()
    aud = client.get("/api/v1/audit", params={"search": "50%"}, headers=adm_hdr)
    assert aud.status_code == 200
    assert [a["reason"] for a in aud.json()["items"]] == ["Threshold_50%_exact"]

    # Path traversal / non-SVG figure must be rejected
    evil_exp = ExperimentRun(
        id="exp-evil-traversal",
        suite="abc",
        profile="smoke",
        status="completed",
        seeds=[42],
        episodes_completed=1,
        config_hashes={},
        summary={"figures": [str((PROJECT_ROOT / "README.md").resolve())]},
        artifact_dir=str((PROJECT_ROOT / "artifacts" / "experiments").resolve()),
        created_by="admin1",
    )
    db_session.add(evil_exp)
    db_session.commit()
    fig_resp = client.get("/api/v1/experiments/exp-evil-traversal/figure", headers=adm_hdr)
    assert fig_resp.status_code == 404


def test_gate_diagnostic_populates_key_assets_single_pass(tmp_path: Path) -> None:
    summary = run_gate_diagnostic(
        profile_name="smoke",
        output_root=tmp_path,
        seeds_override=[42],
        train_timesteps_override=256,
        eval_episodes_override=2,
        warm_only=True,
    )
    for key_block in (
        summary["baselines"]["baseline_rules"]["l7_availability_causes"]["key_assets"],
        summary["baselines"]["signal_rank"]["l7_availability_causes"]["key_assets"],
        summary["checkpoints"][0]["l7_availability_causes"]["key_assets"],
    ):
        assert set(key_block.keys()) == {"db-01", "api-01", "file-01", "web-01", "siem-01"}
        for metrics in key_block.values():
            assert 0.0 <= metrics["unhealthy_rate"] <= 1.0
            assert 0.0 <= metrics["restricted_rate"] <= 1.0
            assert 0.0 <= metrics["isolated_rate"] <= 1.0


def test_topology_precomputed_and_memory_bank_cache_accuracy() -> None:
    import yaml

    from app.settings import CONFIGS_ROOT
    from app.simulation.topology import NetworkTopologyConfig

    topo_cfg, _, _ = _load_default_configs()
    topo = TopologyGraph(topo_cfg)

    all_healthy = {a.id: 1.0 for a in topo_cfg.assets}
    assert topo.evaluate_service_availability(all_healthy, set(), set())["availability"] == 1.0
    # P1 decoupled default (cyberimmune-sim-v2): db-01 affects portal (0.5) only
    assert topo.evaluate_service_availability(all_healthy, set(), {"db-01"})["availability"] == 0.75
    assert topo.evaluate_service_availability(all_healthy, {"db-01"}, set())["availability"] == 0.5
    assert topo.evaluate_service_availability(all_healthy, {"web-01"}, set())["availability"] == 0.5
    assert topo.evaluate_service_availability(all_healthy, set(), {"api-01"})["availability"] == 0.6
    degraded_db = {**all_healthy, "db-01": 0.4}
    assert topo.evaluate_service_availability(degraded_db, set(), set())["availability"] == 0.5

    # Legacy coupled v1 topology remains preserved and verified
    with (CONFIGS_ROOT / "network" / "legacy_coupled_v1.yaml").open("r", encoding="utf-8") as fh:
        legacy_cfg = NetworkTopologyConfig.model_validate(yaml.safe_load(fh))
    legacy_topo = TopologyGraph(legacy_cfg)
    assert legacy_topo.evaluate_service_availability(all_healthy, set(), {"db-01"})["availability"] == 0.6
    assert legacy_topo.evaluate_service_availability(all_healthy, {"db-01"}, set())["availability"] == 0.2
    assert legacy_topo.evaluate_service_availability(degraded_db, set(), set())["availability"] == 0.2

    bank = MemoryBank(frozen=False)
    v1 = np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float32)
    v2 = np.array([0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float32)
    it1, _ = bank.add_verified_experience(
        vector=v1,
        approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["ev-1"],
        outcome={"verified_success": True, "contained": True, "availability": 0.9},
        provenance={"tick": 1},
        expires_at_tick=10,
    )
    bank.add_verified_experience(
        vector=v2,
        approved_action=ActionType.FLAG,
        evidence_ids=["ev-2"],
        outcome={"verified_success": True, "contained": False, "availability": 0.9},
        provenance={"tick": 1},
        expires_at_tick=50,
    )

    # First query warms cache; second hits cache
    q1 = bank.query(v1, current_tick=5)
    q2 = bank.query(v1, current_tick=5)
    assert len(q1.matches) == 1 and q1.matches[0].memory_id == it1.id
    assert q2.matches[0].memory_id == it1.id

    # Expiry filtering works on cached matrix without mutation
    q_exp = bank.query(v1, current_tick=11)
    assert q_exp.matches == []

    # Direct item status mutation must invalidate cache immediately
    it1.status = MemoryStatus.REVOKED
    q_rev = bank.query(v1, current_tick=5)
    assert q_rev.matches == []

    # Selective toggle invalidates cache
    bank.selective = True
    assert bank.query(v2, current_tick=5).matches == []
    bank.selective = False
    assert len(bank.query(v2, current_tick=5).matches) == 1


def test_utf8_bom_hygiene_matches_repo_rules() -> None:
    """PowerShell scripts MUST keep UTF-8 BOM; non-.ps1 tracked files MUST NOT have stray BOM."""
    res = subprocess.run(
        ["git", "-C", str(PROJECT_ROOT), "ls-files"],
        capture_output=True,
        text=True,
        check=True,
    )
    bom = b"\xef\xbb\xbf"
    missing_ps1_bom: list[str] = []
    stray_bom: list[str] = []
    for rel in res.stdout.splitlines():
        path = PROJECT_ROOT / rel
        if not path.is_file():
            continue
        head = path.read_bytes()[:3]
        if rel.endswith(".ps1"):
            if head != bom:
                missing_ps1_bom.append(rel)
        elif head == bom:
            stray_bom.append(rel)
    assert missing_ps1_bom == [], f"PowerShell scripts missing UTF-8 BOM: {missing_ps1_bom}"
    assert stray_bom == [], f"Non-.ps1 files have stray UTF-8 BOM: {stray_bom}"
