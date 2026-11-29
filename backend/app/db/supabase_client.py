"""Supabase (PostgreSQL) asenkron kalıcılık deposu (httpx PostgREST).

Neden doğrudan `httpx.AsyncClient`?
- Ağır SDK bağımlılıkları olmadan tamamen asenkron çalışır.
- Hackathon salonu Wi-Fi'si anlık koparsa hata loglar ve canlı RAM akışını
  kesmez (Graceful Degradation).
- Şema `database_sistem_mimarisi.md` içindeki 4 tabloyla birebir uyumludur:
  `sessions`, `graph_snapshots`, `transcripts`, `meeting_artifacts`.
"""

import logging
import uuid
from typing import Any, Optional

import httpx

from app.db.repository import BaseRepository

logger = logging.getLogger(__name__)


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except (ValueError, AttributeError):
        return False


class SupabaseRepository(BaseRepository):
    def __init__(self, url: str, service_role_key: str) -> None:
        if not url or not service_role_key:
            raise ValueError(
                "STORAGE_MODE=supabase için SUPABASE_URL ve SUPABASE_SERVICE_ROLE_KEY gereklidir."
            )
        base = url.rstrip("/")
        # Yeni Supabase Secret Key (sb_secret_...) JWT değildir; Authorization: Bearer ile gönderilirse 401 verir.
        # Eski legacy service_role (eyJ...) ise her iki header ile çalışır.
        headers = {
            "apikey": service_role_key,
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        }
        if not service_role_key.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {service_role_key}"

        self._client = httpx.AsyncClient(
            base_url=f"{base}/rest/v1",
            headers=headers,
            timeout=8.0,
        )

    async def _safe_post(
        self,
        table: str,
        payload: dict[str, Any],
        on_conflict: Optional[str] = None,
    ) -> None:
        headers: dict[str, str] = {}
        params: dict[str, str] = {}
        if on_conflict:
            headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
            params["on_conflict"] = on_conflict
        try:
            resp = await self._client.post(
                f"/{table}", json=payload, headers=headers, params=params
            )
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Supabase yazma hatası (%s) — RAM akışı devam ediyor: %s", table, exc)

    async def create_session(
        self,
        session_id: str,
        room_code: str,
        title: str,
        password_hash: Optional[str] = None,
    ) -> None:
        payload: dict[str, Any] = {
            "id": session_id,
            "room_code": room_code,
            "title": title,
            "status": "active",
        }
        if password_hash is not None:
            payload["password_hash"] = password_hash
        await self._safe_post("sessions", payload)

    async def room_code_exists(self, room_code: str) -> bool:
        try:
            resp = await self._client.get(
                "/sessions",
                params={"room_code": f"eq.{room_code.strip().upper()}", "select": "id", "limit": "1"},
            )
            resp.raise_for_status()
            return bool(resp.json())
        except Exception as exc:
            logger.warning("Supabase oda kodu kontrol hatası (%s): %s", room_code, exc)
            return False

    async def save_snapshot(
        self,
        session_id: str,
        version: int,
        graph_json: dict[str, Any],
        trigger_type: str = "ai_auto",
        created_by: str = "AI",
    ) -> None:
        await self._safe_post(
            "graph_snapshots",
            {
                "session_id": session_id,
                "version": version,
                "graph_json": graph_json,
                "trigger_type": trigger_type,
                "created_by": created_by,
            },
            on_conflict="session_id,version",
        )

    async def save_transcript(
        self,
        session_id: str,
        speaker_id: str,
        speaker_name: str,
        content: str,
    ) -> None:
        await self._safe_post(
            "transcripts",
            {
                "session_id": session_id,
                "speaker_id": speaker_id,
                "speaker_name": speaker_name,
                "content": content,
            },
        )

    async def save_meeting_artifact(
        self,
        session_id: str,
        summary_md: str,
        action_items: list[dict[str, Any]],
        mermaid_code: Optional[str],
    ) -> None:
        await self._safe_post(
            "meeting_artifacts",
            {
                "session_id": session_id,
                "summary_md": summary_md,
                "action_items": action_items,
                "mermaid_code": mermaid_code,
            },
            on_conflict="session_id",
        )

    async def get_latest_session_state(self, session_id: str) -> Optional[dict[str, Any]]:
        try:
            # Hem UUID (session_id) hem özel/WB oda kodu ile kurtarma desteği
            if _is_uuid(session_id):
                filter_key, filter_val = "id", session_id
            else:
                filter_key, filter_val = "room_code", session_id.strip().upper()
            s_resp = await self._client.get(
                "/sessions", params={filter_key: f"eq.{filter_val}", "select": "*"}
            )
            s_resp.raise_for_status()
            sessions = s_resp.json()
            if not sessions:
                return None

            resolved_id = sessions[0]["id"]
            snap_resp = await self._client.get(
                "/graph_snapshots",
                params={
                    "session_id": f"eq.{resolved_id}",
                    "order": "version.desc",
                    "limit": "1",
                },
            )
            snap_resp.raise_for_status()
            snaps = snap_resp.json()

            tr_resp = await self._client.get(
                "/transcripts",
                params={"session_id": f"eq.{resolved_id}", "order": "created_at.asc"},
            )
            tr_resp.raise_for_status()

            return {
                "session": sessions[0],
                "latest_snapshot": snaps[0] if snaps else None,
                "transcripts": tr_resp.json(),
            }
        except Exception as exc:
            logger.warning("Supabase okuma hatası (%s): %s", session_id, exc)
            return None

    async def delete_session(self, session_id: str) -> None:
        try:
            # Hem UUID hem özel/WB oda kodu ile silme desteği (ON DELETE CASCADE alt tabloları da siler)
            if _is_uuid(session_id):
                filter_key, filter_val = "id", session_id
            else:
                filter_key, filter_val = "room_code", session_id.strip().upper()
            resp = await self._client.delete(
                "/sessions", params={filter_key: f"eq.{filter_val}"}
            )
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Supabase silme hatası (%s): %s", session_id, exc)

    async def close(self) -> None:
        await self._client.aclose()
