"""Configuration module for the Whiteboard-Live AI engine.

Reads all settings strictly from standard ``os.environ`` without extra
third-party packages and avoids exposing sensitive credentials in logs/repr.
"""

from __future__ import annotations

import math
import os
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

DEFAULT_DELTA_MODEL = "claude-haiku-5-5"
DEFAULT_SUMMARY_MODEL = "claude-sonnet-5-5"
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_USE_MOCK_AI = False

_TRUE_VALUES = frozenset({"true", "1", "yes"})
_FALSE_VALUES = frozenset({"false", "0", "no"})


def _parse_optional_str(raw: Optional[str]) -> Optional[str]:
    """Return trimmed string or ``None`` if unset/whitespace-only."""
    if raw is None:
        return None
    cleaned = raw.strip()
    return cleaned if cleaned else None


def _parse_bool_env(raw: Optional[str], *, env_name: str, default: bool) -> bool:
    """Parse boolean environment variables strictly."""
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized == "":
        return default
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    raise ValueError(
        f"Invalid boolean value for {env_name}: {raw!r}. "
        "Expected one of: true, 1, yes, false, 0, no."
    )


def _parse_timeout_env(raw: Optional[str], *, env_name: str, default: float) -> float:
    """Parse positive finite timeout in seconds from environment."""
    if raw is None:
        return default
    cleaned = raw.strip()
    if cleaned == "":
        return default
    try:
        value = float(cleaned)
    except ValueError as exc:
        raise ValueError(
            f"Invalid float value for {env_name}: {raw!r}. Must be a positive number."
        ) from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(
            f"Invalid value for {env_name}: {value}. Must be a finite number greater than 0."
        )
    return value


def _parse_model_env(raw: Optional[str], *, env_name: str, default: str) -> str:
    """Parse non-empty model name from environment."""
    if raw is None:
        return default
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError(f"{env_name} cannot be empty or whitespace-only.")
    return cleaned


class AIConfig(BaseModel):
    """Typed runtime configuration for the Claude-powered AI engine."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    anthropic_api_key: Optional[str] = Field(
        default=None,
        alias="ANTHROPIC_API_KEY",
        repr=False,
    )
    deepseek_api_key: Optional[str] = Field(
        default=None,
        alias="DEEPSEEK_API_KEY",
        repr=False,
    )
    anthropic_base_url: Optional[str] = Field(
        default=None,
        alias="ANTHROPIC_BASE_URL",
    )
    claude_delta_model: str = Field(
        default=DEFAULT_DELTA_MODEL,
        alias="CLAUDE_DELTA_MODEL",
    )
    claude_summary_model: str = Field(
        default=DEFAULT_SUMMARY_MODEL,
        alias="CLAUDE_SUMMARY_MODEL",
    )
    ai_timeout_seconds: float = Field(
        default=DEFAULT_TIMEOUT_SECONDS,
        alias="AI_TIMEOUT_SECONDS",
    )
    use_mock_ai: bool = Field(
        default=DEFAULT_USE_MOCK_AI,
        alias="USE_MOCK_AI",
    )

    @property
    def resolved_base_url(self) -> Optional[str]:
        """Return configured base URL, defaulting to DeepSeek Anthropic endpoint when DEEPSEEK_API_KEY is set."""
        if self.anthropic_base_url:
            return self.anthropic_base_url
        if self.deepseek_api_key:
            return "https://api.deepseek.com/anthropic"
        return None

    @property
    def is_deepseek(self) -> bool:
        """Return True when targeting DeepSeek's Anthropic-compatible endpoint."""
        base = self.resolved_base_url
        return bool(base and "deepseek.com" in base.lower())

    @property
    def resolved_api_key(self) -> Optional[str]:
        """Select DEEPSEEK_API_KEY when using DeepSeek, otherwise ANTHROPIC_API_KEY."""
        if self.is_deepseek:
            return self.deepseek_api_key or self.anthropic_api_key
        return self.anthropic_api_key or self.deepseek_api_key

    @field_validator("anthropic_api_key", "deepseek_api_key", "anthropic_base_url", mode="before")
    @classmethod
    def _validate_api_key(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("API key / base URL must be a string or None.")
        cleaned = value.strip()
        return cleaned if cleaned else None

    @field_validator("claude_delta_model", "claude_summary_model")
    @classmethod
    def _validate_model_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Model name cannot be empty or whitespace-only.")
        return cleaned

    @field_validator("ai_timeout_seconds")
    @classmethod
    def _validate_timeout(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0:
            raise ValueError("AI_TIMEOUT_SECONDS must be a finite number greater than 0.")
        return value


def get_ai_config() -> AIConfig:
    """Load and validate ``AIConfig`` from current process environment variables."""
    return AIConfig(
        anthropic_api_key=_parse_optional_str(os.environ.get("ANTHROPIC_API_KEY")),
        deepseek_api_key=_parse_optional_str(os.environ.get("DEEPSEEK_API_KEY")),
        anthropic_base_url=_parse_optional_str(os.environ.get("ANTHROPIC_BASE_URL")),
        claude_delta_model=_parse_model_env(
            os.environ.get("CLAUDE_DELTA_MODEL"),
            env_name="CLAUDE_DELTA_MODEL",
            default=DEFAULT_DELTA_MODEL,
        ),
        claude_summary_model=_parse_model_env(
            os.environ.get("CLAUDE_SUMMARY_MODEL"),
            env_name="CLAUDE_SUMMARY_MODEL",
            default=DEFAULT_SUMMARY_MODEL,
        ),
        ai_timeout_seconds=_parse_timeout_env(
            os.environ.get("AI_TIMEOUT_SECONDS"),
            env_name="AI_TIMEOUT_SECONDS",
            default=DEFAULT_TIMEOUT_SECONDS,
        ),
        use_mock_ai=_parse_bool_env(
            os.environ.get("USE_MOCK_AI"),
            env_name="USE_MOCK_AI",
            default=DEFAULT_USE_MOCK_AI,
        ),
    )
