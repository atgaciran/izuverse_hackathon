"""WebSocket olay (event) ve REST API istek/yanıt şemaları."""

import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .graph import GraphState, LockOwner, PatchOp, RoomMode, SpeakerInfo

ROOM_CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{2,31}$")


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
    model_config = ConfigDict(populate_by_name=True)

    title: str = "Canlı Oturum"
    room_code: Optional[str] = Field(default=None, alias="roomCode")
    password: Optional[str] = Field(default=None, max_length=64)

    @field_validator("room_code")
    @classmethod
    def validate_room_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            return None
        if not ROOM_CODE_PATTERN.match(cleaned):
            raise ValueError(
                "Oda kodu 3–32 karakter olmalı; yalnızca harf, rakam, '-' ve '_' içerebilir."
            )
        return cleaned


class CreateSessionResponse(BaseModel):
    session_id: str
    room_code: str
    title: str
    has_password: bool = False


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


class SessionMetricsResponse(BaseModel):
    session_id: str
    room_code: str
    stt_calls: int
    avg_stt_ms: float
    llm_calls: int
    avg_llm_ms: float
    patch_count: int
    avg_patch_bytes: float
    total_transcripts: int
    node_count: int
    edge_count: int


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
