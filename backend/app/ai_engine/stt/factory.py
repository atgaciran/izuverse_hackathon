"""STT sağlayıcı fabrikası: .env ayarından tek noktada sağlayıcı seçimi."""

from app.ai_engine.stt.base import BaseSTTProvider
from app.config import Settings


def create_stt_provider(settings: Settings) -> BaseSTTProvider:
    if settings.stt_provider == "mock":
        from app.ai_engine.mock_ai import MockSTTProvider

        return MockSTTProvider()

    # USE_MOCK_AI=true iken API anahtarı boşsa MockSTT'ye düş;
    # ancak gerçek STT anahtarı (örn. GROQ_API_KEY) tanımlıysa gerçek STT çalışsın!
    if settings.use_mock_ai:
        has_key = (
            (settings.stt_provider == "groq_whisper" and bool(settings.groq_api_key))
            or (settings.stt_provider == "openai_stt" and bool(settings.openai_api_key))
            or (settings.stt_provider == "deepgram" and bool(settings.deepgram_api_key))
        )
        if not has_key:
            from app.ai_engine.mock_ai import MockSTTProvider

            return MockSTTProvider()

    if settings.stt_provider == "groq_whisper":
        from app.ai_engine.stt.groq_whisper import GroqWhisperSTTProvider

        return GroqWhisperSTTProvider(
            api_key=settings.groq_api_key,
            model=settings.groq_whisper_model,
        )

    if settings.stt_provider == "openai_stt":
        from app.ai_engine.stt.openai_stt import OpenAISTTProvider

        return OpenAISTTProvider(
            api_key=settings.openai_api_key,
            model=settings.openai_stt_model,
        )

    if settings.stt_provider == "faster_whisper":
        from app.ai_engine.stt.faster_whisper_stt import FasterWhisperSTTProvider

        return FasterWhisperSTTProvider(
            model_size=settings.faster_whisper_model,
            device=settings.faster_whisper_device,
            compute_type=settings.faster_whisper_compute_type,
        )

    if settings.stt_provider == "deepgram":
        from app.ai_engine.stt.deepgram_stt import DeepgramSTTProvider

        return DeepgramSTTProvider(
            api_key=settings.deepgram_api_key,
            model=settings.deepgram_model,
        )

    raise ValueError(f"Desteklenmeyen STT sağlayıcısı: {settings.stt_provider}")
