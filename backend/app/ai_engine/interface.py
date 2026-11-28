"""AI Ekibi (Naima & Nihan) ile Backend (Özge) arasındaki sabit arayüz sözleşmesi.

Bu dosya değişmediği sürece Backend ve AI ekibi birbirini bloklamadan paralel çalışabilir.
"""

from abc import ABC, abstractmethod
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.models.graph import PatchOp


class GraphDeltaResult(BaseModel):
    intent: Literal["graph_update", "voice_command", "chitchat"] = "graph_update"
    operations: list[PatchOp] = Field(default_factory=list)
    reasoning: Optional[str] = None


class SummaryResult(BaseModel):
    summary_md: str
    action_items: list[dict[str, Any]] = Field(default_factory=list)
    mermaid_code: Optional[str] = None


class BaseLLMService(ABC):
    """Nihan'ın implement edeceği LLM servis sözleşmesi."""

    @abstractmethod
    async def generate_graph_delta(
        self,
        current_graph: dict[str, Any],
        new_utterance: str,
        speaker_name: str,
        recent_context: list[str],
    ) -> GraphDeltaResult:
        """Mevcut graf + yeni konuşma cümlesi -> Kademeli PatchOp listesi döner."""

    @abstractmethod
    async def generate_meeting_summary(
        self,
        final_graph: dict[str, Any],
        full_transcript: list[dict[str, Any]],
    ) -> SummaryResult:
        """Toplantı sonunda özet, eylem maddeleri ve Mermaid kodu üretir."""
