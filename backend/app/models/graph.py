"""Frontend, Backend ve AI ekibinin ortak Graf JSON veri sözleşmesi.

Not: Frontend TypeScript şeması camelCase (sessionId, userId, lockOwner),
Python tarafı snake_case kullanır. `populate_by_name=True` ile her iki
isimlendirme de kabul edilir.
"""

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

NodeType = Literal["start", "process", "decision", "actor", "note", "end"]
RoomMode = Literal["LIVE", "PAUSED_EDITING"]
PatchOpType = Literal[
    "add_node",
    "update_node",
    "delete_node",
    "add_edge",
    "delete_edge",
]


class SpeakerInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: str = Field(alias="userId")
    name: str
    color: str = "#6366f1"
    timestamp: str = ""


class NodePosition(BaseModel):
    x: float
    y: float


class GraphNode(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    type: NodeType = "process"
    label: str
    description: Optional[str] = None
    speaker: Optional[SpeakerInfo] = None
    position: Optional[NodePosition] = None
    pinned: bool = False


class GraphEdge(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    source: str
    target: str
    label: Optional[str] = None
    animated: bool = False


class LockOwner(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: str = Field(alias="userId")
    name: str


class GraphState(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    session_id: str = Field(alias="sessionId")
    version: int = 0
    mode: RoomMode = "LIVE"
    lock_owner: Optional[LockOwner] = Field(default=None, alias="lockOwner")
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class PatchOp(BaseModel):
    """AI'dan veya istemciden gelen kademeli graf değişiklik işlemi."""

    model_config = ConfigDict(populate_by_name=True)

    op: PatchOpType
    node: Optional[dict[str, Any]] = None
    edge: Optional[dict[str, Any]] = None
    target_id: Optional[str] = Field(default=None, alias="targetId")
