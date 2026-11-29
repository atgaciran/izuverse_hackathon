"""Whiteboard-Live FastAPI giriş noktası."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai_engine import (
    MockLLMService,
    RealLLMService,
    create_stt_provider,
)
from app.api import rest_router, ws_router
from app.config import get_settings
from app.core import AIOrchestrator, RoomManager
from app.db import create_repository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    repository = create_repository(settings)
    stt_provider = create_stt_provider(settings)
    llm_service = (
        MockLLMService() if settings.use_mock_ai else RealLLMService(settings)
    )
    room_manager = RoomManager(
        repository=repository,
        lock_timeout_seconds=settings.interrupt_lock_timeout_seconds,
        snapshot_every_n_patches=settings.snapshot_every_n_patches,
        persist_transcripts=settings.persist_transcripts,
    )
    orchestrator = AIOrchestrator(
        room_manager=room_manager,
        stt_provider=stt_provider,
        llm_service=llm_service,
        stt_language=settings.stt_language,
        llm_debounce_seconds=settings.llm_debounce_seconds,
        llm_buffer_max_chars=settings.llm_buffer_max_chars,
    )

    app.state.settings = settings
    app.state.repository = repository
    app.state.stt_provider = stt_provider
    app.state.llm_service = llm_service
    app.state.room_manager = room_manager
    app.state.orchestrator = orchestrator

    try:
        yield
    finally:
        close_llm = getattr(llm_service, "close", None)
        if callable(close_llm):
            await close_llm()
        await stt_provider.close()
        await repository.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Whiteboard-Live Backend API",
        version="0.1.0",
        description="Konuşurken kendi kendini çizen canlı diyagram tuvali için gerçek zamanlı FastAPI sunucusu.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(rest_router)
    app.include_router(ws_router)
    return app


app = create_app()
