from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
CONFIGS_ROOT = PROJECT_ROOT / "configs"
ARTIFACTS_ROOT = PROJECT_ROOT / "artifacts"

_SK_PATTERN = re.compile(r"sk-[A-Za-z0-9_-]{8,}")
_BEARER_PATTERN = re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    app_host: str = Field(default="127.0.0.1", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT")
    database_url: str = Field(
        default=f"sqlite:///{(BACKEND_ROOT / 'data' / 'cyberimmune.db').as_posix()}",
        alias="DATABASE_URL",
    )
    jwt_secret: str = Field(
        default="dev-only-insecure-secret-replace-via-setup-ps1",
        alias="JWT_SECRET",
    )
    jwt_expire_minutes: int = Field(default=60, alias="JWT_EXPIRE_MINUTES")
    torch_threads: int = Field(default=2, alias="TORCH_THREADS")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # AI Provider configuration (AC21)
    ai_enabled: bool = Field(default=False, alias="AI_ENABLED")
    ai_provider: str = Field(default="mock", alias="AI_PROVIDER")
    ai_base_url: str = Field(default="", alias="AI_BASE_URL")
    ai_model: str = Field(default="", alias="AI_MODEL")
    ai_api_key: str = Field(default="", alias="AI_API_KEY")
    ai_timeout_seconds: float = Field(default=15.0, alias="AI_TIMEOUT_SECONDS")
    ai_max_output_tokens: int = Field(default=400, alias="AI_MAX_OUTPUT_TOKENS")
    ai_daily_request_limit: int = Field(default=20, alias="AI_DAILY_REQUEST_LIMIT")
    ai_input_cost_per_1k: str = Field(default="", alias="AI_INPUT_COST_PER_1K")
    ai_output_cost_per_1k: str = Field(default="", alias="AI_OUTPUT_COST_PER_1K")

    @field_validator("database_url")
    @classmethod
    def resolve_relative_sqlite_url(cls, value: str) -> str:
        prefix = "sqlite:///"
        if value.startswith(prefix):
            raw_path = value[len(prefix) :]
            if raw_path and raw_path != ":memory:":
                p = Path(raw_path)
                if not p.is_absolute():
                    resolved = (BACKEND_ROOT / p).resolve()
                    return f"{prefix}{resolved.as_posix()}"
        return value

    @property
    def checkpoints_dir(self) -> Path:
        path = ARTIFACTS_ROOT / "checkpoints"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def experiments_dir(self) -> Path:
        path = ARTIFACTS_ROOT / "experiments"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def exports_dir(self) -> Path:
        path = ARTIFACTS_ROOT / "exports"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def logs_dir(self) -> Path:
        path = ARTIFACTS_ROOT / "logs"
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()


def scrub_secrets(text: str, extra_secrets: list[str] | None = None) -> str:
    """Remove API keys, Bearer tokens and known secret strings from text."""
    if not text:
        return text
    settings = get_settings()
    result = re.sub(r"(?i)([?&]ticket=)[^&\s#]+", r"\1[REDACTED]", text)
    secrets_to_mask: list[str] = []
    if settings.ai_api_key and len(settings.ai_api_key) >= 4:
        secrets_to_mask.append(settings.ai_api_key)
    if settings.jwt_secret and len(settings.jwt_secret) >= 8:
        secrets_to_mask.append(settings.jwt_secret)
    if extra_secrets:
        secrets_to_mask.extend([s for s in extra_secrets if s and len(s) >= 4])
    for secret in secrets_to_mask:
        result = result.replace(secret, "[REDACTED]")
    result = _SK_PATTERN.sub("[REDACTED_KEY]", result)
    result = _BEARER_PATTERN.sub("Bearer [REDACTED]", result)
    return result


def scrub_object(obj: Any, extra_secrets: list[str] | None = None) -> Any:
    """Recursively scrub secrets from dicts, lists, and strings."""
    if isinstance(obj, str):
        return scrub_secrets(obj, extra_secrets=extra_secrets)
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            key_lower = str(k).lower()
            if any(tok in key_lower for tok in ("api_key", "secret", "password", "token", "authorization")):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = scrub_object(v, extra_secrets=extra_secrets)
        return cleaned
    if isinstance(obj, list):
        return [scrub_object(item, extra_secrets=extra_secrets) for item in obj]
    if isinstance(obj, tuple):
        return tuple(scrub_object(item, extra_secrets=extra_secrets) for item in obj)
    return obj


class SecretScrubFilter(logging.Filter):
    """Logging filter that scrubs secrets from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = scrub_secrets(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: scrub_secrets(str(v)) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    scrub_secrets(str(a)) if isinstance(a, str) else a for a in record.args
                )
        return True


def configure_logging() -> None:
    settings = get_settings()
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    scrub_filter = SecretScrubFilter()
    for name in ("uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, SecretScrubFilter) for f in logger.filters):
            logger.addFilter(scrub_filter)
    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        handler.addFilter(scrub_filter)
        root_logger.addHandler(handler)
    else:
        for h in root_logger.handlers:
            if not any(isinstance(f, SecretScrubFilter) for f in h.filters):
                h.addFilter(scrub_filter)
