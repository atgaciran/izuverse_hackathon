"""İlk saatlerde Frontend + Backend entegrasyonu için Mock STT ve Mock LLM servisi.

`USE_MOCK_AI=true` iken gerçek API anahtarı olmadan uçtan uca akış test edilebilir.
"""

import uuid
from typing import Any

from app.ai_engine.interface import BaseLLMService, GraphDeltaResult, SummaryResult
from app.ai_engine.stt.base import BaseSTTProvider
from app.models.graph import PatchOp


class MockSTTProvider(BaseSTTProvider):
    provider_name = "mock"

    async def transcribe(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
        language: str = "tr",
    ) -> str:
        if not audio_bytes:
            return ""
        return f"[Mock STT - {len(audio_bytes)} bayt ses alındı]"


class MockLLMService(BaseLLMService):
    async def generate_graph_delta(
        self,
        current_graph: dict[str, Any],
        new_utterance: str,
        speaker_name: str,
        recent_context: list[str],
    ) -> GraphDeltaResult:
        text = new_utterance.strip()
        if not text:
            return GraphDeltaResult(intent="chitchat", operations=[])

        nodes = current_graph.get("nodes", [])
        node_id = f"n_{uuid.uuid4().hex[:6]}"
        label = text if len(text) <= 42 else f"{text[:39]}..."

        ops: list[PatchOp] = [
            PatchOp(
                op="add_node",
                node={
                    "id": node_id,
                    "type": "start" if not nodes else "process",
                    "label": label,
                    "description": f"{speaker_name}: {text}",
                },
            )
        ]

        # Mevcut son düğüm varsa yeni düğümü ona bağla
        if nodes:
            prev_id = nodes[-1]["id"]
            ops.append(
                PatchOp(
                    op="add_edge",
                    edge={
                        "id": f"e_{prev_id}_{node_id}",
                        "source": prev_id,
                        "target": node_id,
                    },
                )
            )

        return GraphDeltaResult(
            intent="graph_update",
            operations=ops,
            reasoning="MockLLMService tarafından otomatik düğüm eklendi.",
        )

    async def generate_meeting_summary(
        self,
        final_graph: dict[str, Any],
        full_transcript: list[dict[str, Any]],
    ) -> SummaryResult:
        node_count = len(final_graph.get("nodes", []))
        edge_count = len(final_graph.get("edges", []))
        lines = [
            "## Toplantı Özeti (Mock)",
            f"- Toplam **{node_count}** düğüm ve **{edge_count}** bağlantı oluşturuldu.",
            f"- Toplam **{len(full_transcript)}** konuşma kaydı işlendi.",
        ]
        mermaid_lines = ["flowchart TD"]
        for node in final_graph.get("nodes", []):
            mermaid_lines.append(f'    {node["id"]}["{node["label"]}"]')
        for edge in final_graph.get("edges", []):
            label = f"|{edge['label']}|" if edge.get("label") else ""
            mermaid_lines.append(f"    {edge['source']} -->{label} {edge['target']}")

        return SummaryResult(
            summary_md="\n".join(lines),
            action_items=[
                {
                    "owner": "Ekip",
                    "task": "Gerçek LLM servisini (Nihan) entegre et",
                    "priority": "high",
                }
            ],
            mermaid_code="\n".join(mermaid_lines),
        )
