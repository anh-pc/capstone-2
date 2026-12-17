from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class AIExplanationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=2000)
    evidence_ids: list[str] = Field(default_factory=list)
    uncertainty: Literal["low", "medium", "high"] = "medium"
    recommended_review: bool = True


@dataclass
class AIResult:
    text: str
    model: str
    latency_ms: float
    usage: dict[str, int] | None = None
    attempt_count: int = 1


class AIProviderError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        attempt_count: int = 1,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.attempt_count = attempt_count
        self.status_code = status_code


class AIProvider(Protocol):
    name: str

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
    ) -> AIResult: ...


def validate_ai_json_response(
    raw_text: str,
    allowed_evidence_ids: set[str],
) -> tuple[AIExplanationOutput, list[str]]:
    """
    Parse and validate AI JSON output strictly against AIExplanationOutput schema.
    Strips any hallucinated evidence_ids not in allowed_evidence_ids (AC23).
    """
    import json

    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        parsed: Any = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise AIProviderError("AI_INVALID_JSON", f"Phản hồi AI không phải JSON hợp lệ: {exc}") from exc

    if not isinstance(parsed, dict):
        raise AIProviderError("AI_INVALID_JSON", "Phản hồi AI phải là đối tượng JSON")

    # Reject extra unexpected keys safely by validating schema
    try:
        obj = AIExplanationOutput.model_validate(parsed)
    except Exception as exc:
        raise AIProviderError("AI_SCHEMA_ERROR", f"Phản hồi AI sai lược đồ bắt buộc: {exc}") from exc

    dropped: list[str] = []
    filtered_ids: list[str] = []
    for eid in obj.evidence_ids:
        if eid in allowed_evidence_ids:
            if eid not in filtered_ids:
                filtered_ids.append(eid)
        else:
            dropped.append(eid)
    obj.evidence_ids = filtered_ids
    return obj, dropped
