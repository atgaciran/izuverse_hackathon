"""Isolated, socket-free unit tests for ``app.ai_engine.llm_service.RealLLMService``."""

from __future__ import annotations

import importlib.util
import logging
from collections.abc import Coroutine
from pathlib import Path
from typing import Any, TypeVar
from unittest.mock import AsyncMock

import pytest

from app.ai_engine.client import (
    GRAPH_DELTA_TOOL_NAME,
    MEETING_SUMMARY_TOOL_NAME,
    ClaudeTimeoutError,
    ClaudeToolResponse,
)
from app.ai_engine.config import DEFAULT_DELTA_MODEL, DEFAULT_SUMMARY_MODEL
from app.ai_engine.interface import (
    BaseLLMService,
    GraphDeltaResult as InterfaceGraphDeltaResult,
    SummaryResult as InterfaceSummaryResult,
)
from app.ai_engine.llm_service import (
    RealLLMService,
    convert_delta_result,
    convert_schema_patch_op,
    convert_summary_result,
    settings_to_ai_config,
)
from app.ai_engine.mock_ai import MockLLMService
from app.ai_engine.schemas import (
    ActionItem,
    GraphDeltaResult as SchemaGraphDeltaResult,
    GraphEdge,
    GraphNode,
    GraphState,
    MeetingSummaryResult as SchemaMeetingSummaryResult,
    PatchOp as SchemaPatchOp,
)
from app.config import Settings
from app.models.graph import GraphState as BackendGraphState, PatchOp as BackendPatchOp


def _load_patch_engine_apply_fn() -> Any:
    """Load ``patch_engine.apply_patch_operations`` without importing ``fastapi``."""
    patch_engine_path = (
        Path(__file__).resolve().parents[2] / "app" / "core" / "patch_engine.py"
    )
    spec = importlib.util.spec_from_file_location("_patch_engine_standalone", patch_engine_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.apply_patch_operations


apply_patch_operations = _load_patch_engine_apply_fn()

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


def _make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "anthropic_api_key": "sk-ant-secret-test-key",
        "claude_delta_model": DEFAULT_DELTA_MODEL,
        "claude_summary_model": DEFAULT_SUMMARY_MODEL,
        "ai_timeout_seconds": 12.0,
        "use_mock_ai": False,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_claude_client_mock(
    *,
    delta_return: Any = None,
    delta_side_effect: Any = None,
    summary_return: Any = None,
    summary_side_effect: Any = None,
) -> AsyncMock:
    client = AsyncMock()
    client.generate_graph_delta = AsyncMock(
        return_value=delta_return,
        side_effect=delta_side_effect,
    )
    client.generate_meeting_summary = AsyncMock(
        return_value=summary_return,
        side_effect=summary_side_effect,
    )
    return client


# ---------------------------------------------------------------------------
# Settings -> AIConfig & Initialization Tests
# ---------------------------------------------------------------------------


def test_settings_to_ai_config_and_secret_safe_repr() -> None:
    settings = _make_settings()
    ai_cfg = settings_to_ai_config(settings)

    assert ai_cfg.anthropic_api_key == "sk-ant-secret-test-key"
    assert ai_cfg.claude_delta_model == DEFAULT_DELTA_MODEL
    assert ai_cfg.claude_summary_model == DEFAULT_SUMMARY_MODEL
    assert ai_cfg.ai_timeout_seconds == 12.0
    assert ai_cfg.use_mock_ai is False

    service = RealLLMService(settings, client=_make_claude_client_mock())
    assert isinstance(service, BaseLLMService)
    assert "sk-ant-secret-test-key" not in repr(service)
    assert DEFAULT_DELTA_MODEL in repr(service)


def test_init_with_missing_api_key_logs_warning_without_crashing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = _make_settings(anthropic_api_key="")

    with caplog.at_level(logging.WARNING, logger="app.ai_engine.llm_service"):
        service = RealLLMService(settings)

    assert service.ai_config.anthropic_api_key is None
    assert any("api_key_configured=False" in rec.getMessage() for rec in caplog.records)


def test_settings_to_ai_config_rejects_invalid_settings() -> None:
    with pytest.raises(ValueError, match="Settings"):
        settings_to_ai_config(None)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Schema Conversion & patch_engine Compatibility Tests
# ---------------------------------------------------------------------------


def test_convert_delta_result_preserves_existing_node_position_on_update(
    sample_graph_state: GraphState,
) -> None:
    schema_delta = SchemaGraphDeltaResult(
        intent="voice_command",
        operations=[
            SchemaPatchOp(
                op="update_node",
                target_id="n_payment",
                node=GraphNode(
                    id="n_payment",
                    type="process",
                    label="Güvenli Ödeme",
                    pinned=True,
                ),
            ),
            SchemaPatchOp(
                op="add_edge",
                edge=GraphEdge(
                    id="e_new",
                    source="n_cart",
                    target="n_confirm",
                    label="Hızlı",
                ),
            ),
        ],
        reasoning="Ödeme düğümü güncellendi.",
    )

    converted = convert_delta_result(schema_delta)
    assert isinstance(converted, InterfaceGraphDeltaResult)
    assert all(isinstance(op, BackendPatchOp) for op in converted.operations)
    # exclude_none=True prevents overwriting existing canvas position with None
    assert "position" not in (converted.operations[0].node or {})

    backend_graph = BackendGraphState.model_validate(
        sample_graph_state.model_dump(by_alias=True)
    )
    updated_graph, applied = apply_patch_operations(backend_graph, converted.operations)
    assert len(applied) == 2

    payment_node = next(n for n in updated_graph.nodes if n.id == "n_payment")
    assert payment_node.label == "Güvenli Ödeme"
    assert payment_node.position is not None
    assert payment_node.position.y == 240.0


def test_convert_summary_result_converts_action_items_to_dicts() -> None:
    schema_summary = SchemaMeetingSummaryResult(
        summary_md="## Özet\nTest özeti.",
        action_items=[ActionItem(owner="Özge", task="API test et", priority="high")],
        mermaid_code='flowchart TD\n    n1["Test"]',
    )

    converted = convert_summary_result(schema_summary)

    assert isinstance(converted, InterfaceSummaryResult)
    assert converted.summary_md == "## Özet\nTest özeti."
    assert converted.action_items == [
        {"owner": "Özge", "task": "API test et", "priority": "high"}
    ]
    assert converted.mermaid_code == 'flowchart TD\n    n1["Test"]'


def test_convert_schema_patch_op_delete_node() -> None:
    converted = convert_schema_patch_op(SchemaPatchOp(op="delete_node", target_id="n_cart"))
    assert converted == BackendPatchOp(op="delete_node", target_id="n_cart")


# ---------------------------------------------------------------------------
# RealLLMService End-to-End Integration (Mocked ClaudeClient)
# ---------------------------------------------------------------------------


def test_real_llm_service_generate_graph_delta_happy_path(
    sample_graph_state: GraphState,
) -> None:
    raw_delta = SchemaGraphDeltaResult(
        intent="graph_update",
        operations=[
            SchemaPatchOp(
                op="add_node",
                node=GraphNode(id="n_sms", type="actor", label="SMS Servisi"),
            ),
            SchemaPatchOp(
                op="add_edge",
                edge=GraphEdge(
                    id="e_confirm_sms",
                    source="n_confirm",
                    target="n_sms",
                    label="Bildirim",
                ),
            ),
        ],
        reasoning="SMS Servisi eklendi.",
    )
    tool_resp = ClaudeToolResponse(
        data=raw_delta,
        model=DEFAULT_DELTA_MODEL,
        tool_name=GRAPH_DELTA_TOOL_NAME,
        latency_ms=110.0,
        attempts=1,
    )
    mock_client = _make_claude_client_mock(delta_return=tool_resp)

    async def _run() -> InterfaceGraphDeltaResult:
        async with RealLLMService(_make_settings(), client=mock_client) as service:
            return await service.generate_graph_delta(
                current_graph=sample_graph_state.model_dump(by_alias=True),
                new_utterance="Sipariş onayından sonra SMS Servisi bildirim göndersin.",
                speaker_name="Nihan",
                recent_context=["Tolga: Sipariş onayı eklensin."],
            )

    result = _run_coro(_run())

    assert isinstance(result, InterfaceGraphDeltaResult)
    assert result.intent == "graph_update"
    assert len(result.operations) == 2
    assert all(isinstance(op, BackendPatchOp) for op in result.operations)
    mock_client.generate_graph_delta.assert_awaited_once()


def test_real_llm_service_delta_chitchat_and_timeout_fallback(
    sample_graph_state: GraphState,
) -> None:
    mock_client = _make_claude_client_mock(
        delta_side_effect=ClaudeTimeoutError("timeout", attempts=3)
    )
    graph_dict = sample_graph_state.model_dump(by_alias=True)

    async def _run() -> tuple[InterfaceGraphDeltaResult, InterfaceGraphDeltaResult]:
        async with RealLLMService(_make_settings(), client=mock_client) as service:
            chitchat = await service.generate_graph_delta(
                current_graph=graph_dict,
                new_utterance="Sesim geliyor mu?",
                speaker_name="Tolga",
                recent_context=[],
            )
            fallback = await service.generate_graph_delta(
                current_graph=graph_dict,
                new_utterance="Yeni fatura adımı ekle",
                speaker_name="Nihan",
                recent_context=[],
            )
            return chitchat, fallback

    chitchat, fallback = _run_coro(_run())

    assert chitchat.intent == "chitchat" and chitchat.operations == []
    assert fallback.intent == "chitchat" and fallback.operations == []
    assert fallback.reasoning == "fallback:timeout"
    # Only the non-chitchat utterance hit Claude
    mock_client.generate_graph_delta.assert_awaited_once()


def test_real_llm_service_missing_api_key_falls_back_safely_on_delta(
    sample_graph_state: GraphState,
) -> None:
    settings = _make_settings(anthropic_api_key="")
    graph_dict = sample_graph_state.model_dump(by_alias=True)

    async def _run() -> InterfaceGraphDeltaResult:
        async with RealLLMService(settings) as service:
            return await service.generate_graph_delta(
                current_graph=graph_dict,
                new_utterance="Ödeme sonrası kargo adımı ekle",
                speaker_name="Naima",
                recent_context=[],
            )

    result = _run_coro(_run())
    assert result.intent == "chitchat"
    assert result.operations == []
    assert result.reasoning == "fallback:api_error"


def test_real_llm_service_generate_meeting_summary_happy_path_and_fallback(
    sample_graph_state: GraphState,
    sample_transcript: list[dict[str, str]],
) -> None:
    llm_summary = SchemaMeetingSummaryResult(
        summary_md="## Toplantı Özeti\nÖdeme akışı netleştirildi.",
        action_items=[ActionItem(owner="Özge", task="Ödeme API test", priority="high")],
        mermaid_code="graph LR\n    BAD --> CODE",
    )
    tool_resp = ClaudeToolResponse(
        data=llm_summary,
        model=DEFAULT_SUMMARY_MODEL,
        tool_name=MEETING_SUMMARY_TOOL_NAME,
        latency_ms=650.0,
        attempts=1,
    )
    mock_client = _make_claude_client_mock(summary_return=tool_resp)
    graph_dict = sample_graph_state.model_dump(by_alias=True)

    async def _run_happy() -> InterfaceSummaryResult:
        async with RealLLMService(_make_settings(), client=mock_client) as service:
            return await service.generate_meeting_summary(
                final_graph=graph_dict,
                full_transcript=sample_transcript,
            )

    summary = _run_coro(_run_happy())

    assert isinstance(summary, InterfaceSummaryResult)
    assert summary.summary_md == llm_summary.summary_md
    assert summary.action_items == [
        {"owner": "Özge", "task": "Ödeme API test", "priority": "high"}
    ]
    assert summary.mermaid_code is not None
    assert summary.mermaid_code.startswith("flowchart TD\n")
    assert "BAD" not in summary.mermaid_code

    # Timeout fallback still yields valid deterministic summary & Mermaid
    failing_client = _make_claude_client_mock(
        summary_side_effect=ClaudeTimeoutError("timeout", attempts=3)
    )

    async def _run_fallback() -> InterfaceSummaryResult:
        async with RealLLMService(_make_settings(), client=failing_client) as service:
            return await service.generate_meeting_summary(
                final_graph=graph_dict,
                full_transcript=sample_transcript,
            )

    fallback = _run_coro(_run_fallback())
    assert isinstance(fallback, InterfaceSummaryResult)
    assert "Otomatik Diyagram Özeti" in fallback.summary_md
    assert fallback.action_items == []
    assert fallback.mermaid_code is not None
    assert fallback.mermaid_code.startswith("flowchart TD\n")


def test_default_settings_use_mock_ai_false_selects_real_llm_service() -> None:
    default_settings = Settings(_env_file=None)
    assert default_settings.use_mock_ai is False

    selected_real = (
        MockLLMService()
        if default_settings.use_mock_ai
        else RealLLMService(default_settings, client=_make_claude_client_mock())
    )
    assert isinstance(selected_real, RealLLMService)

    mock_settings = Settings(_env_file=None, use_mock_ai=True)
    selected_mock = (
        MockLLMService()
        if mock_settings.use_mock_ai
        else RealLLMService(mock_settings, client=_make_claude_client_mock())
    )
    assert isinstance(selected_mock, MockLLMService)
