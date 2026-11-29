"""Uygulama yapılandırma ayarları (.env üzerinden yönetilir)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Sunucu
    app_env: str = "development"
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,https://grup6.solveline.com.tr"

    # Mock / Geliştirme modu
    use_mock_ai: bool = False

    # STT Sağlayıcı Seçimi (son dakika kolay geçiş için)
    stt_provider: Literal[
        "groq_whisper",
        "openai_stt",
        "faster_whisper",
        "deepgram",
        "mock",
    ] = "groq_whisper"
    stt_language: str = "tr"

    # Groq Whisper
    groq_api_key: str = ""
    groq_whisper_model: str = "whisper-large-v3-turbo"

    # OpenAI STT
    openai_api_key: str = ""
    openai_stt_model: str = "gpt-transcribe"

    # Faster-Whisper (Local)
    faster_whisper_model: str = "small"
    faster_whisper_device: str = "cpu"
    faster_whisper_compute_type: str = "int8"

    # Deepgram
    deepgram_api_key: str = ""
    deepgram_model: str = "nova-3"

    # LLM (Anthropic-uyumlu: DeepSeek veya Anthropic Claude API)
    deepseek_api_key: str = ""
    anthropic_base_url: str = ""
    anthropic_api_key: str = ""
    claude_delta_model: str = "claude-haiku-5-5"
    claude_summary_model: str = "claude-sonnet-5-5"
    ai_timeout_seconds: float = 15.0
    gemini_api_key: str = ""
    llm_model: str = "claude-haiku-5-5"

    # Veritabanı / Kalıcılık
    storage_mode: Literal["memory", "supabase"] = "memory"
    supabase_url: str = ""
    supabase_service_role_key: str = ""

    # LiveKit (Çoklu Cihaz Gerçek Zamanlı Ses)
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_url: str = "wss://grup6.solveline.com.tr/livekit"

    # Oda, Interrupt, KVKK & WebSocket Güvenlik Ayarları
    persist_transcripts: bool = True   # Açık rıza ile canlı transkriptlerin Supabase'e kaydedilmesi (KVKK DELETE ile silinir)
    interrupt_lock_timeout_seconds: int = 120
    snapshot_every_n_patches: int = 5
    max_audio_chunk_bytes: int = 10 * 1024 * 1024  # 10 MB (Groq 25 MB limitinin altında)
    llm_debounce_seconds: float = 2.5  # Simultane tercüman tampon penceresi (sn)
    llm_buffer_max_chars: int = 280    # Tampon bu karakteri aşarsa beklemeden LLM'e gider

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
