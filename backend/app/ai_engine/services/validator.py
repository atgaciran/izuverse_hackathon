"""Graph patch safety and consistency validation layer for the AI engine.

Validates and sanitizes ``PatchOp`` lists produced by the LLM against the
current ``GraphState`` via sequential state simulation:

- Drops ``update_node``, ``delete_node``, and ``delete_edge`` operations
  targeting non-existent IDs.
- Blocks ``add_edge`` operations with missing ``source``/``target`` endpoints,
  self-loops (``source == target``), or exact duplicate connections
  (same ``source``, ``target``, and normalized ``label``).
- Deterministically renames duplicate ``node.id`` and ``edge.id`` values and
  keeps subsequent operations within the same batch consistent.
- Automatically emits ``delete_edge`` operations to clean up orphan edges
  connected to any deleted node without producing duplicate deletions.
- Never mutates caller-provided ``current_graph``, ``operations``, or
  ``GraphDeltaResult`` objects.
- Logs only KVKK-safe technical metrics (operation types, counts, reason codes).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, ValidationError

from app.ai_engine.schemas import (
    GraphDeltaResult,
    GraphEdge,
    GraphNode,
    GraphState,
    PatchOp,
)

logger = logging.getLogger(__name__)

ValidationAction = Literal["dropped", "adjusted", "generated"]

# Machine-readable reason codes (KVKK-safe for logging and telemetry)
REASON_INVALID_OPERATION_TYPE = "invalid_operation_type"
REASON_INVALID_OPERATION_PAYLOAD = "invalid_operation_payload"
REASON_MISSING_TARGET_NODE = "missing_target_node"
REASON_MISSING_TARGET_EDGE = "missing_target_edge"
REASON_BROKEN_EDGE_ENDPOINT = "broken_edge_endpoint"
REASON_SELF_LOOP_EDGE = "self_loop_edge"
REASON_DUPLICATE_EDGE = "duplicate_edge"
REASON_DUPLICATE_NODE_ID_RENAMED = "duplicate_node_id_renamed"
REASON_DUPLICATE_EDGE_ID_RENAMED = "duplicate_edge_id_renamed"
REASON_REMAPPED_NODE_REFERENCE = "remapped_node_reference"
REASON_REMAPPED_EDGE_REFERENCE = "remapped_edge_reference"
REASON_ORPHAN_EDGE_CLEANUP = "orphan_edge_cleanup"


class PatchValidationError(ValueError):
    """Raised when top-level validator inputs are invalid or malformed."""


@dataclass(frozen=True)
class ValidationIssue:
    """Technical record of a dropped, adjusted, or auto-generated operation."""

    index: int
    op: Optional[str]
    action: ValidationAction
    reason: str


@dataclass(frozen=True)
class PatchValidationResult:
    """Result of validating a sequence of ``PatchOp`` objects."""

    operations: list[PatchOp] = field(default_factory=list)
    dropped: list[ValidationIssue] = field(default_factory=list)
    adjusted: list[ValidationIssue] = field(default_factory=list)
    generated: list[ValidationIssue] = field(default_factory=list)
    node_id_map: dict[str, str] = field(default_factory=dict)
    edge_id_map: dict[str, str] = field(default_factory=dict)

    @property
    def dropped_count(self) -> int:
        return len(self.dropped)

    @property
    def adjusted_count(self) -> int:
        return len(self.adjusted)

    @property
    def generated_count(self) -> int:
        return len(self.generated)

    @property
    def has_modifications(self) -> bool:
        return bool(self.dropped or self.adjusted or self.generated)


@dataclass(frozen=True)
class DeltaValidationResult:
    """Validated ``GraphDeltaResult`` bundled with its patch validation report."""

    delta: GraphDeltaResult
    validation: PatchValidationResult


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------


def _coerce_graph_state(current_graph: Union[GraphState, BaseModel, dict[str, Any]]) -> GraphState:
    """Convert and deep-copy ``current_graph`` into a ``schemas.GraphState``."""
    if isinstance(current_graph, GraphState):
        return current_graph.model_copy(deep=True)
    if isinstance(current_graph, BaseModel):
        try:
            return GraphState.model_validate(current_graph.model_dump(by_alias=True))
        except ValidationError as exc:
            raise PatchValidationError(
                f"current_graph failed GraphState validation ({exc.error_count()} error(s))."
            ) from exc
    if isinstance(current_graph, dict):
        try:
            return GraphState.model_validate(current_graph)
        except ValidationError as exc:
            raise PatchValidationError(
                f"current_graph dict failed GraphState validation ({exc.error_count()} error(s))."
            ) from exc
    raise PatchValidationError(
        f"current_graph must be a GraphState or dict, got {type(current_graph).__name__}."
    )


def _coerce_delta_result(
    delta: Union[GraphDeltaResult, BaseModel, dict[str, Any]],
) -> GraphDeltaResult:
    """Convert and deep-copy ``delta`` into a ``schemas.GraphDeltaResult``."""
    if isinstance(delta, GraphDeltaResult):
        return delta.model_copy(deep=True)
    if isinstance(delta, BaseModel):
        try:
            return GraphDeltaResult.model_validate(delta.model_dump(by_alias=True))
        except ValidationError as exc:
            raise PatchValidationError(
                f"delta failed GraphDeltaResult validation ({exc.error_count()} error(s))."
            ) from exc
    if isinstance(delta, dict):
        try:
            return GraphDeltaResult.model_validate(delta)
        except ValidationError as exc:
            raise PatchValidationError(
                f"delta dict failed GraphDeltaResult validation ({exc.error_count()} error(s))."
            ) from exc
    raise PatchValidationError(
        f"delta must be a GraphDeltaResult or dict, got {type(delta).__name__}."
    )


def _coerce_patch_op(raw_op: Any) -> tuple[Optional[PatchOp], Optional[str], Optional[str]]:
    """Coerce a single operation item to a deep-copied ``PatchOp``.

    Returns ``(op_model, raw_op_name, error_reason)``.
    """
    if isinstance(raw_op, PatchOp):
        return raw_op.model_copy(deep=True), raw_op.op, None

    if isinstance(raw_op, BaseModel):
        raw_name = getattr(raw_op, "op", None)
        op_name = raw_name if isinstance(raw_name, str) else None
        try:
            return (
                PatchOp.model_validate(raw_op.model_dump(by_alias=True)),
                op_name,
                None,
            )
        except ValidationError:
            return None, op_name, REASON_INVALID_OPERATION_PAYLOAD

    if isinstance(raw_op, dict):
        raw_name = raw_op.get("op")
        op_name = raw_name if isinstance(raw_name, str) else None
        try:
            return PatchOp.model_validate(raw_op), op_name, None
        except ValidationError:
            return None, op_name, REASON_INVALID_OPERATION_PAYLOAD

    return None, None, REASON_INVALID_OPERATION_TYPE


def _normalize_edge_label(label: Optional[str]) -> str:
    """Normalize an edge label for duplicate-connection comparison."""
    return (label or "").strip()


def _edge_signature(edge: GraphEdge) -> tuple[str, str, str]:
    """Return canonical ``(source, target, normalized_label)`` tuple for an edge."""
    return (edge.source, edge.target, _normalize_edge_label(edge.label))


def _generate_unique_id(base_id: str, used_ids: set[str]) -> str:
    """Deterministically generate a unique ID derived from ``base_id``."""
    suffix = 2
    candidate = f"{base_id}_{suffix}"
    while candidate in used_ids:
        suffix += 1
        candidate = f"{base_id}_{suffix}"
    return candidate


# ---------------------------------------------------------------------------
# Public Validation Functions
# ---------------------------------------------------------------------------


def validate_patch_operations(
    current_graph: Union[GraphState, BaseModel, dict[str, Any]],
    operations: Sequence[Union[PatchOp, BaseModel, dict[str, Any]]],
) -> PatchValidationResult:
    """Validate and sanitize a sequence of ``PatchOp`` items against ``current_graph``.

    Simulates every operation sequentially on an isolated copy of the graph state.
    Caller-provided inputs are never mutated.
    """
    if isinstance(operations, (str, bytes, dict)) or not isinstance(operations, Sequence):
        raise PatchValidationError(
            f"operations must be a sequence of PatchOp items, got {type(operations).__name__}."
        )

    graph = _coerce_graph_state(current_graph)

    # Isolated simulation state (never references caller objects).
    nodes_by_id: dict[str, GraphNode] = {node.id: node for node in graph.nodes}
    edges_by_id: dict[str, GraphEdge] = {edge.id: edge for edge in graph.edges}
    seen_node_ids: set[str] = set(nodes_by_id.keys())
    seen_edge_ids: set[str] = set(edges_by_id.keys())

    # Batch-scoped remapping tables when duplicate IDs are deterministically renamed.
    node_id_map: dict[str, str] = {}
    edge_id_map: dict[str, str] = {}

    cleaned_ops: list[PatchOp] = []
    dropped: list[ValidationIssue] = []
    adjusted: list[ValidationIssue] = []
    generated: list[ValidationIssue] = []

    def _record_drop(idx: int, op_name: Optional[str], reason: str) -> None:
        dropped.append(ValidationIssue(index=idx, op=op_name, action="dropped", reason=reason))
        logger.debug(
            "validator_op_dropped index=%d op=%s reason=%s",
            idx,
            op_name or "unknown",
            reason,
        )

    def _record_adjust(idx: int, op_name: str, reason: str) -> None:
        adjusted.append(ValidationIssue(index=idx, op=op_name, action="adjusted", reason=reason))
        logger.debug(
            "validator_op_adjusted index=%d op=%s reason=%s",
            idx,
            op_name,
            reason,
        )

    def _record_generated(idx: int, op_name: str, reason: str) -> None:
        generated.append(ValidationIssue(index=idx, op=op_name, action="generated", reason=reason))
        logger.debug(
            "validator_op_generated index=%d op=%s reason=%s",
            idx,
            op_name,
            reason,
        )

    for idx, raw_op in enumerate(operations):
        op_item, raw_op_name, coerce_error = _coerce_patch_op(raw_op)
        if op_item is None:
            _record_drop(idx, raw_op_name, coerce_error or REASON_INVALID_OPERATION_PAYLOAD)
            continue

        if op_item.op == "add_node":
            assert op_item.node is not None  # Guaranteed by PatchOp validator
            node = op_item.node.model_copy(deep=True)
            original_id = node.id

            if original_id in nodes_by_id:
                new_id = _generate_unique_id(original_id, seen_node_ids)
                node = node.model_copy(update={"id": new_id})
                node_id_map[original_id] = new_id
                _record_adjust(idx, "add_node", REASON_DUPLICATE_NODE_ID_RENAMED)

            nodes_by_id[node.id] = node
            seen_node_ids.add(node.id)
            cleaned_ops.append(PatchOp(op="add_node", node=node))

        elif op_item.op == "update_node":
            assert op_item.node is not None and op_item.target_id is not None
            resolved_target = node_id_map.get(op_item.target_id, op_item.target_id)
            if resolved_target not in nodes_by_id:
                _record_drop(idx, "update_node", REASON_MISSING_TARGET_NODE)
                continue

            updated_node = op_item.node.model_copy(deep=True)
            if resolved_target != op_item.target_id:
                updated_node = updated_node.model_copy(update={"id": resolved_target})
                _record_adjust(idx, "update_node", REASON_REMAPPED_NODE_REFERENCE)

            nodes_by_id[resolved_target] = updated_node
            cleaned_ops.append(
                PatchOp(
                    op="update_node",
                    target_id=resolved_target,
                    node=updated_node,
                )
            )

        elif op_item.op == "delete_node":
            assert op_item.target_id is not None
            resolved_target = node_id_map.get(op_item.target_id, op_item.target_id)
            if resolved_target not in nodes_by_id:
                _record_drop(idx, "delete_node", REASON_MISSING_TARGET_NODE)
                continue

            if resolved_target != op_item.target_id:
                _record_adjust(idx, "delete_node", REASON_REMAPPED_NODE_REFERENCE)

            # Remove all connected edges first so no transient orphan edges exist.
            orphan_edge_ids = [
                edge_id
                for edge_id, edge in edges_by_id.items()
                if edge.source == resolved_target or edge.target == resolved_target
            ]
            for orphan_id in orphan_edge_ids:
                del edges_by_id[orphan_id]
                cleaned_ops.append(PatchOp(op="delete_edge", target_id=orphan_id))
                _record_generated(idx, "delete_edge", REASON_ORPHAN_EDGE_CLEANUP)

            del nodes_by_id[resolved_target]
            cleaned_ops.append(PatchOp(op="delete_node", target_id=resolved_target))

        elif op_item.op == "add_edge":
            assert op_item.edge is not None
            edge = op_item.edge.model_copy(deep=True)
            resolved_source = node_id_map.get(edge.source, edge.source)
            resolved_target = node_id_map.get(edge.target, edge.target)

            if resolved_source != edge.source or resolved_target != edge.target:
                edge = edge.model_copy(
                    update={"source": resolved_source, "target": resolved_target}
                )
                _record_adjust(idx, "add_edge", REASON_REMAPPED_NODE_REFERENCE)

            if edge.source not in nodes_by_id or edge.target not in nodes_by_id:
                _record_drop(idx, "add_edge", REASON_BROKEN_EDGE_ENDPOINT)
                continue

            if edge.source == edge.target:
                _record_drop(idx, "add_edge", REASON_SELF_LOOP_EDGE)
                continue

            signature = _edge_signature(edge)
            existing_signatures = {_edge_signature(existing) for existing in edges_by_id.values()}
            if signature in existing_signatures:
                _record_drop(idx, "add_edge", REASON_DUPLICATE_EDGE)
                continue

            original_edge_id = edge.id
            if original_edge_id in edges_by_id:
                new_edge_id = _generate_unique_id(original_edge_id, seen_edge_ids)
                edge = edge.model_copy(update={"id": new_edge_id})
                edge_id_map[original_edge_id] = new_edge_id
                _record_adjust(idx, "add_edge", REASON_DUPLICATE_EDGE_ID_RENAMED)

            edges_by_id[edge.id] = edge
            seen_edge_ids.add(edge.id)
            cleaned_ops.append(PatchOp(op="add_edge", edge=edge))

        elif op_item.op == "delete_edge":
            assert op_item.target_id is not None
            resolved_edge_id = edge_id_map.get(op_item.target_id, op_item.target_id)
            if resolved_edge_id not in edges_by_id:
                _record_drop(idx, "delete_edge", REASON_MISSING_TARGET_EDGE)
                continue

            if resolved_edge_id != op_item.target_id:
                _record_adjust(idx, "delete_edge", REASON_REMAPPED_EDGE_REFERENCE)

            del edges_by_id[resolved_edge_id]
            cleaned_ops.append(PatchOp(op="delete_edge", target_id=resolved_edge_id))

    logger.info(
        "validator_summary input_ops=%d output_ops=%d dropped=%d adjusted=%d generated=%d",
        len(operations),
        len(cleaned_ops),
        len(dropped),
        len(adjusted),
        len(generated),
    )

    return PatchValidationResult(
        operations=cleaned_ops,
        dropped=dropped,
        adjusted=adjusted,
        generated=generated,
        node_id_map=node_id_map,
        edge_id_map=edge_id_map,
    )


def validate_graph_delta(
    current_graph: Union[GraphState, BaseModel, dict[str, Any]],
    delta: Union[GraphDeltaResult, BaseModel, dict[str, Any]],
) -> DeltaValidationResult:
    """Validate a full ``GraphDeltaResult`` against ``current_graph``.

    Returns a new ``GraphDeltaResult`` with sanitized ``operations`` alongside
    the detailed ``PatchValidationResult`` report. Never mutates inputs.
    """
    coerced_delta = _coerce_delta_result(delta)
    validation = validate_patch_operations(current_graph, coerced_delta.operations)
    clean_delta = coerced_delta.model_copy(
        update={"operations": [op.model_copy(deep=True) for op in validation.operations]}
    )
    return DeltaValidationResult(delta=clean_delta, validation=validation)


class GraphPatchValidator:
    """Reusable facade for graph patch validation in ``delta_service``."""

    def validate_operations(
        self,
        current_graph: Union[GraphState, BaseModel, dict[str, Any]],
        operations: Sequence[Union[PatchOp, BaseModel, dict[str, Any]]],
    ) -> PatchValidationResult:
        """Validate and sanitize a sequence of ``PatchOp`` items."""
        return validate_patch_operations(current_graph, operations)

    def validate_delta(
        self,
        current_graph: Union[GraphState, BaseModel, dict[str, Any]],
        delta: Union[GraphDeltaResult, BaseModel, dict[str, Any]],
    ) -> DeltaValidationResult:
        """Validate and sanitize a ``GraphDeltaResult``."""
        return validate_graph_delta(current_graph, delta)
