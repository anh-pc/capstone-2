import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.ai.service import AIService
from app.api.routers import ai_router
from app.persistence.models import ExperimentRun, MemoryRecord, TrainingJob
from app.settings import Settings
from tests.conftest import auth_headers

URL = "/api/v1/ai/research"


def test_private_run_not_visible_to_other_analyst(client, seeded_users):
    owner = auth_headers(seeded_users["analyst1"])
    other = auth_headers(seeded_users["analyst2"])
    run_id = client.post("/api/v1/runs", headers=owner, json={"shared": False}).json()["id"]
    step_id = client.post(f"/api/v1/runs/{run_id}/step", headers=owner).json()["id"]
    for task in ("explain-decision", "explain-event", "summarize-run"):
        body = {"run_id": run_id} if task == "summarize-run" else {"step_id": step_id}
        assert client.post("/api/v1/ai/" + task, headers=other, json=body).status_code == 404
        assert client.post("/api/v1/ai/" + task, headers=owner, json=body).status_code == 200


def test_research_roles_and_input(client, seeded_users):
    viewer = auth_headers(seeded_users["viewer1"])
    analyst = auth_headers(seeded_users["analyst1"])
    assert client.get(URL + "-sources", headers=viewer).status_code == 403
    assert client.post(URL, headers=viewer, json={"source": "memory"}).status_code == 403
    assert client.post(URL, headers=analyst, json={"source": "memory", "apply": True}).status_code == 422
    assert client.post(URL, headers=analyst, json={"source": "training", "source_id": "missing"}).status_code == 404


def test_review_validation_and_paired_results(client, seeded_users, db_session):
    user = auth_headers(seeded_users["analyst1"])
    job = TrainingJob(status="completed", profile="smoke", seed=42, total_timesteps=512,
                      current_timesteps=512, model_config_snapshot={"learning_rate": 0.0003, "notes": "PRIVATE"},
                      validation_metrics={"ppo": {"miss_rate": 0.9, "f1": None, "episodes_completed": 4},
                                          "baseline_rules": {"miss_rate": 0.5, "f1": 0.3}}, created_by="analyst1")
    exp = ExperimentRun(id="abc-test", profile="smoke", suite="abc", summary={
        "paired_differences": {"C_minus_B_f1": {"mean": 0.0, "valid_pairs": 2, "total_pairs": 5}},
        "artifact_dir": "PRIVATE",
    })
    db_session.add_all([job, exp])
    db_session.commit()
    options = client.get(URL + "-sources", headers=user).json()
    assert {job.id, exp.id} <= {row["id"] for row in options}
    answer = client.post(URL, headers=user, json={"source": "training", "source_id": job.id}).json()
    assert answer["advisory_only"] and answer["mode_label"] == "Offline"
    assert "N/A" in answer["result"]["summary"]
    assert "w_miss" in str(answer["checklist"]) and "0.00015" in str(answer["checklist"])
    assert "PRIVATE" not in str(answer)
    db_session.refresh(job)
    assert job.model_config_snapshot["learning_rate"] == 0.0003
    abc = client.post(URL, headers=user, json={"source": "experiment", "source_id": exp.id}).json()
    assert "2/5" in abc["result"]["summary"] and "PRIVATE" not in str(abc)
    assert abc["evidence"]["C_minus_B_f1"]["mean"] == 0


@pytest.mark.parametrize("supported", [True, False])
def test_only_aggregates_leave_memory_and_evidence_is_required(
    client, seeded_users, db_session, monkeypatch, supported
):
    user = auth_headers(seeded_users["admin1"])
    for status in ("conflicted", "verified"):
        db_session.add(MemoryRecord(status=status, encoder_version="test", vector=[0.1234567],
                                    evidence_ids=["PRIVATE"], approved_action="FLAG",
                                    provenance={"user": "PRIVATE"}, outcome={"verified_success": True},
                                    expires_at=datetime.now(UTC) - timedelta(hours=1)))
    db_session.commit()
    calls = []

    def handler(req: httpx.Request):
        payload = req.content.decode()
        assert "PRIVATE" not in payload and "0.1234567" not in payload and "admin1" not in payload
        assert "review_memory" in payload
        calls.append(payload)
        content = json.dumps({"summary": "Đối chiếu dữ liệu", "evidence_ids": ["review" if supported else "fake"],
                              "uncertainty": "medium", "recommended_review": True})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    settings = Settings(AI_ENABLED=True, AI_PROVIDER="openai_compat", AI_MODEL="test",
                        AI_BASE_URL="https://ai.example.test/v1", AI_API_KEY="test-only")
    service = AIService(settings=settings, http_transport=httpx.MockTransport(handler))
    monkeypatch.setattr(ai_router, "AIService", lambda: service)
    answer = client.post(URL, headers=user, json={"source": "memory"}).json()
    assert len(calls) == 1 and answer["evidence"]["review"]["conflicted"] >= 1
    assert answer["evidence"]["review"]["expired"] >= 1
    assert answer["fallback_used"] is not supported
    assert "fake" not in answer["result"]["evidence_ids"]
    assert answer["advisory_only"]


def test_local_cross_check_does_not_change_verified_records(client, seeded_users, db_session):
    user = auth_headers(seeded_users["analyst1"])
    records = [
        MemoryRecord(status="verified", encoder_version="test", vector=[0.8, 0.6],
                     evidence_ids=["local"], approved_action=act, outcome={"verified_success": True})
        for act in ("FLAG", "RESTRICT_TEMP")
    ]
    db_session.add_all(records)
    db_session.commit()
    reply = client.post(URL, headers=user, json={"source": "memory"}).json()
    assert reply["evidence"]["cross_check"]["suspect_pairs"] >= 1
    for record in records:
        db_session.refresh(record)
        assert record.status == "verified"


def test_one_remaining_attempt_and_partial_token_usage(db_session):
    calls = []

    def handler(req: httpx.Request):
        calls.append(req)
        if len(calls) == 1:
            content = json.dumps({"summary": "ok", "evidence_ids": ["e1"],
                                  "uncertainty": "high", "recommended_review": True})
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                            "usage": {"prompt_tokens": 40}})
        return httpx.Response(500)

    settings = Settings(AI_ENABLED=True, AI_PROVIDER="openai_compat", AI_MODEL="test",
                        AI_BASE_URL="https://ai.example.test/v1", AI_API_KEY="test-only",
                        AI_INPUT_COST_PER_1K="1", AI_OUTPUT_COST_PER_1K="2", AI_DAILY_REQUEST_LIMIT=2)
    service = AIService(settings=settings, http_transport=httpx.MockTransport(handler), sleep_fn=lambda _: None)
    replies = [service.explain(db_session, task="explain_event", raw_payload={"event_id": "e1"},
                               allowed_evidence_ids=["e1"], actor="analyst1", bypass_cache=True)
               for _ in range(3)]
    assert replies[0]["estimated_cost_usd"] is None
    assert replies[2]["error_code"] == "AI_QUOTA_EXCEEDED"
    assert len(calls) == 2
