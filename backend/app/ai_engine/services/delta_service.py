"""End-to-end graph delta orchestration service for the Whiteboard-Live AI engine.

Orchestrates the full incremental diagram update pipeline:

1. Validate caller inputs (``current_graph``, ``new_utterance``, ``speaker_name``,
   ``recent_context``).
2. Run deterministic ``CommandParser`` pre-filter; short-circuit noise/chitchat
   directly to ``GraphDeltaResult(intent="chitchat", operations=[])`` without
   calling Claude.
3. Build token-efficient Turkish system & user prompts via
   ``prompts.graph_delta`` (stripping ``position`` and visual metadata while
   preserving ``pinned: true`` and full node/edge state).
4. Call ``ClaudeClient.generate_graph_delta`` (using ``AIConfig.claude_delta_model``)
   and validate the structured ``GraphDeltaResult`` with Pydantic v2.
5. Sanitize and verify patch consistency against ``current_graph`` via
   ``GraphPatchValidator``.
6. On any transient API error, timeout, response/validation error, or unexpected
   LLM failure, return a safe empty ``GraphDeltaResult(intent="chitchat",
   operations=[], reasoning="fallback:<reason>")`` without crashing the app.

All logs emit strictly KVKK-safe technical metrics (never raw speech, speaker
names, or diagram labels).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional, Union

from pydantic import BaseModel, ValidationError

from app.ai_engine.client import (
    DEFAULT_DELTA_MAX_TOKENS,
    ClaudeAPIError,
    ClaudeClient,
    ClaudeClientError,
    ClaudeConfigurationError,
    ClaudeResponseError,
    ClaudeTimeoutError,
    ClaudeToolResponse,
    ClaudeTransientError,
    ClaudeValidationError,
)
from app.ai_engine.config import AIConfig, get_ai_config
from app.ai_engine.prompts.graph_delta import (
    DEFAULT_MAX_CONTEXT_MESSAGES,
    PromptBuildError,
    build_graph_delta_prompts,
    serialize_graph_for_prompt,
)
from app.ai_engine.schemas import GraphDeltaResult, GraphState
from app.ai_engine.services.command_parser import (
    CommandParseError,
    CommandParser,
    CommandParseResult,
)
from app.ai_engine.services.validator import (
    GraphPatchValidator,
    PatchValidationError,
    PatchValidationResult,
)

logger = logging.getLogger(__name__)

# Machine-readable, KVKK-safe fallback reason codes
FALLBACK_TIMEOUT = "timeout"
FALLBACK_TRANSIENT_ERROR = "transient_error"
FALLBACK_VALIDATION_ERROR = "validation_error"
FALLBACK_RESPONSE_ERROR = "response_error"
FALLBACK_API_ERROR = "api_error"
FALLBACK_UNEXPECTED_ERROR = "unexpected_error"


class DeltaServiceInputError(ValueError):
    """Raised when caller-provided arguments to ``DeltaService`` are invalid."""


@dataclass(frozen=True)
class DeltaExecutionResult:
    """Full execution outcome and KVKK-safe telemetry from ``DeltaService``."""

    delta: GraphDeltaResult
    used_llm: bool
    latency_ms: float
    parse_result: CommandParseResult
    validation: Optional[PatchValidationResult] = None
    fallback_reason: Optional[str] = None
    model: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None


def _elapsed_ms(started_at: float) -> float:
    """Compute non-negative elapsed milliseconds from a perf_counter timestamp."""
    return round(max(0.0, (time.perf_counter() - started_at) * 1000.0), 2)


def _build_fallback_delta(reason: str) -> GraphDeltaResult:
    """Return a safe empty ``GraphDeltaResult`` for degraded LLM responses."""
    return GraphDeltaResult(
        intent="chitchat",
        operations=[],
        reasoning=f"fallback:{reason}",
    )


def _validate_caller_inputs(
    current_graph: Union[GraphState, BaseModel, dict[str, Any]],
    new_utterance: str,
    speaker_name: str,
    recent_context: Optional[Sequence[str]],
    max_context_messages: int,
) -> tuple[str, list[str]]:
    """Validate top-level caller arguments before pre-filtering or LLM calls.

    Raises:
        DeltaServiceInputError: When any argument has an invalid type or schema.
    """
    if not isinstance(new_utterance, str):
        raise DeltaServiceInputError(
            f"new_utterance must be a str (got {type(new_utterance).__name__})."
        )

    if not isinstance(speaker_name, str) or not speaker_name.strip():
        raise DeltaServiceInputError("speaker_name must be a non-empty string.")
    cleaned_speaker = speaker_name.strip()

    if (
        isinstance(max_context_messages, bool)
        or not isinstance(max_context_messages, int)
        or max_context_messages < 0
    ):
        raise DeltaServiceInputError("max_context_messages must be an integer >= 0.")

    cleaned_context: list[str] = []
    if recent_context is not None:
        if isinstance(recent_context, (str, bytes, dict)) or not isinstance(
            recent_context, Sequence
        ):
            raise DeltaServiceInputError(
                "recent_context must be a sequence of strings or None "
                f"(got {type(recent_context).__name__})."
            )
        for idx, item in enumerate(recent_context):
            if not isinstance(item, str):
                raise DeltaServiceInputError(
                    f"recent_context[{idx}] must be a str (got {type(item).__name__})."
                )
            stripped = item.strip()
            if stripped:
                cleaned_context.append(stripped)

    try:
        serialize_graph_for_prompt(current_graph)
    except PromptBuildError as exc:
        raise DeltaServiceInputError(str(exc)) from exc

    return cleaned_speaker, cleaned_context


def _classify_llm_error(exc: BaseException) -> str:
    """Map an LLM/client exception to a machine-readable fallback reason code."""
    if isinstance(exc, (ClaudeTimeoutError, TimeoutError, asyncio.TimeoutError)):
        return FALLBACK_TIMEOUT
    if isinstance(exc, ClaudeTransientError):
        return FALLBACK_TRANSIENT_ERROR
    if isinstance(exc, (ClaudeValidationError, ValidationError)):
        return FALLBACK_VALIDATION_ERROR
    if isinstance(exc, ClaudeResponseError):
        return FALLBACK_RESPONSE_ERROR
    if isinstance(exc, (ClaudeAPIError, ClaudeConfigurationError, ClaudeClientError)):
        return FALLBACK_API_ERROR
    return FALLBACK_UNEXPECTED_ERROR


def _coerce_llm_response(
    raw_response: Any,
) -> tuple[GraphDeltaResult, Optional[str], Optional[int], Optional[int]]:
    """Extract and Pydantic-validate ``GraphDeltaResult`` from a client return value."""
    model_name: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None

    if isinstance(raw_response, ClaudeToolResponse):
        payload = raw_response.data
        model_name = raw_response.model
        input_tokens = raw_response.input_tokens
        output_tokens = raw_response.output_tokens
    else:
        payload = raw_response

    if isinstance(payload, GraphDeltaResult):
        return payload.model_copy(deep=True), model_name, input_tokens, output_tokens
    if isinstance(payload, BaseModel):
        validated = GraphDeltaResult.model_validate(payload.model_dump(by_alias=True))
        return validated, model_name, input_tokens, output_tokens
    if isinstance(payload, dict):
        validated = GraphDeltaResult.model_validate(payload)
        return validated, model_name, input_tokens, output_tokens

    raise ClaudeResponseError(
        f"Unexpected delta response type from client: {type(payload).__name__}."
    )


class DeltaService:
    """Async orchestrator for real-time incremental graph delta generation."""

    def __init__(
        self,
        *,
        client: Optional[Any] = None,
        config: Optional[AIConfig] = None,
        command_parser: Optional[CommandParser] = None,
        validator: Optional[GraphPatchValidator] = None,
        include_few_shot: bool = True,
        max_context_messages: int = DEFAULT_MAX_CONTEXT_MESSAGES,
        max_tokens: int = DEFAULT_DELTA_MAX_TOKENS,
        temperature: float = 0.0,
    ) -> None:
        if not isinstance(include_few_shot, bool):
            raise DeltaServiceInputError("include_few_shot must be a bool.")
        if (
            isinstance(max_context_messages, bool)
            or not isinstance(max_context_messages, int)
            or max_context_messages < 0
        ):
            raise DeltaServiceInputError("max_context_messages must be an integer >= 0.")
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
            raise DeltaServiceInputError("max_tokens must be a positive integer.")

        self._config = config if config is not None else get_ai_config()
        self._client = client
        self._owns_client = False
        self._closed = False
        self._command_parser = command_parser if command_parser is not None else CommandParser()
        self._validator = validator if validator is not None else GraphPatchValidator()
        self._include_few_shot = include_few_shot
        self._max_context_messages = max_context_messages
        self._max_tokens = max_tokens
        self._temperature = float(temperature)

    @property
    def config(self) -> AIConfig:
        """Return immutable ``AIConfig`` used by this service."""
        return self._config

    def _get_or_create_client(self) -> Any:
        """Return injected client or lazily construct a ``ClaudeClient``."""
        if self._client is None:
            self._client = ClaudeClient(config=self._config)
            self._owns_client = True
        return self._client

    async def close(self) -> None:
        """Close the underlying ``ClaudeClient`` if owned by this service."""
        if self._closed:
            return
        self._closed = True
        if not self._owns_client or self._client is None:
            return
        close_fn = getattr(self._client, "close", None)
        if callable(close_fn):
            result = close_fn()
            if asyncio.iscoroutine(result):
                await result

    async def __aenter__(self) -> DeltaService:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    async def generate_graph_delta_detailed(
        self,
        current_graph: Union[GraphState, BaseModel, dict[str, Any]],
        new_utterance: str,
        speaker_name: str,
        recent_context: Optional[Sequence[str]] = None,
    ) -> DeltaExecutionResult:
        """Run the full delta pipeline and return ``DeltaExecutionResult`` with telemetry."""
        started_at = time.perf_counter()

        cleaned_speaker, cleaned_context = _validate_caller_inputs(
            current_graph=current_graph,
            new_utterance=new_utterance,
            speaker_name=speaker_name,
            recent_context=recent_context,
            max_context_messages=self._max_context_messages,
        )

        try:
            parse_result = self._command_parser.parse(new_utterance)
        except CommandParseError as exc:
            raise DeltaServiceInputError(str(exc)) from exc

        if parse_result.should_skip_llm:
            short_circuit = parse_result.short_circuit_result or GraphDeltaResult(
                intent="chitchat",
                operations=[],
                reasoning=f"pre_filter:{parse_result.reason}",
            )
            latency_ms = _elapsed_ms(started_at)
            logger.info(
                "delta_service_short_circuit reason=%s char_len=%d word_count=%d latency_ms=%.2f",
                parse_result.reason,
                parse_result.char_len,
                parse_result.word_count,
                latency_ms,
            )
            return DeltaExecutionResult(
                delta=short_circuit,
                used_llm=False,
                latency_ms=latency_ms,
                parse_result=parse_result,
            )

        try:
            prompts = build_graph_delta_prompts(
                current_graph=current_graph,
                new_utterance=parse_result.cleaned_text,
                speaker_name=cleaned_speaker,
                recent_context=cleaned_context,
                include_few_shot=self._include_few_shot,
                max_context_messages=self._max_context_messages,
            )
        except PromptBuildError as exc:
            raise DeltaServiceInputError(str(exc)) from exc

        try:
            client = self._get_or_create_client()
            raw_response = await client.generate_graph_delta(
                system_prompt=prompts.system_prompt,
                user_prompt=prompts.user_prompt,
                max_tokens=self._max_tokens,
                temperature=self._temperature,
            )
            raw_delta, model_name, input_tokens, output_tokens = _coerce_llm_response(
                raw_response
            )
        except BaseException as exc:  # noqa: BLE001
            if isinstance(exc, (KeyboardInterrupt, SystemExit, asyncio.CancelledError)):
                raise
            reason = _classify_llm_error(exc)
            latency_ms = _elapsed_ms(started_at)
            status_code = getattr(exc, "status_code", None)
            logger.warning(
                "delta_service_fallback reason=%s error_type=%s status_code=%s latency_ms=%.2f",
                reason,
                type(exc).__name__,
                status_code,
                latency_ms,
            )
            return DeltaExecutionResult(
                delta=_build_fallback_delta(reason),
                used_llm=True,
                latency_ms=latency_ms,
                parse_result=parse_result,
                fallback_reason=reason,
                model=self._config.claude_delta_model,
            )

        try:
            validated = self._validator.validate_delta(current_graph, raw_delta)
        except PatchValidationError as exc:
            latency_ms = _elapsed_ms(started_at)
            logger.warning(
                "delta_service_fallback reason=%s error_type=%s latency_ms=%.2f",
                FALLBACK_VALIDATION_ERROR,
                type(exc).__name__,
                latency_ms,
            )
            return DeltaExecutionResult(
                delta=_build_fallback_delta(FALLBACK_VALIDATION_ERROR),
                used_llm=True,
                latency_ms=latency_ms,
                parse_result=parse_result,
                fallback_reason=FALLBACK_VALIDATION_ERROR,
                model=model_name or self._config.claude_delta_model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )

        latency_ms = _elapsed_ms(started_at)
        logger.info(
            "delta_service_success intent=%s ops=%d dropped=%d adjusted=%d "
            "generated=%d latency_ms=%.2f model=%s",
            validated.delta.intent,
            len(validated.delta.operations),
            validated.validation.dropped_count,
            validated.validation.adjusted_count,
            validated.validation.generated_count,
            latency_ms,
            model_name or self._config.claude_delta_model,
        )

        return DeltaExecutionResult(
            delta=validated.delta,
            used_llm=True,
            latency_ms=latency_ms,
            parse_result=parse_result,
            validation=validated.validation,
            fallback_reason=None,
            model=model_name or self._config.claude_delta_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

    async def generate_graph_delta(
        self,
        current_graph: Union[GraphState, BaseModel, dict[str, Any]],
        new_utterance: str,
        speaker_name: str,
        recent_context: Optional[Sequence[str]] = None,
    ) -> GraphDeltaResult:
        """Generate a validated ``GraphDeltaResult`` compatible with ``RealLLMService``."""
        execution = await self.generate_graph_delta_detailed(
            current_graph=current_graph,
            new_utterance=new_utterance,
            speaker_name=speaker_name,
            recent_context=recent_context,
        )
        return execution.delta
