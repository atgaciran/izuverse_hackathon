# AI Engine Session Takip Dosyası — Whiteboard-Live

**Sorumlular:** Nihan & Naima (Yapay Zekâ Ekibi)  
**Çalışma Klasörü:** `izuverse_hackathon/backend/app/ai_engine/` ve `izuverse_hackathon/backend/tests/ai_engine/`  
**Referanslar:** `analiz.md`, `backend_sistem_mimarisi.md`, `entegrasyon_analizi.md`  
**Son Güncelleme:** 2026-12-01 00:25

---

## 1. Tamamlanan İşler

- [x] **Ortak Veri Sözleşmesi ve Pydantic v2 Şemaları (`schemas.py`):** `SpeakerInfo`, `NodePosition`, `GraphNode`, `GraphEdge`, `GraphState`, `PatchOp`, `GraphDeltaResult`, `ActionItem`, `MeetingSummaryResult` ve Claude `tool_use` JSON Schema yardımcıları hazır.
- [x] **AI Konfigürasyonu (`config.py`):** `AIConfig`, `get_ai_config()`, KVKK güvenli `repr=False` ve güncel **Claude 5.5** (`claude-haiku-5-5`, `claude-sonnet-5-5`) varsayılanları ayarlandı. *(Canlı `claude-haiku-5-5` API anahtarı `896 ms` yanıtla doğrulandı!)*
- [x] **Asenkron Claude API İstemcisi (`client.py`):** `AsyncAnthropic`, `tool_choice` JSON zorlama, timeout, 1–2 retry, `latency_ms` ölçümü, KVKK-güvenli loglama (**29 passed, 1 skipped**).
- [x] **Graf Patch Güvenlik ve Tutarlılık Doğrulayıcısı (`services/validator.py`):** Sıralı simülasyon, olmayan `target_id` düşürme, kırık/self-loop/mükerrer kenar engelleme, çakışan ID yeniden adlandırma, `delete_node` yetim kenar temizliği (**36/36 passed**).
- [x] **Gürültü & Chitchat Ön-Filtresi (`services/command_parser.py`):** Deterministik `CommandParser` / `parse_utterance` ön-filtresi, boş/kısa/noktalama-only/sayısal gürültü ve Türkçe dolgu/chitchat ifadelerinde erken `GraphDeltaResult(intent="chitchat", operations=[])` kısa devresi, `delta_service.py` uyumlu `CommandParseResult`, girdi doğrulama (`CommandParseError`) ve KVKK-güvenli metrik loglaması (**51/51 passed**).
- [x] **Simultane Özetleme, Kategori Sınıflandırma & Sesli Komut İstemi (`prompts/graph_delta.py`):** Net Türkçe sistem istemi (`GRAPH_DELTA_SYSTEM_INSTRUCTIONS`, `build_graph_delta_system_prompt`), `GraphDeltaResult` şemasıyla doğrulanmış 6 few-shot örneği (`GRAPH_DELTA_FEW_SHOT_EXAMPLES`), `position` ve görsel metadata (`speaker.color`/`timestamp`/`userId`, `animated`) temizleyip `pinned: true` ve tüm düğüm/kenarları koruyan `serialize_graph_for_prompt`, `recent_context` sınırlamalı `build_graph_delta_user_prompt` / `build_graph_delta_prompts`, girdi doğrulama (`PromptBuildError`) ve KVKK-güvenli loglama (**23/23 passed**).
- [x] **Delta Servisi (`services/delta_service.py`):** `command_parser` → `graph_delta` prompt → `ClaudeClient` (`claude-haiku-5-5`) → Pydantic doğrulama → `GraphPatchValidator` tam orkestrasyonu; `generate_graph_delta` + telemetrili `generate_graph_delta_detailed` (`DeltaExecutionResult`), gürültü/chitchat erken kısa devresi, geçici/API/timeout/doğrulama hatalarında çökmeden `intent="chitchat", operations=[], reasoning="fallback:<reason>"` dönüşü, `DeltaServiceInputError` girdi doğrulaması ve KVKK-güvenli loglama (**23/23 passed**).
- [x] **Toplantı Özeti, Eylem Maddeleri & Deterministik Mermaid (`prompts/meeting_summary.py`, `services/summary_service.py`):** Türkçe özet/eylem maddesi istemi (`position` ve görsel metadata hariç, `TranscriptEntry` ve fixture transkript uyumlu), tek-geçişli özel karakter kaçışlamalı deterministik `flowchart TD` Mermaid üreticisi (`start`/`end` `(["..."])`, `process` `["..."]`, `decision` `{"..."}`, `actor` `[["..."]]`, `note` `("...")`), `SummaryService` (`claude-sonnet-5-5`, boş oturum kısa devresi, Claude hatalarında graf-tabanlı deterministik fallback, `SummaryServiceInputError`) ve KVKK-güvenli loglama (**18/18 passed**).
- [x] **`RealLLMService` Bağlantısı & Mock LLM'in Kapatılması (`llm_service.py`, `config.py`, `.env*.example`, `main.py`):** `BaseLLMService` sabit arayüzü (`interface.py`) bozulmadan `DeltaService` ve `SummaryService` bağlandı; `Settings` → `AIConfig` eşleştirme (`settings_to_ai_config`), `exclude_none=True` şema dönüşümü (`patch_engine.py` ile `position` korunumu), lazy istemci & KVKK-güvenli loglama, `main.py` lifespan `close()` temizliği ve `USE_MOCK_AI=false` geçişi tamamlandı (**11/11 passed**).
- [x] **Toplam AI Birim Testleri:** **228 passed, 1 skipped** (`test_schemas.py` 37 + `test_client.py` 29 + `test_validator.py` 36 + `test_command_parser.py` 51 + `test_graph_delta_prompt.py` 23 + `test_delta_service.py` 23 + `test_summary_service.py` 18 + `test_llm_service.py` 11).

---

## 2. Bilinen Sorunlar ve Canlı Test Gözlemleri (ACİL)

1. **Tüm Düğümler Ham Cümle + `process` Olarak Çıkıyor:**
   - Canlı sistemde Groq Whisper Türkçe sesi başarıyla yazıya çeviriyor; ancak `RealLLMService` henüz bağlı olmadığı (`USE_MOCK_AI=true`) için her konuşma cümlesi özetlenmeden birebir `process` kutusu olarak ekleniyor.
2. **Akıllı Özetleme & Kategori Ayrıştırması Gerekli (Simultane Tercüman Davranışı):**
   - Kullanıcılar konuşurken uzun/dağınık cümleler kuruyor. Yapay zekâ söylenen metni **birebir kopyalamamalı**, tıpkı simultane tercüman gibi konuşmanın özünü çıkarıp **2–5 kelimelik net şema etiketine** dönüştürmeli ve doğru düğüm tipine ayırmalı:
     - `start` → Akışı başlatan tetikleyici / giriş olayı (*"Kullanıcı siteye girer"*)
     - `process` → İşlem / eylem adımı (*"Ödeme İşlenir"*, *"Veritabanına Kaydet"*)
     - `decision` → Koşul / dallanma / soru (*"Ödeme Başarılı mı?"*, *"Stok Var mı?"*) + kenarlarda `"Evet"` / `"Hayır"` etiketleri!
     - `actor` → Kişi / rol / dış sistem (*"Müşteri"*, *"Kargo API"*, *"Afet Ekibi"*)
     - `note` → Kural, kısıt, hatırlatma veya yan bilgi (*"KVKK gereği ses saklanmaz"*)
     - `end` → Akışı sonlandıran sonuç (*"Sipariş Tamamlandı"*, *"İşlem İptal"*)
3. **Yarım Cümle / Gürültü Koruması:**
   - Groq Whisper 4.5 sn pencerelerde bazen kısa dolgu/sohbet (*"alo"*, *"sesim geliyor mu"*, *"bir saniye"*) veya yarım cümle gönderebilir. Bunlar şemaya çöp düğüm eklememeli (`intent="chitchat", operations=[]`).

---

## 3. Kalan İşler (Nihan & Naima Eylem Listesi — Öncelik Sırasıyla)

### Acil / Yüksek Öncelik (Canlıya Geçiş İçin Kritik)
- [x] **1. Gürültü & Chitchat Ön-Filtresi (`services/command_parser.py`):**
  - Boş metin, 2 karakterden kısa gürültü ve dolgu ifadelerini (*"ııı"*, *"şey"*, *"sesim geliyor mu"*, *"tamam"*) Claude'a gitmeden `intent="chitchat", operations=[]` olarak ele.
- [x] **2. Simultane Özetleme, Kategori Sınıflandırma & Sesli Komut İstemi (`prompts/graph_delta.py`):**
  - Claude'a net Türkçe sistem istemi ve few-shot örnekleri yaz:
    - Uzun konuşma cümlesini **özetleyip** 2–5 kelimelik başlığa indir, uzun detayı varsa `description` alanına yaz.
    - Her kavramı doğru kategoriye (`start | process | decision | actor | note | end`) ayır; `decision` düğümlerinden çıkan oklara mutlaka anlamlı etiket (`"Evet"`, `"Hayır"`, `"Başarısızsa"`) koy.
    - Sesli düzenleme komutlarını tanı: *"Sepet adımını sil"*, *"Ödeme adımını kayıttan sonraya al"*, *"Onay kutusunu Sipariş Onayı yap"*.
    - Yarım/anlamsız konuşma gelirse zorla kutu ekleme, `intent="chitchat", operations=[]` dön.
    - **Interrupt Uyumu:** `current_graph` tek doğru kaynaktır; kullanıcının elle düzenlediği / `pinned: true` düğümleri açık komut olmadan bozma, sildiği düğümleri geri hortlatma (prompt'a gereksiz `position` koordinatlarını gönderme).
- [x] **3. Delta Servisi (`services/delta_service.py`):**
  - Akış: `command_parser` → `graph_delta` prompt → `ClaudeClient` (`claude-haiku-5-5`) → Pydantic doğrulama → `validator.py` temizliği → `GraphDeltaResult`.
  - Geçici API hatasında uygulamayı çökertmeden güvenli boş delta dön.
- [x] **4. Toplantı Özeti, Eylem Maddeleri & Mermaid (`prompts/meeting_summary.py`, `services/summary_service.py`):**
  - Son graf + tam transkriptten `summary_md`, `action_items` (`owner`, `task`, `priority`) ve deterministik `flowchart TD` Mermaid kodu üret (`claude-sonnet-5-5`).
- [x] **5. `RealLLMService` Bağlantısı & Mock LLM'in Kapatılması (`USE_MOCK_AI=false`):**
  - `backend/app/ai_engine/llm_service.py` içindeki `RealLLMService.generate_graph_delta` ve `generate_meeting_summary` metotlarına kendi servislerini bağla.
  - Entegrasyon doğrulandıktan sonra `.env`, `.env.example`, `.env.deploy.example` ve sunucudaki `/opt/whiteboard-live/.env` içinde **`USE_MOCK_AI=false`** yapılarak `MockLLMService` kapatılacak ve canlı sistem gerçek **Claude 5.5** (`claude-haiku-5-5` / `claude-sonnet-5-5`) ile çalışacak!

### Orta Öncelik (Jüri Sunumu & Metrikler)
- [ ] **6. Testler, 2 Demo Senaryosu Doğrulaması & Benchmark:**
  - `test_delta_service.py`, `test_voice_commands.py`, `test_interrupt_flow.py`, `test_summary_service.py`, `test_eval_benchmark.py` testlerini tamamla.
  - Gerçek Claude 5.5 ile 2 sahne demo senaryosunu uçtan uca doğrula: (1) **E-Ticaret Ödeme Akışı**, (2) **Afet/Kriz Koordinasyon Akışı**.
  - Sunum ve kök `README.md` için sayısal metrikleri çıkar: ortalama delta gecikmesi (`< 2.5 sn`), doğru kategori/düğüm oranı (`>= %85`), ortalama JSON patch boyutu (`< 5 KB` — `%90+` veri trafiği tasarrufu kanıtı).
- [ ] **7. Bağımsız AI Test Router'ı (`router.py`) *(Opsiyonel)*:** `/api/ai/delta`, `/api/ai/summary`, `/api/ai/health` Swagger test uçları.

---

## 4. Gelecek Geliştirmeler / Yol Haritası

- **Kısa Vade (Dayanıklılık & Şablonlar):** Otomatik çoklu LLM geçişi (fallback) ve hazır sektör şablonlarına uygun diyagram üretimi.
- **Orta Vade (Yeni Çıktılar & Çoklu Dil):** Zihin haritası, ER ve UML diyagram türleri desteği; çok dilli simultane çeviri ve yönetici özet raporu üretimi.
- **Uzun Vade (Kurumsal & Yerel AI):** İnternetsiz yerel (On-Premise) LLM desteği ve kurumsal toplantı bilgi grafı (Knowledge Graph) altyapısı.
