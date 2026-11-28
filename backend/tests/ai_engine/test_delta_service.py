"""Isolated, socket-free unit tests for ``app.ai_engine.services.delta_service``."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any, TypeVar
from unittest.mock import AsyncMock

import pytest

from app.ai_engine.client import (
    GRAPH_DELTA_TOOL_NAME,
    ClaudeAPIError,
    ClaudeResponseError,
    ClaudeTimeoutError,
    ClaudeToolResponse,
    ClaudeTransientError,
    ClaudeValidationError,
)
from app.ai_engine.config import DEFAULT_DELTA_MODEL, AIConfig
from app.ai_engine.schemas import (
    GraphDeltaResult,
    GraphEdge,
    GraphNode,
    GraphState,
    PatchOp,
)
from app.ai_engine.services import (
    FALLBACK_API_ERROR,
    FALLBACK_RESPONSE_ERROR,
    FALLBACK_TIMEOUT,
    FALLBACK_TRANSIENT_ERROR,
    FALLBACK_UNEXPECTED_ERROR,
    FALLBACK_VALIDATION_ERROR,
    DeltaExecutionResult,
    DeltaService,
    DeltaServiceInputError,
)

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
        CLAUDE_DELTA_MODEL=DEFAULT_DELTA_MODEL,
        AI_TIMEOUT_SECONDS=5.0,
    )


def _make_client_mock(
    return_value: Any = None,
    side_effect: Any = None,
) -> AsyncMock:
    client = AsyncMock()
    client.generate_graph_delta = AsyncMock(
        return_value=return_value,
        side_effect=side_effect,
    )
    return client


# ---------------------------------------------------------------------------
# Happy Path — Full Pipeline + Validator Sanitization
# ---------------------------------------------------------------------------


def test_generate_graph_delta_happy_path_and_validator_sanitization(
    sample_graph_state: GraphState,
) -> None:
    raw_delta = GraphDeltaResult(
        intent="graph_update",
        operations=[
            PatchOp(
                op="add_node",
                node=GraphNode(
                    id="n_cargo_api",
                    type="actor",
                    label="Kargo API",
                    description="Sipariş onayında kargo bildirimi alır",
                ),
            ),
            PatchOp(
                op="add_edge",
                edge=GraphEdge(
                    id="e_confirm_cargo",
                    source="n_confirm",
                    target="n_cargo_api",
                    label="Bildirim",
                ),
            ),
            # Broken edge targeting non-existent node -> validator must drop it
            PatchOp(
                op="add_edge",
                edge=GraphEdge(
                    id="e_broken",
                    source="n_confirm",
                    target="n_does_not_exist",
                ),
            ),
        ],
        reasoning="Kargo API aktörü eklendi ve onay düğümüne bağlandı.",
    )
    tool_response = ClaudeToolResponse(
        data=raw_delta,
        model=DEFAULT_DELTA_MODEL,
        tool_name=GRAPH_DELTA_TOOL_NAME,
        latency_ms=145.5,
        attempts=1,
        stop_reason="tool_use",
        input_tokens=420,
        output_tokens=95,
    )
    mock_client = _make_client_mock(return_value=tool_response)

    async def _run() -> DeltaExecutionResult:
        async with DeltaService(client=mock_client, config=_make_config()) as service:
            return await service.generate_graph_delta_detailed(
                current_graph=sample_graph_state,
                new_utterance="  Sipariş onayından sonra Kargo API bildirim alsın.  ",
                speaker_name="Nihan",
                recent_context=["Tolga: Kullanıcı kayıt olsun."],
            )

    execution = _run_coro(_run())

    assert isinstance(execution, DeltaExecutionResult)
    assert execution.used_llm is True
    assert execution.fallback_reason is None
    assert execution.model == DEFAULT_DELTA_MODEL
    assert execution.input_tokens == 420
    assert execution.output_tokens == 95
    assert execution.validation is not None
    assert execution.validation.dropped_count == 1

    # Valid operations kept, broken edge stripped
    assert execution.delta.intent == "graph_update"
    assert len(execution.delta.operations) == 2
    assert [op.op for op in execution.delta.operations] == ["add_node", "add_edge"]

    # Claude client called exactly once with sanitized prompt (no position coords)
    mock_client.generate_graph_delta.assert_awaited_once()
    call_kwargs = mock_client.generate_graph_delta.await_args.kwargs
    assert '"position"' not in call_kwargs["user_prompt"]
    assert '"pinned":true' in call_kwargs["user_prompt"]
    assert "Sipariş onayından sonra Kargo API bildirim alsın." in call_kwargs["user_prompt"]


def test_generate_graph_delta_convenience_method_returns_delta_result(
    sample_graph_state: GraphState,
) -> None:
    expected = GraphDeltaResult(
        intent="voice_command",
        operations=[PatchOp(op="delete_node", target_id="n_cart")],
        reasoning="Sepet düğümü silindi.",
    )
    mock_client = _make_client_mock(return_value=expected)

    async def _run() -> GraphDeltaResult:
        async with DeltaService(client=mock_client, config=_make_config()) as service:
            return await service.generate_graph_delta(
                current_graph=sample_graph_state.model_dump(by_alias=True),
                new_utterance="Sepet adımını sil",
                speaker_name="Özge",
                recent_context=[],
            )

    result = _run_coro(_run())

    assert isinstance(result, GraphDeltaResult)
    assert result.intent == "voice_command"
    # Validator auto-generates delete_edge ops for orphan edges connected to n_cart
    assert any(op.op == "delete_node" and op.target_id == "n_cart" for op in result.operations)
    assert any(op.op == "delete_edge" for op in result.operations)


# ---------------------------------------------------------------------------
# Pre-Filter Short-Circuit (No Claude API Call)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("noise_utterance", ["", "   ", "ııı...", "Sesim geliyor mu?", "Tamam"])
def test_chitchat_and_noise_short_circuit_without_calling_claude(
    sample_graph_state: GraphState,
    noise_utterance: str,
) -> None:
    mock_client = _make_client_mock()

    async def _run() -> DeltaExecutionResult:
        async with DeltaService(client=mock_client, config=_make_config()) as service:
            return await service.generate_graph_delta_detailed(
                current_graph=sample_graph_state,
                new_utterance=noise_utterance,
                speaker_name="Tolga",
                recent_context=["Özge: Merhaba"],
            )

    execution = _run_coro(_run())

    assert execution.used_llm is False
    assert execution.fallback_reason is None
    assert execution.validation is None
    assert execution.delta.intent == "chitchat"
    assert execution.delta.operations == []
    assert execution.delta.reasoning is not None
    assert execution.delta.reasoning.startswith("pre_filter:")
    mock_client.generate_graph_delta.assert_not_awaited()


# ---------------------------------------------------------------------------
# Graceful Fallback on Transient / Timeout / API / Validation Errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "exc, expected_reason",
    [
        (ClaudeTimeoutError("Request timed out", attempts=3), FALLBACK_TIMEOUT),
        (ClaudeTransientError("503 service unavailable", status_code=503), FALLBACK_TRANSIENT_ERROR),
        (ClaudeValidationError("Schema mismatch"), FALLBACK_VALIDATION_ERROR),
        (ClaudeResponseError("Missing tool_use block"), FALLBACK_RESPONSE_ERROR),
        (ClaudeAPIError("Unauthorized", status_code=401), FALLBACK_API_ERROR),
        (RuntimeError("Unexpected SDK failure"), FALLBACK_UNEXPECTED_ERROR),
    ],
)
def test_llm_errors_return_safe_empty_delta_and_log_kvkk_safely(
    sample_graph_state: GraphState,
    caplog: pytest.LogCaptureFixture,
    exc: Exception,
    expected_reason: str,
) -> None:
    secret_utterance = "TC 12345678901 için ödeme adımını ekle"
    secret_speaker = "GizliKullanici"
    mock_client = _make_client_mock(side_effect=exc)

    async def _run() -> DeltaExecutionResult:
        async with DeltaService(client=mock_client, config=_make_config()) as service:
            return await service.generate_graph_delta_detailed(
                current_graph=sample_graph_state,
                new_utterance=secret_utterance,
                speaker_name=secret_speaker,
            )

    with caplog.at_level(logging.WARNING, logger="app.ai_engine.services.delta_service"):
        execution = _run_coro(_run())

    assert execution.used_llm is True
    assert execution.fallback_reason == expected_reason
    assert execution.delta == GraphDeltaResult(
        intent="chitchat",
        operations=[],
        reasoning=f"fallback:{expected_reason}",
    )

    combined_logs = "\n".join(record.getMessage() for record in caplog.records)
    assert f"reason={expected_reason}" in combined_logs
    assert "12345678901" not in combined_logs
    assert secret_utterance not in combined_logs
    assert secret_speaker not in combined_logs


def test_invalid_raw_payload_from_client_returns_safe_validation_fallback(
    sample_graph_state: GraphState,
) -> None:
    # Dict missing required 'intent' -> Pydantic ValidationError -> safe fallback
    mock_client = _make_client_mock(return_value={"operations": [{"op": "unknown"}]})

    async def _run() -> DeltaExecutionResult:
        async with DeltaService(client=mock_client, config=_make_config()) as service:
            return await service.generate_graph_delta_detailed(
                current_graph=sample_graph_state,
                new_utterance="Yeni bildirim adımı ekle",
                speaker_name="Naima",
            )

    execution = _run_coro(_run())

    assert execution.used_llm is True
    assert execution.fallback_reason == FALLBACK_VALIDATION_ERROR
    assert execution.delta.intent == "chitchat"
    assert execution.delta.operations == []


def test_cancelled_error_is_propagated_for_interrupt_cancellation(
    sample_graph_state: GraphState,
) -> None:
    mock_client = _make_client_mock(side_effect=asyncio.CancelledError())

    async def _run() -> GraphDeltaResult:
        async with DeltaService(client=mock_client, config=_make_config()) as service:
            return await service.generate_graph_delta(
                current_graph=sample_graph_state,
                new_utterance="Ödeme adımını güncelle",
                speaker_name="Nihan",
            )

    with pytest.raises(asyncio.CancelledError):
        _run_coro(_run())


# ---------------------------------------------------------------------------
# Caller Input Validation (Raises DeltaServiceInputError)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"current_graph": None, "new_utterance": "Sepeti sil", "speaker_name": "Nihan"},
        {"current_graph": {"sessionId": ""}, "new_utterance": "Sepeti sil", "speaker_name": "Nihan"},
        {"new_utterance": None, "speaker_name": "Nihan"},
        {"new_utterance": 123, "speaker_name": "Nihan"},
        {"new_utterance": "Sepeti sil", "speaker_name": ""},
        {"new_utterance": "Sepeti sil", "speaker_name": "   "},
        {"new_utterance": "Sepeti sil", "speaker_name": "Nihan", "recent_context": "not-a-list"},
        {"new_utterance": "Sepeti sil", "speaker_name": "Nihan", "recent_context": ["ok", 99]},
    ],
)
def test_invalid_caller_inputs_raise_delta_service_input_error(
    sample_graph_state: GraphState,
    kwargs: dict[str, Any],
) -> None:
    mock_client = _make_client_mock()
    call_args: dict[str, Any] = {"current_graph": sample_graph_state}
    call_args.update(kwargs)

    async def _run() -> GraphDeltaResult:
        async with DeltaService(client=mock_client, config=_make_config()) as service:
            return await service.generate_graph_delta(**call_args)

    with pytest.raises(DeltaServiceInputError):
        _run_coro(_run())

    mock_client.generate_graph_delta.assert_not_awaited()
