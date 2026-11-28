# Backend Session Takip Dosyası — Whiteboard-Live

**Sorumlular:** Özge (Backend Lideri) + Tolga (Destek)  
**Çalışma Klasörü:** `izuverse_hackathon/backend/`  
**Referanslar:** `backend_sistem_mimarisi.md`, `database_sistem_mimarisi.md`, `entegrasyon_analizi.md`

---

## 1. Tamamlanan İşler

- [x] **FastAPI Çekirdek & Konfigürasyon (`app/main.py`, `app/config.py`, `Dockerfile`, `requirements.txt`):**
  - Asenkron `lifespan`, CORS (`localhost:5173` + `https://grup6.solveline.com.tr`), Swagger `/docs`.
  - Claude API (`anthropic>=0.40.0`, `claude-haiku-5-5`, `claude-sonnet-5-5`) ayarları eklendi.
- [x] **Ortak JSON & Event Modelleri (`app/models/graph.py`, `app/models/events.py`):**
  - `GraphState`, `GraphNode`, `GraphEdge`, `PatchOp` (hem `target_id` hem `targetId` uyumlu), REST ve WS şemaları Frontend ve AI Engine ile hizalandı.
- [x] **REST API (`app/api/rest.py`):**
  - `GET /api/health`, `POST /api/sessions`, `GET /api/sessions/{id}`, `POST /api/sessions/{id}/summary`, `DELETE /api/sessions/{id}` (KVKK kalıcı silme).
- [x] **WebSocket Gateway (`app/api/ws.py`):**
  - `/ws/{session_id}?user_id=...&user_name=...` üzerinden `audio_chunk`, `transcript_input`, `interrupt_start`, `interrupt_resume`, `interrupt_cancel`, `undo_request`.
- [x] **Oda Yönetimi, Kilit ve Patch Motoru (`app/core/room_manager.py`, `patch_engine.py`, `orchestrator.py`):**
  - Tek yazar kilidi (Single-Writer Lock), kilit zaman aşımı, kopmada otomatik kilit açma, in-flight AI iptali, `base_version` bayat patch reddi, undo yığını, kırık kenar temizleme (`sanitize_graph_state`).
- [x] **Değiştirilebilir STT Fabrikası (`app/ai_engine/stt/`):**
  - `groq_whisper`, `openai_stt`, `deepgram`, `faster_whisper` ve `mock` sağlayıcıları hazır.
- [x] **Hibrit Kalıcılık (`app/db/repository.py`, `supabase_client.py`, `supabase_schema.sql`):**
  - `STORAGE_MODE=memory|supabase` soyutlaması, arka plan snapshot/transkript kaydı, Graceful Degradation.
  - `WB-XXXX` oda koduyla Crash Recovery düzeltmesi ve yeni Supabase `sb_secret_...` header uyumluluğu eklendi.
- [x] **Birim & Entegrasyon Testleri (`tests/test_backend.py`):** **5/5 backend testi + 37/37 AI şema testi = 42/42 yeşil.**

---

## 2. Kalan İşler (Özge Eylem Listesi)

### Yüksek Öncelik (Çok Cihazlı Canlı Demo İçin Zorunlu)
- [ ] **1. LiveKit Token Endpoint'i (`POST /api/livekit/token`):**
  - `requirements.txt`'ye `livekit-api` ekle.
  - `LIVEKIT_API_KEY` ve `LIVEKIT_API_SECRET` kullanarak `{ room_code, user_id, user_name }` için geçerli LiveKit JWT token dönen endpoint'i yaz.
  - Böylece farklı bilgisayarlardaki kullanıcılar `wss://grup6.solveline.com.tr/livekit` üzerinden birbirlerini gerçek zamanlı sesli duyabilir.
- [ ] **2. Gerçek AI (`RealLLMService`) Entegrasyon Testi:**
  - Nihan & Naima `llm_service.py`'yi doldurduğunda `USE_MOCK_AI=false` yapıp `transcript_input` → Claude Delta → `graph_patch` ve `POST /summary` uçlarını uçtan uca test et.
- [ ] **3. Gerçek STT Testi (Groq Whisper veya Seçilen Sağlayıcı):**
  - `.env`'de `STT_PROVIDER=groq_whisper` + `GROQ_API_KEY` tanımlayıp Tolga'nın `audio_chunk` paketleriyle canlı Türkçe STT doğruluğu ve gecikmesini (`stt_ms`) test et.
- [ ] **4. Canlı Supabase Testi:**
  - Gerçek Supabase projesi açıldığında `STORAGE_MODE=supabase` ile:
    - Oturum oluşturma & snapshot yazımı,
    - Sunucuyu restart edip `WB-XXXX` koduyla oturumu geri yükleme (Crash Recovery),
    - `DELETE /api/sessions/{id}` ile tüm alt tabloların silindiğini doğrulama (KVKK).

### Orta Öncelik (Sponsor & Jüri Bonus Puanı)
- [ ] **5. Solveline SMS API Entegrasyonu (`app/services/sms_service.py` + REST Uçları):**
  - `api.jpeg` içindeki Solveline SMS API'sini (`https://smslogin.nac.com.tr:9588/sms/create`) kullanarak:
    - `POST /api/sessions/{id}/invite-sms`: Oda kodu ve linkini (`https://grup6.solveline.com.tr/?room=WB-XXXX`) girilen numaraya SMS atar.
    - `POST /api/sessions/{id}/summary-sms`: Toplantı sonu özeti/linkini SMS atar.
- [ ] **6. Metrik Endpoint'i / Loglama (Opsiyonel Bonus):**
  - `GET /api/sessions/{id}/metrics` veya loglarda ortalama `stt_ms`, `llm_ms`, ortalama JSON patch byte boyutu (sunumda sayısal başarı ölçütü göstermek için).
- [ ] **7. Hızlı Art Arda Konuşma (Debounce / Kuyruk) Testi:**
  - 2–3 cihaz aynı anda ses/metin gönderdiğinde `orchestrator.py` içindeki paralel task'lerin `base_version` çakışmasından dolayı geçerli cümleleri aşırı düşürmediğini doğrula; gerekirse oda başına sıralı `asyncio.Queue` ekle.
