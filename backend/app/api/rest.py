"""REST API uç noktaları: /api/sessions, /summary, /health ve KVKK silme."""

from fastapi import APIRouter, HTTPException, Request

from app.models.events import (
    CreateSessionRequest,
    CreateSessionResponse,
    HealthResponse,
)

router = APIRouter(prefix="/api", tags=["sessions"])


@router.get("/health", response_model=HealthResponse)
async def health_check(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    room_manager = request.app.state.room_manager
    orchestrator = request.app.state.orchestrator
    return HealthResponse(
        status="ok",
        storage_mode=settings.storage_mode,
        stt_provider=orchestrator.stt_provider_name,
        use_mock_ai=settings.use_mock_ai,
        active_rooms=room_manager.active_room_count,
    )


@router.post("/sessions", response_model=CreateSessionResponse)
async def create_session(
    body: CreateSessionRequest,
    request: Request,
) -> CreateSessionResponse:
    room_manager = request.app.state.room_manager
    room = await room_manager.create_room(title=body.title)
    return CreateSessionResponse(
        session_id=room.session_id,
        room_code=room.room_code,
        title=room.title,
    )


@router.get("/sessions/{session_id}")
async def get_session(session_id: str, request: Request) -> dict:
    room_manager = request.app.state.room_manager
    room = await room_manager.get_or_restore_room(session_id)
    if not room:
        raise HTTPException(status_code=404, detail="Oturum bulunamadı.")
    return {
        "session_id": room.session_id,
        "room_code": room.room_code,
        "title": room.title,
        "state": room.build_state_sync_payload(),
    }


@router.post("/sessions/{session_id}/summary")
async def generate_session_summary(session_id: str, request: Request) -> dict:
    room_manager = request.app.state.room_manager
    llm_service = request.app.state.llm_service
    repo = request.app.state.repository

    room = await room_manager.get_or_restore_room(session_id)
    if not room:
        raise HTTPException(status_code=404, detail="Oturum bulunamadı.")

    final_graph = room.graph.model_dump(by_alias=True)
    transcripts = [t.model_dump(by_alias=True) for t in room.transcripts]

    summary = await llm_service.generate_meeting_summary(
        final_graph=final_graph,
        full_transcript=transcripts,
    )
    await repo.save_meeting_artifact(
        session_id=room.session_id,
        summary_md=summary.summary_md,
        action_items=summary.action_items,
        mermaid_code=summary.mermaid_code,
    )
    return summary.model_dump()


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str, request: Request) -> dict:
    """KVKK (6698 Sayılı Kanun) gereği oturum verilerini RAM + DB'den kalıcı siler."""
    room_manager = request.app.state.room_manager
    existed = await room_manager.delete_room(session_id)
    return {
        "deleted": True,
        "existed_in_memory": existed,
        "session_id": session_id,
    }
