# Backend Session Takip Dosyası — Whiteboard-Live

**Sorumlular:** Özge (Backend Lideri) + Tolga (Destek)  
**Çalışma Klasörü:** `izuverse_hackathon/backend/`  
**Referanslar:** `backend_sistem_mimarisi.md`, `database_sistem_mimarisi.md`, `entegrasyon_analizi.md`  
**Güvenli Geri Dönüş Etiketi:** `backend-basic-backup` (`c3d1750` — ilk temel `main` hali)  
**Kural:** `backend/app/ai_engine/` LLM dosyalarına backend oturumlarında dokunulmaz (AI Ekibi: Naima & Nihan).  
**Son Güncelleme:** 2026-11-28 22:45

---

## 1. Tamamlanan İşler

- [x] **FastAPI Çekirdek & Canlı Sunucu Deploy (`https://grup6.solveline.com.tr`):**
  - Docker Compose (`frontend + backend + livekit + caddy` otomatik HTTPS) canlıda ayakta.
  - `GET /api/health` canlıda doğrulandı (`storage_mode: supabase`, `stt_provider: groq_whisper` desteği).
- [x] **REST API (`app/api/rest.py`):**
  - `/api/health`, `POST /api/sessions`, `GET /api/sessions/{id}`, `POST /api/sessions/{id}/summary`, `DELETE /api/sessions/{id}`, `POST /api/livekit/token` (hem `camelCase` hem `snake_case`).
- [x] **WebSocket Gateway, Sıralı Kuyruk ve Interrupt Kilidi (`ws.py`, `room_manager.py`, `orchestrator.py`, `patch_engine.py`):**
  - `ping`/`pong` heartbeat, `MAX_AUDIO_CHUNK_BYTES` (10 MB) limiti, tek yazar Interrupt kilidi, kilit zaman aşımı, in-flight AI iptali, `base_version` bayat patch reddi, oda bazlı sıralı `utterance_queue`.
- [x] **Canlı Doğrulanan Dış Servisler:**
  - **Supabase (`sb_secret_...`):** Canlı test %100 geçti (`create_session` + `save_snapshot` + `save_transcript` + UUID/WB-code restore + KVKK `DELETE`).
  - **Groq Whisper (`whisper-large-v3-turbo`):** Canlı API testi geçti (`427 ms`); `factory.py` `USE_MOCK_AI=true` iken de `GROQ_API_KEY` varsa gerçek Groq STT kullanacak şekilde güncellendi.
  - **Claude API (`claude-haiku-5-5`):** Canlı API testi geçti (`896 ms`).
- [x] **Otomatik Testler:** `tests/test_backend.py` (8/8) + `tests/ai_engine/` (102/102) yeşil.

---

## 2. Bilinen Sorunlar ve Mevcut Davranışlar

1. **Özel Oda Kodu Belirlenemiyor:** `POST /api/sessions` yalnızca rastgele `WB-XXXX` üretiyor; kullanıcı kendi özel oda kodunu belirlemek istediğinde parametre kabul etmiyor.
2. **Oda Koduyla Silme Eksik (`DELETE /api/sessions/{id}`):** `delete_room` ve `SupabaseRepository.delete_session` şu an yalnızca `session_id` (UUID) üzerinden siliyor; `WB-4821` gibi oda kodu verildiğinde DB'den silmiyor.
3. **Her 4.5 sn'lik Parça Ayrı Ayrı LLM'e Gidiyor (Simultane Tercüman Tamponu Eksik):**
   - Şu an `orchestrator.py` her gelen ses parçasını tek başına doğrudan LLM'e gönderiyor. Yarım kalmış cümleler parçalı düğüm oluşturabilir.
   - **Gereken:** Transkripti **anında** `transcript_added` olarak yayınlayıp, LLM çağrısı için oda bazlı **~2–4 saniyelik kısa bir metin biriktirme penceresi (debounce / rolling buffer)** ekleyerek tam anlam bloğu oluşunca Claude'a göndermek (simultane tercüman mantığı).
4. **LLM Hâlâ Mock Modda (`USE_MOCK_AI=true`):** Nihan & Naima'nın `delta_service` ve `llm_service` bağlantısı tamamlanmadığı için canlı sunucu hâlâ her cümleyi ham metin + `process` olarak ekliyor.
5. **Versiyon Sayacı (`v1, v2, v3`):** Her değişiklikte `version += 1` olması **bilerek tasarlanmış Optimistic Locking mekanizmasıdır** (bayat AI patch reddi + Undo + Supabase snapshot benzersizliği için zorunlu).

---

## 3. Kalan İşler (Özge Eylem Listesi — Öncelik Sırasıyla)

### Yüksek Öncelik
- [ ] **1. İsteğe Bağlı Özel Oda Kodu (`POST /api/sessions`):**
  - `CreateSessionRequest` içine `room_code: Optional[str] = None` ekle.
  - Kullanıcı kod verdiyse temizle (`strip().upper()`, geçerli karakter kontrolü), RAM + Supabase'de zaten varsa `409 Conflict` dön; boş bıraktıysa mevcut rastgele `WB-XXXX` üreticisini kullan.
- [ ] **2. `DELETE /api/sessions/{id_or_code}` Oda Kodu Desteği:**
  - `delete_room` ve `SupabaseRepository.delete_session` metodlarının hem UUID hem `room_code` ile silme yapmasını sağla (böylece kullanıcı/admin `DELETE /api/sessions/WB-4821` ile tek istekte DB + RAM temizleyebilsin).
- [ ] **3. Simultane Tercüman Tamponu (`orchestrator.py`):**
  - STT metni geldiği anda `transcript_added` yayınla (sıfır algılanan gecikme).
  - LLM çağrısını ~2.5–3.5 saniyelik debounce/tampon penceresiyle birleştir (birden fazla kısa STT parçasını tek anlamlı konuşma bloğu olarak `generate_graph_delta`'ya ver; Interrupt gelirse tamponu temizle).
- [ ] **4. Gerçek AI (`RealLLMService`) Geçişi ve `USE_MOCK_AI=false`:**
  - Nihan & Naima `llm_service.py`'yi tamamladığında `backend/app/config.py` varsayılanını ve `.env` / sunucu `/opt/whiteboard-live/.env` dosyasını **`USE_MOCK_AI=false`** olarak güncelle (`MockLLMService` kapatılacak).
  - Canlı Groq STT → Simultane Tampon → Claude Delta (`start|process|decision|actor|note|end`) → React Flow akışını uçtan uca doğrula.

### Orta Öncelik (Sponsor & Jüri Bonus Puanı)
- [ ] **5. Solveline SMS API Entegrasyonu (`app/services/sms_service.py` + REST Uçları):**
  - `POST /api/sessions/{id}/invite-sms` (oda kodu + linki SMS gönder).
  - `POST /api/sessions/{id}/summary-sms` (toplantı özeti/linkini SMS gönder).
- [ ] **6. Canlı Performans Metrikleri Endpoint'i (`GET /api/sessions/{id}/metrics`):**
  - Ortalama `stt_ms`, `llm_ms` ve ortalama JSON patch boyutunu (byte) döndür (jüri sunumu kanıtı).

### Final, Deploy & Sahne Provası (Son 4–5 Saat)
- [ ] **7. Sunucu Final Deploy & `README.md` API/Mimari Bölümü:**
  - `USE_MOCK_AI=false` geçişi sonrası sunucuda `docker compose up -d --build` + `https://grup6.solveline.com.tr/api/health` (`stt_provider: groq_whisper`, `use_mock_ai: false`, `storage_mode: supabase`) doğrulamasını yap.
  - Kök `izuverse_hackathon/README.md` içine REST/WebSocket uçları, kurulum ve test sonuçları bölümünü ekle.
- [ ] **8. Kod Dondurma (Feature Freeze) & Sahne Provası Desteği:**
  - Sunumdan en az 4 saat önce yeni özellik eklemeyi durdur, yalnızca kritik hata düzeltmesi yap.
  - 2 sahne demo senaryosunun provasında 2. cihaz olarak katıl ve sunucu loglarını (`docker compose logs -f backend`) izle.
