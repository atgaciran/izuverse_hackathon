# Whiteboard-Live Sistem Mimarisi

Bu doküman **Whiteboard-Live** platformunun bileşen yapısını, gerçek zamanlı veri akışını, durum makinesini, kalıcılık modelini ve üretim dağıtım mimarisini özetler.

---

## 1. Yüksek Seviye Bileşen Mimarisi

```text
+-----------------------------------+          +------------------------------------+
|        Frontend (Browser)         |          |          Backend (FastAPI)         |
|  React 19 + React Flow + Dagre    |<--WS---->|  RoomManager + Orchestrator        |
|  Zustand + Web Speech API (tr-TR) |<--REST-->|  REST API + Auth (SHA-256 Hash)    |
+----------------+------------------+          +---------+----------------+---------+
                 |                                       |                |
            WebRTC Audio                         Async API Calls     Async PostgREST
                 v                                       v                v
      +---------------------+              +----------------------+  +-----------------+
      |   LiveKit SFU       |              | AI & STT Engine      |  | Supabase (PG)   |
      | (Self-hosted Audio) |              | Claude 5.5 + Whisper |  | Persistence &   |
      +---------------------+              +----------------------+  | Crash Recovery  |
                                                                     +-----------------+
```

---

## 2. Çekirdek Alt Sistemler

### 2.1. Çift Katmanlı Konuşmadan Metne (STT) Akışı
1. **Birincil Katman (İstemci):** Destekleyen tarayıcılarda **Web Speech API (`tr-TR`)** düşük gecikmeli sürekli konuşma tanıma sağlar ve sonuçları `transcript_input` olayıyla WebSocket üzerinden sunucuya iletir.
2. **Yedek / Sunucu Katmanı:** Tarayıcı API'si desteklenmediğinde veya ses paketi gönderildiğinde backend üzerindeki değiştirilebilir STT fabrikası (`app/ai_engine/stt/factory.py`) devreye girer. Varsayılan sağlayıcı **Groq Whisper (`whisper-large-v3-turbo`)** olup Türkçe bağlam ipucu ve halüsinasyon filtresi içerir. Alternatif olarak `openai_stt`, `deepgram`, `faster_whisper` veya `mock` seçilebilir.
3. **Konuşmacı Kimliklendirmesi:** Çok cihazlı oturumlarda her istemci kendi `user_id` ve `user_name` bilgisiyle WebSocket'e bağlandığından her transkript doğrudan konuşmacı kimliğiyle eşleşir.

### 2.2. Artımlı JSON Delta Patch Motoru
- LLM servisi (`app/ai_engine/`) tüm diyagramı her cümlede sıfırdan yeniden çizmek yerine mevcut grafik durumu + yeni transkript penceresi üzerinden yalnızca **artımlı yamalar** üretir:
  - `add_node`, `update_node`, `delete_node`
  - `add_edge`, `delete_edge`
  - `set_layout`
- Üretilen yamalar doğrulayıcı katmandan (`validator.py`) geçer, grafik sürüm numarası (`version`) artırılır ve yalnızca kilobayt düzeyindeki güncel durum bağlı tüm istemcilere yayınlanır.
- İstemci tarafında `@dagrejs/dagre` otomatik hiyerarşik yerleşim uygular; manuel olarak konumlandırılmış düğümler korunur.

### 2.3. LIVE / INTERRUPT Durum Makinesi ve Kilit Yönetimi

```text
   [LIVE Modu] --(interrupt_start)--> [INTERRUPT Modu (lock_owner atanır)]
        ^                                      |                |
        |                                      |                |
        +----(interrupt_resume: yeni graf)-----+                |
        +----(interrupt_cancel / 120sn timeout)-----------------+
```

- **LIVE Modu:** Yapay zekâ gelen transkriptleri işleyerek diyagrama yama uygulayabilir.
- **INTERRUPT Modu:** Bir katılımcı müdahale kilidini aldığında:
  - Yapay zekânın otomatik grafik yazımı duraklatılır.
  - Yalnızca kilit sahibi (`lock_owner`) tuval üzerinde düğüm ekleme, taşıma, metin düzenleme, bağlantı oluşturma ve silme işlemlerini gerçekleştirebilir.
  - Kilit sahibi `interrupt_resume` ile güncellenmiş grafiği gönderdiğinde sunucu sürüm çakışması (`base_version`) kontrolü yapar, yeni durumu tüm istemcilere yayınlar ve sistemi tekrar `LIVE` moduna geçirir.
  - Kilit sahibi bağlantıyı koparırsa veya `INTERRUPT_LOCK_TIMEOUT_SECONDS` (varsayılan 120 sn) dolarsa kilit otomatik serbest bırakılır.

### 2.4. Hibrit Kalıcılık ve Hata Kurtarma (Crash Recovery)
- **Bellek İçi Hızlı Katman (RAM):** `RoomManager` aktif odaları, bağlı WebSocket istemcilerini, kilit durumunu ve güncel grafik sürümünü milisaniyelik erişim için bellekte tutar.
- **Kalıcı Katman (Supabase PostgreSQL):** `SupabaseRepository` (`httpx.AsyncClient` ile PostgREST üzerinden) şu 4 tabloya asenkron yazma yapar:
  - `sessions`: `id`, `room_code`, `title`, `status`, `password_hash`, `created_at`
  - `graph_snapshots`: `session_id`, `version`, `graph_json`, `trigger_type`, `created_by` (varsayılan her 5 patch'te bir + her interrupt sonrası)
  - `transcripts`: `session_id`, `speaker_id`, `speaker_name`, `content`, `created_at`
  - `meeting_artifacts`: `session_id`, `summary_md`, `action_items`, `mermaid_code`
- **Graceful Degradation:** Veritabanı geçici olarak erişilemez olursa canlı RAM akışı kesilmez; sunucu yeniden başlatıldığında `get_or_restore_room` mevcut oda kodu (`WB-XXXX` veya özel kod) ya da UUID ile son snapshot'ı, transkriptleri ve `password_hash` bilgisini geri yükler.

---

## 3. Üretim Dağıtım Mimarisi (Docker Compose)

| Servis | Rol |
| --- | --- |
| **Caddy** | Otomatik Let's Encrypt HTTPS sertifikası ve ters vekil (`/api`, `/ws`, `/livekit`, frontend) |
| **Frontend** | Derlenmiş statik SPA (React + Vite) sunumu |
| **Backend** | FastAPI + Uvicorn ASGI sunucusu |
| **LiveKit Server** | Kendi sunucusunda barındırılan (self-hosted) WebRTC SFU ses sunucusu |
