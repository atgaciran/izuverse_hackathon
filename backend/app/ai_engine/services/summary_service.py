"""End-to-end meeting summary, action items, and deterministic Mermaid service.

Orchestrates:
1. Input validation and coercion of ``final_graph`` and ``full_transcript``.
2. Deterministic ``flowchart TD`` Mermaid generation directly from ``final_graph``
   (always used as the authoritative ``mermaid_code`` to guarantee syntax safety
   and 1:1 consistency with the final whiteboard diagram).
3. Empty-session short-circuit when both graph and transcript are empty (no API
   call needed).
4. Prompt construction via ``prompts.meeting_summary`` and Claude API call via
   ``ClaudeClient.generate_meeting_summary`` (``claude-sonnet-5-5`` by default).
5. Pydantic v2 validation into ``MeetingSummaryResult`` and graceful graph-based
   deterministic fallback on transient API, timeout, response, or validation
   failures without crashing the application.

All logs emit strictly KVKK-safe technical metrics (never raw transcript text,
speaker names, or diagram labels).
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional, Union

from pydantic import BaseModel, ValidationError

from app.ai_engine.client import (
    DEFAULT_SUMMARY_MAX_TOKENS,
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
from app.ai_engine.prompts.meeting_summary import (
    SummaryPromptBuildError,
    build_meeting_summary_prompts,
    serialize_transcript_for_prompt,
)
from app.ai_engine.schemas import GraphNode, GraphState, MeetingSummaryResult

logger = logging.getLogger(__name__)

# Machine-readable, KVKK-safe fallback / short-circuit reason codes
SUMMARY_REASON_EMPTY_SESSION = "empty_session"
SUMMARY_FALLBACK_TIMEOUT = "timeout"
SUMMARY_FALLBACK_TRANSIENT_ERROR = "transient_error"
SUMMARY_FALLBACK_VALIDATION_ERROR = "validation_error"
SUMMARY_FALLBACK_RESPONSE_ERROR = "response_error"
SUMMARY_FALLBACK_API_ERROR = "api_error"
SUMMARY_FALLBACK_UNEXPECTED_ERROR = "unexpected_error"

_MERMAID_ID_INVALID_RE = re.compile(r"[^A-Za-z0-9_]+")
_WHITESPACE_RE = re.compile(r"\s+")

_MERMAID_LABEL_TRANSLATION = str.maketrans(
    {
        "&": "&amp;",
        "#": "&#35;",
        '"': "&quot;",
        "<": "&lt;",
        ">": "&gt;",
        "[": "&#91;",
        "]": "&#93;",
        "(": "&#40;",
        ")": "&#41;",
        "{": "&#123;",
        "}": "&#125;",
        "|": "&#124;",
        ";": "&#59;",
        "`": "&#96;",
    }
)

_NODE_TYPE_TURKISH_LABELS: dict[str, str] = {
    "start": "Başlangıç",
    "process": "İşlem",
    "decision": "Karar",
    "actor": "Aktör/Sistem",
    "note": "Not",
    "end": "Bitiş",
}


class SummaryServiceInputError(ValueError):
    """Raised when caller-provided arguments to ``SummaryService`` are invalid."""


@dataclass(frozen=True)
class SummaryExecutionResult:
    """Full execution outcome and KVKK-safe telemetry from ``SummaryService``."""

    summary: MeetingSummaryResult
    used_llm: bool
    latency_ms: float
    fallback_reason: Optional[str] = None
    model: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None


# ---------------------------------------------------------------------------
# Deterministic Mermaid Generator
# ---------------------------------------------------------------------------


def _coerce_graph_state(
    final_graph: Union[GraphState, BaseModel, dict[str, Any]],
) -> GraphState:
    """Validate and copy ``final_graph`` into ``schemas.GraphState``."""
    if isinstance(final_graph, GraphState):
        return final_graph.model_copy(deep=True)
    if isinstance(final_graph, BaseModel):
        try:
            return GraphState.model_validate(final_graph.model_dump(by_alias=True))
        except ValidationError as exc:
            raise SummaryServiceInputError(
                f"final_graph failed GraphState validation ({exc.error_count()} error(s))."
            ) from exc
    if isinstance(final_graph, dict):
        try:
            return GraphState.model_validate(final_graph)
        except ValidationError as exc:
            raise SummaryServiceInputError(
                f"final_graph dict failed GraphState validation ({exc.error_count()} error(s))."
            ) from exc
    raise SummaryServiceInputError(
        f"final_graph must be a GraphState, BaseModel, or dict (got {type(final_graph).__name__})."
    )


def sanitize_mermaid_label(text: str) -> str:
    """Sanitize a node or edge label so it cannot break Mermaid ``flowchart TD`` syntax."""
    collapsed = _WHITESPACE_RE.sub(" ", text).strip()
    if not collapsed:
        return "Adım"
    return collapsed.translate(_MERMAID_LABEL_TRANSLATION)


def _sanitize_mermaid_id(raw_id: str, used_ids: set[str]) -> str:
    """Convert an arbitrary node ID into a unique, Mermaid-safe identifier."""
    cleaned = _MERMAID_ID_INVALID_RE.sub("_", raw_id.strip()).strip("_")
    if not cleaned:
        cleaned = "node"
    if cleaned[0].isdigit():
        cleaned = f"n_{cleaned}"

    candidate = cleaned
    suffix = 2
    while candidate in used_ids:
        candidate = f"{cleaned}_{suffix}"
        suffix += 1
    used_ids.add(candidate)
    return candidate


def _format_mermaid_node(node_id: str, node: GraphNode) -> str:
    """Render a single ``GraphNode`` using the agreed Mermaid shape mapping."""
    safe_label = sanitize_mermaid_label(node.label)
    if node.type in ("start", "end"):
        return f'    {node_id}(["{safe_label}"])'
    if node.type == "decision":
        return f'    {node_id}{{"{safe_label}"}}'
    if node.type == "actor":
        return f'    {node_id}[["{safe_label}"]]'
    if node.type == "note":
        return f'    {node_id}("{safe_label}")'
    # Default: process
    return f'    {node_id}["{safe_label}"]'


def generate_deterministic_mermaid(
    final_graph: Union[GraphState, BaseModel, dict[str, Any]],
) -> str:
    """Deterministically generate a syntax-safe ``flowchart TD`` Mermaid diagram.

    Shape mapping:
    - ``start`` / ``end`` -> ``(["..."])``
    - ``process`` -> ``["..."]``
    - ``decision`` -> ``{"..."}``
    - ``actor`` -> ``[["..."]]``
    - ``note`` -> ``("...")``
    """
    graph = _coerce_graph_state(final_graph)

    if not graph.nodes:
        return 'flowchart TD\n    n_empty(["Henüz diyagram düğümü yok"])'

    lines: list[str] = ["flowchart TD"]
    used_ids: set[str] = set()
    id_map: dict[str, str] = {}

    for node in graph.nodes:
        mermaid_id = _sanitize_mermaid_id(node.id, used_ids)
        id_map[node.id] = mermaid_id
        lines.append(_format_mermaid_node(mermaid_id, node))

    for edge in graph.edges:
        src_id = id_map.get(edge.source)
        tgt_id = id_map.get(edge.target)
        if src_id is None or tgt_id is None:
            continue
        if edge.label is not None and edge.label.strip():
            safe_edge_label = sanitize_mermaid_label(edge.label)
            lines.append(f'    {src_id} -->|"{safe_edge_label}"| {tgt_id}')
        else:
            lines.append(f"    {src_id} --> {tgt_id}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Internal Helpers & Fallback Builders
# ---------------------------------------------------------------------------


def _elapsed_ms(started_at: float) -> float:
    return round(max(0.0, (time.perf_counter() - started_at) * 1000.0), 2)


def _classify_llm_error(exc: BaseException) -> str:
    if isinstance(exc, (ClaudeTimeoutError, TimeoutError, asyncio.TimeoutError)):
        return SUMMARY_FALLBACK_TIMEOUT
    if isinstance(exc, ClaudeTransientError):
        return SUMMARY_FALLBACK_TRANSIENT_ERROR
    if isinstance(exc, (ClaudeValidationError, ValidationError)):
        return SUMMARY_FALLBACK_VALIDATION_ERROR
    if isinstance(exc, ClaudeResponseError):
        return SUMMARY_FALLBACK_RESPONSE_ERROR
    if isinstance(exc, (ClaudeAPIError, ClaudeConfigurationError, ClaudeClientError)):
        return SUMMARY_FALLBACK_API_ERROR
    return SUMMARY_FALLBACK_UNEXPECTED_ERROR


def _coerce_summary_response(
    raw_response: Any,
) -> tuple[MeetingSummaryResult, Optional[str], Optional[int], Optional[int]]:
    """Extract and Pydantic-validate ``MeetingSummaryResult`` from client output."""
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

    if isinstance(payload, MeetingSummaryResult):
        return payload.model_copy(deep=True), model_name, input_tokens, output_tokens
    if isinstance(payload, BaseModel):
        validated = MeetingSummaryResult.model_validate(payload.model_dump(by_alias=True))
        return validated, model_name, input_tokens, output_tokens
    if isinstance(payload, dict):
        validated = MeetingSummaryResult.model_validate(payload)
        return validated, model_name, input_tokens, output_tokens

    raise ClaudeResponseError(
        f"Unexpected summary response type from client: {type(payload).__name__}."
    )


def _build_empty_session_summary(mermaid_code: str) -> MeetingSummaryResult:
    """Return deterministic summary when both graph and transcript are empty."""
    return MeetingSummaryResult(
        summary_md=(
            "## Toplantı Özeti\n"
            "Bu oturumda henüz bir diyagram düğümü veya konuşma kaydı bulunmamaktadır."
        ),
        action_items=[],
        mermaid_code=mermaid_code,
    )


def _build_fallback_summary(
    graph: GraphState,
    transcript_count: int,
    mermaid_code: str,
) -> MeetingSummaryResult:
    """Return a deterministic graph-based fallback summary when Claude fails."""
    lines = [
        "## Toplantı Özeti (Otomatik Diyagram Özeti)",
        (
            f"- Oturumda toplam **{len(graph.nodes)}** düğüm, "
            f"**{len(graph.edges)}** bağlantı ve **{transcript_count}** konuşma kaydı işlendi."
        ),
    ]
    if graph.nodes:
        type_counts = Counter(node.type for node in graph.nodes)
        breakdown = ", ".join(
            f"{_NODE_TYPE_TURKISH_LABELS.get(node_type, node_type)}: {count}"
            for node_type, count in type_counts.items()
        )
        lines.append(f"- Düğüm dağılımı: {breakdown}.")
        step_labels = ", ".join(node.label for node in graph.nodes[:8])
        if len(graph.nodes) > 8:
            step_labels += f" (+{len(graph.nodes) - 8} adım)"
        lines.append(f"- Ana adımlar: {step_labels}.")

    lines.append(
        "- *Not: Yapay zekâ özet servisine geçici olarak erişilemediği için "
        "diyagram durumundan otomatik özet oluşturuldu.*"
    )

    return MeetingSummaryResult(
        summary_md="\n".join(lines),
        action_items=[],
        mermaid_code=mermaid_code,
    )


# ---------------------------------------------------------------------------
# Summary Service
# ---------------------------------------------------------------------------


class SummaryService:
    """Async orchestrator for end-of-session meeting summaries and Mermaid export."""

    def __init__(
        self,
        *,
        client: Optional[Any] = None,
        config: Optional[AIConfig] = None,
        max_tokens: int = DEFAULT_SUMMARY_MAX_TOKENS,
        temperature: float = 0.2,
    ) -> None:
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
            raise SummaryServiceInputError("max_tokens must be a positive integer.")

        self._config = config if config is not None else get_ai_config()
        self._client = client
        self._owns_client = False
        self._closed = False
        self._max_tokens = max_tokens
        self._temperature = float(temperature)

    @property
    def config(self) -> AIConfig:
        """Return immutable ``AIConfig`` used by this service."""
        return self._config

    def _get_or_create_client(self) -> Any:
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

    async def __aenter__(self) -> SummaryService:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    async def generate_meeting_summary_detailed(
        self,
        final_graph: Union[GraphState, BaseModel, dict[str, Any]],
        full_transcript: Optional[Sequence[Union[BaseModel, dict[str, Any]]]] = None,
    ) -> SummaryExecutionResult:
        """Run the full summary pipeline and return ``SummaryExecutionResult``."""
        started_at = time.perf_counter()

        graph = _coerce_graph_state(final_graph)
        try:
            transcript_entries = serialize_transcript_for_prompt(full_transcript)
        except SummaryPromptBuildError as exc:
            raise SummaryServiceInputError(str(exc)) from exc

        deterministic_mermaid = generate_deterministic_mermaid(graph)

        # Short-circuit completely empty sessions without calling Claude
        if not graph.nodes and not transcript_entries:
            latency_ms = _elapsed_ms(started_at)
            logger.info(
                "summary_service_short_circuit reason=%s latency_ms=%.2f",
                SUMMARY_REASON_EMPTY_SESSION,
                latency_ms,
            )
            return SummaryExecutionResult(
                summary=_build_empty_session_summary(deterministic_mermaid),
                used_llm=False,
                latency_ms=latency_ms,
                fallback_reason=SUMMARY_REASON_EMPTY_SESSION,
            )

        try:
            prompts = build_meeting_summary_prompts(
                final_graph=graph,
                full_transcript=full_transcript,
            )
        except SummaryPromptBuildError as exc:
            raise SummaryServiceInputError(str(exc)) from exc

        try:
            client = self._get_or_create_client()
            raw_response = await client.generate_meeting_summary(
                system_prompt=prompts.system_prompt,
                user_prompt=prompts.user_prompt,
                max_tokens=self._max_tokens,
                temperature=self._temperature,
            )
            llm_summary, model_name, input_tokens, output_tokens = _coerce_summary_response(
                raw_response
            )
        except BaseException as exc:  # noqa: BLE001
            if isinstance(exc, (KeyboardInterrupt, SystemExit, asyncio.CancelledError)):
                raise
            reason = _classify_llm_error(exc)
            latency_ms = _elapsed_ms(started_at)
            status_code = getattr(exc, "status_code", None)
            logger.warning(
                "summary_service_fallback reason=%s error_type=%s status_code=%s "
                "nodes=%d transcript_entries=%d latency_ms=%.2f",
                reason,
                type(exc).__name__,
                status_code,
                len(graph.nodes),
                len(transcript_entries),
                latency_ms,
            )
            return SummaryExecutionResult(
                summary=_build_fallback_summary(
                    graph=graph,
                    transcript_count=len(transcript_entries),
                    mermaid_code=deterministic_mermaid,
                ),
                used_llm=True,
                latency_ms=latency_ms,
                fallback_reason=reason,
                model=self._config.claude_summary_model,
            )

        # Always replace LLM mermaid_code with deterministic graph-derived flowchart TD
        final_summary = llm_summary.model_copy(
            update={"mermaid_code": deterministic_mermaid}
        )
        latency_ms = _elapsed_ms(started_at)

        logger.info(
            "summary_service_success nodes=%d edges=%d action_items=%d "
            "latency_ms=%.2f model=%s",
            len(graph.nodes),
            len(graph.edges),
            len(final_summary.action_items),
            latency_ms,
            model_name or self._config.claude_summary_model,
        )

        return SummaryExecutionResult(
            summary=final_summary,
            used_llm=True,
            latency_ms=latency_ms,
            fallback_reason=None,
            model=model_name or self._config.claude_summary_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

    async def generate_meeting_summary(
        self,
        final_graph: Union[GraphState, BaseModel, dict[str, Any]],
        full_transcript: Optional[Sequence[Union[BaseModel, dict[str, Any]]]] = None,
    ) -> MeetingSummaryResult:
        """Generate a validated ``MeetingSummaryResult`` compatible with ``RealLLMService``."""
        execution = await self.generate_meeting_summary_detailed(
            final_graph=final_graph,
            full_transcript=full_transcript,
        )
        return execution.summary
