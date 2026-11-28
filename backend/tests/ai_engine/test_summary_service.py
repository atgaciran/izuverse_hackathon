"""Isolated, socket-free unit tests for meeting summary prompts, Mermaid, and SummaryService."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any, TypeVar
from unittest.mock import AsyncMock

import pytest

from app.ai_engine.client import (
    MEETING_SUMMARY_TOOL_NAME,
    ClaudeAPIError,
    ClaudeResponseError,
    ClaudeTimeoutError,
    ClaudeToolResponse,
    ClaudeTransientError,
    ClaudeValidationError,
)
from app.ai_engine.config import DEFAULT_SUMMARY_MODEL, AIConfig
from app.ai_engine.prompts import (
    MeetingSummaryPromptBundle,
    SummaryPromptBuildError,
    build_meeting_summary_prompts,
    build_meeting_summary_system_prompt,
    build_meeting_summary_user_prompt,
    serialize_transcript_for_prompt,
)
from app.ai_engine.schemas import (
    ActionItem,
    GraphEdge,
    GraphNode,
    GraphState,
    MeetingSummaryResult,
)
from app.ai_engine.services import (
    SUMMARY_FALLBACK_API_ERROR,
    SUMMARY_FALLBACK_RESPONSE_ERROR,
    SUMMARY_FALLBACK_TIMEOUT,
    SUMMARY_FALLBACK_TRANSIENT_ERROR,
    SUMMARY_FALLBACK_UNEXPECTED_ERROR,
    SUMMARY_FALLBACK_VALIDATION_ERROR,
    SUMMARY_REASON_EMPTY_SESSION,
    SummaryExecutionResult,
    SummaryService,
    SummaryServiceInputError,
    generate_deterministic_mermaid,
    sanitize_mermaid_label,
)
from app.models.events import TranscriptEntry

T = TypeVar("T")


def _run_coro(coro: Coroutine[Any, Any, T], *, max_steps: int = 50) -> T:
    """Drive a pure-mock coroutine without opening an OS socket/event loop."""
    try:
        for _ in range(max_steps):
            yielded = coro.send(None)
            raise AssertionError(
                f"Coroutine unexpectedly suspended on {yielded!r}; all I/O must be mocked."
            )
        raise AssertionError("Coroutine exceeded max_steps without completing.")
    except StopIteration as stop:
        return stop.value
    finally:
        coro.close()


def _make_config() -> AIConfig:
    return AIConfig(
        ANTHROPIC_API_KEY="sk-ant-test-key",
        CLAUDE_SUMMARY_MODEL=DEFAULT_SUMMARY_MODEL,
        AI_TIMEOUT_SECONDS=5.0,
    )


def _make_client_mock(
    return_value: Any = None,
    side_effect: Any = None,
) -> AsyncMock:
    client = AsyncMock()
    client.generate_meeting_summary = AsyncMock(
        return_value=return_value,
        side_effect=side_effect,
    )
    return client


# ---------------------------------------------------------------------------
# Prompt Builder & Transcript Serializer Tests
# ---------------------------------------------------------------------------


def test_meeting_summary_prompt_builder_strips_position_and_formats_transcript(
    sample_graph_state: GraphState,
    sample_transcript: list[dict[str, str]],
) -> None:
    bundle = build_meeting_summary_prompts(
        final_graph=sample_graph_state,
        full_transcript=sample_transcript,
    )

    assert isinstance(bundle, MeetingSummaryPromptBundle)
    assert "summary_md" in bundle.system_prompt
    assert "action_items" in bundle.system_prompt
    assert "flowchart TD" in bundle.system_prompt
    assert bundle.system_prompt == build_meeting_summary_system_prompt()

    # No canvas coordinates or visual metadata in user prompt
    assert '"position"' not in bundle.user_prompt
    assert "240.0" not in bundle.user_prompt
    assert "#F59E0B" not in bundle.user_prompt
    assert "animated" not in bundle.user_prompt

    # Transcript entries preserved
    assert "[14:20:01] Tolga: Kullanıcı önce kayıt ekranından sisteme girsin." in bundle.user_prompt
    assert "[14:21:02] Nihan:" in bundle.user_prompt


def test_serialize_transcript_accepts_backend_transcript_entry_and_skips_blank() -> None:
    entries = [
        TranscriptEntry(
            id="t1",
            userId="u_ozge",
            userName="Özge",
            text="  Ödeme API testi yapılacak.  ",
            timestamp="15:01:00",
        ),
        {"speaker_name": "Tolga", "content": "   ", "timestamp": "15:01:05"},
    ]

    serialized = serialize_transcript_for_prompt(entries)

    assert serialized == [
        {
            "speaker": "Özge",
            "text": "Ödeme API testi yapılacak.",
            "timestamp": "15:01:00",
        }
    ]


@pytest.mark.parametrize(
    "invalid_transcript",
    [
        "not-a-list",
        [123],
        [{"speaker_name": "Tolga"}],
        [{"speaker_name": "Tolga", "text": 999}],
    ],
)
def test_meeting_summary_prompt_rejects_invalid_transcript_inputs(
    sample_graph_state: GraphState,
    invalid_transcript: Any,
) -> None:
    with pytest.raises(SummaryPromptBuildError):
        build_meeting_summary_user_prompt(
            final_graph=sample_graph_state,
            full_transcript=invalid_transcript,
        )


# ---------------------------------------------------------------------------
# Deterministic Mermaid Generator Tests
# ---------------------------------------------------------------------------


def test_generate_deterministic_mermaid_renders_all_six_node_types_and_edges() -> None:
    graph = GraphState(
        sessionId="WB-ALL-TYPES",
        version=3,
        nodes=[
            GraphNode(id="n_start", type="start", label="İhbar Alınır"),
            GraphNode(id="n_team", type="actor", label="Afet Ekibi"),
            GraphNode(id="n_dispatch", type="process", label="Ekip Sevk Et"),
            GraphNode(id="n_urgent", type="decision", label="Acil Durum mu?"),
            GraphNode(id="n_note", type="note", label="KVKK Kuralı"),
            GraphNode(id="n_done", type="end", label="Operasyon Tamam"),
        ],
        edges=[
            GraphEdge(id="e1", source="n_start", target="n_urgent"),
            GraphEdge(id="e2", source="n_urgent", target="n_dispatch", label="Evet"),
            GraphEdge(id="e3", source="n_dispatch", target="n_done", label="Tamamlandı"),
            # Orphan edge targeting missing node -> must be ignored safely
            GraphEdge(id="e_orphan", source="n_done", target="n_missing"),
        ],
    )

    mermaid = generate_deterministic_mermaid(graph)
    lines = mermaid.splitlines()

    assert lines[0] == "flowchart TD"
    assert '    n_start(["İhbar Alınır"])' in lines
    assert '    n_team[["Afet Ekibi"]]' in lines
    assert '    n_dispatch["Ekip Sevk Et"]' in lines
    assert '    n_urgent{"Acil Durum mu?"}' in lines
    assert '    n_note("KVKK Kuralı")' in lines
    assert '    n_done(["Operasyon Tamam"])' in lines
    assert "    n_start --> n_urgent" in lines
    assert '    n_urgent -->|"Evet"| n_dispatch' in lines
    assert '    n_dispatch -->|"Tamamlandı"| n_done' in lines
    assert "n_missing" not in mermaid


def test_generate_deterministic_mermaid_escapes_special_characters_and_ids() -> None:
    graph = GraphState(
        sessionId="WB-SPECIAL",
        version=1,
        nodes=[
            GraphNode(
                id="1-node with spaces!",
                type="process",
                label='API "v2" [test] (a) {b}\n<tag>|pipe; #1',
            ),
            GraphNode(
                id="n_end",
                type="end",
                label="Bitiş",
            ),
        ],
        edges=[
            GraphEdge(
                id="e1",
                source="1-node with spaces!",
                target="n_end",
                label='Evet | "Hızlı" [ok]',
            )
        ],
    )

    mermaid = generate_deterministic_mermaid(graph)

    assert "n_1_node_with_spaces" in mermaid
    assert "&quot;" in mermaid
    assert "&#91;" in mermaid and "&#93;" in mermaid
    assert "&#123;" in mermaid and "&#125;" in mermaid
    assert "&#124;" in mermaid
    assert "&lt;tag&gt;" in mermaid
    # Label newlines must be collapsed to single line
    assert len(mermaid.splitlines()) == 4
    assert sanitize_mermaid_label("   ") == "Adım"


def test_generate_deterministic_mermaid_empty_graph_and_invalid_input() -> None:
    empty_mermaid = generate_deterministic_mermaid(
        {"sessionId": "WB-EMPTY", "nodes": [], "edges": []}
    )
    assert empty_mermaid.startswith("flowchart TD\n")
    assert "n_empty" in empty_mermaid

    with pytest.raises(SummaryServiceInputError):
        generate_deterministic_mermaid(None)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# SummaryService Happy Path, Empty Short-Circuit, and Fallbacks
# ---------------------------------------------------------------------------


def test_summary_service_happy_path_overrides_llm_mermaid_with_deterministic_code(
    sample_graph_state: GraphState,
    sample_transcript: list[dict[str, str]],
) -> None:
    llm_result = MeetingSummaryResult(
        summary_md="## Toplantı Özeti\nE-ticaret ödeme akışı tasarlandı.",
        action_items=[
            ActionItem(owner="Özge", task="Ödeme API'sini test et", priority="high"),
        ],
        mermaid_code="graph LR\n    WRONG --> MERMAID",
    )
    tool_response = ClaudeToolResponse(
        data=llm_result,
        model=DEFAULT_SUMMARY_MODEL,
        tool_name=MEETING_SUMMARY_TOOL_NAME,
        latency_ms=890.0,
        attempts=1,
        stop_reason="tool_use",
        input_tokens=700,
        output_tokens=210,
    )
    mock_client = _make_client_mock(return_value=tool_response)

    async def _run() -> SummaryExecutionResult:
        async with SummaryService(client=mock_client, config=_make_config()) as service:
            return await service.generate_meeting_summary_detailed(
                final_graph=sample_graph_state,
                full_transcript=sample_transcript,
            )

    execution = _run_coro(_run())

    assert isinstance(execution, SummaryExecutionResult)
    assert execution.used_llm is True
    assert execution.fallback_reason is None
    assert execution.model == DEFAULT_SUMMARY_MODEL
    assert execution.input_tokens == 700
    assert execution.output_tokens == 210
    assert execution.summary.summary_md == llm_result.summary_md
    assert len(execution.summary.action_items) == 1
    assert execution.summary.action_items[0].owner == "Özge"
    assert execution.summary.action_items[0].priority == "high"

    # Deterministic flowchart TD always replaces LLM mermaid_code
    assert execution.summary.mermaid_code.startswith("flowchart TD\n")
    assert "WRONG" not in execution.summary.mermaid_code
    assert '    n_payment_check{"Ödeme Başarılı mı?"}' in execution.summary.mermaid_code
    assert '    n_payment_check -->|"Başarısızsa"| n_cart' in execution.summary.mermaid_code

    mock_client.generate_meeting_summary.assert_awaited_once()
    call_kwargs = mock_client.generate_meeting_summary.await_args.kwargs
    assert '"position"' not in call_kwargs["user_prompt"]


def test_summary_service_empty_session_short_circuits_without_calling_claude() -> None:
    mock_client = _make_client_mock()
    empty_graph = GraphState(sessionId="WB-EMPTY", version=0, nodes=[], edges=[])

    async def _run() -> SummaryExecutionResult:
        async with SummaryService(client=mock_client, config=_make_config()) as service:
            return await service.generate_meeting_summary_detailed(
                final_graph=empty_graph,
                full_transcript=[],
            )

    execution = _run_coro(_run())

    assert execution.used_llm is False
    assert execution.fallback_reason == SUMMARY_REASON_EMPTY_SESSION
    assert execution.summary.action_items == []
    assert execution.summary.mermaid_code.startswith("flowchart TD\n")
    mock_client.generate_meeting_summary.assert_not_awaited()


@pytest.mark.parametrize(
    "exc, expected_reason",
    [
        (ClaudeTimeoutError("Timeout", attempts=3), SUMMARY_FALLBACK_TIMEOUT),
        (ClaudeTransientError("503", status_code=503), SUMMARY_FALLBACK_TRANSIENT_ERROR),
        (ClaudeValidationError("Bad schema"), SUMMARY_FALLBACK_VALIDATION_ERROR),
        (ClaudeResponseError("Missing tool_use"), SUMMARY_FALLBACK_RESPONSE_ERROR),
        (ClaudeAPIError("401", status_code=401), SUMMARY_FALLBACK_API_ERROR),
        (RuntimeError("Unexpected"), SUMMARY_FALLBACK_UNEXPECTED_ERROR),
    ],
)
def test_summary_service_llm_errors_return_deterministic_fallback_and_kvkk_logs(
    sample_graph_state: GraphState,
    caplog: pytest.LogCaptureFixture,
    exc: Exception,
    expected_reason: str,
) -> None:
    secret_transcript = [
        {
            "speaker_name": "GizliKisi",
            "content": "TC 12345678901 müşteri bilgisini özetle.",
            "timestamp": "16:00:00",
        }
    ]
    mock_client = _make_client_mock(side_effect=exc)

    async def _run() -> SummaryExecutionResult:
        async with SummaryService(client=mock_client, config=_make_config()) as service:
            return await service.generate_meeting_summary_detailed(
                final_graph=sample_graph_state,
                full_transcript=secret_transcript,
            )

    with caplog.at_level(logging.WARNING, logger="app.ai_engine.services.summary_service"):
        execution = _run_coro(_run())

    assert execution.used_llm is True
    assert execution.fallback_reason == expected_reason
    assert execution.summary.action_items == []
    assert "Otomatik Diyagram Özeti" in execution.summary.summary_md
    assert execution.summary.mermaid_code.startswith("flowchart TD\n")
    assert '    n_payment["Ödeme İşlemi"]' in execution.summary.mermaid_code

    combined_logs = "\n".join(record.getMessage() for record in caplog.records)
    assert f"reason={expected_reason}" in combined_logs
    assert "12345678901" not in combined_logs
    assert "GizliKisi" not in combined_logs


def test_summary_service_cancelled_error_and_invalid_inputs(
    sample_graph_state: GraphState,
) -> None:
    cancel_client = _make_client_mock(side_effect=asyncio.CancelledError())

    async def _run_cancel() -> MeetingSummaryResult:
        async with SummaryService(client=cancel_client, config=_make_config()) as service:
            return await service.generate_meeting_summary(
                final_graph=sample_graph_state,
                full_transcript=[],
            )

    with pytest.raises(asyncio.CancelledError):
        _run_coro(_run_cancel())

    unused_client = _make_client_mock()

    async def _run_invalid() -> MeetingSummaryResult:
        async with SummaryService(client=unused_client, config=_make_config()) as service:
            return await service.generate_meeting_summary(
                final_graph=None,  # type: ignore[arg-type]
                full_transcript=[],
            )

    with pytest.raises(SummaryServiceInputError):
        _run_coro(_run_invalid())

    unused_client.generate_meeting_summary.assert_not_awaited()
