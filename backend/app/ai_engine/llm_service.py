"""Gerçek Claude tabanlı LLM Graf Delta ve Toplantı Özeti servisi.

`USE_MOCK_AI=false` iken FastAPI `lifespan` tarafından başlatılır ve
`BaseLLMService` sabit arayüz sözleşmesini (`interface.py`) bozmadan
`DeltaService` ile `SummaryService` üzerine köprüler.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from app.ai_engine.config import AIConfig
from app.ai_engine.interface import (
    BaseLLMService,
    GraphDeltaResult as InterfaceGraphDeltaResult,
    SummaryResult as InterfaceSummaryResult,
)
from app.ai_engine.schemas import (
    GraphDeltaResult as SchemaGraphDeltaResult,
    MeetingSummaryResult as SchemaMeetingSummaryResult,
    PatchOp as SchemaPatchOp,
)
from app.ai_engine.services.delta_service import DeltaService
from app.ai_engine.services.summary_service import SummaryService
from app.config import Settings
from app.models.graph import PatchOp as BackendPatchOp

logger = logging.getLogger(__name__)


def settings_to_ai_config(settings: Settings) -> AIConfig:
    """Convert application ``Settings`` into an immutable ``AIConfig``."""
    if settings is None or not hasattr(settings, "claude_delta_model"):
        raise ValueError(
            f"settings must be a valid Settings instance (got {type(settings).__name__})."
        )

    raw_api_key = getattr(settings, "anthropic_api_key", None)
    cleaned_key = (
        raw_api_key.strip()
        if isinstance(raw_api_key, str) and raw_api_key.strip()
        else None
    )
    raw_deepseek_key = getattr(settings, "deepseek_api_key", None)
    cleaned_deepseek_key = (
        raw_deepseek_key.strip()
        if isinstance(raw_deepseek_key, str) and raw_deepseek_key.strip()
        else None
    )
    raw_base_url = getattr(settings, "anthropic_base_url", None)
    cleaned_base_url = (
        raw_base_url.strip()
        if isinstance(raw_base_url, str) and raw_base_url.strip()
        else None
    )

    return AIConfig(
        ANTHROPIC_API_KEY=cleaned_key,
        DEEPSEEK_API_KEY=cleaned_deepseek_key,
        ANTHROPIC_BASE_URL=cleaned_base_url,
        CLAUDE_DELTA_MODEL=settings.claude_delta_model,
        CLAUDE_SUMMARY_MODEL=settings.claude_summary_model,
        AI_TIMEOUT_SECONDS=settings.ai_timeout_seconds,
        USE_MOCK_AI=settings.use_mock_ai,
    )


def convert_schema_patch_op(op: SchemaPatchOp) -> BackendPatchOp:
    """Convert ``ai_engine.schemas.PatchOp`` into ``app.models.graph.PatchOp``.

    Uses ``exclude_none=True`` when dumping ``node``/``edge`` dicts so
    ``patch_engine.apply_patch_operations`` does not overwrite existing
    canvas fields (such as ``position`` or ``speaker``) with ``None`` on
    ``update_node``.
    """
    node_dict = (
        op.node.model_dump(by_alias=True, exclude_none=True)
        if op.node is not None
        else None
    )
    edge_dict = (
        op.edge.model_dump(by_alias=True, exclude_none=True)
        if op.edge is not None
        else None
    )
    return BackendPatchOp(
        op=op.op,
        node=node_dict,
        edge=edge_dict,
        target_id=op.target_id,
    )


def convert_delta_result(
    result: SchemaGraphDeltaResult,
) -> InterfaceGraphDeltaResult:
    """Adapt ``schemas.GraphDeltaResult`` to ``interface.GraphDeltaResult``."""
    return InterfaceGraphDeltaResult(
        intent=result.intent,
        operations=[convert_schema_patch_op(op) for op in result.operations],
        reasoning=result.reasoning,
    )


def convert_summary_result(
    result: SchemaMeetingSummaryResult,
) -> InterfaceSummaryResult:
    """Adapt ``schemas.MeetingSummaryResult`` to ``interface.SummaryResult``."""
    return InterfaceSummaryResult(
        summary_md=result.summary_md,
        action_items=[item.model_dump() for item in result.action_items],
        mermaid_code=result.mermaid_code,
    )


class RealLLMService(BaseLLMService):
    """Claude-backed ``BaseLLMService`` implementation for production & live demos."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: Optional[Any] = None,
        delta_service: Optional[DeltaService] = None,
        summary_service: Optional[SummaryService] = None,
    ) -> None:
        self._settings = settings
        self._ai_config = settings_to_ai_config(settings)
        self._closed = False

        if (
            client is None
            and not self._ai_config.resolved_api_key
            and (delta_service is None or summary_service is None)
        ):
            logger.warning(
                "real_llm_service_init api_key_configured=False "
                "base_url=%s delta_model=%s summary_model=%s",
                self._ai_config.resolved_base_url or "default",
                self._ai_config.claude_delta_model,
                self._ai_config.claude_summary_model,
            )
        else:
            logger.info(
                "real_llm_service_init api_key_configured=%s "
                "base_url=%s delta_model=%s summary_model=%s timeout_seconds=%.1f",
                bool(self._ai_config.resolved_api_key or client is not None),
                self._ai_config.resolved_base_url or "default",
                self._ai_config.claude_delta_model,
                self._ai_config.claude_summary_model,
                self._ai_config.ai_timeout_seconds,
            )

        self._delta_service = (
            delta_service
            if delta_service is not None
            else DeltaService(client=client, config=self._ai_config)
        )
        self._summary_service = (
            summary_service
            if summary_service is not None
            else SummaryService(client=client, config=self._ai_config)
        )

    @property
    def ai_config(self) -> AIConfig:
        """Return immutable ``AIConfig`` derived from ``Settings``."""
        return self._ai_config

    def __repr__(self) -> str:
        """KVKK/secret-safe representation that never exposes ``ANTHROPIC_API_KEY``."""
        return (
            f"RealLLMService(delta_model={self._ai_config.claude_delta_model!r}, "
            f"summary_model={self._ai_config.claude_summary_model!r}, "
            f"timeout_seconds={self._ai_config.ai_timeout_seconds})"
        )

    async def close(self) -> None:
        """Close underlying AI services and any owned Claude SDK clients."""
        if self._closed:
            return
        self._closed = True
        await self._delta_service.close()
        await self._summary_service.close()

    async def __aenter__(self) -> RealLLMService:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    async def generate_graph_delta(
        self,
        current_graph: dict[str, Any],
        new_utterance: str,
        speaker_name: str,
        recent_context: list[str],
    ) -> InterfaceGraphDeltaResult:
        """Mevcut graf + yeni konuşma cümlesi -> Kademeli PatchOp listesi döner."""
        schema_result = await self._delta_service.generate_graph_delta(
            current_graph=current_graph,
            new_utterance=new_utterance,
            speaker_name=speaker_name,
            recent_context=recent_context,
        )
        return convert_delta_result(schema_result)

    async def generate_meeting_summary(
        self,
        final_graph: dict[str, Any],
        full_transcript: list[dict[str, Any]],
    ) -> InterfaceSummaryResult:
        """Toplantı sonunda özet, eylem maddeleri ve deterministik Mermaid kodu üretir."""
        schema_result = await self._summary_service.generate_meeting_summary(
            final_graph=final_graph,
            full_transcript=full_transcript,
        )
        return convert_summary_result(schema_result)
