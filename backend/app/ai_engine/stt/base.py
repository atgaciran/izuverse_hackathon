"""STT (Speech-to-Text) sağlayıcıları için soyut temel sınıf (Strategy Pattern).

Yeni bir STT motoru eklemek veya son dakika değiştirmek için:
1. Bu sınıftan türeyen yeni bir adapter yazın.
2. `factory.py` içine kaydedin.
3. `.env` dosyasında `STT_PROVIDER=<yeni_saglayici>` yapın.
Backend'in geri kalanında (ws.py, orchestrator.py) hiçbir kod değişikliği gerekmez.
"""

from abc import ABC, abstractmethod

MIME_TO_EXTENSION: dict[str, str] = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "m4a",
    "audio/flac": "flac",
}


def extension_from_mime(mime_type: str) -> str:
    clean = mime_type.split(";")[0].strip().lower()
    return MIME_TO_EXTENSION.get(clean, "webm")


class BaseSTTProvider(ABC):
    """Tüm STT motorlarının uygulamak zorunda olduğu tek metotlu sözleşme.

    KVKK Kuralı: `audio_bytes` yalnızca bellek içinde işlenir, diske yazılmaz.
    Tek Cihaz = Tek Konuşmacı: Konuşmacı ayrıştırma (diarization) yapılmaz.
    """

    provider_name: str = "base"

    @abstractmethod
    async def transcribe(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
        language: str = "tr",
    ) -> str:
        """Ham ses paketini metne çevirir. Sessizlik/boş ses varsa boş string döner."""

    async def close(self) -> None:
        """Uygulama kapanırken açık HTTP/SDK istemcilerini temizler."""
        return None
