"""Deepgram Nova-3 STT Sağlayıcısı (Değiştirilebilir Alternatif).

Doğrulanmış bilgi (Deepgram Docs):
- `nova-3` Türkçe (`tr`) destekler.
- Varsayılan dil `en` olduğu için `language=tr` parametresi mutlaka açıkça gönderilir.
- Hafif ve sürüm bağımsız olması için doğrudan `httpx.AsyncClient` ile resmi
  `/v1/listen` REST uç noktasına bağlanır.
"""

import httpx

from app.ai_engine.stt.base import BaseSTTProvider


class DeepgramSTTProvider(BaseSTTProvider):
    provider_name = "deepgram"

    def __init__(self, api_key: str, model: str = "nova-3") -> None:
        if not api_key:
            raise ValueError("DEEPGRAM_API_KEY tanımlı değil (.env dosyasını kontrol edin).")
        self._model = model
        self._client = httpx.AsyncClient(
            base_url="https://api.deepgram.com",
            headers={"Authorization": f"Token {api_key}"},
            timeout=20.0,
        )

    async def transcribe(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
        language: str = "tr",
    ) -> str:
        if not audio_bytes:
            return ""

        clean_mime = mime_type.split(";")[0].strip() or "audio/webm"
        response = await self._client.post(
            "/v1/listen",
            params={
                "model": self._model,
                "language": language,
                "smart_format": "true",
                "punctuate": "true",
            },
            content=audio_bytes,
            headers={"Content-Type": clean_mime},
        )
        response.raise_for_status()
        data = response.json()
        alternatives = (
            data.get("results", {})
            .get("channels", [{}])[0]
            .get("alternatives", [{}])
        )
        if not alternatives:
            return ""
        return (alternatives[0].get("transcript") or "").strip()

    async def close(self) -> None:
        await self._client.aclose()
