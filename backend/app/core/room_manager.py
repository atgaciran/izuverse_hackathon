"""Çoklu cihaz oda yönetimi, Interrupt kilidi, Undo yığını ve WebSocket yayını.

Mimari kural: Her WebSocket bağlantısı tek bir bilgisayarı / tek bir konuşmacıyı
temsil eder (1 cihaz = 1 user_id). Konuşmacı ayrıştırma (diarization) gerekmez.
"""

import asyncio
import hashlib
import json
import logging
import random
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import WebSocket

from app.core.patch_engine import apply_patch_operations, sanitize_graph_state
from app.db.repository import BaseRepository
from app.models.events import ParticipantInfo, TranscriptEntry
from app.models.graph import GraphState, LockOwner, PatchOp, SpeakerInfo

logger = logging.getLogger(__name__)


class RoomCodeConflictError(ValueError):
    """İstenen özel oda kodu zaten kullanımda olduğunda fırlatılır."""

SPEAKER_COLORS = [
    "#6366f1",  # indigo
    "#10b981",  # emerald
    "#f59e0b",  # amber
    "#ec4899",  # pink
    "#06b6d4",  # cyan
    "#8b5cf6",  # violet
]


def _utc_hms() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


@dataclass
class ConnectedClient:
    websocket: WebSocket
    user_id: str
    user_name: str
    color: str


def _hash_password(password: Optional[str]) -> Optional[str]:
    if not password or not password.strip():
        return None
    return hashlib.sha256(password.strip().encode("utf-8")).hexdigest()


@dataclass
class Room:
    session_id: str
    room_code: str
    title: str
    graph: GraphState
    password_hash: Optional[str] = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    clients: dict[str, ConnectedClient] = field(default_factory=dict)
    transcripts: list[TranscriptEntry] = field(default_factory=list)
    undo_stack: list[GraphState] = field(default_factory=list)
    in_flight_ai_tasks: set[asyncio.Task] = field(default_factory=set)
    utterance_queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    queue_worker_task: Optional[asyncio.Task] = None
    buffer_client: Optional[ConnectedClient] = None
    buffer_texts: list[str] = field(default_factory=list)
    buffer_flush_task: Optional[asyncio.Task] = None
    lock_acquired_at: Optional[float] = None
    patches_since_snapshot: int = 0
    stt_latencies_ms: list[int] = field(default_factory=list)
    llm_latencies_ms: list[int] = field(default_factory=list)
    patch_payload_bytes: list[int] = field(default_factory=list)

    def verify_password(self, password: Optional[str]) -> bool:
        if not self.password_hash:
            return True
        return _hash_password(password) == self.password_hash

    def build_metrics_payload(self) -> dict[str, Any]:
        avg_stt = (
            round(sum(self.stt_latencies_ms) / len(self.stt_latencies_ms), 1)
            if self.stt_latencies_ms
            else 0.0
        )
        avg_llm = (
            round(sum(self.llm_latencies_ms) / len(self.llm_latencies_ms), 1)
            if self.llm_latencies_ms
            else 0.0
        )
        avg_bytes = (
            round(sum(self.patch_payload_bytes) / len(self.patch_payload_bytes), 1)
            if self.patch_payload_bytes
            else 0.0
        )
        return {
            "session_id": self.session_id,
            "room_code": self.room_code,
            "stt_calls": len(self.stt_latencies_ms),
            "avg_stt_ms": avg_stt,
            "llm_calls": len(self.llm_latencies_ms),
            "avg_llm_ms": avg_llm,
            "patch_count": len(self.patch_payload_bytes),
            "avg_patch_bytes": avg_bytes,
            "total_transcripts": len(self.transcripts),
            "node_count": len(self.graph.nodes),
            "edge_count": len(self.graph.edges),
        }

    def clear_utterance_buffer(self) -> None:
        if self.buffer_flush_task and not self.buffer_flush_task.done():
            self.buffer_flush_task.cancel()
        self.buffer_flush_task = None
        self.buffer_client = None
        self.buffer_texts.clear()

    def drain_utterance_queue(self) -> None:
        while not self.utterance_queue.empty():
            try:
                self.utterance_queue.get_nowait()
                self.utterance_queue.task_done()
            except asyncio.QueueEmpty:
                break

    def participants_list(self) -> list[ParticipantInfo]:
        return [
            ParticipantInfo(userId=c.user_id, name=c.user_name, color=c.color)
            for c in self.clients.values()
        ]

    def build_state_sync_payload(self) -> dict[str, Any]:
        return {
            "type": "state_sync",
            "graph": self.graph.model_dump(by_alias=True),
            "version": self.graph.version,
            "mode": self.graph.mode,
            "lock_owner": (
                self.graph.lock_owner.model_dump(by_alias=True)
                if self.graph.lock_owner
                else None
            ),
            "participants": [p.model_dump(by_alias=True) for p in self.participants_list()],
            "transcripts": [t.model_dump(by_alias=True) for t in self.transcripts[-100:]],
        }


class RoomManager:
    def __init__(
        self,
        repository: BaseRepository,
        lock_timeout_seconds: int = 120,
        snapshot_every_n_patches: int = 5,
        persist_transcripts: bool = False,
    ) -> None:
        self._repo = repository
        self._rooms: dict[str, Room] = {}
        self._code_to_id: dict[str, str] = {}
        self._lock_timeout = lock_timeout_seconds
        self._snapshot_interval = snapshot_every_n_patches
        self._persist_transcripts = persist_transcripts

    @property
    def active_room_count(self) -> int:
        return len(self._rooms)

    def _generate_room_code(self) -> str:
        while True:
            code = f"WB-{random.randint(1000, 9999)}"
            if code not in self._code_to_id:
                return code

    def _spawn_bg(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        task.add_done_callback(self._log_bg_error)

    @staticmethod
    def _log_bg_error(task: asyncio.Task) -> None:
        if not task.cancelled() and task.exception():
            logger.warning("Arka plan görevi hatası: %s", task.exception())

    async def create_room(
        self,
        title: str = "Canlı Oturum",
        custom_room_code: Optional[str] = None,
        password: Optional[str] = None,
    ) -> Room:
        session_id = str(uuid.uuid4())
        if custom_room_code:
            room_code = custom_room_code.strip().upper()
            if room_code in self._code_to_id or await self._repo.room_code_exists(room_code):
                raise RoomCodeConflictError(f"'{room_code}' oda kodu zaten mevcut. Farklı bir kod seçin.")
        else:
            room_code = self._generate_room_code()

        initial_graph = GraphState(sessionId=session_id, version=0, mode="LIVE")
        room = Room(
            session_id=session_id,
            room_code=room_code,
            title=title,
            graph=initial_graph,
            password_hash=_hash_password(password),
        )
        self._rooms[session_id] = room
        self._code_to_id[room_code] = session_id

        async def _persist_new_room() -> None:
            await self._repo.create_session(
                session_id,
                room_code,
                title,
                password_hash=room.password_hash,
            )
            await self._repo.save_snapshot(
                session_id,
                version=0,
                graph_json=initial_graph.model_dump(by_alias=True),
                trigger_type="init",
                created_by="system",
            )

        self._spawn_bg(_persist_new_room())
        return room

    async def get_or_restore_room(self, session_id_or_code: str) -> Optional[Room]:
        # Önce RAM'de session_id veya oda kodu (büyük/küçük harf duyarsız) ile ara
        if session_id_or_code in self._rooms:
            return self._rooms[session_id_or_code]
        normalized_code = session_id_or_code.strip().upper()
        if normalized_code in self._code_to_id:
            return self._rooms[self._code_to_id[normalized_code]]

        # Sunucu yeniden başlamışsa DB'den kurtar (Crash Recovery)
        restored = await self._repo.get_latest_session_state(session_id_or_code)
        if not restored:
            return None

        sess = restored["session"]
        snap = restored.get("latest_snapshot")
        graph = (
            GraphState.model_validate(snap["graph_json"])
            if snap and snap.get("graph_json")
            else GraphState(sessionId=sess["id"], version=0, mode="LIVE")
        )
        room = Room(
            session_id=sess["id"],
            room_code=sess["room_code"],
            title=sess.get("title", "Canlı Oturum"),
            graph=graph,
            password_hash=sess.get("password_hash"),
        )
        for tr in restored.get("transcripts", []):
            room.transcripts.append(
                TranscriptEntry(
                    id=str(tr.get("id", uuid.uuid4().hex[:8])),
                    userId=tr.get("speaker_id", "unknown"),
                    userName=tr.get("speaker_name", "Katılımcı"),
                    text=tr.get("content", ""),
                    timestamp=str(tr.get("created_at", "")),
                )
            )
        self._rooms[room.session_id] = room
        self._code_to_id[room.room_code] = room.session_id
        return room

    async def connect(
        self,
        room: Room,
        websocket: WebSocket,
        user_id: str,
        user_name: str,
    ) -> ConnectedClient:
        await websocket.accept()
        async with room.lock:
            color = SPEAKER_COLORS[len(room.clients) % len(SPEAKER_COLORS)]
            client = ConnectedClient(
                websocket=websocket,
                user_id=user_id,
                user_name=user_name,
                color=color,
            )
            room.clients[user_id] = client
            sync_payload = room.build_state_sync_payload()

        await self.broadcast(room, sync_payload)
        return client

    async def disconnect(self, room: Room, user_id: str) -> None:
        release_lock = False
        async with room.lock:
            room.clients.pop(user_id, None)
            # Kilit sahibi bağlantı koparırsa kilidi otomatik aç (deadlock önleme)
            if (
                room.graph.mode == "PAUSED_EDITING"
                and room.graph.lock_owner
                and room.graph.lock_owner.user_id == user_id
            ):
                room.graph = room.graph.model_copy(update={"mode": "LIVE", "lock_owner": None})
                room.lock_acquired_at = None
                release_lock = True
            sync_payload = room.build_state_sync_payload()

        if release_lock or room.clients:
            await self.broadcast(room, sync_payload)

    async def broadcast(self, room: Room, payload: dict[str, Any]) -> None:
        dead_user_ids: list[str] = []
        for uid, client in list(room.clients.items()):
            try:
                await client.websocket.send_json(payload)
            except Exception:
                dead_user_ids.append(uid)

        for uid in dead_user_ids:
            room.clients.pop(uid, None)

    async def add_transcript(
        self,
        room: Room,
        user_id: str,
        user_name: str,
        text: str,
    ) -> TranscriptEntry:
        entry = TranscriptEntry(
            id=uuid.uuid4().hex[:10],
            userId=user_id,
            userName=user_name,
            text=text,
            timestamp=_utc_hms(),
        )
        async with room.lock:
            room.transcripts.append(entry)

        if self._persist_transcripts:
            self._spawn_bg(self._repo.save_transcript(room.session_id, user_id, user_name, text))
        await self.broadcast(
            room,
            {
                "type": "transcript_added",
                "id": entry.id,
                "user_id": entry.user_id,
                "user_name": entry.user_name,
                "text": entry.text,
                "timestamp": entry.timestamp,
            },
        )
        return entry

    async def start_interrupt(self, room: Room, user_id: str, user_name: str) -> bool:
        async with room.lock:
            # Eski kilit zaman aşımına uğradıysa serbest bırak
            if (
                room.graph.mode == "PAUSED_EDITING"
                and room.lock_acquired_at
                and (time.monotonic() - room.lock_acquired_at) > self._lock_timeout
            ):
                room.graph = room.graph.model_copy(update={"mode": "LIVE", "lock_owner": None})
                room.lock_acquired_at = None

            if room.graph.mode == "PAUSED_EDITING" and room.graph.lock_owner:
                if room.graph.lock_owner.user_id != user_id:
                    return False

            owner = LockOwner(userId=user_id, name=user_name)
            room.graph = room.graph.model_copy(
                update={"mode": "PAUSED_EDITING", "lock_owner": owner}
            )
            room.lock_acquired_at = time.monotonic()

            # Devam eden (in-flight) AI görevlerini, tamponu ve bekleyen konuşma kuyruğunu iptal et
            room.clear_utterance_buffer()
            room.drain_utterance_queue()
            if room.queue_worker_task and not room.queue_worker_task.done():
                room.queue_worker_task.cancel()
            room.queue_worker_task = None
            for task in list(room.in_flight_ai_tasks):
                task.cancel()
            room.in_flight_ai_tasks.clear()

        await self.broadcast(
            room,
            {
                "type": "session_paused",
                "lock_owner": owner.model_dump(by_alias=True),
            },
        )
        return True

    async def resume_interrupt(
        self,
        room: Room,
        user_id: str,
        user_name: str,
        new_graph: GraphState,
        base_version: int,
    ) -> tuple[bool, str]:
        async with room.lock:
            if (
                room.graph.lock_owner
                and room.graph.lock_owner.user_id != user_id
            ):
                return False, "Düzenleme kilidi başka bir kullanıcıya ait."

            if base_version != room.graph.version:
                return (
                    False,
                    f"Versiyon uyuşmazlığı (beklenen={room.graph.version}, gelen={base_version}).",
                )

            room.undo_stack.append(room.graph.model_copy(deep=True))
            if len(room.undo_stack) > 30:
                room.undo_stack.pop(0)

            clean_graph = sanitize_graph_state(new_graph)
            next_version = room.graph.version + 1
            room.graph = clean_graph.model_copy(
                update={
                    "session_id": room.session_id,
                    "version": next_version,
                    "mode": "LIVE",
                    "lock_owner": None,
                }
            )
            room.lock_acquired_at = None
            sync_payload = room.build_state_sync_payload()
            snap_json = room.graph.model_dump(by_alias=True)

        self._spawn_bg(
            self._repo.save_snapshot(
                room.session_id,
                version=next_version,
                graph_json=snap_json,
                trigger_type="manual_interrupt",
                created_by=user_name,
            )
        )
        await self.broadcast(room, sync_payload)
        return True, "ok"

    async def cancel_interrupt(self, room: Room, user_id: str) -> bool:
        async with room.lock:
            if (
                room.graph.lock_owner
                and room.graph.lock_owner.user_id != user_id
            ):
                return False
            room.graph = room.graph.model_copy(update={"mode": "LIVE", "lock_owner": None})
            room.lock_acquired_at = None
            sync_payload = room.build_state_sync_payload()

        await self.broadcast(room, sync_payload)
        return True

    async def apply_ai_patch(
        self,
        room: Room,
        base_version: int,
        operations: list[PatchOp],
        speaker: SpeakerInfo,
    ) -> bool:
        """Bayat (stale) AI yanıtlarını reddeder; geçerliyse uygular ve yayınlar."""
        if not operations:
            return False

        async with room.lock:
            if room.graph.mode != "LIVE" or room.graph.version != base_version:
                logger.info(
                    "Bayat AI patch elendi (room=%s, mode=%s, current_v=%s, base_v=%s)",
                    room.session_id,
                    room.graph.mode,
                    room.graph.version,
                    base_version,
                )
                return False

            room.undo_stack.append(room.graph.model_copy(deep=True))
            if len(room.undo_stack) > 30:
                room.undo_stack.pop(0)

            updated_graph, applied_ops = apply_patch_operations(
                room.graph, operations, speaker=speaker
            )
            if not applied_ops:
                return False

            next_version = room.graph.version + 1
            room.graph = updated_graph.model_copy(update={"version": next_version})
            room.patches_since_snapshot += 1

            should_snapshot = room.patches_since_snapshot >= self._snapshot_interval
            if should_snapshot:
                room.patches_since_snapshot = 0
                snap_json = room.graph.model_dump(by_alias=True)
            else:
                snap_json = None

        if snap_json is not None:
            self._spawn_bg(
                self._repo.save_snapshot(
                    room.session_id,
                    version=next_version,
                    graph_json=snap_json,
                    trigger_type="ai_auto",
                    created_by="AI",
                )
            )

        patch_event = {
            "type": "graph_patch",
            "version": next_version,
            "operations": [op.model_dump(exclude_none=True) for op in applied_ops],
            "speaker": speaker.model_dump(by_alias=True),
        }
        patch_size = len(json.dumps(patch_event, ensure_ascii=False).encode("utf-8"))
        room.patch_payload_bytes.append(patch_size)

        await self.broadcast(room, patch_event)
        return True

    async def undo(self, room: Room, requested_by: str) -> bool:
        async with room.lock:
            if not room.undo_stack:
                return False
            prev = room.undo_stack.pop()
            next_version = room.graph.version + 1
            room.graph = prev.model_copy(
                update={
                    "version": next_version,
                    "mode": "LIVE",
                    "lock_owner": None,
                }
            )
            sync_payload = room.build_state_sync_payload()
            snap_json = room.graph.model_dump(by_alias=True)

        self._spawn_bg(
            self._repo.save_snapshot(
                room.session_id,
                version=next_version,
                graph_json=snap_json,
                trigger_type="undo",
                created_by=requested_by,
            )
        )
        await self.broadcast(room, sync_payload)
        return True

    async def delete_room(self, session_id_or_code: str) -> bool:
        normalized_code = session_id_or_code.strip().upper()
        resolved_id = self._code_to_id.get(normalized_code, session_id_or_code)
        room = self._rooms.pop(resolved_id, None)
        if room:
            self._code_to_id.pop(room.room_code, None)
            room.clear_utterance_buffer()
            room.drain_utterance_queue()
            if room.queue_worker_task and not room.queue_worker_task.done():
                room.queue_worker_task.cancel()
            room.queue_worker_task = None
            for task in list(room.in_flight_ai_tasks):
                task.cancel()
        await self._repo.delete_session(resolved_id)
        return room is not None
