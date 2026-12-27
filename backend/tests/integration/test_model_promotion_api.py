from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import ModelStatus
from app.persistence.models import AuditLog, ModelCheckpoint, User
from tests.conftest import auth_headers


def _seed_checkpoint(
    db: Session,
    *,
    model_id: str,
    status: ModelStatus,
) -> ModelCheckpoint:
    row = ModelCheckpoint(
        id=model_id,
        name=model_id,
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
    db.add(row)
    return row


def test_model_promotion_and_rollback_http_api_rbac_validation_and_audit(
    client: TestClient,
    db_session: Session,
    seeded_users: dict[str, User],
) -> None:
    """AC20 HTTP API: RBAC, validation reason length, rejection 409, 404, promote/rollback & audit."""
    _seed_checkpoint(db_session, model_id="api-rejected", status=ModelStatus.REJECTED_VALIDATION)
    _seed_checkpoint(db_session, model_id="api-v1", status=ModelStatus.VALIDATED)
    _seed_checkpoint(db_session, model_id="api-v2", status=ModelStatus.VALIDATED)
    db_session.commit()

    admin_hdr = auth_headers(seeded_users["admin1"])
    analyst_hdr = auth_headers(seeded_users["analyst1"])
    viewer_hdr = auth_headers(seeded_users["viewer1"])

    # Non-admin roles must be forbidden (403)
    for hdr in (analyst_hdr, viewer_hdr):
        resp = client.post(
            "/api/v1/models/api-v1/promote",
            json={"reason": "Cố duyệt khi không phải Admin"},
            headers=hdr,
        )
        assert resp.status_code == 403

    # Reason shorter than 2 characters must fail Pydantic validation (422)
    short_reason = client.post(
        "/api/v1/models/api-v1/promote",
        json={"reason": "x"},
        headers=admin_hdr,
    )
    assert short_reason.status_code == 422
    assert short_reason.json()["code"] == "VALIDATION_ERROR"

    # Rejected checkpoint must be blocked with 409 PROMOTION_REJECTED
    rej = client.post(
        "/api/v1/models/api-rejected/promote",
        json={"reason": "Thử duyệt model suy giảm"},
        headers=admin_hdr,
    )
    assert rej.status_code == 409
    assert rej.json()["code"] == "PROMOTION_REJECTED"

    # Unknown checkpoint must return 404 MODEL_NOT_FOUND
    missing = client.post(
        "/api/v1/models/does-not-exist/promote",
        json={"reason": "Kiểm tra không tồn tại"},
        headers=admin_hdr,
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "MODEL_NOT_FOUND"

    # Admin promotes api-v1 -> active
    p1 = client.post(
        "/api/v1/models/api-v1/promote",
        json={"reason": "Duyệt phiên bản v1 cho mô phỏng"},
        headers=admin_hdr,
    )
    assert p1.status_code == 200
    assert p1.json()["status"] == ModelStatus.ACTIVE.value

    listing = client.get("/api/v1/models", headers=admin_hdr)
    assert listing.status_code == 200
    assert listing.json()["active_model_id"] == "api-v1"

    # Admin promotes api-v2 -> active, archiving api-v1
    p2 = client.post(
        "/api/v1/models/api-v2/promote",
        json={"reason": "Nâng cấp lên phiên bản v2"},
        headers=admin_hdr,
    )
    assert p2.status_code == 200
    assert p2.json()["status"] == ModelStatus.ACTIVE.value

    db_session.expire_all()
    v1_row = db_session.get(ModelCheckpoint, "api-v1")
    assert v1_row is not None and v1_row.status == ModelStatus.ARCHIVED.value

    # Cannot rollback to an active (non-archived) model -> 409 ROLLBACK_REJECTED
    bad_rb = client.post(
        "/api/v1/models/api-v2/rollback",
        json={"reason": "Thử rollback sang model đang active"},
        headers=admin_hdr,
    )
    assert bad_rb.status_code == 409
    assert bad_rb.json()["code"] == "ROLLBACK_REJECTED"

    # Rollback to archived api-v1 succeeds and archives api-v2
    rb = client.post(
        "/api/v1/models/api-v1/rollback",
        json={"reason": "Quay về bản ổn định v1"},
        headers=admin_hdr,
    )
    assert rb.status_code == 200
    assert rb.json()["status"] == ModelStatus.ACTIVE.value

    db_session.expire_all()
    v2_row = db_session.get(ModelCheckpoint, "api-v2")
    assert v2_row is not None and v2_row.status == ModelStatus.ARCHIVED.value

    # Verify audit records capture all 3 transitions with their reasons
    audits = db_session.execute(
        select(AuditLog)
        .where(AuditLog.action_type == "model.promote")
        .order_by(AuditLog.created_at.asc())
    ).scalars().all()
    reasons = [a.reason for a in audits]
    assert "Duyệt phiên bản v1 cho mô phỏng" in reasons
    assert "Nâng cấp lên phiên bản v2" in reasons
    assert "Rollback model: Quay về bản ổn định v1" in reasons
