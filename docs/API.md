# API ve WebSocket Protokol Sözleşmesi

Bu doküman **Whiteboard-Live** backend servisinin tüm REST uç noktalarını ve WebSocket gerçek zamanlı olay protokolünü tanımlar.

---

## 1. REST API Uç Noktaları

Temel yol öneki: `/api`

### `GET /api/health`
Sistem sağlık durumunu ve aktif yapılandırma özetini döner.

**Örnek Yanıt (`200 OK`):**
```json
{
  "status": "ok",
  "storage_mode": "supabase",
  "stt_provider": "groq_whisper",
  "use_mock_ai": false,
  "active_rooms": 1
}
```

---

### `POST /api/sessions`
Yeni bir canlı beyaz tahta oturumu oluşturur.

**İstek Gövdesi:**
```json
{
  "title": "Sistem Mimarisi Oturumu",
  "room_code": "PROJE-01",
  "password": "opsiyonel-sifre"
}
```
- `room_code` boş bırakılırsa otomatik `WB-XXXX` kodu üretilir.
- `password` opsiyoneldir; verilirse sunucuda SHA-256 özeti (`password_hash`) olarak saklanır.

**Yanıtlar:**
- `200 OK`: `{ "session_id": "...", "room_code": "PROJE-01", "title": "...", "has_password": true }`
- `409 Conflict`: Belirtilen `room_code` zaten mevcutsa çakışma hatası döner.

---

### `GET /api/sessions/{session_id_veya_oda_kodu}`
Oturumun güncel durumunu döner (sunucu yeniden başlamışsa veritabanından otomatik geri yükler).

**Sorgu Parametresi:**
- `password` *(opsiyonel)*: Şifreli odalar için oda şifresi.

**Yanıtlar:**
- `200 OK`: Oturum meta verisi + `state` (`state_sync` yükü)
- `403 Forbidden`: Oda şifreli ve gönderilen şifre hatalı/eksik
- `404 Not Found`: Oturum bulunamadı

---

### `POST /api/sessions/{session_id}/summary`
Oturumun güncel transkriptleri ve son diyagramı üzerinden yapılandırılmış Markdown özet, aksiyon maddeleri ve Mermaid kodu üretir; veritabanına kaydeder.

**Yanıt (`200 OK`):**
```json
{
  "summary_md": "## Toplantı Özeti ...",
  "action_items": [],
  "mermaid_code": "flowchart TD\n  ..."
}
```

---

### `GET /api/sessions/{session_id}/metrics`
Oturuma ait canlı STT/LLM gecikme sürelerini ve JSON patch boyut metriklerini döner.

---

### `DELETE /api/sessions/{session_id}`
**6698 Sayılı KVKK** gereği oturuma ait tüm kayıtları hem sunucu belleğinden hem de veritabanındaki tüm ilişkili tablolardan kalıcı olarak siler.

**Yanıt (`200 OK`):**
```json
{
  "deleted": true,
  "existed_in_memory": true,
  "session_id": "..."
}
```

---

### `POST /api/livekit/token`
Çoklu cihaz gerçek zamanlı ses iletişimi için LiveKit oda JWT erişim anahtarı üretir.

**İstek Gövdesi:**
```json
{
  "room_code": "WB-1234",
  "user_id": "u_12345678",
  "user_name": "Katılımcı 1"
}
```

**Yanıtlar:**
- `200 OK`: `{ "token": "<jwt>", "url": "wss://.../livekit", "room_code": "WB-1234" }`
- `503 Service Unavailable`: LiveKit ortam değişkenleri yapılandırılmamışsa.

---

## 2. WebSocket Protokolü

**Bağlantı Adresi:**
```text
/ws/{session_id_veya_oda_kodu}?user_id=<id>&user_name=<ad>&password=<opsiyonel>
```

**Özel Kapanış Kodları:**
- `4004`: Oturum bulunamadı.
- `4003`: Oda şifresi hatalı.

### 2.1. İstemciden Sunucuya Olaylar (Client -> Server)

| Olay (`type`) | Açıklama | Temel Alanlar |
| --- | --- | --- |
| `ping` | Bağlantı canlılık kontrolü (heartbeat) | `ts` |
| `transcript_input` | Tarayıcı STT'den gelen metin girişi | `text` |
| `audio_chunk` | Sunucu STT için Base64 ses parçası | `audio_b64`, `mime_type` |
| `interrupt_start` | Müdahale (INTERRUPT) kilidi talep eder | — |
| `interrupt_resume` | Elle düzenlenmiş grafiği onaylayıp LIVE moduna döner | `graph`, `base_version` |
| `interrupt_cancel` | Müdahaleyi iptal edip kilidi serbest bırakır | — |
| `undo_request` | Grafik durumunu bir önceki sürüme geri alır | — |

### 2.2. Sunucudan İstemciye Olaylar (Server -> Client)

| Olay (`type`) | Açıklama |
| --- | --- |
| `pong` | `ping` mesajına canlılık yanıtı |
| `state_sync` | Tam grafik durumu, sürüm, mod (`LIVE`/`INTERRUPT`), kilit sahibi, katılımcı listesi ve son transkriptler |
| `transcript` | Konuşmacı bilgisiyle yayınlanan yeni canlı transkript satırı |
| `graph_patch` | Yapay zekâ veya kullanıcı kaynaklı artımlı grafik güncellemesi |
| `ai_status` | Yapay zekâ işlem durumu bildirimi (`processing` / `idle`) |
| `error` | Yapısal hata bildirimi (`code`, `message`) |

### 2.3. Yaygın WebSocket Hata Kodları (`error.code`)

- `LOCK_CONFLICT`: Başka bir kullanıcı aktif müdahale kilidine sahip.
- `INTERRUPT_RESUME_FAILED`: Sürüm uyuşmazlığı veya kilit sahipliği doğrulaması başarısız.
- `INVALID_AUDIO_PAYLOAD` / `AUDIO_CHUNK_TOO_LARGE`: Geçersiz veya boyut sınırını aşan ses yükü.
- `INVALID_TRANSCRIPT_PAYLOAD` / `INVALID_GRAPH_SCHEMA`: Şema doğrulama hatası.
- `NOTHING_TO_UNDO`: Geri alınacak geçmiş sürüm yok.
- `UNKNOWN_EVENT`: Tanımlanmamış olay tipi.
