"""Gerçek LLM Graf Delta ve Özet servisi iskeleti (Nihan'ın dolduracağı modül).

`USE_MOCK_AI=false` yapıldığında Orchestrator bu servisi çağırır.
"""

from typing import Any

from app.ai_engine.interface import BaseLLMService, GraphDeltaResult, SummaryResult
from app.config import Settings


class RealLLMService(BaseLLMService):
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        # TODO (Nihan): Gemini (`google-genai`) veya OpenAI Structured Outputs istemcisini burada başlatın.

    async def generate_graph_delta(
        self,
        current_graph: dict[str, Any],
        new_utterance: str,
        speaker_name: str,
        recent_context: list[str],
    ) -> GraphDeltaResult:
        # TODO (Nihan): System prompt + current_graph + new_utterance ile
        # Structured JSON Output olarak `GraphDeltaResult` döndürün.
        raise NotImplementedError(
            "RealLLMService.generate_graph_delta henüz implement edilmedi. "
            "Test için .env içinde USE_MOCK_AI=true kullanın."
        )

    async def generate_meeting_summary(
        self,
        final_graph: dict[str, Any],
        full_transcript: list[dict[str, Any]],
    ) -> SummaryResult:
        # TODO (Nihan): Toplantı sonu özeti, eylem maddeleri ve Mermaid çıktısını üretin.
        raise NotImplementedError(
            "RealLLMService.generate_meeting_summary henüz implement edilmedi."
        )
