"""Asynchronous Anthropic Claude API client for the Whiteboard-Live AI engine.

Provides strict JSON structured outputs via Claude ``tool_use`` enforcement,
bounded retries on transient errors, per-request timeout protection, latency
measurement (``latency_ms``), and KVKK-safe technical logging.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Generic, Optional, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from app.ai_engine.config import AIConfig, get_ai_config
from app.ai_engine.schemas import (
    GraphDeltaResult,
    MeetingSummaryResult,
    get_graph_delta_tool_schema,
    get_meeting_summary_tool_schema,
)

logger = logging.getLogger(__name__)

GRAPH_DELTA_TOOL_NAME = "generate_graph_delta"
MEETING_SUMMARY_TOOL_NAME = "generate_meeting_summary"

GRAPH_DELTA_TOOL_DESCRIPTION = (
    "Generate incremental whiteboard graph patch operations from a spoken utterance."
)
MEETING_SUMMARY_TOOL_DESCRIPTION = (
    "Generate a structured meeting summary, action items, and Mermaid flowchart."
)

DEFAULT_MAX_RETRIES = 2
DEFAULT_RETRY_BACKOFF_SECONDS = 0.25
DEFAULT_DELTA_MAX_TOKENS = 1024
DEFAULT_SUMMARY_MAX_TOKENS = 4096

_RETRYABLE_STATUS_CODES = frozenset({408, 409, 429, 500, 502, 503, 504, 529})

TModel = TypeVar("TModel", bound=BaseModel)


# ---------------------------------------------------------------------------
# Exception Hierarchy
# ---------------------------------------------------------------------------


class ClaudeClientError(Exception):
    """Base exception for all ClaudeClient failures."""

    def __init__(
        self,
        message: str,
        *,
        model: Optional[str] = None,
        tool_name: Optional[str] = None,
        attempts: int = 0,
        latency_ms: Optional[float] = None,
        status_code: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.model = model
        self.tool_name = tool_name
        self.attempts = attempts
        self.latency_ms = latency_ms
        self.status_code = status_code


class ClaudeConfigurationError(ClaudeClientError):
    """Raised when client configuration (such as ANTHROPIC_API_KEY) is invalid."""


class ClaudeInputError(ClaudeClientError):
    """Raised when caller-provided prompt or parameter inputs are invalid."""


class ClaudeAPIError(ClaudeClientError):
    """Raised on non-retryable Anthropic API errors (e.g. 400, 401, 403, 404)."""


class ClaudeTransientError(ClaudeClientError):
    """Raised when retryable API or network errors persist after all retries."""


class ClaudeTimeoutError(ClaudeTransientError):
    """Raised when a Claude API request times out after all retry attempts."""


class ClaudeResponseError(ClaudeClientError):
    """Raised when Claude returns a missing, mismatched, or malformed tool_use block."""


class ClaudeValidationError(ClaudeResponseError):
    """Raised when the tool_use JSON payload fails Pydantic schema validation."""


# ---------------------------------------------------------------------------
# Structured Response Model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ClaudeToolResponse(Generic[TModel]):
    """Validated structured response and technical telemetry from a Claude call."""

    data: TModel
    model: str
    tool_name: str
    latency_ms: float
    attempts: int
    stop_reason: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------


def _elapsed_ms(started_at: float) -> float:
    """Compute non-negative elapsed milliseconds from a perf_counter timestamp."""
    return round(max(0.0, (time.perf_counter() - started_at) * 1000.0), 2)


def _redact_secret(text: str, secret: Optional[str]) -> str:
    """Remove any accidental occurrence of the API key from error strings."""
    if secret and secret in text:
        return text.replace(secret, "[REDACTED]")
    return text


def _extract_status_code(exc: BaseException) -> Optional[int]:
    """Extract integer HTTP status code from an exception if present."""
    status = getattr(exc, "status_code", None)
    return status if isinstance(status, int) else None


def _is_timeout_error(exc: BaseException) -> bool:
    """Return True if exception represents a request timeout."""
    return isinstance(exc, (TimeoutError, asyncio.TimeoutError, anthropic.APITimeoutError))


def _is_retryable_error(exc: BaseException) -> bool:
    """Return True only for transient errors safe to retry."""
    if _is_timeout_error(exc):
        return True
    if isinstance(
        exc,
        (
            anthropic.APIConnectionError,
            anthropic.RateLimitError,
            anthropic.InternalServerError,
        ),
    ):
        return True
    if isinstance(exc, anthropic.APIStatusError):
        status = _extract_status_code(exc)
        return status is not None and (status in _RETRYABLE_STATUS_CODES or status >= 500)
    return False


def _block_attr(block: Any, key: str, default: Any = None) -> Any:
    """Read a field from either an SDK object or a plain dict block."""
    if isinstance(block, dict):
        return block.get(key, default)
    return getattr(block, key, default)


def _extract_usage_tokens(response: Any) -> tuple[Optional[int], Optional[int]]:
    """Extract input/output token counts from a Claude message response."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return None, None
    input_tokens = _block_attr(usage, "input_tokens")
    output_tokens = _block_attr(usage, "output_tokens")
    return (
        input_tokens if isinstance(input_tokens, int) else None,
        output_tokens if isinstance(output_tokens, int) else None,
    )


def _extract_tool_input(
    response: Any,
    expected_tool_name: str,
    *,
    model: str,
    attempts: int,
    latency_ms: float,
) -> dict[str, Any]:
    """Locate and validate the expected ``tool_use`` block from a Claude response."""
    content = getattr(response, "content", None)
    if not isinstance(content, (list, tuple)) or not content:
        raise ClaudeResponseError(
            f"Claude response contained no content blocks for tool '{expected_tool_name}'.",
            model=model,
            tool_name=expected_tool_name,
            attempts=attempts,
            latency_ms=latency_ms,
        )

    tool_blocks = [block for block in content if _block_attr(block, "type") == "tool_use"]
    if not tool_blocks:
        raise ClaudeResponseError(
            f"Claude response did not contain a tool_use block for '{expected_tool_name}'.",
            model=model,
            tool_name=expected_tool_name,
            attempts=attempts,
            latency_ms=latency_ms,
        )

    matching_block = next(
        (block for block in tool_blocks if _block_attr(block, "name") == expected_tool_name),
        None,
    )
    if matching_block is None:
        found_names = [str(_block_attr(block, "name", "<unknown>")) for block in tool_blocks]
        raise ClaudeResponseError(
            f"Expected tool_use '{expected_tool_name}', got {found_names!r}.",
            model=model,
            tool_name=expected_tool_name,
            attempts=attempts,
            latency_ms=latency_ms,
        )

    tool_input = _block_attr(matching_block, "input")
    if not isinstance(tool_input, dict):
        raise ClaudeResponseError(
            f"Tool '{expected_tool_name}' input must be a JSON object (dict), "
            f"got {type(tool_input).__name__}.",
            model=model,
            tool_name=expected_tool_name,
            attempts=attempts,
            latency_ms=latency_ms,
        )

    return tool_input


def _validate_prompt(value: str, field_name: str) -> str:
    """Ensure a prompt string is non-empty and not whitespace-only."""
    if not isinstance(value, str) or not value.strip():
        raise ClaudeInputError(f"{field_name} must be a non-empty string.")
    return value


# ---------------------------------------------------------------------------
# Async Claude Client
# ---------------------------------------------------------------------------


class ClaudeClient:
    """Async wrapper around ``anthropic.AsyncAnthropic`` for strict tool_use calls."""

    def __init__(
        self,
        config: Optional[AIConfig] = None,
        *,
        anthropic_client: Optional[Any] = None,
        client_factory: Optional[Callable[[str], Any]] = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: float = DEFAULT_RETRY_BACKOFF_SECONDS,
        sleep_fn: Optional[Callable[[float], Awaitable[None]]] = None,
    ) -> None:
        self._config = config if config is not None else get_ai_config()

        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
            raise ClaudeConfigurationError("max_retries must be an integer >= 0.")
        if (
            isinstance(retry_backoff_seconds, bool)
            or not isinstance(retry_backoff_seconds, (int, float))
            or not math.isfinite(retry_backoff_seconds)
            or retry_backoff_seconds < 0
        ):
            raise ClaudeConfigurationError(
                "retry_backoff_seconds must be a finite number >= 0."
            )

        self._max_retries = max_retries
        self._retry_backoff_seconds = float(retry_backoff_seconds)
        self._sleep = sleep_fn if sleep_fn is not None else asyncio.sleep
        self._closed = False

        if anthropic_client is not None:
            self._client = anthropic_client
            self._owns_client = False
        else:
            api_key = self._config.resolved_api_key
            if not api_key:
                raise ClaudeConfigurationError(
                    "DEEPSEEK_API_KEY / ANTHROPIC_API_KEY is missing or empty. "
                    "Set DEEPSEEK_API_KEY or ANTHROPIC_API_KEY in the environment."
                )
            if client_factory is not None:
                self._client = client_factory(api_key)
            else:
                client_kwargs: dict[str, Any] = {
                    "api_key": api_key,
                    "timeout": self._config.ai_timeout_seconds,
                    "max_retries": 0,
                }
                if self._config.resolved_base_url:
                    client_kwargs["base_url"] = self._config.resolved_base_url
                self._client = anthropic.AsyncAnthropic(**client_kwargs)
            self._owns_client = True

    @property
    def config(self) -> AIConfig:
        """Return immutable ``AIConfig`` used by this client."""
        return self._config

    def __repr__(self) -> str:
        """Safe representation that never exposes ``ANTHROPIC_API_KEY``."""
        return (
            f"ClaudeClient(delta_model={self._config.claude_delta_model!r}, "
            f"summary_model={self._config.claude_summary_model!r}, "
            f"timeout_seconds={self._config.ai_timeout_seconds}, "
            f"max_retries={self._max_retries})"
        )

    async def close(self) -> None:
        """Close the underlying SDK client if owned by this ``ClaudeClient``."""
        if self._closed:
            return
        self._closed = True
        if not self._owns_client:
            return
        close_fn = getattr(self._client, "close", None)
        if callable(close_fn):
            result = close_fn()
            if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
                await result

    async def __aenter__(self) -> ClaudeClient:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    async def invoke_tool(
        self,
        *,
        model: str,
        tool_name: str,
        tool_description: str,
        input_schema: dict[str, Any],
        response_model: type[TModel],
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float = 0.0,
    ) -> ClaudeToolResponse[TModel]:
        """Call Claude Messages API forcing a specific ``tool_use`` JSON schema."""
        _validate_prompt(system_prompt, "system_prompt")
        _validate_prompt(user_prompt, "user_prompt")
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
            raise ClaudeInputError("max_tokens must be a positive integer.")

        timeout_seconds = self._config.ai_timeout_seconds
        max_attempts = self._max_retries + 1
        started_at = time.perf_counter()

        request_kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
            "tools": [
                {
                    "name": tool_name,
                    "description": tool_description,
                    "input_schema": input_schema,
                }
            ],
            "tool_choice": {"type": "tool", "name": tool_name},
            "timeout": timeout_seconds,
        }
        # Yeni anthropic SDK sürümlerinde `temperature` üst düzey kwarg olarak kaldırıldığı için
        # `messages.create(...)` çağrısına doğrudan `temperature` geçmiyoruz.
        # DeepSeek modelleri (deepseek-flash / deepseek-v4-pro) varsayılan olarak thinking modunda
        # açılır ve thinking modunda `tool_choice: {"type": "tool", ...}` HTTP 400 döndürür.
        # `extra_body` ile non-thinking moda çekip temperature'ı JSON gövdesinde gönderiyoruz.
        if self._config.is_deepseek or model.lower().startswith("deepseek"):
            request_kwargs["extra_body"] = {
                "thinking": {"type": "disabled"},
                "temperature": temperature,
            }

        last_exc: Optional[BaseException] = None

        for attempt in range(1, max_attempts + 1):
            try:
                response = await asyncio.wait_for(
                    self._client.messages.create(**request_kwargs),
                    timeout=timeout_seconds,
                )
            except BaseException as exc:  # noqa: BLE001
                if isinstance(exc, (KeyboardInterrupt, SystemExit, asyncio.CancelledError)):
                    raise

                latency_ms = _elapsed_ms(started_at)
                status_code = _extract_status_code(exc)
                retryable = _is_retryable_error(exc)

                safe_exc_detail = _redact_secret(
                    str(exc),
                    self._config.resolved_api_key,
                )[:300]
                logger.warning(
                    "claude_call_error model=%s tool_name=%s attempt=%d/%d "
                    "latency_ms=%.2f retryable=%s status_code=%s error_type=%s detail=%s",
                    model,
                    tool_name,
                    attempt,
                    max_attempts,
                    latency_ms,
                    retryable,
                    status_code,
                    type(exc).__name__,
                    safe_exc_detail,
                )

                if not retryable:
                    safe_detail = _redact_secret(
                        type(exc).__name__,
                        self._config.resolved_api_key,
                    )
                    raise ClaudeAPIError(
                        f"Non-retryable Claude API error ({safe_detail}, "
                        f"status_code={status_code}) for tool '{tool_name}'.",
                        model=model,
                        tool_name=tool_name,
                        attempts=attempt,
                        latency_ms=latency_ms,
                        status_code=status_code,
                    ) from exc

                last_exc = exc
                if attempt < max_attempts:
                    delay = self._retry_backoff_seconds * (2 ** (attempt - 1))
                    if delay > 0:
                        await self._sleep(delay)
                    continue

                if _is_timeout_error(exc):
                    raise ClaudeTimeoutError(
                        f"Claude API request timed out after {attempt} attempt(s) "
                        f"for tool '{tool_name}'.",
                        model=model,
                        tool_name=tool_name,
                        attempts=attempt,
                        latency_ms=latency_ms,
                        status_code=status_code,
                    ) from exc

                raise ClaudeTransientError(
                    f"Claude API transient error ({type(exc).__name__}, "
                    f"status_code={status_code}) persisted after {attempt} attempt(s) "
                    f"for tool '{tool_name}'.",
                    model=model,
                    tool_name=tool_name,
                    attempts=attempt,
                    latency_ms=latency_ms,
                    status_code=status_code,
                ) from exc

            latency_ms = _elapsed_ms(started_at)
            tool_input = _extract_tool_input(
                response,
                tool_name,
                model=model,
                attempts=attempt,
                latency_ms=latency_ms,
            )

            try:
                parsed = response_model.model_validate(tool_input)
            except ValidationError as exc:
                logger.warning(
                    "claude_call_validation_error model=%s tool_name=%s attempt=%d/%d "
                    "latency_ms=%.2f error_type=%s error_count=%d",
                    model,
                    tool_name,
                    attempt,
                    max_attempts,
                    latency_ms,
                    type(exc).__name__,
                    exc.error_count(),
                )
                raise ClaudeValidationError(
                    f"Tool '{tool_name}' output failed {response_model.__name__} "
                    f"validation ({exc.error_count()} error(s)).",
                    model=model,
                    tool_name=tool_name,
                    attempts=attempt,
                    latency_ms=latency_ms,
                ) from exc

            input_tokens, output_tokens = _extract_usage_tokens(response)
            stop_reason = getattr(response, "stop_reason", None)
            if not isinstance(stop_reason, str):
                stop_reason = None

            logger.info(
                "claude_call_success model=%s tool_name=%s attempt=%d/%d "
                "latency_ms=%.2f stop_reason=%s input_tokens=%s output_tokens=%s",
                model,
                tool_name,
                attempt,
                max_attempts,
                latency_ms,
                stop_reason,
                input_tokens,
                output_tokens,
            )

            return ClaudeToolResponse(
                data=parsed,
                model=model,
                tool_name=tool_name,
                latency_ms=latency_ms,
                attempts=attempt,
                stop_reason=stop_reason,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )

        # Defensive fallback (loop always returns or raises above).
        raise ClaudeTransientError(
            f"Claude API call failed for tool '{tool_name}'.",
            model=model,
            tool_name=tool_name,
            attempts=max_attempts,
            latency_ms=_elapsed_ms(started_at),
        ) from last_exc

    async def generate_graph_delta(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = DEFAULT_DELTA_MAX_TOKENS,
        temperature: float = 0.0,
    ) -> ClaudeToolResponse[GraphDeltaResult]:
        """Generate a validated ``GraphDeltaResult`` using ``claude_delta_model``."""
        return await self.invoke_tool(
            model=self._config.claude_delta_model,
            tool_name=GRAPH_DELTA_TOOL_NAME,
            tool_description=GRAPH_DELTA_TOOL_DESCRIPTION,
            input_schema=get_graph_delta_tool_schema(),
            response_model=GraphDeltaResult,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            temperature=temperature,
        )

    async def generate_meeting_summary(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = DEFAULT_SUMMARY_MAX_TOKENS,
        temperature: float = 0.2,
    ) -> ClaudeToolResponse[MeetingSummaryResult]:
        """Generate a validated ``MeetingSummaryResult`` using ``claude_summary_model``."""
        return await self.invoke_tool(
            model=self._config.claude_summary_model,
            tool_name=MEETING_SUMMARY_TOOL_NAME,
            tool_description=MEETING_SUMMARY_TOOL_DESCRIPTION,
            input_schema=get_meeting_summary_tool_schema(),
            response_model=MeetingSummaryResult,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            temperature=temperature,
        )
