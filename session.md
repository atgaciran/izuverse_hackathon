# Whiteboard-Live — Yapay Zekâ Modülü (`ai_engine`) Merkezi Hafıza ve Takip Dosyası

**Proje:** Whiteboard-Live (Konuşurken Kendi Kendini Çizen Canlı Diyagram Tuvali)  
**Yarışma:** İZÜVERSE Hackathon 2026 — Yapay Zeka Destekli Yeni Nesil İletişim Çözümleri  
**Kalan Süre:** ~20 Saat (18. saatte Kod Dondurma / Son 2 saat prova ve bugfix)  
**Sorumlular:** **Nihan & Naima** (Tüm görevler ortak / pair-programming ile yürütülür)  
**Ekip Entegrasyon Noktaları:** Özge (Backend + Supabase) · Tolga (Frontend + Takım Kaptanı)

---

## 1. Yapay Zekâ Sorumlusu İçin Temel Mimari Kararlar

1. **Sınır ve Sorumluluk Netliği (STT vs. LLM):**
   - Claude API yalnızca metin/görsel işler; yerel ses-metin (STT) uç noktası yoktur.
   - Rapor Bölüm 7 ve `backend_sistem_mimarisi.md` / `frontend_sistem_mimarisi.md` uyumluluğu gereği **ham sesin yazıya çevrilmesi (STT)** Backend (Özge) veya Frontend Web Speech API (`tr-TR`) katmanında gerçekleşir.
   - **Nihan & Naima (`ai_engine`)**, metin transkriptlerini (`new_utterance`, `speaker_id`, `speaker_name`, `recent_context`) ve mevcut graf JSON'ını (`current_graph`) alıp **niyet ayrımı + sesli komut işleme + kademeli graf delta (`GraphDeltaResult`) + toplantı sonu özet/eylem maddeleri** üreten katmandan %100 sorumludur.
2. **Delta (Kademeli Güncelleme) Mimarisi:**
   - Claude her cümlede tüm grafı yeniden yazmaz; yalnızca atomik işlemler (`add_node`, `update_node`, `delete_node`, `add_edge`, `delete_edge`) döndürür.
   - Bu yaklaşım hem tuval titremesini önler hem de `<5 KB/işlem` veri boyutuyla düşük bant genişliği / yüksek hız avantajı sağlar.
3. **Katı JSON Şema Garantisi (Structured Output / Tool Use):**
   - Serbest metin + regex parse yerine Pydantic v2 modellerinden `model_json_schema()` ile üretilen **JSON Şeması**, Anthropic SDK `tools` + `tool_choice={"type": "tool", "name": "..."}` parametresiyle zorunlu tutulur.
   - LLM çıktısı her çağrıdan sonra Pydantic v2 doğrulamasından ve ek graf tutarlılık katmanından (`validator.py`) geçirilir.
4. **Düşük Gecikme İçin Model Stratejisi:**
   - Canlı diyagram güncellemelerinde (`generate_graph_delta`) hız önceliklidir (`CLAUDE_DELTA_MODEL`, örn. `claude-haiku-4-5`, hedef `< 1.5–2.0 sn`).
   - Toplantı sonu özet ve eylem maddelerinde (`generate_meeting_summary`) kalite önceliklidir (`CLAUDE_SUMMARY_MODEL`, örn. `claude-sonnet-4-5` veya `claude-haiku-4-5`).
   - Model adları koda gömülmez, ortam değişkenlerinden (`.env`) okunur.
5. **Kullanıcı Interrupt (Human-in-the-Loop) Uyumu:**
   - Kullanıcı tuvalde veya JSON editöründe değişiklik yapıp "Devam Et" dediğinde Backend yeni `current_graph` JSON'ını verir.
   - AI istemi, mevcut `current_graph`'ı tek doğru kaynak (Single Source of Truth) kabul eder; kullanıcının elle düzenlediği veya `pinned: true` işaretlediği düğümleri açık bir sesli komut olmadıkça silmez/bozmaz.
6. **Paralel Çalışma İçin Kontrat-Önce (`Mock AI`) Yaklaşımı:**
   - `interface.py` ve `mock_ai.py` ilk 2 saatte teslim edilir. Böylece Özge ve Tolga, gerçek Claude prompt'ları tamamlanmadan `USE_MOCK_AI=true` ile uçtan uca geliştirme yapabilir.
7. **KVKK (6698 Sayılı Kanun) ve Güvenlik Uyumu:**
   - Ham ses verisi AI modülüne hiç gelmez ve diskte/logda tutulmaz.
   - Loglarda yalnızca teknik metrikler (gecikme ms, intent türü, operasyon sayısı, hata kodu) tutulur; kişisel veri içeren transkript içerikleri üretim loglarına yazılmaz.
   - Prompt injection koruması: Kullanıcı konuşması sistem talimatlarından açık ayırıcılarla (`<utterance>...</utterance>`) izole edilir.
8. **Ortak Veri Sözleşmesi Uyumu:**
   - Düğüm tipleri Frontend (`frontend_sistem_mimarisi.md`) ile birebir aynıdır: `start`, `process`, `decision`, `actor`, `note`, `end`.
   - İşlem tipleri Backend (`backend_sistem_mimarisi.md`) ile birebir aynıdır: `add_node`, `update_node`, `delete_node`, `add_edge`, `delete_edge`.
   - Toplantı çıktısı Database (`database_sistem_mimarisi.md`) `meeting_artifacts` tablosuyla birebir aynıdır: `summary_md`, `action_items` (`owner`, `task`, `priority`), `mermaid_code`.

---

## 2. Teknoloji Yığını ve Klasör Yapısı

### 2.1. Teknoloji Yığını ve Temel Kütüphaneler

> **Kısıt:** Yalnızca belirlenen çekirdek yığın kullanılır; gereksiz ek kütüphane eklenmez.

| Bileşen | Kütüphane / Teknoloji | Kullanım Amacı |
| :--- | :--- | :--- |
| **LLM API** | **Claude API** | Canlı niyet/varlık çıkarımı, graf delta üretimi, sesli komut çözümleme ve toplantı özeti. |
| **Python SDK** | **`anthropic`** (`AsyncAnthropic`) | Claude API'ye asenkron çağrılar, `tool_use` zorlaması, timeout ve retry yönetimi. |
| **Şema & Doğrulama** | **`pydantic` (v2)** + **JSON Şeması** | Giriş/çıkış modelleri, `model_json_schema()` ile Claude tool şeması üretimi ve katı tip doğrulaması. |
| **Web / Entegrasyon** | **`fastapi`** (`uvicorn` ile lokal test) | Özge'nin FastAPI backend'ine doğrudan entegrasyon + bağımsız AI test router'ı (`/api/ai/*`) ve Swagger testleri. |
| **Test Çatısı** | **`pytest`** (`pytest-asyncio` / `asyncio`) | Şema, validator, sesli komut, interrupt, mock/canlı API ve gecikme/tutarlılık testleri. |

**Minimal `requirements-ai.txt`:**
```text
anthropic>=0.40.0
pydantic>=2.9.0
fastapi>=0.115.0
uvicorn>=0.32.0
pytest>=8.3.0
```
*(Not: Async pytest testleri için harici eklenti istenmezse standart `asyncio.run(...)` kullanılır; eklenmek istenirse yalnızca `pytest-asyncio` tercih edilebilir. `.env` yüklemesi için standart `os.environ` veya Backend'deki mevcut config yapısı kullanılır.)*

### 2.2. Klasör ve Dosya Dizin Ağacı

Backend (`backend_sistem_mimarisi.md`) yapısıyla birebir uyumlu, bakımı kolay modüler dizin yapısı:

```text
backend/
├── app/
│   └── ai_engine/
│       ├── __init__.py                 # Dışa açılan tek giriş noktası (interface fonksiyonları)
│       ├── config.py                   # API key, model adları, timeout, retry, USE_MOCK_AI ayarları
│       ├── schemas.py                  # Pydantic v2 modelleri & JSON Schema üreticileri
│       ├── interface.py                # Backend (Özge) ile sabit asenkron fonksiyon kontratı
│       ├── client.py                   # AsyncAnthropic sarmalayıcı (tool_use, timeout, ms ölçümü)
│       ├── mock_ai.py                  # İlk entegrasyon için deterministik Mock AI motoru
│       ├── router.py                   # Bağımsız FastAPI test uçları (/api/ai/delta, /summary, /health)
│       ├── prompts/
│       │   ├── __init__.py
│       │   ├── graph_delta.py          # Canlı graf delta + sesli komut + interrupt bağlamı istemleri
│       │   └── meeting_summary.py      # Toplantı özeti + eylem maddeleri + Mermaid istemleri
│       └── services/
│           ├── __init__.py
│           ├── command_parser.py       # ASR gürültü temizliği, boş/kısa cümle ve komut ön-işleme
│           ├── validator.py            # Kırık edge, duplicate ID, geçersiz target_id güvenlik katmanı
│           ├── delta_service.py        # generate_graph_delta ana iş mantığı
│           └── summary_service.py      # generate_meeting_summary ana iş mantığı
└── tests/
    └── ai_engine/
        ├── conftest.py                 # Ortak fixture'lar (örnek graflar, mock Claude yanıtları)
        ├── test_schemas.py             # Pydantic & JSON Schema doğrulama testleri
        ├── test_validator.py           # Graf tutarlılık ve güvenlik katmanı testleri
        ├── test_delta_service.py       # Konuşmadan graf delta + chitchat filtreleme testleri
        ├── test_voice_commands.py      # Sesli düzenleme komutları testleri
        ├── test_interrupt_flow.py      # Interrupt sonrası elle düzenlenen grafı koruma testleri
        ├── test_summary_service.py     # Özet, eylem maddesi ve Mermaid üretimi testleri
        ├── test_router.py              # FastAPI TestClient ile bağımsız uç nokta testleri
        └── test_eval_benchmark.py      # Tutarlılık (%) ve gecikme (ms) benchmark testleri
```

---

## 3. Görev Listesi (Nihan & Naima — Ortak)

> **Çalışma Kuralı:** Tüm iş kalemleri sırayla ve bağımsız test edilebilir biçimde ilerler. Bir iş kaleminin doğrulama kriteri geçmeden bir sonrakine geçilmez.

### Faz 1: Sözleşme ve İskelet (Saat 0–2)

- [x] **Task 1 — Ortak Veri Sözleşmesi, Konfigürasyon ve Pydantic/JSON Şemaları** *(Hedef: 0–1. Saat)*
  - **Proje Geneli Ön Koşul:** Tolga (Frontend), Özge (Backend/DB) ve Nihan & Naima'nın `GraphNode` (`start|process|decision|actor|note|end`), `GraphEdge`, `GraphState`, `PatchOp` (`add_node|update_node|delete_node|add_edge|delete_edge`) ve `meeting_artifacts` (`summary_md`, `action_items`, `mermaid_code`) alan adları üzerinde mutabık kalması; GitHub repo branch'inin açılmış olması.
  - **Oluşturulacak Dosyalar:**
    - `backend/app/ai_engine/config.py`
    - `backend/app/ai_engine/schemas.py`
    - `backend/tests/ai_engine/conftest.py`
    - `backend/tests/ai_engine/test_schemas.py`
  - **Beklenen İşler:**
    - `SpeakerInfo`, `NodePosition`, `GraphNode`, `GraphEdge`, `GraphState`, `PatchOp`, `GraphDeltaResult` (`intent: graph_update | voice_command | chitchat`), `ActionItem`, `MeetingSummaryResult` Pydantic v2 modellerini tanımla.
    - Claude `tools` parametresine doğrudan verilecek `get_graph_delta_tool_schema()` ve `get_meeting_summary_tool_schema()` JSON Schema yardımcılarını yaz.
    - `config.py` içinde `ANTHROPIC_API_KEY`, `CLAUDE_DELTA_MODEL`, `CLAUDE_SUMMARY_MODEL`, `AI_TIMEOUT_SECONDS`, `USE_MOCK_AI` ayarlarını tanımla.
  - **Doğrulama Kriteri:** `pytest backend/tests/ai_engine/test_schemas.py` komutu %100 yeşil geçer; üretilen JSON Schema dict'leri geçerli JSON Schema yapısındadır; hatalı `node.type` veya eksik `source/target` gönderildiğinde Pydantic `ValidationError` fırlatır.

- [ ] **Task 2 — Backend Entegrasyon Kontratı ve Mock AI Motoru** *(Hedef: 1–2. Saat)*
  - **Proje Geneli Ön Koşul:** Task 1'in tamamlanmış olması; Özge'nin (Backend) `backend/app/` kök klasör yapısını ve `orchestrator.py` içinde çağıracağı asenkron fonksiyon imzalarını onaylamış olması.
  - **Oluşturulacak Dosyalar:**
    - `backend/app/ai_engine/interface.py`
    - `backend/app/ai_engine/mock_ai.py`
    - `backend/app/ai_engine/__init__.py`
  - **Beklenen İşler:**
    - `interface.py` içinde sabit imzaları tanımla: `generate_graph_delta(current_graph, new_utterance, speaker_name, recent_context, speaker_id=None)` ve `generate_meeting_summary(final_graph, full_transcript)`.
    - `USE_MOCK_AI=true` iken anahtar kelimelere göre (örn. "sepet", "ödeme", "sil", "merhaba") deterministik `GraphDeltaResult` ve `MeetingSummaryResult` üreten `mock_ai.py`'yi yaz.
    - `interface.py`'yi `USE_MOCK_AI` bayrağına göre otomatik `mock_ai` veya gerçek servise yönlendirecek şekilde bağla.
  - **Doğrulama Kriteri:** `USE_MOCK_AI=true` ile `generate_graph_delta` ve `generate_meeting_summary` çağrıldığında Claude API anahtarı olmadan geçerli `GraphDeltaResult` ve `MeetingSummaryResult` döner; Özge `from app.ai_engine.interface import generate_graph_delta, generate_meeting_summary` satırını hatasız import edebilir.

---

### Faz 2: Claude API İstemcisi ve Güvenlik Katmanı (Saat 2–6)

- [ ] **Task 3 — Asenkron Claude API İstemcisi ve Tool-Use JSON Zorlama** *(Hedef: 2–4. Saat)*
  - **Proje Geneli Ön Koşul:** Task 1'in tamamlanmış olması; ekipte aktif bir `ANTHROPIC_API_KEY` temin edilip lokal `.env` dosyasına eklenmiş olması.
  - **Oluşturulacak Dosyalar:**
    - `backend/app/ai_engine/client.py`
    - `backend/tests/ai_engine/test_client.py`
  - **Beklenen İşler:**
    - `anthropic.AsyncAnthropic` tabanlı `ClaudeClient` sınıfını yaz.
    - `call_structured_tool(system_prompt, user_prompt, tool_name, tool_description, input_schema, model, max_tokens)` metodunu `tool_choice={"type": "tool", "name": tool_name}` ile implement et.
    - Timeout, geçici API hataları (`RateLimitError`, `APIConnectionError`, `APITimeoutError`) için üstel geri çekilmeli (max 1–2 retry) hata yönetimi ve milisaniye (`latency_ms`) ölçümü ekle.
  - **Doğrulama Kriteri:** Mock istemciyle timeout/retry ve tool cevabı ayıklama testleri (`pytest backend/tests/ai_engine/test_client.py`) geçer; gerçek API anahtarıyla yapılan tek bir duman (smoke) testinde Claude'dan şemaya %100 uyan JSON dict döner ve `latency_ms` loglanır.

- [ ] **Task 4 — Graf Patch Güvenlik ve Tutarlılık Doğrulayıcısı (`validator.py`)** *(Hedef: 4–6. Saat)*
  - **Proje Geneli Ön Koşul:** Task 1'in tamamlanmış olması; Özge'nin (Backend) `patch_engine.py` tarafında geçersiz `PatchOp` geldiğinde (ör. olmayan düğüme kenar ekleme) AI katmanından temizlenmiş/güvenli liste beklediğini teyit etmiş olması.
  - **Oluşturulacak Dosyalar:**
    - `backend/app/ai_engine/services/__init__.py`
    - `backend/app/ai_engine/services/validator.py`
    - `backend/tests/ai_engine/test_validator.py`
  - **Beklenen İşler:**
    - AI'dan dönen `operations: List[PatchOp]` listesini mevcut `current_graph` durumuna göre denetleyen `sanitize_patch_operations(current_graph, operations)` fonksiyonunu yaz.
    - Şu kuralları garanti altına al:
      1. `add_node`: Aynı `id` zaten varsa `update_node`'a çevir veya benzersiz ID üret; eksik `type` varsa varsayılan `process` ata.
      2. `update_node` / `delete_node`: `target_id` mevcut grafta yoksa işlemi güvenle düşür (drop).
      3. `add_edge`: `source` veya `target` (mevcut grafta veya aynı patch içindeki `add_node`'larda) yoksa kırık kenarı düşür; aynı `source->target` tekrarını engelle.
      4. `delete_edge`: `target_id` mevcut kenarlarda yoksa işlemi düşür.
      5. `delete_node` yapıldığında o düğüme bağlı yetim kenarlar için otomatik `delete_edge` ekle (veya backend kontratına uygun temizle).
  - **Doğrulama Kriteri:** `pytest backend/tests/ai_engine/test_validator.py` tüm kenar durumları (olmayan `target_id`, kırık kenar, aynı patch'te yeni eklenen düğüme bağlanan kenar, duplicate node ID, yetim kenar temizliği) dahil %100 geçer.

---

### Faz 3: Canlı Diyagram Üretimi, Sesli Komutlar ve Interrupt Uyumu (Saat 6–12)

- [ ] **Task 5 — Konuşmadan Canlı Graf Delta Üretimi (Temel Akış)** *(Hedef: 6–8. Saat)*
  - **Proje Geneli Ön Koşul:** Task 2, Task 3 ve Task 4'ün tamamlanmış olması; Tolga'nın (Frontend) özel kartlarda göstereceği `speaker` (`userId`, `name`, `timestamp`) ve `label` uzunluk sınırlarını (örn. kısa ve net başlıklar) paylaşmış olması.
  - **Oluşturulacak Dosyalar:**
    - `backend/app/ai_engine/prompts/__init__.py`
    - `backend/app/ai_engine/prompts/graph_delta.py`
    - `backend/app/ai_engine/services/delta_service.py`
    - `backend/tests/ai_engine/test_delta_service.py`
  - **Beklenen İşler:**
    - Türkçe konuşma dilinden akış şeması adımlarını, aktörleri, karar düğümlerini (`decision`) ve ilişkileri çıkaran sistem ve kullanıcı istemlerini (`graph_delta.py`) yaz.
    - Prompt'a kesin kurallar ekle: yalnızca delta üret, mevcut düğüm ID'lerini koru, her yeni düğüme konuşmacı bilgisini ekle, kısa okunabilir etiketler üret (`2–5 kelime`), gereksiz düğüm patlaması yapma.
    - `delta_service.py` içinde `generate_graph_delta` fonksiyonunu yaz: istem oluştur → `ClaudeClient` çağır → Pydantic doğrula → `validator.py` ile temizle → `GraphDeltaResult` döndür.
  - **Doğrulama Kriteri:** `pytest backend/tests/ai_engine/test_delta_service.py` geçer; örnek e-ticaret konuşmasındaki ardışık 4 cümlede ("Kullanıcı kayıt olur", "Sepete ürün ekler", "Ödeme yapar", "Ödeme başarısızsa sepete döner") doğru `start`/`process`/`decision` düğümleri ve geri dönüş oku üretilir.

- [ ] **Task 6 — Sesli Düzenleme Komutları, Chitchat Filtresi ve ASR Gürültü Temizliği** *(Hedef: 8–10. Saat)*
  - **Proje Geneli Ön Koşul:** Task 5'in tamamlanmış olması; ekipçe jüri demosunda söylenecek örnek sesli düzenleme cümlelerinin belirlenmiş olması.
  - **Oluşturulacak Dosyalar:**
    - `backend/app/ai_engine/services/command_parser.py`
    - `backend/app/ai_engine/prompts/graph_delta.py` *(güncelleme: few-shot komut ve chitchat örnekleri)*
    - `backend/tests/ai_engine/test_voice_commands.py`
  - **Beklenen İşler:**
    - `command_parser.py` içinde boş metin, dolgu sesleri ("ııı", "şey", "hımm") ve 2 karakterden kısa gürültüleri Claude'a gitmeden önce `intent="chitchat", operations=[]` olarak sıfır maliyetle eleyen ön-filtreyi yaz.
    - Prompt'a Türkçe sesli düzenleme komutları için few-shot örnekler ekle:
      - Silme: *"Sepet adımını silelim"*, *"Son eklediğini kaldır"* → `delete_node` + bağlı `delete_edge`.
      - Yeniden bağlama / yer değiştirme: *"Hayır, ödeme adımını kayıttan sonraya alalım"* → eski `delete_edge` + yeni `add_edge`.
      - Yeniden adlandırma: *"Onay kutusunu Sipariş Onayı yapalım"* → `update_node`.
      - Sohbet / gürültü: *"Sesim geliyor mu?"*, *"Bir saniye su içeyim"* → `intent="chitchat"`, `operations=[]`.
  - **Doğrulama Kriteri:** `pytest backend/tests/ai_engine/test_voice_commands.py` içinde en az 10 farklı Türkçe senaryo (silme, yeniden bağlama, yeniden adlandırma, chitchat, gürültü) %90+ doğrulukla geçer; chitchat cümleleri diyagrama tek bir düğüm bile eklemez.

- [ ] **Task 7 — Kullanıcı Interrupt (Müdahale) Sonrası Yeni Graf Bağlamı Uyumu** *(Hedef: 10–12. Saat)*
  - **Proje Geneli Ön Koşul:** Task 5 ve Task 6'nın tamamlanmış olması; Özge'nin (Backend) `interrupt_resume` sonrasında güncellenmiş `current_graph` JSON'ını AI'a göndereceğini ve Tolga'nın (Frontend) `pinned: true` bayrağını düğümlerde tutacağını onaylamış olması.
  - **Oluşturulacak Dosyalar:**
    - `backend/app/ai_engine/prompts/graph_delta.py` *(güncelleme: elle düzenlenmiş graf ve `pinned` düğüm koruma kuralları)*
    - `backend/app/ai_engine/services/delta_service.py` *(güncelleme: güncel graf özeti / kompakt bağlam serileştirme)*
    - `backend/tests/ai_engine/test_interrupt_flow.py`
  - **Beklenen İşler:**
    - Kullanıcı elle bir düğüm eklediğinde, etiketini değiştirdiğinde veya sildiğinde, `generate_graph_delta`'nın eski konuşma geçmişindeki silinmiş düğümleri "geri hortlatmamasını" (current_graph önceliği) sağla.
    - `pinned: true` olan düğümlerin konum/metadata bütünlüğünü koruyan `update_node` kuralını ekle.
    - Büyük graflarda gecikmeyi düşük tutmak için Claude'a gönderilen `current_graph` payload'ını sadeleştir (gereksiz UI koordinatlarını prompt'tan ayıkla, yalnızca `id`, `type`, `label`, `edges` gönder).
  - **Doğrulama Kriteri:** `pytest backend/tests/ai_engine/test_interrupt_flow.py` geçer; kullanıcı elle `n_payment` adını `"3D Secure Ödeme"` yapıp `n_old` düğümünü sildikten sonra gelen yeni cümle, `n_old`'u yeniden oluşturmaz ve yeni adımı `"3D Secure Ödeme"` düğümüne doğru `id` ile bağlar.

---

### Faz 4: Toplantı Çıktısı ve Bağımsız FastAPI Test Arayüzü (Saat 12–15)

- [ ] **Task 8 — Toplantı Özeti, Eylem Maddeleri ve Mermaid Üretimi** *(Hedef: 12–14. Saat)*
  - **Proje Geneli Ön Koşul:** Task 3'ün tamamlanmış olması; Özge'nin (Backend/DB) `meeting_artifacts` şemasını (`summary_md`, `action_items`, `mermaid_code`) ve Tolga'nın `SummaryExportModal` beklentisini onaylamış olması.
  - **Oluşturulacak Dosyalar:**
    - `backend/app/ai_engine/prompts/meeting_summary.py`
    - `backend/app/ai_engine/services/summary_service.py`
    - `backend/tests/ai_engine/test_summary_service.py`
  - **Beklenen İşler:**
    - Son `final_graph` ve `full_transcript` bilgisinden Markdown formatında kısa toplantı özeti (`summary_md`), konuşmacılara bağlanmış eylem maddeleri (`action_items: [{owner, task, priority}]`) ve geçerli `flowchart TD` Mermaid kodu (`mermaid_code`) üreten `generate_meeting_summary` servisini yaz.
    - `mermaid_code` için deterministik Python fallback/üretici ekle (LLM'in Mermaid sözdizimi hatası yapma riskini sıfırlamak için `final_graph`'tan doğrudan temiz `flowchart TD` üretimi).
  - **Doğrulama Kriteri:** `pytest backend/tests/ai_engine/test_summary_service.py` geçer; çıktı `MeetingSummaryResult` Pydantic şemasına %100 uyar, her eylem maddesinde geçerli `owner`/`task`/`priority` bulunur ve `mermaid_code` geçerli `flowchart TD` bloğu içerir.

- [ ] **Task 9 — Bağımsız FastAPI AI Test Router'ı ve Swagger Doğrulaması** *(Hedef: 14–15. Saat)*
  - **Proje Geneli Ön Koşul:** Task 5, Task 6, Task 7 ve Task 8'in tamamlanmış olması; Özge'nin (Backend) `/api/ai/*` yollarının mevcut REST endpoint'leriyle çakışmadığını doğrulaması.
  - **Oluşturulacak Dosyalar:**
    - `backend/app/ai_engine/router.py`
    - `backend/tests/ai_engine/test_router.py`
  - **Beklenen İşler:**
    - `APIRouter(prefix="/api/ai", tags=["AI Engine"])` oluştur:
      - `POST /api/ai/delta` (manuel cümle + graf JSON ile anlık delta testi)
      - `POST /api/ai/summary` (örnek transkript + graf ile özet testi)
      - `GET /api/ai/health` (API key varlığı, aktif model adları, `USE_MOCK_AI` durumu)
    - Hatalı JSON gövdelerinde temiz `422`, Claude erişim hatalarında kontrollü `503` yanıtı dön.
  - **Doğrulama Kriteri:** `pytest backend/tests/ai_engine/test_router.py` (`fastapi.testclient.TestClient`) %100 geçer; `uvicorn` ile ayağa kaldırıldığında `/docs` (Swagger UI) üzerinden canlı istek atılıp JSON yanıtı alınabilir.

---

### Faz 5: Uçtan Uca Entegrasyon, Benchmark ve Kod Dondurma (Saat 15–20)

- [ ] **Task 10 — Gerçek AI Modülünün Backend Orchestrator ve REST API'ye Bağlanması** *(Hedef: 15–17. Saat)*
  - **Proje Geneli Ön Koşul:** Özge'nin (Backend) `orchestrator.py` (STT/transcript → AI → stale `base_version` kontrolü → broadcast), `room_manager.py` ve `POST /api/sessions/{session_id}/summary` uçlarını `USE_MOCK_AI=true` ile çalışır duruma getirmiş olması; Tolga'nın (Frontend) WebSocket `graph_patch` ve `transcript_input` akışını tamamlamış olması.
  - **Oluşturulacak / Güncellenecek Dosyalar:**
    - `backend/app/ai_engine/interface.py` *(gerçek servis bağlantısı kontrolü)*
    - `backend/.env.example` *(AI ortam değişkenlerinin eksiksiz belgelenmesi)*
  - **Beklenen İşler:**
    - `USE_MOCK_AI=false` yapılarak Özge ve Tolga ile uçtan uca canlı entegrasyon testini yap.
    - Hızlı art arda konuşma (debounce), interrupt sırasında iptal (`asyncio.CancelledError`) ve stale yanıtların güvenle düşürülmesi sırasında `ai_engine`'de bellek sızıntısı veya yakalanmamış istisna oluşmadığını doğrula.
  - **Doğrulama Kriteri:** İki farklı cihaz/sekmeden aynı odaya girilip konuşulduğunda (veya `transcript_input` gönderildiğinde) 2–3 saniye içinde her iki ekranda diyagram canlı büyür; sesli komut çalışır; interrupt → düzenle → devam et akışı sorunsuz işler; oturum sonunda özet ve eylem listesi ekrana gelir.

- [ ] **Task 11 — Tutarlılık ve Gecikme (ms) Benchmark + Demo Senaryo Testleri** *(Hedef: 17–18. Saat)*
  - **Proje Geneli Ön Koşul:** Task 10'un tamamlanmış olması; tüm ekibin jüri sunumunda kullanacağı 2 ana senaryonun (1. E-Ticaret Ödeme Akışı, 2. Afet/Kriz Koordinasyon Akışı) konuşma metinlerini dondurmuş olması.
  - **Oluşturulacak Dosyalar:**
    - `backend/tests/ai_engine/test_eval_benchmark.py`
  - **Beklenen İşler:**
    - Rapor Bölüm 10 Başarı Ölçütleri'ni otomatik ölçen pytest eval/benchmark betiğini yaz:
      1. Ortalama ve p95 konuşmadan delta üretimine gecikme (`ms` / `saniye`)
      2. Doğru oluşturulan düğüm ve bağlantı oranı (`%`)
      3. Hatalı / elle düzeltme gerektiren işlem sayısı
      4. Ortalama JSON patch boyutu (`byte` — düşük bant genişliği / `%90+` tasarruf kanıtı için)
    - Çıkan sayısal metrikleri `session.md` Bölüm 4'e ve sunum slaytlarına aktar.
  - **Doğrulama Kriteri:** `pytest backend/tests/ai_engine/test_eval_benchmark.py -s` hatasız çalışır; ortalama delta gecikmesi `< 2.5 sn`, doğru düğüm/bağlantı oranı `>= %85`, geçersiz şema oranı `%0` olarak raporlanır.

- [ ] **Task 12 — KVKK, Dayanıklılık Son Kontrolü ve Kod Dondurma (Feature Freeze)** *(Hedef: 18–20. Saat)*
  - **Proje Geneli Ön Koşul:** Task 10 ve Task 11'in tamamlanmış olması; Backend ve Frontend tarafında 18. saat kod dondurma kararının alınmış olması.
  - **Oluşturulacak / Güncellenecek Dosyalar:**
    - `backend/app/ai_engine/` *(yalnızca kritik hata düzeltmeleri, yeni özellik eklenmez)*
    - `session.md` *(nihai test sonuçları ve metriklerin işlenmesi)*
  - **Beklenen İşler:**
    - Claude API anlık hata verdiğinde sistemin çökmediğini (`intent="chitchat", operations=[]` veya kontrollü hata nesnesi döndüğünü) doğrula.
    - Loglarda ham konuşma / kişisel veri sızıntısı olmadığını (KVKK 6698 uyumu) kontrol et.
    - Tüm `pytest backend/tests/ai_engine/` test paketini baştan sona çalıştır ve sonuçları kaydet.
    - Sahne demosu provasına (2 cihaz + yedek kayıt) destek ver.
  - **Doğrulama Kriteri:** `pytest backend/tests/ai_engine/` sıfır hata ile geçer; sahne demosu kesintisiz tamamlanır; 18. saatten sonra yeni özellik eklenmemiştir.

---

## 4. Tamamlanan İşler, Değişen Dosyalar ve Test Sonuçları

> *Her task tamamlandığında bu tablo ve kayıt alanı Nihan & Naima tarafından güncellenir.*

### 4.1. Tamamlanan İşler Özeti

| Task No | Başlık | Tamamlanma Saati | Durum | Notlar |
| :--- | :--- | :---: | :---: | :--- |
| **Task 1** | Ortak Veri Sözleşmesi, Konfigürasyon ve Pydantic/JSON Şemaları | 2026-11-28 16:10 | Tamamlandı | 37/37 pytest testi %100 geçti (`pydantic==2.14.4`, `pytest==9.2.0`). |

### 4.2. Oluşturulan / Değişen Dosyalar

- `backend/app/__init__.py` (paket başlatıcı)
- `backend/app/ai_engine/__init__.py` (paket başlatıcı — Task 2 fonksiyonları henüz eklenmedi)
- `backend/app/ai_engine/config.py` (`AIConfig`, `get_ai_config()`, env parse & KVKK güvenli `repr=False`)
- `backend/app/ai_engine/schemas.py` (Frontend/Backend/DB uyumlu Pydantic v2 modelleri + Claude tool JSON Schema yardımcıları)
- `backend/tests/ai_engine/conftest.py` (E-ticaret ödeme akışı fixture'ları)
- `backend/tests/ai_engine/test_schemas.py` (37 normal/sınır/hata durumu birim testi)

### 4.3. Pytest & Benchmark Test Sonuçları

```text
Komut: python -m pytest backend/tests/ai_engine/test_schemas.py -v
Sonuç: 37 passed in 0.19s (Python 3.15.2, pytest 9.2.0, pydantic 2.14.4)
```

**Ölçülen Demo Metrikleri (Rapor Bölüm 10):**
- Ortalama Delta Gecikmesi (ms): `—`
- p95 Delta Gecikmesi (ms): `—`
- Doğru Düğüm/Bağlantı Oranı (%): `—`
- Ortalama JSON Patch Boyutu (KB): `—`
- Geçersiz JSON / Şema Hatası Sayısı: `0` *(Task 1 şema doğrulama testleri)*

---

## 5. Aktif Durum ve Sıradaki Adım

- **Aktif Faz:** Faz 1 — Sözleşme ve İskelet
- **Aktif Durum:** **Task 1** tamamlandı ve 37/37 `pytest` testiyle doğrulandı. Task 2 için kullanıcı onayı bekleniyor.
- **Sıradaki Adım:**
  1. **Task 2 — Backend Entegrasyon Kontratı ve Mock AI Motoru:** `backend/app/ai_engine/interface.py`, `backend/app/ai_engine/mock_ai.py` ve `backend/app/ai_engine/__init__.py` dosyalarını oluşturup `USE_MOCK_AI=true` akışını test etmek.
  2. Task 2 tamamlandığında Özge (Backend) ve Tolga (Frontend) paralel entegrasyona hemen başlayabilir.
