from __future__ import annotations

import hashlib
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.mock import MockAIProvider
from app.ai.openai_compat import OpenAICompatProvider
from app.ai.provider import AIProvider, AIProviderError, validate_ai_json_response
from app.ai.redaction import build_safe_messages, redact_and_minimize_payload
from app.ai.research import PROMPTS, research_advice
from app.persistence.models import AICacheEntry, AIRequestLog
from app.settings import Settings, get_settings, scrub_object, scrub_secrets

PROMPT_VERSION = "v1.1"


def _today_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _compute_optional_cost(settings: Settings, usage: dict[str, int] | None) -> float | None:
    """Compute cost ONLY if both unit prices are configured AND provider returned usage (AC24)."""
    if not usage or "prompt_tokens" not in usage or "completion_tokens" not in usage:
        return None
    if not settings.ai_input_cost_per_1k.strip() or not settings.ai_output_cost_per_1k.strip():
        return None
    try:
        in_price = float(settings.ai_input_cost_per_1k)
        out_price = float(settings.ai_output_cost_per_1k)
    except ValueError:
        return None
    cost = (usage.get("prompt_tokens", 0) / 1000.0) * in_price + (
        usage.get("completion_tokens", 0) / 1000.0
    ) * out_price
    return round(cost, 6)


def _rule_based_fallback(
    *,
    task: str,
    raw_payload: dict[str, Any],
    allowed_evidence_ids: list[str],
    fallback_reason: str,
) -> dict[str, Any]:
    """Deterministic Vietnamese rule-based fallback clearly labeled offline (AC24)."""
    started = time.perf_counter()
    if task in PROMPTS:
        summary, _ = research_advice(task, raw_payload)
        rec_review = True
    elif task == "explain_blue_decision":
        action = raw_payload.get("proposal", {}).get("action", "MONITOR")
        summary = (
            f"Giải thích theo luật (offline): Blue đề xuất {action} dựa trên điểm bất thường hiện tại "
            f"và ngưỡng kiểm soát L6. Lý do chuyển dự phòng: {fallback_reason}."
        )
        rec_review = action in ("ISOLATE_LOGICAL", "RESTRICT_TEMP")
    elif task == "post_run_summary":
        ticks = raw_payload.get("current_tick", 0)
        metrics = raw_payload.get("summary_metrics") or {}
        summary = (
            f"Phiên mô phỏng đã xử lý {ticks} tick. "
            f"Cảnh báo: {metrics.get('alerts_count', 'N/A')}. "
            f"Yêu cầu duyệt đã tạo: {metrics.get('pending_approvals_created', 'N/A')}. "
            f"Độ khả dụng trung bình: {metrics.get('mean_availability', 'N/A')}."
        )
        rec_review = False
    else:
        sev = raw_payload.get("severity", "info")
        summary = (
            f"Giải thích theo luật (offline): Sự kiện mô phỏng có mức độ '{sev}'. "
            f"Cần đối chiếu điểm bất thường L3 và tác động dịch vụ L7. ({fallback_reason})."
        )
        rec_review = sev in ("high", "critical")

    return {
        "mode_label": "Offline",
        "source_label": "Giải thích theo luật (offline)",
        "fallback_used": True,
        "fallback_reason": scrub_secrets(fallback_reason),
        "cache_hit": False,
        "provider": "rules_fallback",
        "model": "deterministic-rules",
        "latency_ms": round((time.perf_counter() - started) * 1000, 4),
        "usage": None,
        "estimated_cost_usd": None,
        "dropped_evidence_ids": [],
        "result": {
            "summary": summary,
            "evidence_ids": allowed_evidence_ids[:5],
            "uncertainty": "medium",
            "recommended_review": rec_review,
        },
    }


class AIService:
    """Orchestrates AIProvider selection, quota, cache, redaction, JSON validation, and offline fallback."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_transport: httpx.BaseTransport | None = None,
        sleep_fn: Any | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._http_transport = http_transport
        self._sleep_fn = sleep_fn

    def get_status(self, db: Session) -> dict[str, Any]:
        used_today = self._attempts_used_today(db)
        s = self.settings
        if not s.ai_enabled:
            mode_label = "Offline"
        elif s.ai_provider == "mock":
            mode_label = "Mock"
        elif s.ai_provider == "openai_compat" and s.ai_base_url and s.ai_api_key and s.ai_model:
            mode_label = "Live"
        else:
            mode_label = "Offline"

        return {
            "ai_enabled": s.ai_enabled,
            "provider": s.ai_provider,
            "mode_label": mode_label,
            "model": s.ai_model or ("mock-cyberimmune-v1" if s.ai_provider == "mock" else ""),
            "base_url_configured": bool(s.ai_base_url),
            "api_key_configured": bool(s.ai_api_key),
            "daily_request_limit": s.ai_daily_request_limit,
            "requests_used_today": used_today,
            "requests_remaining_today": max(0, s.ai_daily_request_limit - used_today),
            "timeout_seconds": s.ai_timeout_seconds,
            "max_output_tokens": s.ai_max_output_tokens,
        }

    def _attempts_used_today(self, db: Session) -> int:
        val = db.execute(
            select(func.coalesce(func.sum(AIRequestLog.attempt_count), 0)).where(
                AIRequestLog.day_utc == _today_utc(),
                AIRequestLog.cache_hit.is_(False),
                AIRequestLog.provider != "rules_fallback",
            )
        ).scalar_one()
        return int(val or 0)

    def _build_provider(self, remaining: int) -> tuple[AIProvider | None, str]:
        s = self.settings
        if not s.ai_enabled:
            return None, "Offline"
        if s.ai_provider == "mock":
            return MockAIProvider(model_name=s.ai_model or "mock-cyberimmune-v1"), "Mock"
        if s.ai_provider == "openai_compat":
            kwargs: dict[str, Any] = {
                "base_url": s.ai_base_url,
                "api_key": s.ai_api_key,
                "model": s.ai_model,
                "timeout_seconds": s.ai_timeout_seconds,
                "transport": self._http_transport,
                "max_retries": min(2, max(0, remaining - 1)),
            }
            if self._sleep_fn is not None:
                kwargs["sleep_fn"] = self._sleep_fn
            return OpenAICompatProvider(**kwargs), "Live"
        raise AIProviderError("AI_UNSUPPORTED_PROVIDER", f"Nhà cung cấp AI không được hỗ trợ: {s.ai_provider}")

    def explain(
        self,
        db: Session,
        *,
        task: str,
        raw_payload: dict[str, Any],
        allowed_evidence_ids: list[str],
        actor: str,
        trace_id: str | None = None,
        bypass_cache: bool = False,
    ) -> dict[str, Any]:
        tid = trace_id or str(uuid.uuid4())
        sanitized, _mapping = redact_and_minimize_payload(raw_payload)
        allowed_set = set(allowed_evidence_ids)
        s = self.settings

        empty_memory = task == "review_memory" and sanitized["records"]["total"] == 0
        if not s.ai_enabled or empty_memory:
            fb = _rule_based_fallback(
                task=task,
                raw_payload=sanitized,
                allowed_evidence_ids=allowed_evidence_ids,
                fallback_reason="Kho chưa có dữ liệu" if empty_memory else "AI_ENABLED=false (chế độ ngoại tuyến)",
            )
            self._log_request(
                db, task=task, provider="rules_fallback", model_name="deterministic-rules",
                status="fallback_offline", attempt_count=0, cache_hit=False,
                latency_ms=fb["latency_ms"], usage=None, cost=None, error_code=None, actor=actor, trace_id=tid,
            )
            return fb

        model_key = s.ai_model or ("mock-cyberimmune-v1" if s.ai_provider == "mock" else "unknown")
        cache_input = json.dumps(
            {
                "task": task,
                "payload": sanitized,
                "evidence_ids": sorted(allowed_evidence_ids),
                "model": model_key,
                "prompt_version": PROMPT_VERSION,
                "provider": s.ai_provider,
                "endpoint": s.ai_base_url,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        cache_key = hashlib.sha256(cache_input.encode("utf-8")).hexdigest()

        started = time.perf_counter()
        if not bypass_cache:
            cached = db.get(AICacheEntry, cache_key)
            if cached is not None:
                resp = dict(cached.response_payload)
                resp["cache_hit"] = True
                resp["latency_ms"] = round((time.perf_counter() - started) * 1000, 4)
                resp["usage"] = None
                resp["estimated_cost_usd"] = None
                self._log_request(
                    db, task=task, provider=s.ai_provider, model_name=model_key,
                    status="cache_hit", attempt_count=0, cache_hit=True,
                    latency_ms=resp["latency_ms"], usage=None, cost=None, error_code=None, actor=actor, trace_id=tid,
                )
                return resp

        # Quota check BEFORE calling provider (AC24)
        used = self._attempts_used_today(db)
        if used >= s.ai_daily_request_limit:
            fb = _rule_based_fallback(
                task=task,
                raw_payload=sanitized,
                allowed_evidence_ids=allowed_evidence_ids,
                fallback_reason=f"Đã đạt hạn mức yêu cầu AI trong ngày ({used}/{s.ai_daily_request_limit})",
            )
            fb["error_code"] = "AI_QUOTA_EXCEEDED"
            self._log_request(
                db, task=task, provider="rules_fallback", model_name=model_key,
                status="quota_exceeded", attempt_count=0, cache_hit=False,
                latency_ms=fb["latency_ms"], usage=None, cost=None, error_code="AI_QUOTA_EXCEEDED", actor=actor, trace_id=tid,
            )
            return fb

        messages = build_safe_messages(
            task=task,
            sanitized_payload=sanitized,
            allowed_evidence_ids=allowed_evidence_ids,
            prompt_version=PROMPT_VERSION,
        )

        try:
            provider, mode_label = self._build_provider(s.ai_daily_request_limit - used)
            assert provider is not None
            ai_res = provider.complete(messages, max_tokens=s.ai_max_output_tokens)
            try:
                parsed_out, dropped_ids = validate_ai_json_response(ai_res.text, allowed_set)
            except AIProviderError as error:
                error.attempt_count = ai_res.attempt_count
                raise
            if task in PROMPTS and not parsed_out.evidence_ids:
                raise AIProviderError("AI_NO_EVIDENCE", "Phân tích thiếu bằng chứng hợp lệ.",
                                      attempt_count=ai_res.attempt_count)
            cost = _compute_optional_cost(s, ai_res.usage)

            response_payload: dict[str, Any] = scrub_object(
                {
                    "mode_label": mode_label,
                    "source_label": f"Trợ lý AI ({mode_label})",
                    "fallback_used": False,
                    "fallback_reason": None,
                    "cache_hit": False,
                    "provider": provider.name,
                    "model": ai_res.model,
                    "latency_ms": ai_res.latency_ms,
                    "usage": ai_res.usage,
                    "estimated_cost_usd": cost,
                    "dropped_evidence_ids": dropped_ids,
                    "result": parsed_out.model_dump(mode="json"),
                }
            )
            self._log_request(
                db, task=task, provider=provider.name, model_name=ai_res.model,
                status="ok", attempt_count=ai_res.attempt_count, cache_hit=False,
                latency_ms=ai_res.latency_ms, usage=ai_res.usage, cost=cost,
                error_code=None, actor=actor, trace_id=tid,
            )
            if not bypass_cache:
                db.merge(
                    AICacheEntry(
                        cache_key=cache_key,
                        task=task,
                        model_name=ai_res.model,
                        prompt_version=PROMPT_VERSION,
                        response_payload=response_payload,
                    )
                )
                db.commit()
            return response_payload

        except AIProviderError as exc:
            self._log_request(
                db, task=task, provider=s.ai_provider, model_name=model_key,
                status="error_fallback", attempt_count=exc.attempt_count, cache_hit=False,
                latency_ms=round((time.perf_counter() - started) * 1000, 4), usage=None, cost=None, error_code=exc.code, actor=actor, trace_id=tid,
            )
            fb = _rule_based_fallback(
                task=task,
                raw_payload=sanitized,
                allowed_evidence_ids=allowed_evidence_ids,
                fallback_reason=f"{exc.code}: Không nhận được phản hồi AI hợp lệ.",
            )
            fb["error_code"] = exc.code
            return fb

    def test_connection(self, db: Session, *, actor: str, trace_id: str) -> dict[str, Any]:
        """Admin-only explicit synthetic connection test (AC22)."""
        synthetic_payload = {
            "event_id": "synthetic-healthcheck-001",
            "asset_id": "web-01",
            "severity": "low",
            "summary": "Kiểm tra kết nối tổng hợp từ giao diện quản trị CyberImmune.",
        }
        res = self.explain(
            db,
            task="test_connection",
            raw_payload=synthetic_payload,
            allowed_evidence_ids=["synthetic-healthcheck-001"],
            actor=actor,
            trace_id=trace_id,
            bypass_cache=True,
        )
        res["status_snapshot"] = self.get_status(db)
        return res

    def _log_request(
        self,
        db: Session,
        *,
        task: str,
        provider: str,
        model_name: str,
        status: str,
        attempt_count: int,
        cache_hit: bool,
        latency_ms: float,
        usage: dict[str, int] | None,
        cost: float | None,
        error_code: str | None,
        actor: str,
        trace_id: str,
    ) -> None:
        db.add(
            AIRequestLog(
                day_utc=_today_utc(),
                task=task,
                provider=provider,
                model_name=model_name,
                status=status,
                attempt_count=attempt_count,
                cache_hit=cache_hit,
                latency_ms=latency_ms,
                usage=usage,
                estimated_cost_usd=cost,
                error_code=error_code,
                actor=actor,
                trace_id=trace_id,
            )
        )
        db.commit()
