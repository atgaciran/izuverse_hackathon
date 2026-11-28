"""Shared Pydantic v2 data contracts and Claude JSON Schema helpers.

Aligned with:
- Frontend JSON contract (``frontend_sistem_mimarisi.md`` Section 4)
- Backend AI integration contract (``backend_sistem_mimarisi.md`` Section 5)
- Database ``meeting_artifacts`` contract (``database_sistem_mimarisi.md`` Section 3)
"""

from __future__ import annotations

import math
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NodeType = Literal["start", "process", "decision", "actor", "note", "end"]
SessionMode = Literal["LIVE", "PAUSED_EDITING"]
PatchOpType = Literal["add_node", "update_node", "delete_node", "add_edge", "delete_edge"]
DeltaIntent = Literal["graph_update", "voice_command", "chitchat"]
ActionPriority = Literal["low", "medium", "high"]


def _require_non_blank(value: str, field_name: str) -> str:
    """Ensure string is non-empty and not whitespace-only, returning trimmed value."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty or whitespace-only.")
    return cleaned


class SpeakerInfo(BaseModel):
    """Metadata identifying which participant triggered a diagram element."""

    model_config = ConfigDict(populate_by_name=True)

    user_id: str = Field(..., alias="userId", min_length=1)
    name: str = Field(..., min_length=1)
    color: Optional[str] = None
    timestamp: Optional[str] = None

    @field_validator("user_id")
    @classmethod
    def _validate_user_id(cls, value: str) -> str:
        return _require_non_blank(value, "user_id")

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return _require_non_blank(value, "name")


class LockOwner(BaseModel):
    """Participant currently holding the interrupt/edit lock."""

    model_config = ConfigDict(populate_by_name=True)

    user_id: str = Field(..., alias="userId", min_length=1)
    name: str = Field(..., min_length=1)

    @field_validator("user_id")
    @classmethod
    def _validate_user_id(cls, value: str) -> str:
        return _require_non_blank(value, "user_id")

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return _require_non_blank(value, "name")


class NodePosition(BaseModel):
    """2D canvas coordinates for a node."""

    x: float
    y: float

    @field_validator("x", "y")
    @classmethod
    def _validate_finite_coord(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("NodePosition coordinates must be finite numbers.")
        return value


class GraphNode(BaseModel):
    """A single node on the live whiteboard canvas."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(..., min_length=1)
    type: NodeType
    label: str = Field(..., min_length=1)
    description: Optional[str] = None
    speaker: Optional[SpeakerInfo] = None
    position: Optional[NodePosition] = None
    pinned: bool = False

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        return _require_non_blank(value, "id")

    @field_validator("label")
    @classmethod
    def _validate_label(cls, value: str) -> str:
        return _require_non_blank(value, "label")


class GraphEdge(BaseModel):
    """A directed connection between two nodes."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(..., min_length=1)
    source: str = Field(..., min_length=1)
    target: str = Field(..., min_length=1)
    label: Optional[str] = None
    animated: bool = False

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        return _require_non_blank(value, "id")

    @field_validator("source")
    @classmethod
    def _validate_source(cls, value: str) -> str:
        return _require_non_blank(value, "source")

    @field_validator("target")
    @classmethod
    def _validate_target(cls, value: str) -> str:
        return _require_non_blank(value, "target")


class GraphState(BaseModel):
    """Full synchronized graph state for a Whiteboard-Live session."""

    model_config = ConfigDict(populate_by_name=True)

    session_id: str = Field(..., alias="sessionId", min_length=1)
    version: int = Field(default=0, ge=0)
    mode: SessionMode = "LIVE"
    lock_owner: Optional[LockOwner] = Field(default=None, alias="lockOwner")
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)

    @field_validator("session_id")
    @classmethod
    def _validate_session_id(cls, value: str) -> str:
        return _require_non_blank(value, "session_id")


class PatchOp(BaseModel):
    """Atomic incremental operation applied to a ``GraphState``."""

    model_config = ConfigDict(populate_by_name=True)

    op: PatchOpType
    node: Optional[GraphNode] = None
    edge: Optional[GraphEdge] = None
    target_id: Optional[str] = None

    @model_validator(mode="after")
    def _validate_op_payload(self) -> PatchOp:
        if self.target_id is not None:
            self.target_id = self.target_id.strip()

        if self.op == "add_node":
            if self.node is None:
                raise ValueError("PatchOp with op='add_node' requires 'node'.")
        elif self.op == "update_node":
            if not self.target_id:
                raise ValueError(
                    "PatchOp with op='update_node' requires a non-empty 'target_id'."
                )
            if self.node is None:
                raise ValueError("PatchOp with op='update_node' requires 'node'.")
            if self.node.id != self.target_id:
                raise ValueError(
                    "PatchOp with op='update_node' requires 'node.id' to match 'target_id' "
                    f"(got node.id={self.node.id!r}, target_id={self.target_id!r})."
                )
        elif self.op == "add_edge":
            if self.edge is None:
                raise ValueError("PatchOp with op='add_edge' requires 'edge'.")
        elif self.op in ("delete_node", "delete_edge"):
            if not self.target_id:
                raise ValueError(
                    f"PatchOp with op={self.op!r} requires a non-empty 'target_id'."
                )

        return self


class GraphDeltaResult(BaseModel):
    """Structured AI output for a single spoken utterance."""

    model_config = ConfigDict(populate_by_name=True)

    intent: DeltaIntent
    operations: list[PatchOp] = Field(default_factory=list)
    reasoning: Optional[str] = None


class ActionItem(BaseModel):
    """Action item extracted at the end of a session."""

    owner: str = Field(..., min_length=1)
    task: str = Field(..., min_length=1)
    priority: ActionPriority = "medium"

    @field_validator("owner")
    @classmethod
    def _validate_owner(cls, value: str) -> str:
        return _require_non_blank(value, "owner")

    @field_validator("task")
    @classmethod
    def _validate_task(cls, value: str) -> str:
        return _require_non_blank(value, "task")


class MeetingSummaryResult(BaseModel):
    """End-of-session artifact matching ``meeting_artifacts`` table."""

    summary_md: str = Field(..., min_length=1)
    action_items: list[ActionItem] = Field(default_factory=list)
    mermaid_code: str = Field(..., min_length=1)

    @field_validator("summary_md")
    @classmethod
    def _validate_summary_md(cls, value: str) -> str:
        return _require_non_blank(value, "summary_md")

    @field_validator("mermaid_code")
    @classmethod
    def _validate_mermaid_code(cls, value: str) -> str:
        return _require_non_blank(value, "mermaid_code")


def _build_claude_tool_schema(model_cls: type[BaseModel]) -> dict[str, Any]:
    """Generate a Claude ``tool.input_schema`` compatible JSON Schema dict."""
    schema = model_cls.model_json_schema()
    schema.setdefault("type", "object")
    schema.setdefault("properties", {})
    schema.setdefault("required", [])
    return schema


def get_graph_delta_tool_schema() -> dict[str, Any]:
    """Return JSON Schema for Claude ``generate_graph_delta`` tool_use."""
    return _build_claude_tool_schema(GraphDeltaResult)


def get_meeting_summary_tool_schema() -> dict[str, Any]:
    """Return JSON Schema for Claude ``generate_meeting_summary`` tool_use."""
    return _build_claude_tool_schema(MeetingSummaryResult)
