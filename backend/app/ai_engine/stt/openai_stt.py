"""OpenAI Audio Transcriptions API STT Sağlayıcısı (Değiştirilebilir Alternatif).

Doğrulanmış modeller (OpenAI Docs):
- `gpt-transcribe`: Güncel önerilen model (`extra_body={"languages": [language]}` kullanır)
- `whisper-1`: Eski model (26 Şubat 2027'de kapanacak; tekil `language` parametresi kullanır)
"""

from app.ai_engine.stt.base import BaseSTTProvider, extension_from_mime


class OpenAISTTProvider(BaseSTTProvider):
    provider_name = "openai_stt"

    def __init__(self, api_key: str, model: str = "gpt-transcribe") -> None:
        if not api_key:
            raise ValueError("OPENAI_API_KEY tanımlı değil (.env dosyasını kontrol edin).")
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise RuntimeError(
                "openai paketi kurulu değil. Kurmak için: pip install openai"
            ) from exc

        self._client = AsyncOpenAI(api_key=api_key)
        self._model = model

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
        }
        # OpenAI Docs: gpt-transcribe'da `language` ve `languages` birlikte gönderilmez.
        if self._model == "whisper-1":
            kwargs["language"] = language
        else:
            kwargs["extra_body"] = {"languages": [language]}

        result = await self._client.audio.transcriptions.create(**kwargs)
        return (getattr(result, "text", "") or "").strip()

    async def close(self) -> None:
        await self._client.close()
