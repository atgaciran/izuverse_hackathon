"""WebSocket Gateway: /ws/{session_id}?user_id=...&user_name=...

Her bağlantı tek bir bilgisayarı (tek bir konuşmacıyı) temsil eder.
"""

import logging
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.models.events import (
    AudioChunkPayload,
    InterruptResumePayload,
    TranscriptInputPayload,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websocket"])


async def _send_error(websocket: WebSocket, code: str, message: str) -> None:
    await websocket.send_json({"type": "error", "code": code, "message": message})


@router.websocket("/ws/{session_id}")
async def whiteboard_ws(
    websocket: WebSocket,
    session_id: str,
    user_id: str = Query(default=""),
    user_name: str = Query(default="Katılımcı"),
    password: str | None = Query(default=None),
) -> None:
    room_manager = websocket.app.state.room_manager
    orchestrator = websocket.app.state.orchestrator
    settings = websocket.app.state.settings

    room = await room_manager.get_or_restore_room(session_id)
    if not room:
        await websocket.close(code=4004, reason="Oturum bulunamadı")
        return
    if not room.verify_password(password):
        await websocket.close(code=4003, reason="Oda şifresi hatalı")
        return

    resolved_user_id = user_id.strip() or f"u_{uuid.uuid4().hex[:8]}"
    resolved_user_name = user_name.strip() or "Katılımcı"

    client = await room_manager.connect(
        room=room,
        websocket=websocket,
        user_id=resolved_user_id,
        user_name=resolved_user_name,
    )

    try:
        while True:
            data = await websocket.receive_json()
            event_type = data.get("type")

            if event_type == "ping":
                await websocket.send_json({"type": "pong", "ts": data.get("ts")})
                continue

            if event_type == "audio_chunk":
                try:
                    payload = AudioChunkPayload.model_validate(data)
                except ValidationError as exc:
                    await _send_error(websocket, "INVALID_AUDIO_PAYLOAD", str(exc))
                    continue
                # Base64 boyutu (~4/3 ham bayt) üst sınır kontrolü
                estimated_bytes = (len(payload.audio_b64) * 3) // 4
                if estimated_bytes > settings.max_audio_chunk_bytes:
                    await _send_error(
                        websocket,
                        "AUDIO_CHUNK_TOO_LARGE",
                        f"Ses paketi çok büyük (maks {settings.max_audio_chunk_bytes} bayt).",
                    )
                    continue
                orchestrator.schedule_audio_chunk(
                    room=room,
                    client=client,
                    audio_b64=payload.audio_b64,
                    mime_type=payload.mime_type,
                )

            elif event_type == "transcript_input":
                try:
                    payload = TranscriptInputPayload.model_validate(data)
                except ValidationError as exc:
                    await _send_error(websocket, "INVALID_TRANSCRIPT_PAYLOAD", str(exc))
                    continue
                orchestrator.schedule_transcript_text(
                    room=room,
                    client=client,
                    text=payload.text,
                )

            elif event_type == "interrupt_start":
                acquired = await room_manager.start_interrupt(
                    room=room,
                    user_id=client.user_id,
                    user_name=client.user_name,
                )
                if not acquired:
                    await _send_error(
                        websocket,
                        "LOCK_CONFLICT",
                        "Başka bir kullanıcı şu anda diyagramı düzenliyor.",
                    )

            elif event_type == "interrupt_resume":
                try:
                    payload = InterruptResumePayload.model_validate(data)
                except ValidationError as exc:
                    await _send_error(websocket, "INVALID_GRAPH_SCHEMA", str(exc))
                    continue
                ok, reason = await room_manager.resume_interrupt(
                    room=room,
                    user_id=client.user_id,
                    user_name=client.user_name,
                    new_graph=payload.graph,
                    base_version=payload.base_version,
                )
                if not ok:
                    await _send_error(websocket, "INTERRUPT_RESUME_FAILED", reason)

            elif event_type == "interrupt_cancel":
                ok = await room_manager.cancel_interrupt(room=room, user_id=client.user_id)
                if not ok:
                    await _send_error(
                        websocket,
                        "LOCK_CONFLICT",
                        "Yalnızca kilidi alan kullanıcı düzenlemeyi iptal edebilir.",
                    )

            elif event_type == "undo_request":
                undone = await room_manager.undo(room=room, requested_by=client.user_name)
                if not undone:
                    await _send_error(websocket, "NOTHING_TO_UNDO", "Geri alınacak sürüm yok.")

            else:
                await _send_error(
                    websocket,
                    "UNKNOWN_EVENT",
                    f"Bilinmeyen WebSocket event tipi: {event_type}",
                )

    except WebSocketDisconnect:
        await room_manager.disconnect(room=room, user_id=client.user_id)
    except Exception as exc:
        logger.exception("WebSocket bağlantı hatası (user=%s): %s", client.user_id, exc)
        await room_manager.disconnect(room=room, user_id=client.user_id)
