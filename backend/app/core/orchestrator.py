"""AI Orkestratörü: Ses -> STT -> Anlık Transkript -> LLM Graf Delta -> Stale Kontrolü.

- Tek cihaz = tek konuşmacı olduğu için konuşmacı kimliği doğrudan WebSocket
  bağlantısından alınır (speaker diarization gerekmez).
- STT sağlayıcısı `BaseSTTProvider` soyutlaması arkasındadır; son dakika
  değişikliklerinde bu dosya hiç değişmez.
"""

import asyncio
import base64
import logging
import time
from datetime import datetime, timezone

from app.ai_engine.interface import BaseLLMService
from app.ai_engine.stt.base import BaseSTTProvider
from app.core.room_manager import ConnectedClient, Room, RoomManager
from app.models.graph import SpeakerInfo

logger = logging.getLogger(__name__)


class AIOrchestrator:
    def __init__(
        self,
        room_manager: RoomManager,
        stt_provider: BaseSTTProvider,
        llm_service: BaseLLMService,
        stt_language: str = "tr",
        llm_debounce_seconds: float = 2.5,
        llm_buffer_max_chars: int = 280,
    ) -> None:
        self._rooms = room_manager
        self._stt = stt_provider
        self._llm = llm_service
        self._stt_language = stt_language
        self._llm_debounce_seconds = llm_debounce_seconds
        self._llm_buffer_max_chars = llm_buffer_max_chars

    @property
    def stt_provider_name(self) -> str:
        return self._stt.provider_name

    def _ensure_queue_worker(self, room: Room) -> None:
        if room.queue_worker_task is None or room.queue_worker_task.done():
            room.queue_worker_task = asyncio.create_task(self._utterance_worker(room))

    async def _utterance_worker(self, room: Room) -> None:
        """Oda başına LLM çağrılarını sıralı işler; peş peşe konuşmalarda base_version çakışmasını önler."""
        try:
            while True:
                client, text = await room.utterance_queue.get()
                try:
                    await self._run_llm_delta(room, client, text)
                finally:
                    room.utterance_queue.task_done()
        except asyncio.CancelledError:
            return

    def schedule_audio_chunk(
        self,
        room: Room,
        client: ConnectedClient,
        audio_b64: str,
        mime_type: str,
    ) -> None:
        """Ses paketini ana WebSocket döngüsünü bloklamadan işler (KVKK: RAM'de kalır)."""
        task = asyncio.create_task(
            self._process_audio_chunk(room, client, audio_b64, mime_type)
        )
        room.in_flight_ai_tasks.add(task)
        task.add_done_callback(room.in_flight_ai_tasks.discard)

    def schedule_transcript_text(
        self,
        room: Room,
        client: ConnectedClient,
        text: str,
    ) -> None:
        """Yedek mod (Web Speech API veya metin girişi) için doğrudan LLM hattını tetikler."""
        task = asyncio.create_task(self._process_utterance(room, client, text))
        room.in_flight_ai_tasks.add(task)
        task.add_done_callback(room.in_flight_ai_tasks.discard)

    async def _process_audio_chunk(
        self,
        room: Room,
        client: ConnectedClient,
        audio_b64: str,
        mime_type: str,
    ) -> None:
        if room.graph.mode != "LIVE":
            return

        started = time.perf_counter()
        try:
            audio_bytes = base64.b64decode(audio_b64)
        except Exception:
            logger.warning("Geçersiz base64 ses paketi (user=%s)", client.user_id)
            return

        try:
            text = await self._stt.transcribe(
                audio_bytes=audio_bytes,
                mime_type=mime_type,
                language=self._stt_language,
            )
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.exception("STT hatası (%s): %s", self._stt.provider_name, exc)
            await self._rooms.broadcast(
                room,
                {
                    "type": "error",
                    "code": "STT_ERROR",
                    "message": f"Ses yazıya çevrilemedi ({self._stt.provider_name}).",
                },
            )
            return

        stt_ms = int((time.perf_counter() - started) * 1000)
        room.stt_latencies_ms.append(stt_ms)
        logger.info("STT tamamlandı (%s, %d ms): %r", self._stt.provider_name, stt_ms, text)

        if not text:
            return

        await self._process_utterance(room, client, text)

    async def _flush_buffer(self, room: Room) -> None:
        """Tamponda biriken konuşma parçalarını tek anlamlı blok halinde LLM kuyruğuna aktarır."""
        if not room.buffer_texts or room.buffer_client is None:
            return
        client = room.buffer_client
        combined_text = " ".join(room.buffer_texts).strip()
        room.buffer_texts.clear()
        room.buffer_client = None
        room.buffer_flush_task = None

        if not combined_text or room.graph.mode != "LIVE":
            return
        self._ensure_queue_worker(room)
        await room.utterance_queue.put((client, combined_text))

    async def _delayed_flush(self, room: Room, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
            await self._flush_buffer(room)
        except asyncio.CancelledError:
            return

    async def _process_utterance(
        self,
        room: Room,
        client: ConnectedClient,
        text: str,
    ) -> None:
        if room.graph.mode != "LIVE":
            return

        # 1. Önce metni anında ekrana düşür (algılanan gecikmeyi azaltır)
        await self._rooms.add_transcript(
            room=room,
            user_id=client.user_id,
            user_name=client.user_name,
            text=text,
        )

        # 2. Simultane tercüman tamponu: kısa parçaları anlam bloğu olarak birleştir
        if room.graph.mode != "LIVE":
            return

        if self._llm_debounce_seconds <= 0:
            self._ensure_queue_worker(room)
            await room.utterance_queue.put((client, text))
            return

        # Farklı bir konuşmacı devreye girdiyse önceki konuşmacının tamponunu hemen gönder
        if room.buffer_client is not None and room.buffer_client.user_id != client.user_id:
            if room.buffer_flush_task and not room.buffer_flush_task.done():
                room.buffer_flush_task.cancel()
            await self._flush_buffer(room)

        room.buffer_client = client
        room.buffer_texts.append(text.strip())

        if room.buffer_flush_task and not room.buffer_flush_task.done():
            room.buffer_flush_task.cancel()

        buffered_len = sum(len(t) for t in room.buffer_texts)
        if buffered_len >= self._llm_buffer_max_chars:
            await self._flush_buffer(room)
        else:
            room.buffer_flush_task = asyncio.create_task(
                self._delayed_flush(room, self._llm_debounce_seconds)
            )

    async def _run_llm_delta(
        self,
        room: Room,
        client: ConnectedClient,
        text: str,
    ) -> None:
        # Mevcut graf ve base_version anlık görüntüsünü al
        async with room.lock:
            if room.graph.mode != "LIVE":
                return
            base_version = room.graph.version
            current_graph_dict = room.graph.model_dump(by_alias=True)
            recent_context = [
                f"{t.user_name}: {t.text}" for t in room.transcripts[-6:]
            ]

        # 3. LLM'den kademeli graf delta (PatchOp listesi) iste
        started = time.perf_counter()
        try:
            delta = await self._llm.generate_graph_delta(
                current_graph=current_graph_dict,
                new_utterance=text,
                speaker_name=client.user_name,
                recent_context=recent_context,
            )
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.exception("LLM graf delta hatası: %s", exc)
            await self._rooms.broadcast(
                room,
                {
                    "type": "error",
                    "code": "AI_ERROR",
                    "message": "AI şema servisi geçici bir hata verdi.",
                },
            )
            return

        llm_ms = int((time.perf_counter() - started) * 1000)
        room.llm_latencies_ms.append(llm_ms)
        logger.info(
            "LLM delta tamamlandı (%d ms, intent=%s, ops=%d, reasoning=%s)",
            llm_ms,
            delta.intent,
            len(delta.operations),
            delta.reasoning,
        )

        # DeltaService hataları sessizce "fallback:<reason>" ile chitchat'e çevirir;
        # kullanıcıya görünür hata bildirimi gönder.
        if delta.reasoning and delta.reasoning.startswith("fallback:"):
            reason = delta.reasoning.split(":", 1)[1]
            logger.warning(
                "AI fallback tetiklendi (room=%s, reason=%s)",
                room.session_id,
                reason,
            )
            await self._rooms.broadcast(
                room,
                {
                    "type": "error",
                    "code": "AI_FALLBACK",
                    "message": f"AI şema üretemedi ({reason}).",
                },
            )
            return

        if delta.intent == "chitchat" or not delta.operations:
            return

        # 4. Stale version kontrolüyle patch'i uygula ve yayınla
        speaker = SpeakerInfo(
            userId=client.user_id,
            name=client.user_name,
            color=client.color,
            timestamp=datetime.now(timezone.utc).strftime("%H:%M:%S"),
        )
        await self._rooms.apply_ai_patch(
            room=room,
            base_version=base_version,
            operations=delta.operations,
            speaker=speaker,
        )
