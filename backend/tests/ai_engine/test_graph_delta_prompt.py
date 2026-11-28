"""Isolated, deterministic unit tests for ``app.ai_engine.prompts.graph_delta``."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest

from app.ai_engine.prompts import (
    DEFAULT_MAX_CONTEXT_MESSAGES,
    GRAPH_DELTA_FEW_SHOT_EXAMPLES,
    FewShotExample,
    GraphDeltaPromptBundle,
    PromptBuildError,
    build_graph_delta_prompts,
    build_graph_delta_system_prompt,
    build_graph_delta_user_prompt,
    format_few_shot_examples,
    serialize_graph_for_prompt,
)
from app.ai_engine.schemas import GraphDeltaResult, GraphState
from app.models.graph import GraphState as BackendGraphState


# ---------------------------------------------------------------------------
# System Prompt & Few-Shot Examples
# ---------------------------------------------------------------------------


def test_build_system_prompt_contains_all_required_rules_and_categories() -> None:
    prompt = build_graph_delta_system_prompt()

    # All 6 node categories
    for category in ("start", "process", "decision", "actor", "note", "end"):
        assert f"`{category}`" in prompt

    # Summarization, decision edge labels, voice commands, chitchat guard, interrupt rules
    assert "2–5 kelimelik" in prompt
    assert "`description`" in prompt
    assert '"Evet"' in prompt and '"Hayır"' in prompt and '"Başarısızsa"' in prompt
    assert 'intent="voice_command"' in prompt
    assert 'intent="chitchat"' in prompt
    assert "`current_graph`" in prompt
    assert '"pinned": true' in prompt
    assert "`position`" in prompt
    assert "## Örnekler (Few-Shot)" in prompt


def test_build_system_prompt_without_few_shot_excludes_examples() -> None:
    with_examples = build_graph_delta_system_prompt(include_few_shot=True)
    without_examples = build_graph_delta_system_prompt(include_few_shot=False)

    assert "## Örnekler (Few-Shot)" not in without_examples
    assert len(without_examples) < len(with_examples)
    assert "2–5 kelimelik" in without_examples


def test_all_few_shot_examples_match_graph_delta_schema() -> None:
    assert len(GRAPH_DELTA_FEW_SHOT_EXAMPLES) >= 5

    intents_seen: set[str] = set()
    for example in GRAPH_DELTA_FEW_SHOT_EXAMPLES:
        assert isinstance(example, FewShotExample)
        validated = GraphDeltaResult.model_validate(example.expected_output)
        intents_seen.add(validated.intent)
        # No example should emit canvas coordinates
        raw_json = json.dumps(example.expected_output, ensure_ascii=False)
        assert '"position"' not in raw_json

    assert intents_seen == {"graph_update", "voice_command", "chitchat"}


def test_system_prompt_and_few_shot_reject_invalid_types() -> None:
    with pytest.raises(PromptBuildError, match="include_few_shot"):
        build_graph_delta_system_prompt(include_few_shot="yes")  # type: ignore[arg-type]

    with pytest.raises(PromptBuildError, match="examples"):
        format_few_shot_examples("not-a-sequence")  # type: ignore[arg-type]

    with pytest.raises(PromptBuildError, match="FewShotExample"):
        format_few_shot_examples(["bad-item"])  # type: ignore[list-item]


# ---------------------------------------------------------------------------
# Graph State Serialization (Token Savings & Interrupt Preservation)
# ---------------------------------------------------------------------------


def test_serialize_graph_strips_position_and_visual_metadata_and_keeps_pinned(
    sample_graph_state: GraphState,
) -> None:
    original_snapshot = sample_graph_state.model_dump(by_alias=True)

    serialized = serialize_graph_for_prompt(sample_graph_state)

    assert set(serialized.keys()) == {"nodes", "edges"}
    assert len(serialized["nodes"]) == len(sample_graph_state.nodes)
    assert len(serialized["edges"]) == len(sample_graph_state.edges)

    nodes_by_id = {n["id"]: n for n in serialized["nodes"]}

    # Position and speaker visual metadata must be completely absent
    for node in serialized["nodes"]:
        assert "position" not in node
        assert "userId" not in node
        assert "color" not in node
        assert "timestamp" not in node

    # Speaker name preserved as plain string; description preserved when present
    assert nodes_by_id["n_register"]["speaker"] == "Tolga"
    assert nodes_by_id["n_register"]["description"] == "Yeni kullanıcı hesap oluşturur"
    assert "pinned" not in nodes_by_id["n_register"]

    # Pinned node explicitly preserves pinned: True
    assert nodes_by_id["n_payment"]["pinned"] is True
    assert nodes_by_id["n_payment"]["speaker"] == "Nihan"

    # Edges exclude animated visual flag and keep decision labels
    edges_by_id = {e["id"]: e for e in serialized["edges"]}
    for edge in serialized["edges"]:
        assert "animated" not in edge
    assert edges_by_id["e_check_confirm"]["label"] == "Evet"
    assert edges_by_id["e_check_cart_retry"]["label"] == "Başarısızsa"
    assert "label" not in edges_by_id["e_register_cart"]

    # Caller input must never be mutated
    assert sample_graph_state.model_dump(by_alias=True) == original_snapshot


def test_serialize_graph_accepts_dict_and_backend_model_and_empty_graph(
    sample_graph_state: GraphState,
) -> None:
    as_dict = sample_graph_state.model_dump(by_alias=True)
    backend_model = BackendGraphState.model_validate(as_dict)

    from_dict = serialize_graph_for_prompt(as_dict)
    from_backend = serialize_graph_for_prompt(backend_model)
    assert from_dict == from_backend

    empty = serialize_graph_for_prompt({"sessionId": "WB-EMPTY", "nodes": [], "edges": []})
    assert empty == {"nodes": [], "edges": []}


@pytest.mark.parametrize(
    "invalid_graph",
    [
        None,
        "invalid",
        123,
        {"nodes": "not-a-list"},
        {"sessionId": ""},
    ],
)
def test_serialize_graph_rejects_invalid_inputs(invalid_graph: Any) -> None:
    with pytest.raises(PromptBuildError):
        serialize_graph_for_prompt(invalid_graph)


# ---------------------------------------------------------------------------
# User Prompt & Bundle Builder
# ---------------------------------------------------------------------------


def test_build_user_prompt_happy_path_and_excludes_coordinates(
    sample_graph_state: GraphState,
) -> None:
    prompt = build_graph_delta_user_prompt(
        current_graph=sample_graph_state,
        new_utterance="Ödeme adımından sonra kargo bildirimi eklensin.",
        speaker_name="Nihan",
        recent_context=[
            "Tolga: Kullanıcı kayıt ekranından girsin.",
            "Özge: Sonra sepet ve ödeme olsun.",
        ],
    )

    assert "current_graph" in prompt
    assert '"n_payment"' in prompt
    assert '"pinned":true' in prompt
    assert '"position"' not in prompt
    assert "240.0" not in prompt
    assert "#F59E0B" not in prompt
    assert "animated" not in prompt
    assert "Konuşmacı: Nihan" in prompt
    assert "Ödeme adımından sonra kargo bildirimi eklensin." in prompt
    assert "- Tolga: Kullanıcı kayıt ekranından girsin." in prompt


def test_build_user_prompt_limits_recent_context_to_latest_messages(
    sample_graph_state: GraphState,
) -> None:
    messages = [f"Konuşmacı: Mesaj {i}" for i in range(1, 11)]

    default_prompt = build_graph_delta_user_prompt(
        current_graph=sample_graph_state,
        new_utterance="Yeni adım ekle",
        speaker_name="Tolga",
        recent_context=messages,
    )
    assert DEFAULT_MAX_CONTEXT_MESSAGES == 6
    assert "Mesaj 4" not in default_prompt
    assert "Mesaj 5" in default_prompt
    assert "Mesaj 10" in default_prompt

    custom_prompt = build_graph_delta_user_prompt(
        current_graph=sample_graph_state,
        new_utterance="Yeni adım ekle",
        speaker_name="Tolga",
        recent_context=messages,
        max_context_messages=2,
    )
    assert "Mesaj 8" not in custom_prompt
    assert "Mesaj 9" in custom_prompt
    assert "Mesaj 10" in custom_prompt

    zero_context_prompt = build_graph_delta_user_prompt(
        current_graph=sample_graph_state,
        new_utterance="Yeni adım ekle",
        speaker_name="Tolga",
        recent_context=messages,
        max_context_messages=0,
    )
    assert "(Yok)" in zero_context_prompt


@pytest.mark.parametrize(
    "kwargs",
    [
        {"new_utterance": "", "speaker_name": "Nihan"},
        {"new_utterance": "   \t\n ", "speaker_name": "Nihan"},
        {"new_utterance": None, "speaker_name": "Nihan"},
        {"new_utterance": "Sepet adımını sil", "speaker_name": ""},
        {"new_utterance": "Sepet adımını sil", "speaker_name": 42},
        {"new_utterance": "Sepet adımını sil", "speaker_name": "Nihan", "recent_context": "not-a-list"},
        {"new_utterance": "Sepet adımını sil", "speaker_name": "Nihan", "recent_context": ["ok", 123]},
        {"new_utterance": "Sepet adımını sil", "speaker_name": "Nihan", "max_context_messages": -1},
        {"new_utterance": "Sepet adımını sil", "speaker_name": "Nihan", "max_context_messages": True},
    ],
)
def test_build_user_prompt_validates_inputs(
    sample_graph_state: GraphState,
    kwargs: dict[str, Any],
) -> None:
    with pytest.raises(PromptBuildError):
        build_graph_delta_user_prompt(current_graph=sample_graph_state, **kwargs)


def test_build_graph_delta_prompts_bundle_and_kvkk_safe_logging(
    sample_graph_state: GraphState,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_utterance = "TC 12345678901 için ödeme adımını güncelle"
    secret_speaker = "GizliKonusmaci"

    with caplog.at_level(logging.DEBUG, logger="app.ai_engine.prompts.graph_delta"):
        bundle = build_graph_delta_prompts(
            current_graph=sample_graph_state,
            new_utterance=secret_utterance,
            speaker_name=secret_speaker,
            recent_context=["Önceki mesaj"],
        )

    assert isinstance(bundle, GraphDeltaPromptBundle)
    assert "## Örnekler (Few-Shot)" in bundle.system_prompt
    assert secret_utterance in bundle.user_prompt

    # KVKK compliance: raw speech and speaker PII must never appear in logs
    combined_logs = "\n".join(record.getMessage() for record in caplog.records)
    assert "graph_delta_prompt_built" in combined_logs
    assert "12345678901" not in combined_logs
    assert secret_utterance not in combined_logs
    assert secret_speaker not in combined_logs
