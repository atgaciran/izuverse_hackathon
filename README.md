# Whiteboard-Live

**Konuşurken kendi kendini çizen canlı diyagram tuvali**  
*İZÜ IEEE Hackathon 2026 — Yapay Zekâ Destekli Yeni Nesil İletişim Çözümleri*

## Proje Özeti
Whiteboard-Live, farklı cihazlardan aynı oturuma katılan kişilerin sesli konuşmalarını gerçek zamanlı olarak dinleyen, konuşulan fikirleri kademeli JSON graf güncellemeleriyle canlı akış şemasına dönüştüren ve kullanıcıların dilediği anda **Interrupt (Müdahale)** ederek diyagramı/JSON'ı düzenleyip yapay zekâyı yeni bağlamla sürdürebildiği açık kaynaklı bir iletişim platformudur.

### Öne Çıkan Mimari Özellikler
- **Düşük Bant Genişliği:** Video/ekran paylaşımı yerine yalnızca ses + kilobayt boyutunda JSON graf delta (`graph_patch`) paketleri iletilir.
- **Tek Cihaz = Tek Konuşmacı:** Her WebSocket istemcisi kendi `user_id` ve `user_name` kimliğiyle bağlanır; konuşmacı ayrıştırma (diarization) hatası olmadan *"Kim ne dedi"* bilgisi her düğüme işlenir.
- **Kolay Değiştirilebilir STT (Strategy Pattern):** `.env` üzerinden `groq_whisper` (`whisper-large-v3-turbo`), `openai_stt` (`gpt-transcribe`), `faster_whisper` (çevrimdışı) veya `deepgram` (`nova-3`) arasında kod değiştirmeden geçiş yapılabilir.
- **Interrupt & Optimistic Concurrency Control:** Kullanıcı düzenleme kilidi aldığında devam eden AI görevleri iptal edilir; eski sürüm (`base_version`) ile gelen bayat AI yanıtları reddedilir.
- **Hibrit Kalıcılık + KVKK Uyumu:** Canlı durum bellek içinde (RAM), kalıcılık arka planda Supabase PostgreSQL'de (`STORAGE_MODE=supabase | memory`) tutulur. Ham ses asla diske/DB'ye kaydedilmez; `DELETE /api/sessions/{session_id}` tüm oturum verilerini kalıcı olarak siler.

## Klasör Yapısı
```text
izuverse_hackathon/
├── backend/              # FastAPI + WebSocket + STT/LLM Orkestratör (Özge)
│   ├── app/
│   ├── tests/
│   ├── requirements.txt
│   ├── supabase_schema.sql
│   └── .env.example
├── LICENSE               # MIT Lisansı
└── README.md
```

## Hızlı Başlangıç (Backend)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- **Swagger API Dokümantasyonu:** `http://localhost:8000/docs`
- **Sağlık Kontrolü:** `http://localhost:8000/api/health`
- **Testleri Çalıştırma:** `pytest -v`

## Ekip
- **Tolga** — Takım Kaptanı, Frontend + Backend Destek
- **Özge** — Backend (FastAPI, WebSocket, STT/AI Hattı, Veritabanı)
- **Naima & Nihan** — Yapay Zekâ (STT Optimizasyonu, LLM Graf Delta & Özet)

## Lisans
Bu proje [MIT Lisansı](LICENSE) altında açık kaynak olarak sunulmaktadır.
