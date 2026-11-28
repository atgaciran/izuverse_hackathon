# Whiteboard-Live Backend

FastAPI + WebSocket tabanlı gerçek zamanlı diyagram senkronizasyon ve STT/LLM orkestrasyon sunucusu.

## Mimari Özellikler
- **Tek Cihaz = Tek Konuşmacı:** Her WebSocket bağlantısı tek bir `user_id` ve `user_name` ile kimliklendirilir; konuşmacı ayrıştırma (speaker diarization) gerektirmez.
- **Kolay Değiştirilebilir STT (Strategy Pattern):** `.env` içindeki `STT_PROVIDER` ayarıyla `groq_whisper`, `openai_stt`, `faster_whisper`, `deepgram` veya `mock` arasında kod değiştirmeden geçiş yapılabilir.
- **Interrupt & Optimistic Locking:** Kullanıcı düzenleme başlattığında AI duraklatılır, bayat (stale) AI patch'leri `version` kontrolüyle elenir.
- **Hibrit Kalıcılık:** Canlı durum RAM'de (`RoomManager`), kalıcılık arka planda Supabase (`STORAGE_MODE=supabase`) veya çevrimdışı `memory` modunda çalışır.
- **KVKK Uyumu:** Ham ses hiçbir zaman diske veya veritabanına yazılmaz; `DELETE /api/sessions/{session_id}` tüm oturum verisini kalıcı olarak siler.

## Kurulum & Çalıştırma

> **Python Sürüm Notu:** Python 3.11 veya 3.12 sanal ortamı (`venv`) kullanılması önerilir.

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Swagger API Dokümantasyonu: `http://localhost:8000/docs`
- Sağlık Kontrolü: `http://localhost:8000/api/health`
