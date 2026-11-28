"""Comprehensive pytest suite for ``app.ai_engine.services.validator``."""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from typing import Any

import pytest

from app.ai_engine.schemas import (
    GraphDeltaResult,
    GraphEdge,
    GraphNode,
    GraphState,
    NodePosition,
    PatchOp,
    SpeakerInfo,
)
from app.ai_engine.services import (
    DeltaValidationResult,
    GraphPatchValidator,
    PatchValidationError,
    PatchValidationResult,
    validate_graph_delta,
    validate_patch_operations,
)
from app.ai_engine.services.validator import (
    REASON_BROKEN_EDGE_ENDPOINT,
    REASON_DUPLICATE_EDGE,
    REASON_DUPLICATE_EDGE_ID_RENAMED,
    REASON_DUPLICATE_NODE_ID_RENAMED,
    REASON_INVALID_OPERATION_PAYLOAD,
    REASON_INVALID_OPERATION_TYPE,
    REASON_MISSING_TARGET_EDGE,
    REASON_MISSING_TARGET_NODE,
    REASON_ORPHAN_EDGE_CLEANUP,
    REASON_REMAPPED_EDGE_REFERENCE,
    REASON_REMAPPED_NODE_REFERENCE,
    REASON_SELF_LOOP_EDGE,
)
from app.models.graph import GraphState as BackendGraphState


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


def _empty_graph() -> GraphState:
    return GraphState(sessionId="WB-EMPTY", version=0, nodes=[], edges=[])


# ---------------------------------------------------------------------------
# Normal Flows
# ---------------------------------------------------------------------------


def test_valid_basic_operations_pass_through_unchanged(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        PatchOp(
            op="add_node",
            node=GraphNode(id="n_invoice", type="process", label="Fatura Oluştur"),
        ),
        PatchOp(
            op="add_edge",
            edge=GraphEdge(
                id="e_confirm_invoice",
                source="n_confirm",
                target="n_invoice",
                label="Onay Sonrası",
            ),
        ),
        PatchOp(
            op="update_node",
            target_id="n_invoice",
            node=GraphNode(
                id="n_invoice",
                type="process",
                label="E-Fatura Oluştur",
                description="Otomatik fatura kesimi",
            ),
        ),
        PatchOp(op="delete_edge", target_id="e_check_cart_retry"),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert isinstance(result, PatchValidationResult)
    assert len(result.operations) == 4
    assert result.dropped_count == 0
    assert result.adjusted_count == 0
    assert result.generated_count == 0
    assert result.has_modifications is False
    assert [op.op for op in result.operations] == [
        "add_node",
        "add_edge",
        "update_node",
        "delete_edge",
    ]


def test_chained_add_node_then_add_edge_then_update_node_in_same_batch() -> None:
    graph = _empty_graph()
    ops = [
        PatchOp(
            op="add_node",
            node=GraphNode(id="n_start", type="start", label="Başlangıç"),
        ),
        PatchOp(
            op="add_node",
            node=GraphNode(id="n_verify", type="process", label="Doğrulama"),
        ),
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_1", source="n_start", target="n_verify"),
        ),
        PatchOp(
            op="update_node",
            target_id="n_verify",
            node=GraphNode(id="n_verify", type="decision", label="Doğrulama Başarılı mı?"),
        ),
    ]

    result = validate_patch_operations(graph, ops)

    assert len(result.operations) == 4
    assert result.dropped_count == 0
    assert result.adjusted_count == 0
    assert result.operations[3].node is not None
    assert result.operations[3].node.type == "decision"


def test_validate_graph_delta_and_facade_class(sample_graph_state: GraphState) -> None:
    validator = GraphPatchValidator()
    delta = GraphDeltaResult(
        intent="voice_command",
        operations=[
            PatchOp(op="delete_node", target_id="n_nonexistent"),
            PatchOp(
                op="add_node",
                node=GraphNode(id="n_shipping", type="process", label="Kargo Hazırlığı"),
            ),
        ],
        reasoning="Kargo adımı eklendi.",
    )

    res = validator.validate_delta(sample_graph_state, delta)

    assert isinstance(res, DeltaValidationResult)
    assert res.delta.intent == "voice_command"
    assert res.delta.reasoning == "Kargo adımı eklendi."
    assert len(res.delta.operations) == 1
    assert res.delta.operations[0].op == "add_node"
    assert res.validation.dropped_count == 1
    assert res.validation.dropped[0].reason == REASON_MISSING_TARGET_NODE


def test_compatible_with_dict_graph_backend_model_and_patch_engine(
    sample_graph_state: GraphState,
) -> None:
    graph_dict = sample_graph_state.model_dump(by_alias=True)
    backend_graph = BackendGraphState.model_validate(graph_dict)

    ops = [
        PatchOp(op="delete_node", target_id="n_cart"),
        PatchOp(
            op="add_node",
            node=GraphNode(id="n_express", type="process", label="Hızlı Ödeme"),
        ),
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_reg_express", source="n_register", target="n_express"),
        ),
    ]

    from_dict = validate_patch_operations(graph_dict, ops)
    from_backend = validate_patch_operations(backend_graph, ops)
    assert len(from_dict.operations) == len(from_backend.operations)

    # Apply validated ops through backend patch_engine to verify 100% compatibility
    new_graph, applied = apply_patch_operations(backend_graph, from_backend.operations)
    node_ids = {n.id for n in new_graph.nodes}
    edge_ids = {e.id for e in new_graph.edges}

    assert "n_cart" not in node_ids
    assert "n_express" in node_ids
    assert "e_reg_express" in edge_ids
    assert "e_register_cart" not in edge_ids
    assert "e_cart_payment" not in edge_ids
    assert "e_check_cart_retry" not in edge_ids
    # Every validated operation (3 orphan delete_edge + 1 delete_node + 1 add_node + 1 add_edge) applied cleanly
    assert len(applied) == len(from_backend.operations) == 6


# ---------------------------------------------------------------------------
# Missing target_id Protection
# ---------------------------------------------------------------------------


def test_missing_target_id_dropped_for_update_delete_node_and_delete_edge(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        PatchOp(
            op="update_node",
            target_id="n_ghost",
            node=GraphNode(id="n_ghost", type="process", label="Hayalet"),
        ),
        PatchOp(op="delete_node", target_id="n_ghost"),
        PatchOp(op="delete_edge", target_id="e_ghost"),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert result.operations == []
    assert result.dropped_count == 3
    assert [issue.reason for issue in result.dropped] == [
        REASON_MISSING_TARGET_NODE,
        REASON_MISSING_TARGET_NODE,
        REASON_MISSING_TARGET_EDGE,
    ]
    assert [issue.op for issue in result.dropped] == [
        "update_node",
        "delete_node",
        "delete_edge",
    ]


def test_sequential_delete_node_blocks_subsequent_update_and_delete(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        PatchOp(op="delete_node", target_id="n_confirm"),
        PatchOp(
            op="update_node",
            target_id="n_confirm",
            node=GraphNode(id="n_confirm", type="end", label="Yeni Onay"),
        ),
        PatchOp(op="delete_node", target_id="n_confirm"),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    # 1 orphan delete_edge (e_check_confirm) + 1 delete_node (n_confirm)
    assert [(op.op, op.target_id) for op in result.operations] == [
        ("delete_edge", "e_check_confirm"),
        ("delete_node", "n_confirm"),
    ]
    assert result.dropped_count == 2
    assert all(issue.reason == REASON_MISSING_TARGET_NODE for issue in result.dropped)


# ---------------------------------------------------------------------------
# Broken Edge, Self-Loop & Duplicate Edge Rules
# ---------------------------------------------------------------------------


def test_broken_source_or_target_edges_are_blocked(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_bad_src", source="n_missing", target="n_cart"),
        ),
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_bad_tgt", source="n_cart", target="n_missing"),
        ),
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_bad_both", source="n_x", target="n_y"),
        ),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert result.operations == []
    assert result.dropped_count == 3
    assert all(issue.reason == REASON_BROKEN_EDGE_ENDPOINT for issue in result.dropped)


def test_add_edge_to_node_deleted_earlier_in_same_batch_is_blocked(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        PatchOp(op="delete_node", target_id="n_confirm"),
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_late", source="n_payment", target="n_confirm"),
        ),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert [op.op for op in result.operations] == ["delete_edge", "delete_node"]
    assert result.dropped_count == 1
    assert result.dropped[0].op == "add_edge"
    assert result.dropped[0].reason == REASON_BROKEN_EDGE_ENDPOINT


def test_self_loop_edge_is_blocked(sample_graph_state: GraphState) -> None:
    ops = [
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_self", source="n_cart", target="n_cart", label="Tekrar"),
        )
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert result.operations == []
    assert result.dropped_count == 1
    assert result.dropped[0].reason == REASON_SELF_LOOP_EDGE


def test_duplicate_edge_blocked_and_distinct_labels_allowed(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        # Exact duplicate of existing e_check_confirm (source=n_payment_check, target=n_confirm, label="Evet")
        PatchOp(
            op="add_edge",
            edge=GraphEdge(
                id="e_dup_1",
                source="n_payment_check",
                target="n_confirm",
                label="  Evet  ",
            ),
        ),
        # Duplicate of unlabeled e_register_cart (label=None vs label="   ")
        PatchOp(
            op="add_edge",
            edge=GraphEdge(
                id="e_dup_2",
                source="n_register",
                target="n_cart",
                label="   ",
            ),
        ),
        # Distinct label between same endpoints -> ALLOWED
        PatchOp(
            op="add_edge",
            edge=GraphEdge(
                id="e_distinct_label",
                source="n_payment_check",
                target="n_confirm",
                label="Manuel Onay",
            ),
        ),
        # Exact duplicate of the newly added edge in the same batch -> BLOCKED
        PatchOp(
            op="add_edge",
            edge=GraphEdge(
                id="e_dup_3",
                source="n_payment_check",
                target="n_confirm",
                label="Manuel Onay",
            ),
        ),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert len(result.operations) == 1
    assert result.operations[0].edge is not None
    assert result.operations[0].edge.id == "e_distinct_label"
    assert result.dropped_count == 3
    assert all(issue.reason == REASON_DUPLICATE_EDGE for issue in result.dropped)


def test_delete_edge_then_readd_same_connection_is_allowed(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        PatchOp(op="delete_edge", target_id="e_register_cart"),
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_register_cart_new", source="n_register", target="n_cart"),
        ),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert len(result.operations) == 2
    assert result.dropped_count == 0


# ---------------------------------------------------------------------------
# Duplicate ID Management
# ---------------------------------------------------------------------------


def test_duplicate_node_id_against_existing_graph_renames_and_keeps_batch_consistent(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        # Collides with existing 'n_cart' -> deterministically renamed to 'n_cart_2'
        PatchOp(
            op="add_node",
            node=GraphNode(id="n_cart", type="process", label="Yeni Sepet"),
        ),
        # Subsequent edge & update in same batch referring to 'n_cart' remap to 'n_cart_2'
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_to_new_cart", source="n_confirm", target="n_cart"),
        ),
        PatchOp(
            op="update_node",
            target_id="n_cart",
            node=GraphNode(id="n_cart", type="process", label="Güncel Yeni Sepet"),
        ),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert result.dropped_count == 0
    assert result.node_id_map == {"n_cart": "n_cart_2"}
    assert len(result.operations) == 3

    add_op, edge_op, update_op = result.operations
    assert add_op.node is not None and add_op.node.id == "n_cart_2"
    assert edge_op.edge is not None and edge_op.edge.target == "n_cart_2"
    assert update_op.target_id == "n_cart_2"
    assert update_op.node is not None and update_op.node.id == "n_cart_2"

    assert [issue.reason for issue in result.adjusted] == [
        REASON_DUPLICATE_NODE_ID_RENAMED,
        REASON_REMAPPED_NODE_REFERENCE,
        REASON_REMAPPED_NODE_REFERENCE,
    ]


def test_duplicate_node_id_within_same_batch_and_existing_suffix_collision() -> None:
    graph = GraphState(
        sessionId="WB-DUP",
        nodes=[
            GraphNode(id="n_step", type="process", label="Adım 1"),
            GraphNode(id="n_step_2", type="process", label="Adım 2"),
        ],
        edges=[],
    )
    ops = [
        PatchOp(op="add_node", node=GraphNode(id="n_step", type="process", label="Adım 3")),
        PatchOp(op="add_node", node=GraphNode(id="n_step", type="process", label="Adım 4")),
    ]

    result = validate_patch_operations(graph, ops)

    assert result.dropped_count == 0
    assert [op.node.id for op in result.operations if op.node] == ["n_step_3", "n_step_4"]
    assert result.adjusted_count == 2
    assert all(issue.reason == REASON_DUPLICATE_NODE_ID_RENAMED for issue in result.adjusted)


def test_duplicate_edge_id_different_connection_renames_and_remaps_delete(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        # Collides with existing 'e_register_cart' ID, but connects different nodes -> rename to 'e_register_cart_2'
        PatchOp(
            op="add_edge",
            edge=GraphEdge(
                id="e_register_cart",
                source="n_register",
                target="n_payment",
                label="Hızlı Geçiş",
            ),
        ),
        # Subsequent delete_edge targeting 'e_register_cart' resolves to the renamed 'e_register_cart_2'
        PatchOp(op="delete_edge", target_id="e_register_cart"),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert result.dropped_count == 0
    assert result.edge_id_map == {"e_register_cart": "e_register_cart_2"}
    assert len(result.operations) == 2
    assert result.operations[0].edge is not None
    assert result.operations[0].edge.id == "e_register_cart_2"
    assert result.operations[1].target_id == "e_register_cart_2"
    assert [issue.reason for issue in result.adjusted] == [
        REASON_DUPLICATE_EDGE_ID_RENAMED,
        REASON_REMAPPED_EDGE_REFERENCE,
    ]


def test_duplicate_edge_id_with_same_connection_is_dropped_not_renamed(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_register_cart", source="n_register", target="n_cart"),
        )
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert result.operations == []
    assert result.dropped_count == 1
    assert result.dropped[0].reason == REASON_DUPLICATE_EDGE
    assert result.adjusted_count == 0
    assert result.edge_id_map == {}


# ---------------------------------------------------------------------------
# Orphan Edge Cleanup
# ---------------------------------------------------------------------------


def test_delete_node_cleans_single_orphan_edge(sample_graph_state: GraphState) -> None:
    # n_register has 1 connected edge: e_register_cart (source == n_register)
    ops = [PatchOp(op="delete_node", target_id="n_register")]

    result = validate_patch_operations(sample_graph_state, ops)

    assert [(op.op, op.target_id) for op in result.operations] == [
        ("delete_edge", "e_register_cart"),
        ("delete_node", "n_register"),
    ]
    assert result.generated_count == 1
    assert result.generated[0].reason == REASON_ORPHAN_EDGE_CLEANUP
    assert result.dropped_count == 0


def test_delete_node_cleans_multiple_incoming_and_outgoing_orphan_edges_without_duplicates(
    sample_graph_state: GraphState,
) -> None:
    # n_cart has 3 edges: e_register_cart (incoming), e_cart_payment (outgoing), e_check_cart_retry (incoming)
    ops = [
        PatchOp(op="delete_node", target_id="n_cart"),
        # Manual delete_edge after delete_node must be dropped (no duplicate deletion)
        PatchOp(op="delete_edge", target_id="e_cart_payment"),
        PatchOp(op="delete_edge", target_id="e_register_cart"),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    assert [(op.op, op.target_id) for op in result.operations] == [
        ("delete_edge", "e_register_cart"),
        ("delete_edge", "e_cart_payment"),
        ("delete_edge", "e_check_cart_retry"),
        ("delete_node", "n_cart"),
    ]
    assert result.generated_count == 3
    assert result.dropped_count == 2
    assert all(issue.reason == REASON_MISSING_TARGET_EDGE for issue in result.dropped)


def test_manual_delete_edge_before_delete_node_produces_no_duplicate_cleanup(
    sample_graph_state: GraphState,
) -> None:
    ops = [
        PatchOp(op="delete_edge", target_id="e_cart_payment"),
        PatchOp(op="delete_node", target_id="n_cart"),
    ]

    result = validate_patch_operations(sample_graph_state, ops)

    delete_edge_targets = [op.target_id for op in result.operations if op.op == "delete_edge"]
    assert delete_edge_targets == ["e_cart_payment", "e_register_cart", "e_check_cart_retry"]
    assert len(delete_edge_targets) == len(set(delete_edge_targets))
    assert result.generated_count == 2
    assert result.dropped_count == 0


def test_delete_node_cleans_edge_added_earlier_in_same_batch() -> None:
    graph = _empty_graph()
    ops = [
        PatchOp(op="add_node", node=GraphNode(id="n_a", type="start", label="A")),
        PatchOp(op="add_node", node=GraphNode(id="n_b", type="end", label="B")),
        PatchOp(op="add_edge", edge=GraphEdge(id="e_ab", source="n_a", target="n_b")),
        PatchOp(op="delete_node", target_id="n_b"),
    ]

    result = validate_patch_operations(graph, ops)

    assert [(op.op, op.target_id) for op in result.operations] == [
        ("add_node", None),
        ("add_node", None),
        ("add_edge", None),
        ("delete_edge", "e_ab"),
        ("delete_node", "n_b"),
    ]
    assert result.generated_count == 1


# ---------------------------------------------------------------------------
# Edge Cases, Error Handling, Immutability & KVKK Logging
# ---------------------------------------------------------------------------


def test_empty_graph_and_empty_operations_list() -> None:
    result = validate_patch_operations(_empty_graph(), [])
    assert result.operations == []
    assert result.dropped_count == 0
    assert result.adjusted_count == 0
    assert result.generated_count == 0
    assert result.has_modifications is False


@pytest.mark.parametrize("bad_graph", [None, "invalid", 123, {"missing": "session_id"}])
def test_invalid_current_graph_raises_patch_validation_error(bad_graph: Any) -> None:
    with pytest.raises(PatchValidationError):
        validate_patch_operations(bad_graph, [])


@pytest.mark.parametrize("bad_ops", [None, "not-a-list", b"bytes", 42, {"op": "add_node"}])
def test_invalid_operations_container_raises_patch_validation_error(
    sample_graph_state: GraphState,
    bad_ops: Any,
) -> None:
    with pytest.raises(PatchValidationError):
        validate_patch_operations(sample_graph_state, bad_ops)


@pytest.mark.parametrize("bad_delta", [None, "bad", 123, {"intent": "unknown_intent"}])
def test_invalid_delta_raises_patch_validation_error(
    sample_graph_state: GraphState,
    bad_delta: Any,
) -> None:
    with pytest.raises(PatchValidationError):
        validate_graph_delta(sample_graph_state, bad_delta)


def test_malformed_individual_operations_are_dropped_without_failing_batch(
    sample_graph_state: GraphState,
) -> None:
    mixed_ops: list[Any] = [
        None,
        12345,
        {"op": "add_node"},  # Missing required 'node'
        {"op": "unknown_op", "target_id": "n_cart"},
        {
            "op": "add_node",
            "node": {"id": "n_valid", "type": "note", "label": "Geçerli Not"},
        },
    ]

    result = validate_patch_operations(sample_graph_state, mixed_ops)

    assert len(result.operations) == 1
    assert result.operations[0].node is not None
    assert result.operations[0].node.id == "n_valid"
    assert result.dropped_count == 4
    assert [issue.reason for issue in result.dropped] == [
        REASON_INVALID_OPERATION_TYPE,
        REASON_INVALID_OPERATION_TYPE,
        REASON_INVALID_OPERATION_PAYLOAD,
        REASON_INVALID_OPERATION_PAYLOAD,
    ]


def test_inputs_are_never_mutated(sample_graph_state: GraphState) -> None:
    graph_snapshot = sample_graph_state.model_dump(by_alias=True)
    input_ops = [
        PatchOp(
            op="add_node",
            node=GraphNode(
                id="n_cart",
                type="process",
                label="Duplicate Cart",
                position=NodePosition(x=10.0, y=20.0),
            ),
        ),
        PatchOp(
            op="add_edge",
            edge=GraphEdge(id="e_new", source="n_register", target="n_cart"),
        ),
        PatchOp(op="delete_node", target_id="n_confirm"),
    ]
    ops_snapshot = [op.model_dump(by_alias=True) for op in input_ops]
    delta = GraphDeltaResult(
        intent="graph_update",
        operations=input_ops,
        reasoning="Test immutability",
    )
    delta_snapshot = delta.model_dump(by_alias=True)

    res = validate_graph_delta(sample_graph_state, delta)

    # Mutate returned objects to ensure deep isolation from inputs
    assert res.delta.operations[0].node is not None
    res.delta.operations[0].node.label = "MUTATED"

    assert sample_graph_state.model_dump(by_alias=True) == graph_snapshot
    assert [op.model_dump(by_alias=True) for op in input_ops] == ops_snapshot
    assert delta.model_dump(by_alias=True) == delta_snapshot


def test_kvkk_logs_never_leak_sensitive_labels_or_pii(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sensitive_label = "TCKN 12345678901 Ahmet Yılmaz Kredi Kartı"
    sensitive_desc = "Telefon 0532 999 88 77 gizli adres"
    sensitive_speaker = "Mehmet Gizli"
    sensitive_reasoning = "Ahmet Yılmaz kimlik numarası ile ödeme yaptı"

    graph = GraphState(
        sessionId="WB-KVKK",
        nodes=[
            GraphNode(
                id="n_1",
                type="process",
                label=sensitive_label,
                description=sensitive_desc,
                speaker=SpeakerInfo(userId="u_1", name=sensitive_speaker),
            )
        ],
        edges=[],
    )
    delta = GraphDeltaResult(
        intent="graph_update",
        operations=[
            PatchOp(
                op="add_node",
                node=GraphNode(
                    id="n_1",
                    type="process",
                    label=sensitive_label,
                    description=sensitive_desc,
                    speaker=SpeakerInfo(userId="u_2", name=sensitive_speaker),
                ),
            ),
            PatchOp(
                op="add_edge",
                edge=GraphEdge(
                    id="e_bad",
                    source="n_1",
                    target="n_missing",
                    label=sensitive_label,
                ),
            ),
            PatchOp(op="delete_node", target_id="n_nonexistent"),
        ],
        reasoning=sensitive_reasoning,
    )

    with caplog.at_level(logging.DEBUG, logger="app.ai_engine.services.validator"):
        result = validate_graph_delta(graph, delta)

    assert result.validation.dropped_count == 2
    assert result.validation.adjusted_count == 2

    full_logs = "\n".join(record.getMessage() for record in caplog.records)
    assert "validator_summary" in full_logs
    assert "input_ops=3" in full_logs
    assert "dropped=2" in full_logs
    assert REASON_DUPLICATE_NODE_ID_RENAMED in full_logs
    assert REASON_BROKEN_EDGE_ENDPOINT in full_logs

    # Strict KVKK check: zero PII or content leakage
    for forbidden in (
        sensitive_label,
        sensitive_desc,
        sensitive_speaker,
        sensitive_reasoning,
        "12345678901",
        "Ahmet",
        "0532",
        "Mehmet",
    ):
        assert forbidden not in full_logs
