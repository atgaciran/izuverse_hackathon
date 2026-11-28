"""Groq Whisper API STT Sağlayıcısı (Önerilen Varsayılan).

Doğrulanmış modeller (Groq Docs):
- `whisper-large-v3-turbo`: En hızlı & ekonomik transkripsiyon (216x real-time, tr destekli)
- `whisper-large-v3`: En yüksek doğruluk (189x real-time, tr destekli)
"""

from app.ai_engine.stt.base import BaseSTTProvider, extension_from_mime


DEFAULT_TURKISH_PROMPT = (
    "Türkçe iş akışı, sistem mimarisi, yazılım geliştirme, kullanıcı girişi, "
    "sepet, ödeme, karar adımı, onay, veritabanı, afet koordinasyonu."
)

HALLUCINATION_PHRASES = frozenset({
    "altyazı",
    "altyazı m.k.",
    "izlediğiniz için teşekkürler",
    "izlediğiniz için teşekkür ederim",
    "abone olmayı unutmayın",
    "teşekkürler",
    "teşekkür ederim",
    "thank you",
    "thanks for watching",
})


class GroqWhisperSTTProvider(BaseSTTProvider):
    provider_name = "groq_whisper"

    def __init__(
        self,
        api_key: str,
        model: str = "whisper-large-v3-turbo",
        prompt: str | None = DEFAULT_TURKISH_PROMPT,
    ) -> None:
        if not api_key:
            raise ValueError("GROQ_API_KEY tanımlı değil (.env dosyasını kontrol edin).")
        try:
            from groq import AsyncGroq
        except ImportError as exc:
            raise RuntimeError(
                "groq paketi kurulu değil. Kurmak için: pip install groq"
            ) from exc

        self._client = AsyncGroq(api_key=api_key)
        self._model = model
        self._prompt = prompt

    async def transcribe(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
        language: str = "tr",
    ) -> str:
        if not audio_bytes:
            return ""

        ext = extension_from_mime(mime_type)
        kwargs: dict = {
            "file": (f"chunk.{ext}", audio_bytes),
            "model": self._model,
            "language": language,
            "response_format": "json",
            "temperature": 0.0,
        }
        if self._prompt:
            # Groq dokümantasyonu: prompt en fazla 224 token olmalıdır.
            kwargs["prompt"] = self._prompt

        result = await self._client.audio.transcriptions.create(**kwargs)
        cleaned = (result.text or "").strip()
        normalized = cleaned.lower().strip(".!?, ")
        if not normalized or normalized in HALLUCINATION_PHRASES or "altyazı" in normalized:
            return ""
        return cleaned

    async def close(self) -> None:
        await self._client.close()
