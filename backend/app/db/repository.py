"""Kalıcılık (Persistence) soyut arayüzü ve RAM tabanlı çevrimdışı fallback deposu."""

from abc import ABC, abstractmethod
from typing import Any, Optional

from app.config import Settings


class BaseRepository(ABC):
    @abstractmethod
    async def create_session(self, session_id: str, room_code: str, title: str) -> None: ...

    @abstractmethod
    async def save_snapshot(
        self,
        session_id: str,
        version: int,
        graph_json: dict[str, Any],
        trigger_type: str = "ai_auto",
        created_by: str = "AI",
    ) -> None: ...

    @abstractmethod
    async def save_transcript(
        self,
        session_id: str,
        speaker_id: str,
        speaker_name: str,
        content: str,
    ) -> None: ...

    @abstractmethod
    async def save_meeting_artifact(
        self,
        session_id: str,
        summary_md: str,
        action_items: list[dict[str, Any]],
        mermaid_code: Optional[str],
    ) -> None: ...

    @abstractmethod
    async def get_latest_session_state(self, session_id: str) -> Optional[dict[str, Any]]: ...

    @abstractmethod
    async def delete_session(self, session_id: str) -> None:
        """KVKK (6698 Sayılı Kanun) gereği oturuma ait tüm kayıtları kalıcı olarak siler."""

    async def close(self) -> None:
        return None


class MemoryRepository(BaseRepository):
    """STORAGE_MODE=memory iken veya çevrimdışı testlerde kullanılan hafif depo."""

    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}
        self._snapshots: dict[str, list[dict[str, Any]]] = {}
        self._transcripts: dict[str, list[dict[str, Any]]] = {}
        self._artifacts: dict[str, dict[str, Any]] = {}

    async def create_session(self, session_id: str, room_code: str, title: str) -> None:
        self._sessions[session_id] = {
            "id": session_id,
            "room_code": room_code,
            "title": title,
            "status": "active",
        }
        self._snapshots.setdefault(session_id, [])
        self._transcripts.setdefault(session_id, [])

    async def save_snapshot(
        self,
        session_id: str,
        version: int,
        graph_json: dict[str, Any],
        trigger_type: str = "ai_auto",
        created_by: str = "AI",
    ) -> None:
        self._snapshots.setdefault(session_id, []).append(
            {
                "version": version,
                "graph_json": graph_json,
                "trigger_type": trigger_type,
                "created_by": created_by,
            }
        )

    async def save_transcript(
        self,
        session_id: str,
        speaker_id: str,
        speaker_name: str,
        content: str,
    ) -> None:
        self._transcripts.setdefault(session_id, []).append(
            {
                "speaker_id": speaker_id,
                "speaker_name": speaker_name,
                "content": content,
            }
        )

    async def save_meeting_artifact(
        self,
        session_id: str,
        summary_md: str,
        action_items: list[dict[str, Any]],
        mermaid_code: Optional[str],
    ) -> None:
        self._artifacts[session_id] = {
            "summary_md": summary_md,
            "action_items": action_items,
            "mermaid_code": mermaid_code,
        }

    async def get_latest_session_state(self, session_id: str) -> Optional[dict[str, Any]]:
        session = self._sessions.get(session_id)
        if not session:
            return None
        snaps = self._snapshots.get(session_id, [])
        return {
            "session": session,
            "latest_snapshot": snaps[-1] if snaps else None,
            "transcripts": self._transcripts.get(session_id, []),
            "artifact": self._artifacts.get(session_id),
        }

    async def delete_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        self._snapshots.pop(session_id, None)
        self._transcripts.pop(session_id, None)
        self._artifacts.pop(session_id, None)


def create_repository(settings: Settings) -> BaseRepository:
    if settings.storage_mode == "supabase":
        from app.db.supabase_client import SupabaseRepository

        return SupabaseRepository(
            url=settings.supabase_url,
            service_role_key=settings.supabase_service_role_key,
        )
    return MemoryRepository()
