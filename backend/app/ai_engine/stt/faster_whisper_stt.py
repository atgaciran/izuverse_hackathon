"""Yerel (Çevrimdışı) Faster-Whisper STT Sağlayıcısı (Değiştirilebilir Alternatif).

İnternet/API sorunu olursa yerel CPU (int8) veya CUDA GPU üzerinde çalışır.
Not: `model.transcribe(...)` bloklayıcı ve lazy generator döndürür; bu nedenle
FastAPI event loop'unu kilitlememek için `asyncio.to_thread` ile çalıştırılır.
"""

import asyncio
import io

from app.ai_engine.stt.base import BaseSTTProvider


class FasterWhisperSTTProvider(BaseSTTProvider):
    provider_name = "faster_whisper"

    def __init__(
        self,
        model_size: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
    ) -> None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "faster-whisper paketi kurulu değil. Kurmak için: pip install faster-whisper"
            ) from exc

        self._model = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type,
        )

    def _transcribe_sync(self, audio_bytes: bytes, language: str) -> str:
        audio_stream = io.BytesIO(audio_bytes)
        segments, _info = self._model.transcribe(
            audio_stream,
            language=language,
            vad_filter=True,
            beam_size=1,
        )
        return " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()

    async def transcribe(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
        language: str = "tr",
    ) -> str:
        if not audio_bytes:
            return ""
        return await asyncio.to_thread(self._transcribe_sync, audio_bytes, language)
