# Güvenlik Politikası ve KVKK Uyumu

Bu doküman, **Whiteboard-Live** platformunun bilgi güvenliği tasarım ilkelerini, **6698 Sayılı Kişisel Verilerin Korunması Kanunu (KVKK)** kapsamında alınan teknik ve idari tedbirleri ve güvenlik açığı bildirim sürecini açıklar.

---

## 1. 6698 Sayılı KVKK Kapsamında Alınan Tedbirler

- **Ham Ses Verisinin Kalıcı Saklanmaması ve Açık Rızalı Transkript İşleme:** Canlı mikrofon ses akışları yalnızca bellek içinde (ephemeral stream) metne dönüştürülür; **ham ses kayıtları diskte veya veritabanında hiçbir şekilde kalıcı olarak saklanmaz**. Oturuma girişte kullanıcıdan ön-işaretli olmayan zorunlu **KVKK Aydınlatma Metni** onayı alınır; onay sonrası canlı transkriptler oturum kurtarma ve özet üretimi amacıyla saklanır (istenirse `PERSIST_TRANSCRIPTS=false` ile tamamen kapatılabilir).
- **Unutulma / Kalıcı Silme Hakkı:** `DELETE /api/sessions/{session_id}` uç noktası çağrıldığında oturuma ait tüm kayıtlar hem sunucu belleğinden (RAM) hem de veritabanındaki ilişkili tablolardan (`sessions`, `graph_snapshots`, `transcripts`, `meeting_artifacts` — `ON DELETE CASCADE`) kalıcı olarak silinir.
- **Amaçla Sınırlı İşleme:** Konuşma transkriptleri yalnızca aktif oturumun diyagram üretimi ve kullanıcı talebiyle oluşturulan toplantı özeti amacıyla işlenir.
- **Kullanıcı Farkındalığı:** Tarayıcı mikrofon erişimi yalnızca kullanıcının açık tarayıcı izniyle başlatılır; odaya yeni katılımcı girdiğinde veya ayrıldığında tüm oturum üyelerine anlık bildirim gösterilir.

---

## 2. Teknik Güvenlik Önlemleri

- **Oda Erişim Koruması ve Şifre Özeti:**
  - Her oda benzersiz oda kodu çakışma kontrolüyle (`HTTP 409`) oluşturulur.
  - Opsiyonel oda şifreleri düz metin olarak değil, sunucu tarafında **SHA-256** hash (`password_hash`) biçiminde saklanır ve hem REST (`HTTP 403`) hem WebSocket (`4003`) bağlantılarında doğrulanır.
- **Taşıma Katmanı Güvenliği:** Üretim ortamında tüm HTTP, WebSocket ve LiveKit WebRTC trafiği Caddy aracılığıyla otomatik TLS/HTTPS (`https://`, `wss://`) üzerinden şifrelenir.
- **Gizli Anahtar İzolasyonu:** Tüm API anahtarları ve servis sırları `.env` ve `livekit.yaml` dosyalarında tutulur; bu dosyalar `.gitignore` ile sürüm kontrolünün dışında bırakılır.
- **Girdi Doğrulama ve Boyut Sınırları:** Tüm REST ve WebSocket yükleri Pydantic v2 şemalarıyla doğrulanır; ses paketleri `MAX_AUDIO_CHUNK_BYTES` üst sınırıyla korunur.

---

## 3. Güvenlik Açığı Bildirimi

Projede bir güvenlik zafiyeti tespit etmeniz durumunda:

1. Zafiyeti herkese açık bir GitHub Issue olarak paylaşmayın.
2. GitHub **Security Advisories (Private Vulnerability Reporting)** üzerinden veya proje yöneticileriyle doğrudan özel kanal aracılığıyla iletişime geçin.
3. Bildirimde etkilenen bileşeni, yeniden üretim adımlarını ve olası etkiyi belirtin.
