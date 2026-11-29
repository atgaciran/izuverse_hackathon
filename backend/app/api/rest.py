"""REST API uç noktaları: /api/sessions, /summary, /health ve KVKK silme."""

from fastapi import APIRouter, HTTPException, Query, Request

from app.core.room_manager import RoomCodeConflictError
from app.models.events import (
    CreateSessionRequest,
    CreateSessionResponse,
    HealthResponse,
    LiveKitTokenRequest,
    LiveKitTokenResponse,
    SessionMetricsResponse,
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
    try:
        room = await room_manager.create_room(
            title=body.title,
            custom_room_code=body.room_code,
            password=body.password,
        )
    except RoomCodeConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return CreateSessionResponse(
        session_id=room.session_id,
        room_code=room.room_code,
        title=room.title,
        has_password=bool(room.password_hash),
    )


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: str,
    request: Request,
    password: str | None = Query(default=None),
) -> dict:
    room_manager = request.app.state.room_manager
    room = await room_manager.get_or_restore_room(session_id)
    if not room:
        raise HTTPException(status_code=404, detail="Oturum bulunamadı.")
    if not room.verify_password(password):
        raise HTTPException(status_code=403, detail="Oda şifresi hatalı.")
    return {
        "session_id": room.session_id,
        "room_code": room.room_code,
        "title": room.title,
        "has_password": bool(room.password_hash),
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


@router.post("/livekit/token", response_model=LiveKitTokenResponse)
async def create_livekit_token(
    body: LiveKitTokenRequest,
    request: Request,
) -> LiveKitTokenResponse:
    """Çok cihazlı sesli iletişim için LiveKit oda JWT token'ı üretir."""
    settings = request.app.state.settings
    if not settings.livekit_api_key or not settings.livekit_api_secret:
        raise HTTPException(
            status_code=503,
            detail="LiveKit yapılandırılmamış (LIVEKIT_API_KEY / LIVEKIT_API_SECRET eksik).",
        )

    try:
        from livekit import api as livekit_api
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail="livekit-api paketi sunucuda kurulu değil.",
        ) from exc

    token = (
        livekit_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(body.user_id)
        .with_name(body.user_name)
        .with_grants(
            livekit_api.VideoGrants(
                room_join=True,
                room=body.room_code,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .to_jwt()
    )
    return LiveKitTokenResponse(
        token=token,
        url=settings.livekit_url,
        room_code=body.room_code,
    )


@router.get("/sessions/{session_id}/metrics", response_model=SessionMetricsResponse)
async def get_session_metrics(session_id: str, request: Request) -> SessionMetricsResponse:
    """Oturuma ait canlı STT/LLM gecikme ve JSON patch boyut metriklerini döner."""
    room_manager = request.app.state.room_manager
    room = await room_manager.get_or_restore_room(session_id)
    if not room:
        raise HTTPException(status_code=404, detail="Oturum bulunamadı.")
    return SessionMetricsResponse(**room.build_metrics_payload())
