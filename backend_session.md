# Backend Session Takip Dosyası — Whiteboard-Live

**Sorumlular:** Özge (Backend Lideri) + Tolga (Destek)  
**Çalışma Klasörü:** `izuverse_hackathon/backend/`  
**Referanslar:** `backend_sistem_mimarisi.md`, `database_sistem_mimarisi.md`, `entegrasyon_analizi.md`  
**Güvenli Geri Dönüş Etiketi:** `backend-basic-backup` (`c3d1750` — ilk temel `main` hali)  
**Kural:** `backend/app/ai_engine/` klasörüne backend oturumlarında dokunulmaz (AI Ekibi: Naima & Nihan).

---

## 1. Tamamlanan İşler

- [x] **FastAPI Çekirdek & Konfigürasyon (`app/main.py`, `app/config.py`, `Dockerfile`, `requirements.txt`, `.env.example`):**
  - Asenkron `lifespan`, CORS (`localhost:5173` + `https://grup6.solveline.com.tr`), Swagger `/docs`.
  - Claude API (`anthropic>=0.40.0`, `claude-haiku-5-5`, `claude-sonnet-5-5`), `livekit-api>=1.0.0`, `LIVEKIT_*`, `SOLVELINE_SMS_*` ve `MAX_AUDIO_CHUNK_BYTES` (10 MB) ayarları eklendi.
  - Yerel Python 3.14.10 `.venv` ortamı güncel bağımlılıklarla (`fastapi`, `uvicorn`, `pydantic`, `groq`, `anthropic`, `livekit-api`, `pytest`) kuruldu.
- [x] **Ortak JSON & Event Modelleri (`app/models/graph.py`, `app/models/events.py`, `app/models/__init__.py`):**
  - `GraphState`, `GraphNode`, `GraphEdge`, `PatchOp` (hem `target_id` hem `targetId` uyumlu), REST, WS ve LiveKit (`LiveKitTokenRequest` / `LiveKitTokenResponse`) şemaları Frontend ve AI Engine ile hizalandı.
- [x] **REST API (`app/api/rest.py`):**
  - `GET /api/health`, `POST /api/sessions`, `GET /api/sessions/{id}`, `POST /api/sessions/{id}/summary`, `DELETE /api/sessions/{id}` (KVKK kalıcı silme).
  - `POST /api/livekit/token`: `LIVEKIT_API_KEY` ve `LIVEKIT_API_SECRET` ile `{ room_code, user_id, user_name }` (hem `snake_case` hem `camelCase`) için geçerli LiveKit JWT token döner; anahtarlar eksikse `503` döner.
- [x] **WebSocket Gateway & Dayanıklılık (`app/api/ws.py`):**
  - `/ws/{session_id}?user_id=...&user_name=...` üzerinden `audio_chunk`, `transcript_input`, `interrupt_start`, `interrupt_resume`, `interrupt_cancel`, `undo_request`.
  - `ping` → `pong` heartbeat desteği (Caddy/HTTPS proxy arkasında idle kopmayı önler).
  - `audio_chunk` boyut koruması (`MAX_AUDIO_CHUNK_BYTES`, varsayılan 10 MB üstünde `AUDIO_CHUNK_TOO_LARGE` hatası).
- [x] **Oda Yönetimi, Kilit, Sıralı Kuyruk ve Patch Motoru (`app/core/room_manager.py`, `patch_engine.py`, `orchestrator.py`):**
  - Tek yazar kilidi (Single-Writer Lock), kilit zaman aşımı, kopmada otomatik kilit açma, in-flight AI iptali, `base_version` bayat patch reddi, undo yığını, kırık kenar temizleme (`sanitize_graph_state`).
  - Oda başına sıralı `utterance_queue` (`asyncio.Queue`) + tek `_utterance_worker`: 2–3 cihaz art arda konuştuğunda `base_version` çakışması olmadan tüm geçerli cümleler sırayla işlenir; `interrupt_start` ve `delete_room` anında kuyruk temizlenir ve worker iptal edilir.
- [x] **Değiştirilebilir STT Fabrikası (`app/ai_engine/stt/`):**
  - `groq_whisper`, `openai_stt`, `deepgram`, `faster_whisper` ve `mock` sağlayıcıları hazır (`ai_engine/` dokunulmadan korundu).
- [x] **Hibrit Kalıcılık (`app/db/repository.py`, `supabase_client.py`, `supabase_schema.sql`):**
  - `STORAGE_MODE=memory|supabase` soyutlaması, arka plan snapshot/transkript kaydı, Graceful Degradation.
  - `WB-XXXX` oda koduyla Crash Recovery düzeltmesi ve yeni Supabase `sb_secret_...` header uyumluluğu eklendi.
- [x] **Birim & Entegrasyon Testleri (`tests/test_backend.py` + `tests/ai_engine/test_schemas.py`):**
  - **8/8 backend testi + 37/37 AI şema testi = 45/45 yeşil (0 hata, 0 uyarı).**
  - Yeni eklenen testler: `test_livekit_token_endpoint`, `test_websocket_heartbeat_and_audio_size_limit`, `test_rapid_back_to_back_utterances_are_queued_without_dropping`.

---

## 2. Kalan İşler (Özge Eylem Listesi — Sırayla)

### Yüksek Öncelik (Canlı Demo & Entegrasyon İçin Zorunlu)
- [ ] **1. Canlı Supabase Doğrulaması (`STORAGE_MODE=supabase`):**
  - Supabase projesi aç → SQL Editor'de `backend/supabase_schema.sql` çalıştır.
  - `.env` içinde `STORAGE_MODE=supabase`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` tanımla.
  - Şu 3 senaryoyu canlı doğrula:
    - Oturum oluşturma & snapshot/transkript yazımı,
    - Sunucuyu kapatıp açarak `WB-XXXX` koduyla oturumu geri yükleme (Crash Recovery),
    - `DELETE /api/sessions/{id}` ile 4 tablodan da verilerin kalıcı silindiğini doğrulama (KVKK).
- [ ] **2. Gerçek STT Testi (Groq Whisper veya Seçilen Sağlayıcı):**
  - `.env` içinde `STT_PROVIDER=groq_whisper` + `GROQ_API_KEY` tanımlayıp Tolga'nın `audio_chunk` paketleriyle canlı Türkçe STT doğruluğunu ve gecikmesini (`stt_ms`) test et.
- [ ] **3. Gerçek AI (`RealLLMService`) Entegrasyon Testi:**
  - Nihan & Naima `ai_engine/llm_service.py`'yi tamamladığında (`ai_engine/`'e dokunmadan) `.env`'de `USE_MOCK_AI=false` + `ANTHROPIC_API_KEY` yapıp `transcript_input` / `audio_chunk` → Claude Delta → `graph_patch` ve `POST /api/sessions/{id}/summary` uçlarını uçtan uca test et.
- [ ] **4. Canlı LiveKit & Çoklu Cihaz Testi:**
  - Ubuntu sunucusundaki (`wss://grup6.solveline.com.tr/livekit`) gerçek `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` ile 2–3 bilgisayardan sesli iletişim + tuval senkronizasyonu test et.

### Orta Öncelik (Sponsor & Jüri Bonus Puanı)
- [ ] **5. Solveline SMS API Entegrasyonu (`app/services/sms_service.py` + REST Uçları):**
  - `https://smslogin.nac.com.tr:9588/sms/create` üzerinden `httpx.AsyncClient` ile:
    - `POST /api/sessions/{id}/invite-sms`: Oda kodu ve linkini (`https://grup6.solveline.com.tr/?room=WB-XXXX`) girilen numaraya SMS atar.
    - `POST /api/sessions/{id}/summary-sms`: Toplantı sonu özetini SMS atar.
- [ ] **6. Canlı Performans Metrikleri Endpoint'i (`GET /api/sessions/{id}/metrics`) (Opsiyonel Bonus):**
  - Ortalama `stt_ms`, `llm_ms` ve ortalama JSON `graph_patch` byte boyutunu döndür (jüri sunumunda sayısal başarı ölçütü ve %90+ bant genişliği tasarrufu kanıtı için).

### Final — Git & Canlı Deploy
- [ ] **7. Commit, Push & Ubuntu Sunucusunda Deploy:**
  - `pytest -v` ile son doğrulamayı yap, değişiklikleri commit + push et (`.env` ve `.venv` kesinlikle repo dışında).
  - Sunucuda `docker compose up -d --build` sonrası `https://grup6.solveline.com.tr/api/health` ve çoklu cihaz sahne provasını doğrula.
