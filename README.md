# Whiteboard-Live

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Whiteboard-Live**, ekip toplantıları ve beyin fırtınası oturumları sırasında konuşulanları gerçek zamanlı olarak dinleyip canlı akış diyagramlarına (flowchart / sistem şeması) dönüştüren, çok kullanıcılı ve yapay zekâ destekli bir ortak beyaz tahta platformudur.

**Dokümantasyon:** [Sistem Mimarisi](docs/ARCHITECTURE.md) · [API & WebSocket Sözleşmesi](docs/API.md) · [Güvenlik & KVKK](SECURITY.md) · [Katkı Rehberi](CONTRIBUTING.md) · [Lisans (MIT)](LICENSE)

---

## Proje Ne Yapar?

Toplantılarda konuşulan fikirler, mimari kararlar ve iş akışları çoğu zaman notlara gömülür veya sonradan elle çizilmeye çalışılır. **Whiteboard-Live** bu süreci konuşma anında otomatikleştirir:

1. **Canlı Dinleme ve Transkript:** Katılımcıların konuşmaları tarayıcı üzerinden anlık olarak metne dönüştürülür ve konuşmacı etiketiyle birlikte canlı transkript akışına eklenir.
2. **Artımlı Yapay Zekâ Diyagram Üretimi (Delta Patch):** Yapay zekâ motoru yalnızca yeni gelen konuşma parçalarını ve mevcut grafik durumunu analiz ederek tüm şemayı baştan silmek yerine artımlı (`add_node`, `update_node`, `delete_node`, `add_edge`, `delete_edge`, `set_layout`) yamalar üretir.
3. **Otomatik Yerleşim ve Görselleştirme:** Üretilen düğüm ve bağlantılar otomatik hizalama motoruyla çakışmasız biçimde tuvale yerleştirilir; tüm bağlı cihazlarda WebSocket üzerinden eşzamanlı güncellenir.
4. **Canlı (LIVE) ve Müdahale (INTERRUPT) Modları:**
   - **LIVE Modu:** Yapay zekâ konuşmaları dinleyip diyagramı otomatik olarak güncelleyebilir.
   - **INTERRUPT Modu:** Bir katılımcı müdahale kilidini aldığında yapay zekâ duraklatılır; kilit sahibi tuval üzerinde doğrudan düğüm ekleyebilir, taşıyabilir, metin düzenleyebilir, yeni bağlantılar çizebilir ve silebilir. Müdahale sonlandırıldığında manuel değişiklikler korunarak canlı akışa devam edilir.
5. **Oda Güvenliği ve Çoklu Katılımcı Yönetimi:**
   - Her oturum benzersiz bir oda kodu (`WB-XXXX` veya özel oda kodu) ile oluşturulur; mevcut bir oda kodu tekrar alınmaya çalışıldığında çakışma uyarısı verilir.
   - Oda oluştururken opsiyonel **oda şifresi** belirlenebilir. Şifreler sunucu tarafında SHA-256 özeti (`password_hash`) olarak saklanır; yanlış şifreyle REST veya WebSocket bağlantısı kurulamaz.
   - Odaya yeni bir katılımcı girdiğinde veya ayrıldığında tüm kullanıcılara anlık bildirim gösterilir.
6. **Toplantı Özeti ve Dışa Aktarım:**
   - Tek tıkla oturumun transkripti ve son diyagramı analiz edilerek yapılandırılmış Markdown toplantı özeti, aksiyon maddeleri ve Mermaid kodu üretilir.
   - Diyagram; **Tuval PNG**, **Mermaid PNG**, **Mermaid (`.mmd`)** ve **JSON** formatlarında dışa aktarılabilir.
7. **Hibrit Kalıcılık, Kurtarma ve KVKK Uyumu:**
   - Aktif oturumlar düşük gecikme için sunucu belleğinde (RAM) tutulurken periyodik anlık görüntüler (snapshot), transkriptler ve özetler arka planda PostgreSQL/Supabase veritabanına yazılır.
   - Sunucu yeniden başlatıldığında oturumlar veritabanından (şifre koruması dâhil) geri yüklenebilir (Crash Recovery).
   - Oturum silme uç noktası (`DELETE /api/sessions/{id}`) aracılığıyla oturuma ait tüm kayıtlar KVKK gereği kalıcı olarak temizlenebilir.

---

## Sistem Mimarisi

- **Frontend (React + React Flow):** Katılımcıların tarayıcı üzerinden ses/transkript akışını başlatmasını, canlı diyagramı görüntülemesini, müdahale modunda düzenleme yapmasını ve dışa aktarım almasını sağlar.
- **Backend (FastAPI):** Oda yönetimi, SHA-256 şifre doğrulaması, WebSocket üzerinden gerçek zamanlı durum senkronizasyonu (`state_sync` / `patch`) ve müdahale kilidi koordinasyonunu yürütür.
- **LiveKit SFU:** Çoklu cihazlar arasında düşük gecikmeli WebRTC ses iletişimini yönetir.
- **STT Katmanı:** Birincil olarak tarayıcı Web Speech API (`tr-TR`), sunucu tarafında ise Groq Whisper (veya yapılandırılan alternatif STT sağlayıcısı) ile konuşmayı metne dönüştürür.
- **AI Engine (Anthropic Claude API):** Gelen transkript ve mevcut grafik durumundan artımlı grafik yamaları (delta patch) ile toplantı özeti üretir.
- **Supabase (PostgreSQL):** Oturumları, grafik snapshot'larını, transkriptleri ve toplantı çıktılarını asenkron olarak kalıcı hâle getirir; sunucu yeniden başladığında kurtarma (crash recovery) sağlar.

---

## Kullanılan Teknolojiler

### Frontend
| Teknoloji | Kullanım Amacı |
| --- | --- |
| **React 19** + **TypeScript 5.7** | Kullanıcı arayüzü ve tip güvenli bileşen mimarisi |
| **Vite 6** | Hızlı geliştirme sunucusu ve üretim derlemesi |
| **Tailwind CSS v4** | Modern, hafif ve duyarlı arayüz tasarımı |
| **@xyflow/react (React Flow 12)** | Etkileşimli düğüm/bağlantı beyaz tahta tuvali |
| **@dagrejs/dagre** | Diyagram düğümlerinin otomatik hiyerarşik yerleşimi |
| **Zustand 5** | Merkezi istemci durum yönetimi (grafik, mod, bildirimler, katılımcılar) |
| **Zod 3** | İstemci tarafı şema ve veri doğrulama |
| **Mermaid 12** + **html-to-image** | Mermaid şema üretimi ve PNG/MMD dışa aktarım |
| **livekit-client** | Çoklu cihaz gerçek zamanlı ses iletişimi |
| **Web Speech API (`tr-TR`)** | Tarayıcı tabanlı birincil gerçek zamanlı konuşma tanıma |

### Backend & Yapay Zekâ Motoru
| Teknoloji | Kullanım Amacı |
| --- | --- |
| **Python 3.11+** + **FastAPI** | Yüksek performanslı asenkron REST ve WebSocket API |
| **Uvicorn** | ASGI sunucusu |
| **Pydantic v2** + **pydantic-settings** | Veri modelleri, olay doğrulama ve ortam yapılandırması |
| **Anthropic SDK (Claude 5.5)** | Artımlı grafik delta üretimi (`claude-haiku-5-5`) ve toplantı özeti (`claude-sonnet-5-5`) |
| **Groq Whisper (`whisper-large-v3-turbo`)** | Sunucu tarafı hızlı ses-metin (STT) yedek sağlayıcısı (değiştirilebilir STT fabrikası ile OpenAI, Deepgram veya Faster-Whisper destekli) |
| **HTTPX** | Supabase PostgREST ile tam asenkron veritabanı haberleşmesi |
| **livekit-api** | LiveKit odaları için güvenli JWT erişim anahtarı üretimi |

### Veritabanı ve Altyapı
| Teknoloji | Kullanım Amacı |
| --- | --- |
| **Supabase (PostgreSQL)** | Oturumlar, grafik snapshot'ları, transkriptler ve toplantı çıktılarının kalıcı depolanması |
| **LiveKit Server** | Kendi sunucusunda barındırılan (self-hosted) WebRTC ses sunucusu |
| **Docker** + **Docker Compose** | Çoklu servis orkestrasyonu (Frontend, Backend, LiveKit, Caddy) |
| **Caddy** | Otomatik HTTPS (Let's Encrypt) ve ters vekil (reverse proxy) yönetimi |

---

## Proje Dizin Yapısı

```text
.
├── backend/
│   ├── app/
│   │   ├── ai_engine/          # Claude istemcisi, promptlar, delta & özet servisleri, STT fabrikası
│   │   ├── api/                # REST (rest.py) ve WebSocket (ws.py) uç noktaları
│   │   ├── core/               # RoomManager, Orchestrator, Interrupt kilit & oda şifre doğrulama
│   │   ├── db/                 # BaseRepository, MemoryRepository ve SupabaseRepository
│   │   ├── models/             # Pydantic grafik ve olay şemaları
│   │   ├── config.py           # Ortam değişkeni ayarları
│   │   └── main.py             # FastAPI uygulama giriş noktası
│   ├── tests/                  # Backend birim ve entegrasyon testleri
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/         # Tuval (Canvas), paneller, kontroller ve modallar
│   │   ├── services/           # API, WebSocket, AudioCapture ve LiveKit istemcileri
│   │   ├── store/              # Zustand beyaz tahta deposu
│   │   ├── types/              # TypeScript tip tanımları
│   │   └── utils/              # Dagre yerleşimi ve dışa aktarım yardımcıları
│   ├── Dockerfile
│   └── package.json
├── docs/
│   ├── ARCHITECTURE.md         # Sistem mimarisi, durum makinesi ve veri akışı
│   └── API.md                  # REST API ve WebSocket olay protokolü sözleşmesi
├── Caddyfile                   # Otomatik HTTPS ve yönlendirme yapılandırması
├── docker-compose.yml          # Üretim ortamı servis tanımları
├── livekit.yaml.example        # LiveKit sunucu yapılandırma şablonu
├── .env.deploy.example         # Ortam değişkenleri şablonu
├── DEPLOY.md                   # Sunucu dağıtım notları
├── LICENSE                     # MIT açık kaynak lisansı
├── CONTRIBUTING.md             # Katkıda bulunma ve test rehberi
├── SECURITY.md                 # Güvenlik politikası ve 6698 sayılı KVKK uyumu
└── CODE_OF_CONDUCT.md          # Topluluk davranış kuralları
```

---

## Kurulum Rehberi

### Ön Gereksinimler
- **Yerel geliştirme için:** Python `3.11+`, Node.js `20+`, npm
- **Sunucu / konteyner dağıtımı için:** Docker ve Docker Compose
- **Harici servis anahtarları:**
  - `ANTHROPIC_API_KEY` (gerçek yapay zekâ şema ve özet üretimi için; test amaçlı `USE_MOCK_AI=true` ile anahtarsız çalıştırılabilir)
  - `GROQ_API_KEY` (sunucu tarafı Whisper STT için; isteğe bağlı olarak `STT_PROVIDER=mock` kullanılabilir)
  - `SUPABASE_URL` ve `SUPABASE_SERVICE_ROLE_KEY` (kalıcı veritabanı için; yerelde `STORAGE_MODE=memory` kullanılabilir)

---

### 1. Projeyi İndirin ve Ortam Dosyasını Hazırlayın

```bash
git clone <depo-adresi>
cd izuverse_hackathon
```

Ortam değişkenleri şablonunu kopyalayın:

- **Yerel backend için:**
  ```bash
  cp .env.deploy.example backend/.env
  ```
- **Docker Compose ile üretim dağıtımı için:**
  ```bash
  cp .env.deploy.example .env
  ```

`.env` dosyasındaki temel alanları ihtiyacınıza göre doldurun:

| Değişken | Açıklama | Örnek Değer |
| --- | --- | --- |
| `USE_MOCK_AI` | `false` iken gerçek Claude API, `true` iken mock servis kullanılır | `false` |
| `ANTHROPIC_API_KEY` | Anthropic Claude API anahtarı | `sk-ant-...` |
| `CLAUDE_DELTA_MODEL` | Canlı diyagram delta modeli | `claude-haiku-5-5` |
| `CLAUDE_SUMMARY_MODEL` | Toplantı özeti modeli | `claude-sonnet-5-5` |
| `STT_PROVIDER` | `groq_whisper`, `openai_stt`, `deepgram`, `faster_whisper`, `mock` | `groq_whisper` |
| `GROQ_API_KEY` | Groq Whisper API anahtarı | `gsk_...` |
| `STORAGE_MODE` | `supabase` veya `memory` | `supabase` |
| `SUPABASE_URL` | Supabase proje URL'si | `https://<proje>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase servis / gizli anahtarı | `sb_secret_...` |
| `LIVEKIT_URL` | İstemcilerin bağlanacağı LiveKit WebSocket adresi | `wss://alanadiniz.com/livekit` |
| `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` | LiveKit sunucu anahtar çifti | — |
| `CORS_ORIGINS` | İzin verilen frontend adresleri (virgülle ayrılmış) | `http://localhost:5173` |

---

### 2. Veritabanı Kurulumu (Supabase)

`STORAGE_MODE=supabase` kullanacaksanız Supabase **SQL Editor** üzerinde aşağıdaki tabloları oluşturun:

```sql
CREATE TABLE IF NOT EXISTS public.sessions (
    id UUID PRIMARY KEY,
    room_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL DEFAULT 'Canlı Oturum',
    status TEXT NOT NULL DEFAULT 'active',
    password_hash TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.graph_snapshots (
    id BIGSERIAL PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES public.sessions(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    graph_json JSONB NOT NULL,
    trigger_type TEXT NOT NULL DEFAULT 'ai_auto',
    created_by TEXT NOT NULL DEFAULT 'AI',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (session_id, version)
);

CREATE TABLE IF NOT EXISTS public.transcripts (
    id BIGSERIAL PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES public.sessions(id) ON DELETE CASCADE,
    speaker_id TEXT NOT NULL,
    speaker_name TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.meeting_artifacts (
    session_id UUID PRIMARY KEY REFERENCES public.sessions(id) ON DELETE CASCADE,
    summary_md TEXT NOT NULL,
    action_items JSONB NOT NULL DEFAULT '[]'::jsonb,
    mermaid_code TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

Mevcut bir veritabanını oda şifresi desteği için güncelliyorsanız yalnızca şu satırı çalıştırmanız yeterlidir:

```sql
ALTER TABLE public.sessions
ADD COLUMN IF NOT EXISTS password_hash TEXT;
```

---

### 3. Yerel Geliştirme Ortamında Çalıştırma

#### Backend (FastAPI)
```bash
cd backend
python -m venv .venv

# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
Sağlık kontrolü: `http://localhost:8000/api/health`

#### Frontend (Vite + React)
Yeni bir terminal açın:
```bash
cd frontend
npm install
npm run dev
```
Uygulama varsayılan olarak `http://localhost:5173` adresinde açılır.

> **Not:** Yerelde hızlı deneme yapmak için `backend/.env` dosyasında `STORAGE_MODE=memory`, `USE_MOCK_AI=true` ve `STT_PROVIDER=mock` ayarlarını kullanabilirsiniz.

---

### 4. Üretim Ortamı Dağıtımı (Docker Compose + HTTPS)

1. Kök dizinde `.env` dosyasını `.env.deploy.example` üzerinden oluşturup alan adınızı (`DOMAIN`), sunucu IP'nizi (`SERVER_IP`) ve API anahtarlarınızı tanımlayın.
2. LiveKit yapılandırmasını hazırlayın ve `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` değerlerini `.env` ile eşleştirin:
   ```bash
   cp livekit.yaml.example livekit.yaml
   ```
3. Tüm servisleri (Frontend, Backend, LiveKit ve Caddy) derleyip başlatın:
   ```bash
   docker compose up -d --build
   ```
4. Çalışma durumunu doğrulayın:
   ```bash
   docker compose ps
   curl -s https://<alanadiniz>/api/health
   ```

---

## Temel API ve WebSocket Uç Noktaları

| Protokol / Metot | Yol | Açıklama |
| --- | --- | --- |
| `GET` | `/api/health` | Sistem, AI, STT ve veritabanı durum kontrolü |
| `POST` | `/api/sessions` | Yeni oda oluşturur (`title`, opsiyonel `room_code` ve `password`; çakışmada `409`) |
| `GET` | `/api/sessions/{id_veya_kod}` | Oturum bilgisini döner (`?password=...` doğrulaması yapar; hatalı şifrede `403`) |
| `POST` | `/api/sessions/{id}/summary` | Transkript ve grafik üzerinden toplantı özeti ve Mermaid kodu üretir |
| `DELETE` | `/api/sessions/{id}` | KVKK gereği oturuma ait tüm verileri kalıcı olarak siler |
| `POST` | `/api/livekit/token` | LiveKit ses odası için katılımcı JWT anahtarı üretir |
| `WS` | `/ws/{id_veya_kod}` | Canlı grafik yamaları, transkript, ses parçaları ve müdahale kilidi senkronizasyonu |

---

## Testlerin Çalıştırılması

### Frontend Tip Kontrolü ve Derleme
```bash
cd frontend
npm run build
```

### Backend Testleri
```bash
cd backend
USE_MOCK_AI=true STT_PROVIDER=mock STORAGE_MODE=memory python -m pytest tests/test_backend.py -v
```

---

## Güvenlik ve Gizlilik Notları

- `.env` ve `livekit.yaml` dosyaları `.gitignore` içindedir; API anahtarları ve gizli bilgiler sürüm kontrolüne eklenmemelidir.
- Oda şifreleri düz metin olarak değil, SHA-256 hash biçiminde saklanır.
- Mikrofon erişimi tarayıcı güvenlik politikaları gereği üretim ortamında **HTTPS** (yerelde `localhost`) üzerinden çalışır.
- 6698 sayılı KVKK kapsamındaki tüm teknik ve idari tedbirler için [SECURITY.md](SECURITY.md) dosyasına bakın.

---

## Açık Kaynak Uyumu ve Lisans

Bu proje **[MIT Lisansı](LICENSE)** altında açık kaynak olarak yayımlanmaktadır. Kullanılan temel açık kaynak bağımlılıklarının tümü MIT ile uyumlu esnek (permissive) lisanslara sahiptir:

| Bileşen | Lisans |
| --- | --- |
| React, Vite, Tailwind CSS, Zustand, Zod | MIT |
| `@xyflow/react` (React Flow), `@dagrejs/dagre`, Mermaid | MIT |
| FastAPI, Pydantic, Uvicorn | MIT / BSD |
| LiveKit Server & `livekit-client`, Caddy | Apache-2.0 |
| PostgreSQL / Supabase | PostgreSQL / Apache-2.0 |

Katkı kuralları için [CONTRIBUTING.md](CONTRIBUTING.md), topluluk standartları için [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), detaylı teknik belgeler için [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) ve [docs/API.md](docs/API.md) dosyalarına başvurabilirsiniz.
