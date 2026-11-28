# Backend Session Takip Dosyası — Whiteboard-Live

**Sorumlular:** Özge (Backend Lideri) + Tolga (Destek)  
**Çalışma Klasörü:** `izuverse_hackathon/backend/`  
**Referanslar:** `backend_sistem_mimarisi.md`, `database_sistem_mimarisi.md`, `entegrasyon_analizi.md`  
**Güvenli Geri Dönüş Etiketi:** `backend-basic-backup` (`c3d1750` — ilk temel `main` hali)  
**Kural:** `backend/app/ai_engine/` LLM dosyalarına backend oturumlarında dokunulmaz (AI Ekibi: Naima & Nihan).  
**Son Güncelleme:** 2026-11-28 23:36

---

## 1. Tamamlanan İşler

- [x] **FastAPI Çekirdek & Canlı Sunucu Deploy (`https://grup6.solveline.com.tr`):**
  - Docker Compose (`frontend + backend + livekit + caddy` otomatik HTTPS) canlıda ayakta.
  - `GET /api/health` canlıda doğrulandı (`storage_mode: supabase`, `stt_provider: groq_whisper` desteği).
- [x] **REST API (`app/api/rest.py`, `app/models/events.py`):**
  - `/api/health`, `POST /api/sessions` (isteğe bağlı özel oda kodu `room_code`/`roomCode`, normalizasyon, `409 Conflict` çakışma kontrolü, `422` doğrulama, boşsa rastgele `WB-XXXX`), `GET /api/sessions/{id}`, `POST /api/sessions/{id}/summary`, `DELETE /api/sessions/{id}` (hem UUID hem oda koduyla RAM + Supabase KVKK kalıcı silme), `POST /api/livekit/token` (hem `camelCase` hem `snake_case`), `GET /api/sessions/{id}/metrics` (canlı ortalama `stt_ms`, `llm_ms`, `avg_patch_bytes`, düğüm/kenar sayısı).
- [x] **WebSocket Gateway, Simultane Tercüman Tamponu, Sıralı Kuyruk ve Interrupt Kilidi (`ws.py`, `room_manager.py`, `orchestrator.py`, `patch_engine.py`):**
  - `ping`/`pong` heartbeat, `MAX_AUDIO_CHUNK_BYTES` (10 MB) limiti, tek yazar Interrupt kilidi, kilit zaman aşımı, in-flight AI iptali, `base_version` bayat patch reddi, oda bazlı sıralı `utterance_queue`.
  - **Simultane Tercüman Tamponu (`LLM_DEBOUNCE_SECONDS=2.5`, `LLM_BUFFER_MAX_CHARS=280`):** STT metni geldiği anda `transcript_added` yayınlanır; aynı konuşmacının kısa parçaları 2.5 sn içinde tek anlam bloğuna birleştirilir; farklı konuşmacı devreye girerse önceki tampon hemen gönderilir; `interrupt_start` ve `delete_room` tamponu anında temizler.
- [x] **Hibrit Kalıcılık (`app/db/repository.py`, `supabase_client.py`, `supabase_schema.sql`):**
  - `STORAGE_MODE=memory|supabase`, UUID + özel/WB oda koduyla Crash Recovery (`_is_uuid`), UUID + oda koduyla KVKK `DELETE` ve `sb_secret_...` header uyumluluğu.
- [x] **Canlı Doğrulanan Dış Servisler:**
  - **Supabase (`sb_secret_...`):** Canlı test %100 geçti (`create_session` + `save_snapshot` + `save_transcript` + UUID/WB-code restore + KVKK `DELETE`).
  - **Groq Whisper (`whisper-large-v3-turbo`):** Canlı API testi geçti (`427 ms`).
  - **Claude API (`claude-haiku-5-5`):** Canlı API testi geçti (`896 ms`).
- [x] **Otomatik Testler:** `tests/test_backend.py` (**13/13**) + `tests/ai_engine/` (**102/102**) = **115 passed, 1 skipped** (0 hata; `ai_engine/` dokunulmadı).

---

## 2. Kalan İşler (Özge Eylem Listesi — Öncelik Sırasıyla)

### Yüksek Öncelik (AI Ekibi Hazır Olunca)
- [ ] **1. Gerçek AI (`RealLLMService`) Geçişi ve `USE_MOCK_AI=false`:**
  - Nihan & Naima `ai_engine/llm_service.py`'yi tamamladığında `backend/app/config.py` varsayılanını ve sunucu `/opt/whiteboard-live/.env` dosyasını **`USE_MOCK_AI=false`** olarak güncelle (`MockLLMService` kapatılacak).
  - Canlı Groq STT → Simultane Tampon → Claude Delta (`start|process|decision|actor|note|end`) → React Flow akışını uçtan uca doğrula.

### Final, Deploy & Sahne Provası (Son 4–5 Saat)
- [ ] **2. Sunucu Final Deploy & `README.md` API/Mimari Bölümü:**
  - `USE_MOCK_AI=false` geçişi sonrası sunucuda `docker compose up -d --build` + `https://grup6.solveline.com.tr/api/health` (`stt_provider: groq_whisper`, `use_mock_ai: false`, `storage_mode: supabase`) doğrulamasını yap.
  - Kök `izuverse_hackathon/README.md` içine REST/WebSocket uçları, kurulum ve test sonuçları bölümünü güncelle.
- [ ] **3. Kod Dondurma (Feature Freeze) & Sahne Provası Desteği:**
  - Sunumdan en az 4 saat önce yeni özellik eklemeyi durdur, yalnızca kritik hata düzeltmesi yap.
  - 2 sahne demo senaryosunun provasında 2. cihaz olarak katıl ve sunucu loglarını (`docker compose logs -f backend`) izle.
