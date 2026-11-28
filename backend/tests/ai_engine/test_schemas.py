"""Unit tests for Task 1: AI engine config and Pydantic v2 / JSON Schema contracts."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.ai_engine.config import (
    DEFAULT_DELTA_MODEL,
    DEFAULT_SUMMARY_MODEL,
    DEFAULT_TIMEOUT_SECONDS,
    AIConfig,
    get_ai_config,
)
from app.ai_engine.schemas import (
    ActionItem,
    GraphDeltaResult,
    GraphEdge,
    GraphNode,
    GraphState,
    LockOwner,
    MeetingSummaryResult,
    NodePosition,
    PatchOp,
    SpeakerInfo,
    get_graph_delta_tool_schema,
    get_meeting_summary_tool_schema,
)


# ---------------------------------------------------------------------------
# AIConfig & get_ai_config tests
# ---------------------------------------------------------------------------


def test_ai_config_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "ANTHROPIC_API_KEY",
        "CLAUDE_DELTA_MODEL",
        "CLAUDE_SUMMARY_MODEL",
        "AI_TIMEOUT_SECONDS",
        "USE_MOCK_AI",
    ):
        monkeypatch.delenv(var, raising=False)

    cfg = get_ai_config()

    assert cfg.anthropic_api_key is None
    assert cfg.claude_delta_model == DEFAULT_DELTA_MODEL
    assert cfg.claude_summary_model == DEFAULT_SUMMARY_MODEL
    assert cfg.ai_timeout_seconds == DEFAULT_TIMEOUT_SECONDS
    assert cfg.use_mock_ai is False


def test_ai_config_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  sk-ant-test-key-123  ")
    monkeypatch.setenv("CLAUDE_DELTA_MODEL", "claude-haiku-4-5-20251001")
    monkeypatch.setenv("CLAUDE_SUMMARY_MODEL", "claude-sonnet-4-5-20250929")
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "22.5")
    monkeypatch.setenv("USE_MOCK_AI", "true")

    cfg = get_ai_config()

    assert cfg.anthropic_api_key == "sk-ant-test-key-123"
    assert cfg.claude_delta_model == "claude-haiku-4-5-20251001"
    assert cfg.claude_summary_model == "claude-sonnet-4-5-20250929"
    assert cfg.ai_timeout_seconds == 22.5
    assert cfg.use_mock_ai is True
    # Security / KVKK check: API key must never leak in repr()
    assert "sk-ant-test-key-123" not in repr(cfg)


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        ("true", True),
        ("TRUE", True),
        ("1", True),
        ("yes", True),
        (" Yes ", True),
        ("false", False),
        ("FALSE", False),
        ("0", False),
        ("no", False),
        ("  No  ", False),
    ],
)
def test_ai_config_use_mock_ai_parsing(
    monkeypatch: pytest.MonkeyPatch,
    raw_value: str,
    expected: bool,
) -> None:
    monkeypatch.setenv("USE_MOCK_AI", raw_value)
    assert get_ai_config().use_mock_ai is expected


def test_ai_config_invalid_use_mock_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USE_MOCK_AI", "maybe")
    with pytest.raises(ValueError, match="USE_MOCK_AI"):
        get_ai_config()


@pytest.mark.parametrize("bad_timeout", ["abc", "0", "-5", "-0.1", "nan", "inf"])
def test_ai_config_invalid_timeout_env(
    monkeypatch: pytest.MonkeyPatch,
    bad_timeout: str,
) -> None:
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", bad_timeout)
    with pytest.raises(ValueError, match="AI_TIMEOUT_SECONDS"):
        get_ai_config()


def test_ai_config_blank_api_key_becomes_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "    ")
    assert get_ai_config().anthropic_api_key is None


def test_ai_config_blank_model_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_DELTA_MODEL", "   ")
    with pytest.raises(ValueError, match="CLAUDE_DELTA_MODEL"):
        get_ai_config()


def test_ai_config_direct_validation() -> None:
    with pytest.raises(ValidationError):
        AIConfig(ai_timeout_seconds=-1.0)


# ---------------------------------------------------------------------------
# Normal schema validation tests (camelCase & snake_case)
# ---------------------------------------------------------------------------


def test_graph_state_camel_case_and_snake_case(
    sample_nodes: list[GraphNode],
    sample_edges: list[GraphEdge],
) -> None:
    camel_state = GraphState(
        sessionId="WB-1001",
        version=2,
        mode="PAUSED_EDITING",
        lockOwner={"userId": "u_tolga", "name": "Tolga"},
        nodes=sample_nodes,
        edges=sample_edges,
    )
    assert camel_state.session_id == "WB-1001"
    assert camel_state.lock_owner is not None
    assert camel_state.lock_owner.user_id == "u_tolga"

    dumped = camel_state.model_dump(by_alias=True)
    assert dumped["sessionId"] == "WB-1001"
    assert dumped["lockOwner"]["userId"] == "u_tolga"

    snake_state = GraphState(
        session_id="WB-1002",
        version=0,
        mode="LIVE",
        lock_owner=LockOwner(user_id="u_ozge", name="Özge"),
    )
    assert snake_state.session_id == "WB-1002"
    assert snake_state.nodes == []
    assert snake_state.edges == []


def test_speaker_info_both_naming_styles() -> None:
    s1 = SpeakerInfo(userId="u1", name="Nihan", color="#111111", timestamp="14:22:08")
    s2 = SpeakerInfo(user_id="u2", name="Naima")
    assert s1.user_id == "u1"
    assert s2.user_id == "u2"
    assert s2.color is None


def test_valid_patch_ops_and_graph_delta_result(sample_graph_state: GraphState) -> None:
    new_node = GraphNode(id="n_invoice", type="note", label="Fatura Gönder")
    updated_node = GraphNode(id="n_payment", type="process", label="3D Secure Ödeme")
    new_edge = GraphEdge(id="e_confirm_invoice", source="n_confirm", target="n_invoice")

    delta = GraphDeltaResult(
        intent="graph_update",
        operations=[
            PatchOp(op="add_node", node=new_node),
            PatchOp(op="update_node", target_id="n_payment", node=updated_node),
            PatchOp(op="add_edge", edge=new_edge),
            PatchOp(op="delete_edge", target_id="e_check_cart_retry"),
            PatchOp(op="delete_node", target_id="n_register"),
        ],
        reasoning="Fatura adımı eklendi ve ödeme etiketi güncellendi.",
    )

    assert sample_graph_state.version == 5
    assert delta.intent == "graph_update"
    assert len(delta.operations) == 5


def test_meeting_summary_result_valid(sample_transcript: list[dict[str, str]]) -> None:
    assert len(sample_transcript) == 4
    summary = MeetingSummaryResult(
        summary_md="## Özet\nE-ticaret ödeme akışı tasarlandı.",
        action_items=[
            ActionItem(owner="Özge", task="Ödeme API entegrasyonunu test et", priority="high"),
            ActionItem(owner="Tolga", task="Sepet geri dönüş animasyonunu ekle"),
        ],
        mermaid_code="flowchart TD\n  n_register[Kullanıcı Kaydı] --> n_cart[Sepet]",
    )
    assert summary.action_items[0].priority == "high"
    assert summary.action_items[1].priority == "medium"


# ---------------------------------------------------------------------------
# Claude tool JSON Schema helper tests
# ---------------------------------------------------------------------------


def test_tool_schemas_are_valid_json_schemas() -> None:
    delta_schema = get_graph_delta_tool_schema()
    summary_schema = get_meeting_summary_tool_schema()

    for schema in (delta_schema, summary_schema):
        assert isinstance(schema, dict)
        assert schema["type"] == "object"
        assert isinstance(schema["properties"], dict)
        assert isinstance(schema["required"], list)
        # Must serialize cleanly to JSON for Anthropic SDK requests
        serialized = json.dumps(schema, ensure_ascii=False)
        assert isinstance(serialized, str) and len(serialized) > 20

    assert "intent" in delta_schema["properties"]
    assert "operations" in delta_schema["properties"]
    assert "intent" in delta_schema["required"]

    assert "summary_md" in summary_schema["properties"]
    assert "action_items" in summary_schema["properties"]
    assert "mermaid_code" in summary_schema["properties"]
    assert "summary_md" in summary_schema["required"]
    assert "mermaid_code" in summary_schema["required"]


# ---------------------------------------------------------------------------
# Boundary and error validation tests
# ---------------------------------------------------------------------------


def test_invalid_node_type_raises() -> None:
    with pytest.raises(ValidationError):
        GraphNode(id="n1", type="mindmap", label="Geçersiz Tip")  # type: ignore[arg-type]


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_blank_required_strings_raise(blank: str) -> None:
    with pytest.raises(ValidationError):
        GraphNode(id=blank, type="process", label="Geçerli")
    with pytest.raises(ValidationError):
        GraphNode(id="n1", type="process", label=blank)
    with pytest.raises(ValidationError):
        GraphEdge(id=blank, source="n1", target="n2")
    with pytest.raises(ValidationError):
        GraphEdge(id="e1", source=blank, target="n2")
    with pytest.raises(ValidationError):
        GraphEdge(id="e1", source="n1", target=blank)
    with pytest.raises(ValidationError):
        GraphState(sessionId=blank)
    with pytest.raises(ValidationError):
        ActionItem(owner=blank, task="Görev")
    with pytest.raises(ValidationError):
        ActionItem(owner="Nihan", task=blank)
    with pytest.raises(ValidationError):
        MeetingSummaryResult(summary_md=blank, mermaid_code="flowchart TD\nA-->B")
    with pytest.raises(ValidationError):
        MeetingSummaryResult(summary_md="Özet", mermaid_code=blank)


def test_negative_version_raises() -> None:
    with pytest.raises(ValidationError):
        GraphState(sessionId="WB-1", version=-1)


@pytest.mark.parametrize("bad_coord", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_node_position_raises(bad_coord: float) -> None:
    with pytest.raises(ValidationError):
        NodePosition(x=bad_coord, y=10.0)


def test_invalid_patch_op_combinations_raise() -> None:
    node = GraphNode(id="n_cart", type="process", label="Sepet")

    # Invalid op literal
    with pytest.raises(ValidationError):
        PatchOp(op="move_node", node=node)  # type: ignore[arg-type]

    # add_node without node
    with pytest.raises(ValidationError, match="add_node"):
        PatchOp(op="add_node")

    # update_node without target_id
    with pytest.raises(ValidationError, match="target_id"):
        PatchOp(op="update_node", node=node)

    # update_node without node
    with pytest.raises(ValidationError, match="node"):
        PatchOp(op="update_node", target_id="n_cart")

    # update_node with mismatched target_id and node.id
    with pytest.raises(ValidationError, match="match"):
        PatchOp(op="update_node", target_id="n_other", node=node)

    # add_edge without edge
    with pytest.raises(ValidationError, match="add_edge"):
        PatchOp(op="add_edge")

    # delete_node / delete_edge without target_id or whitespace target_id
    for delete_op in ("delete_node", "delete_edge"):
        with pytest.raises(ValidationError, match="target_id"):
            PatchOp(op=delete_op)  # type: ignore[arg-type]
        with pytest.raises(ValidationError, match="target_id"):
            PatchOp(op=delete_op, target_id="   ")  # type: ignore[arg-type]


def test_invalid_delta_intent_and_priority_raise() -> None:
    with pytest.raises(ValidationError):
        GraphDeltaResult(intent="unknown_intent")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ActionItem(owner="Naima", task="Test", priority="urgent")  # type: ignore[arg-type]
