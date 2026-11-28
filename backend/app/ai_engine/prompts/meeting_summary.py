"""Turkish prompt builder and token-efficient serializers for meeting summaries.

Builds system and user prompts for Claude ``generate_meeting_summary`` tool_use
calls from the final ``GraphState`` and full meeting transcript, stripping
canvas layout coordinates (``position``) and visual metadata while never
logging raw transcript text or personal data (KVKK compliant).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional, Union

from pydantic import BaseModel

from app.ai_engine.prompts.graph_delta import (
    PromptBuildError,
    serialize_graph_for_prompt,
)
from app.ai_engine.schemas import GraphState

logger = logging.getLogger(__name__)


class SummaryPromptBuildError(PromptBuildError):
    """Raised when inputs to the meeting summary prompt builders are invalid."""


@dataclass(frozen=True)
class MeetingSummaryPromptBundle:
    """Ready-to-send ``(system_prompt, user_prompt)`` pair for ``ClaudeClient``."""

    system_prompt: str
    user_prompt: str


MEETING_SUMMARY_SYSTEM_INSTRUCTIONS = """Sen Whiteboard-Live toplantı sonu özet ve eylem maddesi asistanısın.
Görevin, bir toplantının son diyagram durumunu (`final_graph`) ve tam konuşma transkriptini (`full_transcript`) birlikte inceleyerek `generate_meeting_summary` aracını çağırmak ve yapılandırılmış Türkçe çıktı üretmektir.

## 1. Toplantı Özeti (`summary_md`)
- Net, okunabilir ve yapılandırılmış **Türkçe Markdown** formatında yaz.
- Şu başlıkları kullan (yalnızca elde veri olan bölümleri doldur, uydurma bilgi ekleme):
  - `## Toplantı Özeti`: Akışın/toplantının 2–4 cümlelik genel özeti.
  - `## Akış ve Alınan Kararlar`: Son diyagramdaki ana adımlar, dallanma koşulları ve sonuçlar.
  - `## Önemli Notlar ve Kısıtlar`: Varsa `note` düğümleri veya konuşmada vurgulanan teknik/KVKK/operasyonel kısıtlar.

## 2. Eylem Maddeleri (`action_items`)
- Konuşmada bir kişiye, role veya ekibe atanan somut görevleri çıkar.
- Her madde şu alanlara sahip olmalıdır:
  - `owner`: Sorumlu kişi veya rol adı (açıkça belirtilmemişse `"Ekip"`).
  - `task`: Net, uygulanabilir Türkçe görev açıklaması.
  - `priority`: `"high"`, `"medium"` veya `"low"` (acil/kritik veya bloklayıcı işler `"high"`, standart görevler `"medium"`, ikincil iyileştirmeler `"low"`).
- Somut bir görev konuşulmadıysa `action_items` alanını boş liste (`[]`) olarak döndür.

## 3. Mermaid Diyagramı (`mermaid_code`)
- `flowchart TD` ile başlayan geçerli bir Mermaid akış şeması taslağı üret (`final_graph` düğüm ve kenarlarıyla birebir uyumlu olmalıdır).

## 4. Doğruluk ve Gizlilik Kuralları
- Yalnızca verilen `final_graph` ve `full_transcript` içindeki bilgilere dayan; uydurma kişi, görev veya adım ekleme.
- `final_graph` son onaylı durumdur; transkriptte geçip son diyagramdan çıkarılmış adımları son akışın parçası gibi sunma."""


def _compact_json(payload: Any) -> str:
    """Serialize payload as readable, UTF-8-preserving compact JSON."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _extract_transcript_entry(raw_entry: Any, index: int) -> Optional[dict[str, str]]:
    """Normalize a single transcript dict or Pydantic model into a lean prompt dict."""
    if isinstance(raw_entry, BaseModel):
        data = raw_entry.model_dump(by_alias=True)
    elif isinstance(raw_entry, dict):
        data = raw_entry
    else:
        raise SummaryPromptBuildError(
            f"full_transcript[{index}] must be a dict or BaseModel "
            f"(got {type(raw_entry).__name__})."
        )

    raw_text = data.get("text")
    if raw_text is None:
        raw_text = data.get("content")
    if raw_text is None:
        raise SummaryPromptBuildError(
            f"full_transcript[{index}] must contain a 'text' or 'content' field."
        )
    if not isinstance(raw_text, str):
        raise SummaryPromptBuildError(
            f"full_transcript[{index}] text/content must be a str "
            f"(got {type(raw_text).__name__})."
        )

    cleaned_text = raw_text.strip()
    if not cleaned_text:
        return None

    raw_speaker = (
        data.get("speaker_name")
        or data.get("userName")
        or data.get("user_name")
        or data.get("speaker")
    )
    speaker = (
        raw_speaker.strip()
        if isinstance(raw_speaker, str) and raw_speaker.strip()
        else "Katılımcı"
    )

    entry: dict[str, str] = {
        "speaker": speaker,
        "text": cleaned_text,
    }

    raw_ts = data.get("timestamp")
    if isinstance(raw_ts, str) and raw_ts.strip():
        entry["timestamp"] = raw_ts.strip()

    return entry


def serialize_transcript_for_prompt(
    full_transcript: Optional[Sequence[Union[BaseModel, dict[str, Any]]]],
) -> list[dict[str, str]]:
    """Validate and serialize ``full_transcript`` into token-efficient entries.

    Supports both ``TranscriptEntry`` (``userName``/``user_name`` + ``text``)
    and AI fixture dicts (``speaker_name`` + ``content``), dropping blank rows
    and internal IDs.
    """
    if full_transcript is None:
        return []
    if isinstance(full_transcript, (str, bytes, dict)) or not isinstance(
        full_transcript, Sequence
    ):
        raise SummaryPromptBuildError(
            "full_transcript must be a sequence of dicts/models or None "
            f"(got {type(full_transcript).__name__})."
        )

    serialized: list[dict[str, str]] = []
    for idx, item in enumerate(full_transcript):
        entry = _extract_transcript_entry(item, idx)
        if entry is not None:
            serialized.append(entry)
    return serialized


def build_meeting_summary_system_prompt() -> str:
    """Return the Turkish system prompt for ``ClaudeClient.generate_meeting_summary``."""
    return MEETING_SUMMARY_SYSTEM_INSTRUCTIONS


def build_meeting_summary_user_prompt(
    final_graph: Union[GraphState, BaseModel, dict[str, Any]],
    full_transcript: Optional[Sequence[Union[BaseModel, dict[str, Any]]]] = None,
) -> str:
    """Build the user message containing sanitized ``final_graph`` and ``full_transcript``."""
    try:
        serialized_graph = serialize_graph_for_prompt(final_graph)
    except PromptBuildError as exc:
        raise SummaryPromptBuildError(str(exc)) from exc

    serialized_transcript = serialize_transcript_for_prompt(full_transcript)

    logger.debug(
        "meeting_summary_prompt_built nodes=%d edges=%d transcript_entries=%d",
        len(serialized_graph["nodes"]),
        len(serialized_graph["edges"]),
        len(serialized_transcript),
    )

    if serialized_transcript:
        transcript_lines = [
            f"- [{entry['timestamp']}] {entry['speaker']}: {entry['text']}"
            if "timestamp" in entry
            else f"- {entry['speaker']}: {entry['text']}"
            for entry in serialized_transcript
        ]
        transcript_block = "\n".join(transcript_lines)
    else:
        transcript_block = "(Transkript kaydı yok)"

    return (
        "## Son Diyagram Durumu (`final_graph`)\n"
        f"```json\n{_compact_json(serialized_graph)}\n```\n\n"
        "## Tam Toplantı Transkripti (`full_transcript`)\n"
        f"{transcript_block}\n\n"
        "Yukarıdaki verilere göre `generate_meeting_summary` aracını çağır."
    )


def build_meeting_summary_prompts(
    final_graph: Union[GraphState, BaseModel, dict[str, Any]],
    full_transcript: Optional[Sequence[Union[BaseModel, dict[str, Any]]]] = None,
) -> MeetingSummaryPromptBundle:
    """Build both system and user prompts for a meeting summary LLM call."""
    return MeetingSummaryPromptBundle(
        system_prompt=build_meeting_summary_system_prompt(),
        user_prompt=build_meeting_summary_user_prompt(
            final_graph=final_graph,
            full_transcript=full_transcript,
        ),
    )
