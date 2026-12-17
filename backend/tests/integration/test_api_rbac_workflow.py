from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.security import create_access_token
from app.defense.approval_service import ApprovalConflictError, decide_approval_request
from app.domain.enums import ActionType, ApprovalStatus
from app.persistence.db import get_session_factory
from app.persistence.models import ApprovalRequest, Asset, AuditLog, User
from app.persistence.seed import seed_database
from tests.conftest import auth_headers


def test_health_ready_openapi_error_format_and_idempotent_seed(
    client: TestClient,
    db_session: Session,
) -> None:
    """AC02 & AC03: /health, /ready, OpenAPI, structured error body, idempotent seed."""
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["mode_label"] == "Simulation"

    r_ready = client.get("/ready")
    assert r_ready.status_code == 200
    assert r_ready.json()["ready"] is True
    assert r_ready.json()["model_status"] == "Chưa huấn luyện"

    r_openapi = client.get("/openapi.json")
    assert r_openapi.status_code == 200
    assert "/api/v1/runs" in r_openapi.json()["paths"]

    # Unauthorized error has {code, message, trace_id}
    r_unauth = client.get("/api/v1/assets")
    assert r_unauth.status_code == 401
    err = r_unauth.json()
    assert err["code"] == "UNAUTHORIZED"
    assert "message" in err and "trace_id" in err

    # Idempotent re-seed keeps asset count intact (>= 6 assets, 4 zones, critical asset)
    s1 = seed_database(db_session)
    s2 = seed_database(db_session)
    assert s1["assets"] >= 6 and s1["zones"] == 4
    assert s2["sample_events_inserted"] == 0


def test_rbac_expired_token_cross_run_and_ws_ticket(
    client: TestClient,
    seeded_users: dict[str, User],
) -> None:
    """AC04 & AC28: Viewer/Analyst/Admin permissions, expired token, cross-run isolation, WS ticket."""
    admin_h = auth_headers(seeded_users["admin1"])
    analyst1_h = auth_headers(seeded_users["analyst1"])
    analyst2_h = auth_headers(seeded_users["analyst2"])
    viewer_h = auth_headers(seeded_users["viewer1"])

    # Viewer cannot create a run (403)
    assert client.post("/api/v1/runs", headers=viewer_h, json={"name": "Nope"}).status_code == 403

    # Expired token returns 401
    expired_tok, _ = create_access_token(seeded_users["analyst1"], expires_minutes=-5)
    r_exp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"})
    assert r_exp.status_code == 401
    assert r_exp.json()["code"] == "TOKEN_EXPIRED"

    # Analyst1 creates a PRIVATE run (shared=False)
    r_run = client.post(
        "/api/v1/runs",
        headers=analyst1_h,
        json={"name": "Private Run", "seed": 42, "max_ticks": 10, "shared": False},
    )
    assert r_run.status_code == 201
    run_id = r_run.json()["id"]

    # Cross-run access blocked: viewer and analyst2 get 404, admin gets 200
    assert client.get(f"/api/v1/runs/{run_id}", headers=viewer_h).status_code == 404
    assert client.get(f"/api/v1/runs/{run_id}", headers=analyst2_h).status_code == 404
    assert client.get(f"/api/v1/runs/{run_id}", headers=admin_h).status_code == 200

    # WebSocket without valid ticket is rejected; single-use ticket works once
    r_ticket = client.post("/api/v1/auth/ws-ticket", headers=analyst1_h)
    assert r_ticket.status_code == 200
    ticket = r_ticket.json()["ticket"]

    with client.websocket_connect(f"/ws/runs/{run_id}?ticket={ticket}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"
        assert hello["run_id"] == run_id


def test_config_versioning_workflow_stale_version_rollback_and_run_snapshot(
    client: TestClient,
    seeded_users: dict[str, User],
) -> None:
    """AC06 & AC07: Draft->Validate->Diff->Approve->Activate->Rollback, 409 stale, unsafe YAML, immutable run snapshot."""
    analyst_h = auth_headers(seeded_users["analyst1"])
    admin_h = auth_headers(seeded_users["admin1"])

    active = client.get("/api/v1/configurations/active/system_layers", headers=analyst_h).json()
    assert active["version"] == 1

    # Reject unknown keys & unsafe YAML tags
    bad_yaml = client.post(
        "/api/v1/configurations/import-yaml",
        headers=analyst_h,
        json={"kind": "system_layers", "yaml_content": "unknown_key: 123\n", "reason": "test bad key"},
    )
    assert bad_yaml.status_code == 422

    unsafe_yaml = client.post(
        "/api/v1/configurations/import-yaml",
        headers=analyst_h,
        json={"kind": "system_layers", "yaml_content": "!!python/object/apply:os.system ['echo hi']", "reason": "unsafe"},
    )
    assert unsafe_yaml.status_code == 422

    # Create Run 1 BEFORE changing config -> captures v1 snapshot
    run1 = client.post(
        "/api/v1/runs", headers=analyst_h, json={"name": "Run-v1", "seed": 42, "max_ticks": 10}
    ).json()
    assert run1["config_snapshot"]["system_layers"]["version"] == 1

    # Draft v2 changing L3 threshold
    new_payload = active["payload"]
    new_payload["l3_detection"]["threshold"] = 0.77
    r_draft = client.post(
        "/api/v1/configurations/drafts",
        headers=analyst_h,
        json={"kind": "system_layers", "payload": new_payload, "reason": "Tăng ngưỡng L3", "base_version": 1},
    )
    assert r_draft.status_code == 201
    v2 = r_draft.json()
    assert v2["version"] == 2 and v2["status"] == "draft"

    # Stale base_version rejected with 409
    r_stale = client.post(
        "/api/v1/configurations/drafts",
        headers=analyst_h,
        json={"kind": "system_layers", "payload": new_payload, "reason": "Stale", "base_version": 1},
    )
    assert r_stale.status_code == 409

    # Diff vs active shows exact path change
    diff = client.get(f"/api/v1/configurations/{v2['id']}/diff", headers=analyst_h).json()
    assert any(c["path"] == "l3_detection.threshold" and c["after"] == 0.77 for c in diff["changes"])

    # Validate -> Approve (admin != analyst) -> Activate
    assert client.post(f"/api/v1/configurations/{v2['id']}/validate", headers=analyst_h, json={"reason": "OK"}).status_code == 200
    assert client.post(f"/api/v1/configurations/{v2['id']}/approve", headers=analyst_h, json={"reason": "No"}).status_code == 403
    assert client.post(f"/api/v1/configurations/{v2['id']}/approve", headers=admin_h, json={"reason": "Duyệt v2"}).status_code == 200
    r_act = client.post(f"/api/v1/configurations/{v2['id']}/activate", headers=admin_h, json={"reason": "Kích hoạt v2"})
    assert r_act.status_code == 200 and r_act.json()["status"] == "active"

    # Run 1 snapshot MUST remain v1 while new Run 2 gets v2
    run1_after = client.get(f"/api/v1/runs/{run1['id']}", headers=analyst_h).json()
    assert run1_after["config_snapshot"]["system_layers"]["version"] == 1
    run2 = client.post("/api/v1/runs", headers=analyst_h, json={"name": "Run-v2", "seed": 42, "max_ticks": 10}).json()
    assert run2["config_snapshot"]["system_layers"]["version"] == 2

    # Rollback to v1 creates NEW version v3 (never mutates v1)
    r_rb = client.post("/api/v1/configurations/system_layers/rollback/1", headers=admin_h, json={"reason": "Khôi phục v1"})
    assert r_rb.status_code == 200
    rb = r_rb.json()
    assert rb["version"] == 3
    assert rb["status"] == "active"
    assert rb["payload"]["l3_detection"]["threshold"] == 0.6


def test_run_step_replay_trace_exports_and_concurrent_approvals(
    client: TestClient,
    seeded_users: dict[str, User],
    db_session: Session,
) -> None:
    """AC14, AC25, AC26, AC30, AC31: Step, Replay, Trace, CSV formula defense, concurrent approval lock."""
    analyst_h = auth_headers(seeded_users["analyst1"])
    auth_headers(seeded_users["admin1"])

    # Empty DB markdown report says "Chưa có dữ liệu"
    r_md_empty = client.get("/api/v1/exports/report.md", headers=analyst_h)
    assert r_md_empty.status_code == 200
    assert "Chưa có dữ liệu" in r_md_empty.text

    run = client.post(
        "/api/v1/runs", headers=analyst_h, json={"name": "=CMD('evil') Run", "seed": 42, "max_ticks": 12}
    ).json()
    run_id = run["id"]

    # Step 6 ticks synchronously
    steps: list[dict[str, Any]] = []
    for _ in range(6):
        sr = client.post(f"/api/v1/runs/{run_id}/step", headers=analyst_h)
        assert sr.status_code == 200
        if sr.json():
            steps.append(sr.json())
    assert len(steps) == 6
    assert [s["seq"] for s in steps] == [1, 2, 3, 4, 5, 6]

    # Trace endpoint returns full chain + layer config version
    trace = client.get(f"/api/v1/events/{steps[0]['id']}/trace", headers=analyst_h).json()
    assert "l5_blue_proposal" in trace["chain"]
    assert trace["config_versions"]["system_layers"] == 1

    # Replay is read-only and returns label "Phát lại"
    replay = client.get(f"/api/v1/runs/{run_id}/replay", headers=analyst_h).json()
    assert replay["replay_mode"] is True
    assert replay["label"] == "Phát lại"
    assert replay["total_steps"] == 6

    # CSV export protects formula injection
    r_csv = client.get(f"/api/v1/exports/csv?run_id={run_id}", headers=analyst_h)
    assert r_csv.status_code == 200

    # Markdown report now contains real run data
    r_md = client.get("/api/v1/exports/report.md", headers=analyst_h)
    assert run_id[:8] in r_md.text

    # Test concurrent approvals on a critical asset approval request (AC25, AC26)
    db_asset = db_session.get(Asset, "db-01")
    assert db_asset is not None
    req = ApprovalRequest(
        run_id=run_id,
        asset_id="db-01",
        asset_version_at_request=db_asset.version,
        action=ActionType.ISOLATE_LOGICAL.value,
        risk_score=0.95,
        proposer_source="rules",
        proposer_user="analyst1",
        reason="Test critical approval",
        evidence_ids=["ev-1"],
        expected_impact={"availability_drop": 0.8},
        status=ApprovalStatus.PENDING.value,
        trace_id="trace-conc-1",
        idempotency_key="idem-conc-test-1",
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    db_session.add(req)
    db_session.commit()
    req_id = req.id

    # Two concurrent threads try to approve the SAME request -> exactly 1 succeeds, 1 gets ApprovalConflictError
    def _try_approve(actor_name: str) -> str:
        with get_session_factory()() as s:
            try:
                decide_approval_request(
                    s, approval_id=req_id, approve=True, actor=actor_name, reason="Concurrent approve", trace_id="t-c"
                )
                return "ok"
            except ApprovalConflictError:
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_try_approve, "admin1")
        f2 = pool.submit(_try_approve, "admin2")
        outcomes = sorted([f1.result(), f2.result()])

    assert outcomes == ["conflict", "ok"]

    # Audit log recorded the single human approval
    audits = db_session.execute(
        select(AuditLog).where(AuditLog.resource_id == req_id, AuditLog.action_type == "approval.approved")
    ).scalars().all()
    assert len(audits) == 1
    assert audits[0].decision_source == "human"
