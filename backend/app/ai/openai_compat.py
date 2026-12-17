from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlparse

import httpx

from app.ai.provider import AIProviderError, AIResult
from app.settings import scrub_secrets


def validate_https_base_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if not cleaned:
        raise AIProviderError("AI_CONFIG_ERROR", "AI_BASE_URL chưa được cấu hình trong biến môi trường")
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.netloc:
        raise AIProviderError(
            "AI_INSECURE_URL",
            "Chỉ chấp nhận endpoint HTTPS hợp lệ được người vận hành cấu hình sẵn trong .env",
        )
    return cleaned


class OpenAICompatProvider:
    """
    OpenAI Chat Completions compatible HTTPS adapter (AC21, AC22, AC24).
    - Reads base_url, api_key, model ONLY from backend env config (never from browser).
    - Enforces HTTPS-only URL.
    - Retries up to 2 times on 429/5xx/timeout honoring Retry-After (capped at 10s).
    - Counts every HTTP attempt so quota accounting includes retries.
    - Accepts httpx.BaseTransport for deterministic MockTransport contract tests.
    """

    name = "openai_compat"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Any = time.sleep,
    ) -> None:
        self.base_url = validate_https_base_url(base_url)
        if not api_key:
            raise AIProviderError("AI_CONFIG_ERROR", "AI_API_KEY chưa được cấu hình")
        if not model:
            raise AIProviderError("AI_CONFIG_ERROR", "AI_MODEL chưa được cấu hình")
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._transport = transport
        self._sleep = sleep_fn

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 400,
    ) -> AIResult:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.1,
        }

        attempts = 0
        t0 = time.perf_counter()

        with httpx.Client(timeout=self.timeout_seconds, transport=self._transport) as client:
            while attempts <= self.max_retries:
                attempts += 1
                try:
                    resp = client.post(url, headers=headers, json=body)
                except httpx.TimeoutException as exc:
                    if attempts <= self.max_retries:
                        self._sleep(min(0.5 * attempts, 2.0))
                        continue
                    raise AIProviderError(
                        "AI_TIMEOUT",
                        scrub_secrets(f"Hết thời gian chờ kết nối AI sau {attempts} lần thử: {exc}", [self._api_key]),
                        retryable=True,
                        attempt_count=attempts,
                    ) from exc
                except httpx.HTTPError as exc:
                    if attempts <= self.max_retries:
                        self._sleep(min(0.5 * attempts, 2.0))
                        continue
                    raise AIProviderError(
                        "AI_NETWORK_ERROR",
                        scrub_secrets(f"Lỗi mạng khi gọi AI provider: {exc}", [self._api_key]),
                        retryable=True,
                        attempt_count=attempts,
                    ) from exc

                if resp.status_code == 200:
                    try:
                        data = resp.json()
                        choices = data.get("choices") or []
                        content = choices[0]["message"]["content"]
                    except Exception as exc:
                        raise AIProviderError(
                            "AI_MALFORMED_RESPONSE",
                            "Cấu trúc phản hồi Chat Completions không hợp lệ",
                            attempt_count=attempts,
                            status_code=200,
                        ) from exc
                    raw_usage = data.get("usage")
                    usage: dict[str, int] | None = None
                    if isinstance(raw_usage, dict):
                        usage = {
                            "prompt_tokens": int(raw_usage.get("prompt_tokens", 0)),
                            "completion_tokens": int(raw_usage.get("completion_tokens", 0)),
                            "total_tokens": int(raw_usage.get("total_tokens", 0)),
                        }
                    latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                    return AIResult(
                        text=str(content),
                        model=str(data.get("model") or self.model),
                        latency_ms=latency_ms,
                        usage=usage,
                        attempt_count=attempts,
                    )

                if resp.status_code == 401 or resp.status_code == 403:
                    raise AIProviderError(
                        "AI_AUTH_ERROR",
                        f"Xác thực API AI thất bại (HTTP {resp.status_code})",
                        retryable=False,
                        attempt_count=attempts,
                        status_code=resp.status_code,
                    )

                if resp.status_code == 429 or resp.status_code >= 500:
                    if attempts <= self.max_retries:
                        retry_after = resp.headers.get("Retry-After")
                        delay = 0.5 * attempts
                        if retry_after:
                            try:
                                delay = min(10.0, max(0.0, float(retry_after)))
                            except ValueError:
                                delay = 1.0
                        self._sleep(delay)
                        continue
                    code = "AI_RATE_LIMITED" if resp.status_code == 429 else "AI_UPSTREAM_5XX"
                    raise AIProviderError(
                        code,
                        f"Nhà cung cấp AI trả lỗi HTTP {resp.status_code} sau {attempts} lần thử",
                        retryable=True,
                        attempt_count=attempts,
                        status_code=resp.status_code,
                    )

                raise AIProviderError(
                    "AI_HTTP_ERROR",
                    f"Nhà cung cấp AI trả mã lỗi HTTP {resp.status_code}",
                    retryable=False,
                    attempt_count=attempts,
                    status_code=resp.status_code,
                )

        raise AIProviderError("AI_FAILED", "Không thể nhận phản hồi từ AI provider", attempt_count=attempts)
