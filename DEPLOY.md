# Ubuntu Sunucusu (grup6.solveline.com.tr) Deployment, Supabase ve API Rehberi

## 1. API Anahtarları İçin Ne Yapmalısın?

### A) Claude API (`ANTHROPIC_API_KEY`)
* `api.jpeg` dosyasındaki anahtar ekibinize özeldir.
* **Dikkat:** Kök klasördeki `.env` dosyasında yer alan anahtar (`..._DQAA`) ile `api.jpeg`'deki maskeli anahtar (`..._wAA`) farklı görünüyor. Sunucuya yazmadan önce hangisinin çalıştığını tek komutla test et:
  ```bash
  curl https://api.anthropic.com/v1/messages \
    -H "x-api-key: BURAYA_KEY" \
    -H "anthropic-version: 2023-06-01" \
    -H "content-type: application/json" \
    -d '{"model":"claude-sonnet-5-5","max_tokens":32,"messages":[{"role":"user","content":"Merhaba"}]}'
  ```
* Çalışan anahtarı sunucudaki `.env` içine `ANTHROPIC_API_KEY=...` olarak yaz.
* Güncel modeller: `CLAUDE_DELTA_MODEL=claude-haiku-5-5`, `CLAUDE_SUMMARY_MODEL=claude-sonnet-5-5`.

### B) STT (Konuşmadan Metne) Anahtarı
* Claude API ses çözmez. İki hızlı seçeneğiniz var:
  1. **Groq Whisper (Önerilen — Ücretsiz & Çok Hızlı):** [console.groq.com](https://console.groq.com) adresinden 1 dakikada ücretsiz `GROQ_API_KEY` al → `.env`'de `STT_PROVIDER=groq_whisper` ve `GROQ_API_KEY=gsk_...` yap.
  2. **Sıfır Key Fallback:** `STT_PROVIDER=mock` bırakıp frontend'den tarayıcı Web Speech API (`tr-TR`) ile `transcript_input` gönder.

### C) Supabase Kurulumu (İsteğe Bağlı ama Demo Sigortası İçin Önerilen)
1. [supabase.com](https://supabase.com) → **New Project** oluştur.
2. Sol menüden **SQL Editor**'e gir → `backend/supabase_schema.sql` dosyasının içeriğini yapıştırıp **Run** de (4 tablo otomatik oluşur).
3. **Settings → API Keys** bölümünden şunları kopyala:
   * **Project URL** (`https://xxxx.supabase.co`) → `SUPABASE_URL`
   * **Secret key** (`sb_secret_...` veya legacy `service_role` JWT) → `SUPABASE_SERVICE_ROLE_KEY` *(Backend'imiz her iki formatı da destekleyecek şekilde güncellendi!)*
4. Sunucudaki `.env` dosyasında `STORAGE_MODE=supabase` yap. *(İnternet/Supabase sorunu yaşarsan tek satırda `STORAGE_MODE=memory` yapıp devam edebilirsin.)*

### D) LiveKit Anahtarları (Kendin Üretiyorsun)
Sunucuda şu komutla rastgele güvenli bir secret üret:
```bash
openssl rand -hex 24
```
Ürettiğin değeri hem `.env` içindeki `LIVEKIT_API_SECRET` alanına hem `livekit.yaml` içindeki `keys:` satırına aynı olacak şekilde yaz.

---

## 2. Sunucuda Ayağa Kaldırma Adımları (`root@grup6.solveline.com.tr`)

### Adım 1: Projeyi Sunucuya Çek
```bash
git clone <GITHUB_REPO_URL> /opt/whiteboard-live
cd /opt/whiteboard-live
```
*(Zaten klonladıysan güncellemek için: `cd /opt/whiteboard-live && git pull`)*

### Adım 2: Sunucuda Gizli Dosyaları Oluştur (Git'e Girmez)
```bash
cp .env.deploy.example .env
cp livekit.yaml.example livekit.yaml
nano .env          # API anahtarlarını ve CORS_ORIGINS'i doldur (Ctrl+O Enter, Ctrl+X)
nano livekit.yaml  # LIVEKIT_API_KEY ve LIVEKIT_API_SECRET'i .env ile eşleştir
```

> **İlk test için hızlı `.env` ayarı:** Nihan'ın gerçek Claude servisi birleşene kadar `USE_MOCK_AI=true` ile başlatabilirsin; tüm sistem (Frontend + Backend + WebSocket + LiveKit + HTTPS) hemen canlıya çıkar!

### Adım 3: Tüm Sistemi Tek Komutla Ayağa Kaldır
```bash
docker compose up -d --build
```
Bu komut aynı anda **4 servisi** başlatır:
1. `frontend` (React + Vite + Nginx)
2. `backend` (`backend/` FastAPI + WebSocket + AI Engine + Supabase)
3. `livekit` (`livekit/livekit-server:latest`, host network)
4. `caddy` (`https://grup6.solveline.com.tr` otomatik Let's Encrypt SSL)

### Adım 4: Doğrulama & Log Kontrolü
```bash
docker compose ps
curl -s https://grup6.solveline.com.tr/api/health
```
* **Frontend:** `https://grup6.solveline.com.tr`
* **Backend Swagger Docs:** `https://grup6.solveline.com.tr/docs` *(istersen Caddyfile'a `/docs` eklenebilir)*
* **Health Check:** `https://grup6.solveline.com.tr/api/health`
* **LiveKit WS:** `wss://grup6.solveline.com.tr/livekit`
