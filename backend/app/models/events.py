"""WebSocket olay (event) ve REST API istek/yanıt şemaları."""

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .graph import GraphState, LockOwner, PatchOp, RoomMode, SpeakerInfo


# --- Ortak Yardımcı Modeller ---


class ParticipantInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: str = Field(alias="userId")
    name: str
    color: str


class TranscriptEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    user_id: str = Field(alias="userId")
    user_name: str = Field(alias="userName")
    text: str
    timestamp: str


# --- REST Şemaları ---


class CreateSessionRequest(BaseModel):
    title: str = "Canlı Oturum"


class CreateSessionResponse(BaseModel):
    session_id: str
    room_code: str
    title: str


class HealthResponse(BaseModel):
    status: str
    storage_mode: str
    stt_provider: str
    use_mock_ai: bool
    active_rooms: int


class LiveKitTokenRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    room_code: str = Field(alias="roomCode", min_length=1)
    user_id: str = Field(alias="userId", min_length=1)
    user_name: str = Field(alias="userName", min_length=1)


class LiveKitTokenResponse(BaseModel):
    token: str
    url: str
    room_code: str


# --- WebSocket: Client -> Server Payloads ---


class AudioChunkPayload(BaseModel):
    """Tek cihazdan gelen ses paketi (diskte saklanmaz, doğrudan STT'ye gider)."""

    audio_b64: str
    mime_type: str = "audio/webm"
    seq: int = 0


class TranscriptInputPayload(BaseModel):
    """Yedek mod (Web Speech API veya demo metin girişi) için doğrudan metin."""

    text: str = Field(min_length=1)


class InterruptResumePayload(BaseModel):
    """Kullanıcının Interrupt sonrası onayladığı güncel graf durumu."""

    graph: GraphState
    base_version: int


# --- WebSocket: Server -> Client Events ---


class StateSyncEvent(BaseModel):
    type: Literal["state_sync"] = "state_sync"
    graph: dict[str, Any]
    version: int
    mode: RoomMode
    lock_owner: Optional[LockOwner] = None
    participants: list[ParticipantInfo] = Field(default_factory=list)
    transcripts: list[TranscriptEntry] = Field(default_factory=list)


class TranscriptAddedEvent(BaseModel):
    type: Literal["transcript_added"] = "transcript_added"
    id: str
    user_id: str
    user_name: str
    text: str
    timestamp: str


class GraphPatchEvent(BaseModel):
    type: Literal["graph_patch"] = "graph_patch"
    version: int
    operations: list[PatchOp]
    speaker: Optional[SpeakerInfo] = None


class SessionPausedEvent(BaseModel):
    type: Literal["session_paused"] = "session_paused"
    lock_owner: LockOwner


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    code: str
    message: str
