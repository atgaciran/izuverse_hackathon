"""Comprehensive async unit and smoke tests for ``app.ai_engine.client``."""

from __future__ import annotations

import asyncio
import logging
import os
from types import SimpleNamespace
from typing import Any

import anthropic
try:
    import httpx2 as httpx
except ImportError:  # pragma: no cover - fallback for older anthropic/httpx installs
    import httpx
import pytest

from app.ai_engine.client import (
    GRAPH_DELTA_TOOL_NAME,
    MEETING_SUMMARY_TOOL_NAME,
    ClaudeAPIError,
    ClaudeClient,
    ClaudeConfigurationError,
    ClaudeInputError,
    ClaudeResponseError,
    ClaudeTimeoutError,
    ClaudeTransientError,
    ClaudeValidationError,
)
from app.ai_engine.config import (
    DEFAULT_DELTA_MODEL,
    DEFAULT_SUMMARY_MODEL,
    AIConfig,
)
from app.ai_engine.schemas import (
    GraphDeltaResult,
    MeetingSummaryResult,
    get_graph_delta_tool_schema,
    get_meeting_summary_tool_schema,
)


# ---------------------------------------------------------------------------
# Test Fakes & Helpers
# ---------------------------------------------------------------------------


def _make_httpx_request() -> httpx.Request:
    return httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def _make_httpx_response(status_code: int) -> httpx.Response:
    return httpx.Response(status_code=status_code, request=_make_httpx_request())


def _make_tool_use_response(
    tool_name: str,
    tool_input: Any,
    *,
    stop_reason: str = "tool_use",
    input_tokens: int = 120,
    output_tokens: int = 45,
    extra_blocks: list[Any] | None = None,
) -> SimpleNamespace:
    blocks = list(extra_blocks or [])
    blocks.append(
        SimpleNamespace(
            type="tool_use",
            id="toolu_01Test",
            name=tool_name,
            input=tool_input,
        )
    )
    return SimpleNamespace(
        content=blocks,
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
    )


class FakeMessagesAPI:
    """Scripted async replacement for ``AsyncAnthropic.messages``."""

    def __init__(self, outcomes: list[Any]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self._outcomes:
            raise AssertionError("FakeMessagesAPI received more calls than scripted outcomes.")
        outcome = self._outcomes.pop(0)
        if callable(outcome):
            result = outcome(**kwargs)
            if asyncio.iscoroutine(result):
                return await result
            return result
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeAsyncAnthropic:
    """Minimal fake for ``anthropic.AsyncAnthropic``."""

    def __init__(self, outcomes: list[Any]) -> None:
        self.messages = FakeMessagesAPI(outcomes)
        self.closed = False

    async def close(self) -> None:
        self.closed = True


async def _noop_sleep(seconds: float) -> None:
    return None


def _valid_delta_payload() -> dict[str, Any]:
    return {
        "intent": "graph_update",
        "operations": [
            {
                "op": "add_node",
                "node": {
                    "id": "n_invoice",
                    "type": "process",
                    "label": "Fatura Oluştur",
                },
            }
        ],
        "reasoning": "Yeni fatura adımı eklendi.",
    }


def _valid_summary_payload() -> dict[str, Any]:
    return {
        "summary_md": "## Toplantı Özeti\nE-ticaret ödeme akışı netleştirildi.",
        "action_items": [
            {
                "owner": "Özge",
                "task": "Ödeme API testlerini tamamla",
                "priority": "high",
            }
        ],
        "mermaid_code": "flowchart TD\n  n_start[Kayıt] --> n_pay[Ödeme]",
    }


# ---------------------------------------------------------------------------
# Happy-Path Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_graph_delta_happy_path() -> None:
    fake_sdk = FakeAsyncAnthropic(
        [_make_tool_use_response(GRAPH_DELTA_TOOL_NAME, _valid_delta_payload())]
    )
    cfg = AIConfig(anthropic_api_key="sk-ant-secret-key", ai_timeout_seconds=12.5)
    client = ClaudeClient(config=cfg, anthropic_client=fake_sdk, sleep_fn=_noop_sleep)

    result = await client.generate_graph_delta(
        system_prompt="Sen bir diyagram asistanısın.",
        user_prompt="Sonra fatura oluşturma adımını ekleyelim.",
    )

    assert isinstance(result.data, GraphDeltaResult)
    assert result.data.intent == "graph_update"
    assert len(result.data.operations) == 1
    assert result.data.operations[0].node is not None
    assert result.data.operations[0].node.id == "n_invoice"
    assert result.model == DEFAULT_DELTA_MODEL == "claude-haiku-5-5"
    assert result.tool_name == GRAPH_DELTA_TOOL_NAME
    assert result.attempts == 1
    assert result.latency_ms >= 0.0
    assert result.stop_reason == "tool_use"
    assert result.input_tokens == 120
    assert result.output_tokens == 45

    # Verify exact request parameters sent to Anthropic SDK
    assert len(fake_sdk.messages.calls) == 1
    sent = fake_sdk.messages.calls[0]
    assert sent["model"] == "claude-haiku-5-5"
    assert sent["timeout"] == 12.5
    assert sent["tool_choice"] == {"type": "tool", "name": GRAPH_DELTA_TOOL_NAME}
    assert len(sent["tools"]) == 1
    assert sent["tools"][0]["name"] == GRAPH_DELTA_TOOL_NAME
    assert sent["tools"][0]["input_schema"] == get_graph_delta_tool_schema()
    assert sent["system"] == "Sen bir diyagram asistanısın."
    assert sent["messages"] == [
        {"role": "user", "content": "Sonra fatura oluşturma adımını ekleyelim."}
    ]


@pytest.mark.asyncio
async def test_generate_meeting_summary_happy_path() -> None:
    fake_sdk = FakeAsyncAnthropic(
        [_make_tool_use_response(MEETING_SUMMARY_TOOL_NAME, _valid_summary_payload())]
    )
    cfg = AIConfig(anthropic_api_key="sk-ant-secret-key", ai_timeout_seconds=18.0)
    client = ClaudeClient(config=cfg, anthropic_client=fake_sdk, sleep_fn=_noop_sleep)

    result = await client.generate_meeting_summary(
        system_prompt="Toplantı özeti çıkar.",
        user_prompt="Transkript özeti burada.",
    )

    assert isinstance(result.data, MeetingSummaryResult)
    assert "Toplantı Özeti" in result.data.summary_md
    assert len(result.data.action_items) == 1
    assert result.data.action_items[0].owner == "Özge"
    assert result.data.mermaid_code.startswith("flowchart TD")
    assert result.model == DEFAULT_SUMMARY_MODEL == "claude-sonnet-5-5"
    assert result.tool_name == MEETING_SUMMARY_TOOL_NAME
    assert result.attempts == 1
    assert result.latency_ms >= 0.0

    sent = fake_sdk.messages.calls[0]
    assert sent["model"] == "claude-sonnet-5-5"
    assert sent["timeout"] == 18.0
    assert sent["tool_choice"] == {"type": "tool", "name": MEETING_SUMMARY_TOOL_NAME}
    assert sent["tools"][0]["name"] == MEETING_SUMMARY_TOOL_NAME
    assert sent["tools"][0]["input_schema"] == get_meeting_summary_tool_schema()


@pytest.mark.asyncio
async def test_supports_dict_blocks_and_mixed_content_blocks() -> None:
    response = SimpleNamespace(
        content=[
            {"type": "text", "text": "Düşünüyorum..."},
            {
                "type": "tool_use",
                "id": "toolu_dict",
                "name": GRAPH_DELTA_TOOL_NAME,
                "input": _valid_delta_payload(),
            },
        ],
        stop_reason="tool_use",
        usage={"input_tokens": 50, "output_tokens": 20},
    )
    fake_sdk = FakeAsyncAnthropic([response])
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        sleep_fn=_noop_sleep,
    )

    result = await client.generate_graph_delta("Sistem", "Kullanıcı")
    assert result.data.intent == "graph_update"
    assert result.input_tokens == 50
    assert result.output_tokens == 20


@pytest.mark.asyncio
async def test_client_factory_and_async_context_manager_closes_owned_client() -> None:
    created_keys: list[str] = []
    fake_sdk = FakeAsyncAnthropic(
        [_make_tool_use_response(GRAPH_DELTA_TOOL_NAME, _valid_delta_payload())]
    )

    def factory(api_key: str) -> FakeAsyncAnthropic:
        created_keys.append(api_key)
        return fake_sdk

    cfg = AIConfig(anthropic_api_key="sk-ant-factory-secret")
    async with ClaudeClient(config=cfg, client_factory=factory, sleep_fn=_noop_sleep) as client:
        assert created_keys == ["sk-ant-factory-secret"]
        assert "sk-ant-factory-secret" not in repr(client)
        res = await client.generate_graph_delta("Sistem", "Kullanıcı")
        assert res.data.intent == "graph_update"

    assert fake_sdk.closed is True


# ---------------------------------------------------------------------------
# Configuration & Secret Safety Tests
# ---------------------------------------------------------------------------


def test_missing_api_key_raises_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ClaudeConfigurationError, match="ANTHROPIC_API_KEY"):
        ClaudeClient()


def test_blank_api_key_raises_configuration_error() -> None:
    cfg = AIConfig(anthropic_api_key="   ")
    with pytest.raises(ClaudeConfigurationError, match="ANTHROPIC_API_KEY"):
        ClaudeClient(config=cfg)


def test_invalid_retry_config_raises_configuration_error() -> None:
    fake_sdk = FakeAsyncAnthropic([])
    with pytest.raises(ClaudeConfigurationError, match="max_retries"):
        ClaudeClient(anthropic_client=fake_sdk, max_retries=-1)
    with pytest.raises(ClaudeConfigurationError, match="retry_backoff_seconds"):
        ClaudeClient(anthropic_client=fake_sdk, retry_backoff_seconds=-0.5)
    with pytest.raises(ClaudeConfigurationError, match="retry_backoff_seconds"):
        ClaudeClient(anthropic_client=fake_sdk, retry_backoff_seconds=float("inf"))


@pytest.mark.asyncio
async def test_api_key_never_leaks_in_repr_errors_or_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_key = "sk-ant-super-secret-do-not-leak-9999"
    sensitive_utterance = "TCKN 12345678901 Ahmet Yılmaz kredi kartı ödemesi yapsın"

    auth_err = anthropic.AuthenticationError(
        message=f"Invalid API key: {secret_key}",
        response=_make_httpx_response(401),
        body={"error": {"message": f"bad key {secret_key}"}},
    )
    fake_sdk = FakeAsyncAnthropic([auth_err])
    cfg = AIConfig(anthropic_api_key=secret_key)
    client = ClaudeClient(config=cfg, anthropic_client=fake_sdk, sleep_fn=_noop_sleep)

    assert secret_key not in repr(client)

    with caplog.at_level(logging.DEBUG, logger="app.ai_engine.client"):
        with pytest.raises(ClaudeAPIError) as exc_info:
            await client.generate_graph_delta(
                system_prompt="Sistem promptu",
                user_prompt=sensitive_utterance,
            )

    assert secret_key not in str(exc_info.value)
    assert sensitive_utterance not in str(exc_info.value)

    full_logs = "\n".join(record.getMessage() for record in caplog.records)
    assert secret_key not in full_logs
    assert sensitive_utterance not in full_logs
    assert "TCKN" not in full_logs
    assert "Ahmet" not in full_logs
    assert "claude-haiku-5-5" in full_logs
    assert GRAPH_DELTA_TOOL_NAME in full_logs
    assert "latency_ms=" in full_logs


@pytest.mark.asyncio
async def test_success_logs_contain_metrics_without_pii(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_key = "sk-ant-another-secret-key"
    sensitive_utterance = "Müşteri Ayşe Demir 0532 000 00 00 adres güncellemesi"
    fake_sdk = FakeAsyncAnthropic(
        [_make_tool_use_response(GRAPH_DELTA_TOOL_NAME, _valid_delta_payload())]
    )
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key=secret_key),
        anthropic_client=fake_sdk,
        sleep_fn=_noop_sleep,
    )

    with caplog.at_level(logging.INFO, logger="app.ai_engine.client"):
        await client.generate_graph_delta(
            system_prompt="Sistem gizli talimat",
            user_prompt=sensitive_utterance,
        )

    full_logs = "\n".join(record.getMessage() for record in caplog.records)
    assert secret_key not in full_logs
    assert sensitive_utterance not in full_logs
    assert "Ayşe Demir" not in full_logs
    assert "0532" not in full_logs
    assert "claude_call_success" in full_logs
    assert "model=claude-haiku-5-5" in full_logs
    assert f"tool_name={GRAPH_DELTA_TOOL_NAME}" in full_logs
    assert "attempt=1/3" in full_logs
    assert "latency_ms=" in full_logs


# ---------------------------------------------------------------------------
# Retry & Timeout Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_retry_on_rate_limit_then_succeeds() -> None:
    rate_limit_err = anthropic.RateLimitError(
        message="Rate limited",
        response=_make_httpx_response(429),
        body=None,
    )
    fake_sdk = FakeAsyncAnthropic(
        [
            rate_limit_err,
            _make_tool_use_response(GRAPH_DELTA_TOOL_NAME, _valid_delta_payload()),
        ]
    )
    sleep_delays: list[float] = []

    async def record_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        max_retries=2,
        retry_backoff_seconds=0.1,
        sleep_fn=record_sleep,
    )

    result = await client.generate_graph_delta("Sistem", "Kullanıcı")
    assert result.attempts == 2
    assert len(fake_sdk.messages.calls) == 2
    assert sleep_delays == [0.1]


@pytest.mark.asyncio
async def test_retry_on_server_500_twice_then_succeeds() -> None:
    server_err = anthropic.InternalServerError(
        message="Internal server error",
        response=_make_httpx_response(500),
        body=None,
    )
    fake_sdk = FakeAsyncAnthropic(
        [
            server_err,
            server_err,
            _make_tool_use_response(GRAPH_DELTA_TOOL_NAME, _valid_delta_payload()),
        ]
    )
    sleep_delays: list[float] = []

    async def record_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        max_retries=2,
        retry_backoff_seconds=0.1,
        sleep_fn=record_sleep,
    )

    result = await client.generate_graph_delta("Sistem", "Kullanıcı")
    assert result.attempts == 3
    assert len(fake_sdk.messages.calls) == 3
    assert sleep_delays == [0.1, 0.2]


@pytest.mark.asyncio
async def test_timeout_retries_exhausted_raises_claude_timeout_error() -> None:
    timeout_err = anthropic.APITimeoutError(request=_make_httpx_request())
    fake_sdk = FakeAsyncAnthropic([timeout_err, timeout_err, timeout_err])
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test", ai_timeout_seconds=1.0),
        anthropic_client=fake_sdk,
        max_retries=2,
        retry_backoff_seconds=0.0,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeTimeoutError) as exc_info:
        await client.generate_graph_delta("Sistem", "Kullanıcı")

    assert exc_info.value.attempts == 3
    assert exc_info.value.latency_ms is not None and exc_info.value.latency_ms >= 0.0
    assert len(fake_sdk.messages.calls) == 3


@pytest.mark.asyncio
async def test_asyncio_wait_for_enforces_timeout_on_hanging_call() -> None:
    async def slow_call(**kwargs: Any) -> Any:
        await asyncio.sleep(0.5)
        return _make_tool_use_response(GRAPH_DELTA_TOOL_NAME, _valid_delta_payload())

    fake_sdk = FakeAsyncAnthropic([slow_call, slow_call])
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test", ai_timeout_seconds=0.02),
        anthropic_client=fake_sdk,
        max_retries=1,
        retry_backoff_seconds=0.0,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeTimeoutError) as exc_info:
        await client.generate_graph_delta("Sistem", "Kullanıcı")

    assert exc_info.value.attempts == 2
    assert len(fake_sdk.messages.calls) == 2


@pytest.mark.asyncio
async def test_connection_error_retries_exhausted_raises_transient_error() -> None:
    conn_err = anthropic.APIConnectionError(request=_make_httpx_request())
    fake_sdk = FakeAsyncAnthropic([conn_err, conn_err])
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        max_retries=1,
        retry_backoff_seconds=0.0,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeTransientError) as exc_info:
        await client.generate_graph_delta("Sistem", "Kullanıcı")

    assert exc_info.value.attempts == 2
    assert len(fake_sdk.messages.calls) == 2


# ---------------------------------------------------------------------------
# Permanent (Non-Retryable) Error Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exc_factory", "expected_status"),
    [
        (
            lambda: anthropic.AuthenticationError(
                message="Unauthorized",
                response=_make_httpx_response(401),
                body=None,
            ),
            401,
        ),
        (
            lambda: anthropic.PermissionDeniedError(
                message="Forbidden",
                response=_make_httpx_response(403),
                body=None,
            ),
            403,
        ),
        (
            lambda: anthropic.BadRequestError(
                message="Bad request",
                response=_make_httpx_response(400),
                body=None,
            ),
            400,
        ),
    ],
)
async def test_permanent_api_errors_fail_fast_without_retry(
    exc_factory: Any,
    expected_status: int,
) -> None:
    fake_sdk = FakeAsyncAnthropic([exc_factory()])
    sleep_called = False

    async def fail_if_slept(delay: float) -> None:
        nonlocal sleep_called
        sleep_called = True

    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        max_retries=2,
        retry_backoff_seconds=0.1,
        sleep_fn=fail_if_slept,
    )

    with pytest.raises(ClaudeAPIError) as exc_info:
        await client.generate_graph_delta("Sistem", "Kullanıcı")

    assert exc_info.value.attempts == 1
    assert exc_info.value.status_code == expected_status
    assert len(fake_sdk.messages.calls) == 1
    assert sleep_called is False


# ---------------------------------------------------------------------------
# Malformed Response & Schema Validation Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_missing_content_blocks_raises_response_error() -> None:
    fake_sdk = FakeAsyncAnthropic([SimpleNamespace(content=[], stop_reason="end_turn")])
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeResponseError, match="no content blocks"):
        await client.generate_graph_delta("Sistem", "Kullanıcı")


@pytest.mark.asyncio
async def test_missing_tool_use_block_raises_response_error() -> None:
    fake_sdk = FakeAsyncAnthropic(
        [
            SimpleNamespace(
                content=[SimpleNamespace(type="text", text="Sadece metin döndüm.")],
                stop_reason="end_turn",
            )
        ]
    )
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeResponseError, match="did not contain a tool_use block"):
        await client.generate_graph_delta("Sistem", "Kullanıcı")


@pytest.mark.asyncio
async def test_wrong_tool_name_raises_response_error() -> None:
    fake_sdk = FakeAsyncAnthropic(
        [_make_tool_use_response("some_other_tool", _valid_delta_payload())]
    )
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeResponseError, match="Expected tool_use"):
        await client.generate_graph_delta("Sistem", "Kullanıcı")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_input", [None, "not-a-dict", ["list"], 123])
async def test_non_dict_tool_input_raises_response_error(bad_input: Any) -> None:
    fake_sdk = FakeAsyncAnthropic(
        [_make_tool_use_response(GRAPH_DELTA_TOOL_NAME, bad_input)]
    )
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeResponseError, match="must be a JSON object"):
        await client.generate_graph_delta("Sistem", "Kullanıcı")


@pytest.mark.asyncio
async def test_schema_mismatch_raises_claude_validation_error() -> None:
    invalid_payload = {
        "intent": "graph_update",
        "operations": [
            {"op": "add_node"}  # Missing required 'node' payload
        ],
    }
    fake_sdk = FakeAsyncAnthropic(
        [_make_tool_use_response(GRAPH_DELTA_TOOL_NAME, invalid_payload)]
    )
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeValidationError, match="GraphDeltaResult"):
        await client.generate_graph_delta("Sistem", "Kullanıcı")


# ---------------------------------------------------------------------------
# Input Validation Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("blank", ["", "   ", "\n\t"])
async def test_blank_prompts_raise_input_error_without_calling_api(blank: str) -> None:
    fake_sdk = FakeAsyncAnthropic([])
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeInputError, match="system_prompt"):
        await client.generate_graph_delta(blank, "Geçerli kullanıcı mesajı")

    with pytest.raises(ClaudeInputError, match="user_prompt"):
        await client.generate_graph_delta("Geçerli sistem mesajı", blank)

    assert len(fake_sdk.messages.calls) == 0


@pytest.mark.asyncio
async def test_non_positive_max_tokens_raises_input_error() -> None:
    fake_sdk = FakeAsyncAnthropic([])
    client = ClaudeClient(
        config=AIConfig(anthropic_api_key="sk-ant-test"),
        anthropic_client=fake_sdk,
        sleep_fn=_noop_sleep,
    )

    with pytest.raises(ClaudeInputError, match="max_tokens"):
        await client.generate_graph_delta("Sistem", "Kullanıcı", max_tokens=0)

    assert len(fake_sdk.messages.calls) == 0


# ---------------------------------------------------------------------------
# Optional Real Anthropic API Smoke Test
# ---------------------------------------------------------------------------


def _should_skip_smoke_test() -> bool:
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        return True
    flag = os.environ.get("RUN_CLAUDE_SMOKE_TESTS", "1").strip().lower()
    return flag in {"0", "false", "no"}


@pytest.mark.asyncio
@pytest.mark.skipif(
    _should_skip_smoke_test(),
    reason="Real Claude API smoke test requires ANTHROPIC_API_KEY (and RUN_CLAUDE_SMOKE_TESTS!=0).",
)
async def test_real_claude_api_smoke_graph_delta() -> None:
    """Live smoke test verifying real Anthropic tool_use round-trip."""
    async with ClaudeClient() as client:
        response = await client.generate_graph_delta(
            system_prompt=(
                "You are a diagram assistant. Always respond using the generate_graph_delta tool. "
                "For greetings or chitchat return intent='chitchat' with empty operations."
            ),
            user_prompt="Merhaba, sesim geliyor mu?",
            max_tokens=256,
        )

    assert isinstance(response.data, GraphDeltaResult)
    assert response.model == client.config.claude_delta_model
    assert response.tool_name == GRAPH_DELTA_TOOL_NAME
    assert response.latency_ms > 0.0
    assert response.attempts >= 1
