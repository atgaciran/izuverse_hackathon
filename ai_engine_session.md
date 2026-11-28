# AI Engine Session Takip Dosyası — Whiteboard-Live

**Sorumlular:** Nihan & Naima (Yapay Zekâ Ekibi)  
**Çalışma Klasörü:** `izuverse_hackathon/backend/app/ai_engine/` ve `izuverse_hackathon/backend/tests/ai_engine/`  
**Referanslar:** `analiz.md`, `backend_sistem_mimarisi.md`, `entegrasyon_analizi.md`

---

## 1. Tamamlanan İşler

- [x] **Ortak Veri Sözleşmesi ve Pydantic v2 Şemaları (`schemas.py`):** `SpeakerInfo`, `NodePosition`, `GraphNode`, `GraphEdge`, `GraphState`, `PatchOp`, `GraphDeltaResult`, `ActionItem`, `MeetingSummaryResult` ve Claude `tool_use` JSON Schema yardımcıları (`get_graph_delta_tool_schema`, `get_meeting_summary_tool_schema`) hazır.
- [x] **AI Konfigürasyonu (`config.py`):** `AIConfig`, `get_ai_config()`, KVKK güvenli `repr=False` API anahtarı saklama ve güncel **Claude 5.5** model varsayılanları (`claude-haiku-5-5`, `claude-sonnet-5-5`) ayarlandı.
- [x] **Şema Birim Testleri (`tests/ai_engine/test_schemas.py` & `conftest.py`):** **37/37 pytest testi %100 geçti.**
- [x] **Backend Entegrasyon Hazırlığı (Tamamlandı):** `backend/app/ai_engine/interface.py` (`BaseLLMService`), `mock_ai.py` (`MockLLMService`) ve `stt/` (Groq Whisper, OpenAI, Deepgram, Faster-Whisper) aynı klasörde birleştirildi; `patch_engine.py` hem Pydantic model hem `dict` kabul edecek şekilde uyumlu hale getirildi.
- [x] **Asenkron Claude API İstemcisi (`client.py`) ve Testleri (`tests/ai_engine/test_client.py`):** `anthropic.AsyncAnthropic` tabanlı `ClaudeClient`, `tool_choice={"type": "tool", "name": ...}` ile katı JSON çıktısı (`claude-haiku-5-5` delta, `claude-sonnet-5-5` özet), `AI_TIMEOUT_SECONDS` + `asyncio.wait_for` timeout koruması, geçici hatalarda (429/5xx/timeout/connection) sınırlı 1–2 retry, kalıcı hatalarda (400/401/403) hızlı başarısızlık, `latency_ms` ölçümü, özel exception hiyerarşisi ve KVKK güvenli loglama eklendi. **Doğrulama:** `test_client.py` (**29 passed, 1 skipped** — gerçek API smoke testi `ANTHROPIC_API_KEY` yoksa atlanır) ve toplam `tests/ai_engine/` paketi (**66 passed, 1 skipped**, %100 başarı).
- [x] **Graf Patch Güvenlik ve Tutarlılık Katmanı (`services/validator.py`) ve Testleri (`tests/ai_engine/test_validator.py`):** `validate_patch_operations`, `validate_graph_delta` ve `GraphPatchValidator` ile sıralı durum simülasyonu, olmayan `target_id` düşürme, kırık uçlu/self-loop/mükerrer kenar engelleme, çakışan `node.id`/`edge.id` için deterministik yeniden adlandırma ve batch içi referans tutarlılığı, `delete_node` öncesi otomatik yetim kenar (`delete_edge`) temizliği, yan etkisiz (immutable) çalışma ve KVKK güvenli metrik loglaması eklendi. **Doğrulama:** `test_validator.py` (**36/36 passed**) ve toplam `tests/ai_engine/` paketi (**102 passed, 1 skipped**, %100 başarı).

---

## 2. Kalan İşler (Nihan & Naima Eylem Listesi)

### Yüksek Öncelik (Canlı Demo İçin Zorunlu)
- [x] **1. Asenkron Claude API İstemcisi (`client.py`):**
  - `anthropic.AsyncAnthropic` ile `ClaudeClient` yaz.
  - `tool_choice={"type": "tool", "name": ...}` ile katı JSON çıktısı zorla (`claude-haiku-5-5` delta, `claude-sonnet-5-5` özet).
  - Timeout (`AI_TIMEOUT_SECONDS`), 1–2 retry ve milisaniye (`latency_ms`) ölçümü ekle.
  - *Doğrulama:* `tests/ai_engine/test_client.py` (**29 passed, 1 skipped**) + gerçek `ANTHROPIC_API_KEY` ile opsiyonel 1 smoke test.
- [x] **2. Graf Patch Güvenlik ve Tutarlılık Katmanı (`services/validator.py`):**
  - AI'dan dönen `PatchOp[]` listesini `current_graph`'a göre temizle: olmayan `target_id` düşür, kırık `source/target` kenarları engelle, duplicate ID düzelt, `delete_node` sonrası yetim kenarları temizle.
  - *Doğrulama:* `tests/ai_engine/test_validator.py` (**36/36 passed**; tüm `tests/ai_engine/` paketi **102 passed, 1 skipped**).
- [ ] **3. Canlı Graf Delta Üretimi + Sesli Komutlar + Chitchat Filtresi:**
  - `prompts/graph_delta.py`: Türkçe konuşmadan `start|process|decision|actor|note|end` düğümleri ve okları üreten sistem istemi; kısa etiketler (`2–5 kelime`).
  - Sesli komut few-shot örnekleri: *"Sepet adımını sil"*, *"Ödeme adımını kayıttan sonraya al"*, *"Onay kutusunu Sipariş Onayı yap"*.
  - `services/command_parser.py`: Boş metin, *"ııı / şey / sesim geliyor mu"* gibi gürültü ve sohbetleri Claude'a gitmeden `intent="chitchat", operations=[]` olarak ele.
  - `services/delta_service.py`: `command_parser` → `ClaudeClient` → Pydantic doğrulama → `validator` akışı.
- [ ] **4. Kullanıcı Interrupt (Elle Düzenleme) Uyumu:**
  - Prompt'ta `current_graph`'ı tek doğru kaynak kabul et; kullanıcının draw.io tuvalinde elle eklediği/değiştirdiği/`pinned: true` düğümleri açık komut olmadan bozma, sildiği düğümleri geri getirme.
  - Prompt boyutunu küçük tutmak için gereksiz UI koordinatlarını (`position`) Claude'a gönderme.
- [ ] **5. Toplantı Özeti, Eylem Maddeleri ve Mermaid Üretimi:**
  - `prompts/meeting_summary.py` & `services/summary_service.py`: `summary_md`, `action_items` (`owner`, `task`, `priority`) ve deterministik `flowchart TD` Mermaid üretimi.
- [ ] **6. `RealLLMService` Bağlantısı (`backend/app/ai_engine/llm_service.py`):**
  - `RealLLMService.generate_graph_delta` ve `RealLLMService.generate_meeting_summary` metotlarının içine kendi `delta_service` ve `summary_service` fonksiyonlarını bağla.
  - Böylece Özge'nin `orchestrator.py` ve `POST /api/sessions/{id}/summary` uçları `USE_MOCK_AI=false` yapıldığı anda gerçek Claude ile çalışır!

### Orta Öncelik (Jüri Puanı ve Güvenilirlik)
- [ ] **7. Bağımsız AI Test Router'ı (`router.py`):** `/api/ai/delta`, `/api/ai/summary`, `/api/ai/health` Swagger test uçları (opsiyonel ama hata ayıklamayı çok hızlandırır).
- [ ] **8. Benchmark & Demo Metrikleri (`tests/ai_engine/test_eval_benchmark.py`):**
  - Sunumda göstermek için ölç: ortalama delta gecikmesi (`< 2.5 sn`), doğru düğüm/bağlantı oranı (`>= %85`), ortalama JSON patch boyutu (`< 5 KB` — düşük bant genişliği kanıtı).
  - İki demo senaryosunu test et: (1) **E-Ticaret Ödeme Akışı**, (2) **Afet/Kriz Koordinasyon Akışı**.
- [ ] **9. KVKK Son Kontrolü:** Loglarda ham kullanıcı konuşması / kişisel veri yazılmadığını, yalnızca teknik metriklerin (ms, intent, op sayısı) loglandığını doğrula.

---

## 3. Kritik Kurallar (Çakışma Önleme)
1. **Model Adları:** `claude-sonnet-4-5` 30 Kasım 2026'da kapanıyor; mutlaka `claude-haiku-5-5` ve `claude-sonnet-5-5` kullanın.
2. **Tek JSON Sözleşmesi:** `PatchOp` alan adlarını değiştirmeyin (`add_node`, `update_node`, `delete_node`, `add_edge`, `delete_edge`).
3. **Hata Dayanıklılığı:** Claude API timeout veya geçici hata verirse uygulama çökmemeli; kontrollü şekilde `GraphDeltaResult(intent="chitchat", operations=[])` dönülmelidir.
