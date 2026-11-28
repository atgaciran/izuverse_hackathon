# Genel Proje ve Yarışma Session Takip Dosyası — Whiteboard-Live

**Ekip (Grup 6):** Tolga (Kaptan / Frontend + Backend Destek) · Özge (Backend) · Naima & Nihan (Yapay Zekâ)  
**Yarışma:** İZÜVERSE Hackathon 2026 — 28–29 Kasım 2026 (**36 Saat**)  
**Canlı Sunucu:** `https://grup6.solveline.com.tr` (`185.86.153.184` — Ubuntu 24.04 LTS)

---

## 1. Tamamlanan Genel Altyapı İşleri

- [x] **Şartname, Rapor ve Sunum Analizi:** `analiz.md` ve 3 sistem mimarisi (`frontend/backend/database_sistem_mimarisi.md`) + `entegrasyon_analizi.md` oluşturuldu.
- [x] **Tek Monorepo Yapısı:** `izuverse_hackathon/` altında `frontend/`, `backend/` (Backend + AI Engine birleşik), kök `LICENSE` (MIT) ve tek merkezi `.gitignore` oluşturuldu.
- [x] **Uzak Ubuntu Sunucusu Hazırlığı:** SSH bağlantısı (`ssh grup6-hackathon`), **Docker 29.10** ve **Docker Compose v5.8** kuruldu (`ufw inactive`).
- [x] **Deployment Konfigürasyonu:** `docker-compose.yml` (Frontend + Backend + LiveKit + Caddy otomatik HTTPS), `Caddyfile`, `livekit.yaml.example`, `.env.deploy.example` ve `DEPLOY.md` hazırlandı.
- [x] **Doğrulama:** Backend + AI Engine **42/42 pytest** yeşil, Frontend `npm run build` **0 hata**.

---

## 2. Kalan Genel İşler (Altyapı, Sunum ve Yarışma Uyumluluğu)

### A) API Anahtarları, Supabase ve İlk Canlı Deploy (Acil)
- [ ] **1. Claude API Anahtarını Doğrula:** Kök `.env` (`..._DQAA`) ile `api.jpeg` (`..._wAA`) arasındaki farkı `DEPLOY.md`'deki `curl` komutuyla test edip çalışan `ANTHROPIC_API_KEY`'i netleştir.
- [ ] **2. STT Anahtarı Temin Et:** [console.groq.com](https://console.groq.com) üzerinden ücretsiz `GROQ_API_KEY` al (`STT_PROVIDER=groq_whisper`).
- [ ] **3. Supabase Projesini Kur:**
  - Proje aç → SQL Editor'de `izuverse_hackathon/backend/supabase_schema.sql` çalıştır.
  - **Settings → API Keys** bölümünden `Project URL` ve `Secret key`'i (`sb_secret_...` veya legacy `service_role`) al.
- [ ] **4. Ubuntu Sunucusunda İlk Canlı Deploy (`https://grup6.solveline.com.tr`):**
  - Kodu GitHub'a pushla (`git status` ile `.env`, `api.jpeg`, `livekit.yaml` kesinlikle repo'da OLMAMALI!).
  - Sunucuda: `git clone` → `cp .env.deploy.example .env` & `cp livekit.yaml.example livekit.yaml` → `openssl rand -hex 24` ile LiveKit secret üret → `docker compose up -d --build`.
  - `https://grup6.solveline.com.tr` ve `https://grup6.solveline.com.tr/api/health` adreslerini tarayıcıdan doğrula.
- [ ] **5. Çoklu Cihaz Testi:** En az 2–3 farklı laptop/telefondan `https://grup6.solveline.com.tr` adresine girip canlı ses + tuval + Interrupt kilit + PNG/Mermaid/JSON dışa aktarma akışını test et.

### B) Şartname ve Jüri Puan Maksimizasyonu (Kritik — 100 Puan)
- [ ] **6. Rapor ve Sunum Düzeltmeleri (`05_Whiteboard-Live_Sunum.pptx` & Rapor):**
  - Tüm `48 saat` ifadelerini **`36 saat`** olarak düzelt (Slayt 1, Slayt 11).
  - Slayt 10 ekip görev dağılımını gerçek ekibe (Tolga [Kaptan], Özge, Naima, Nihan) göre güncelle.
  - Şartname Madde 6 (ödül ön koşulu) gereği yapılmayacak **"görüntülü konuşma"** ve **"zihin haritası"** vaatlerini sunumdan çıkar.
  - **Problem Tanımına Uygunluk (20 Puan) & Toplumsal Etki (10 Puan):** Video ekran paylaşımı yerine `<5 KB` JSON delta ile **%90+ veri trafiği tasarrufu** vurgusu + **Afet/Kriz Koordinasyon Akışı** kullanım senaryosu + **6698 Sayılı KVKK** (ham ses saklanmaz, açık rıza, silme hakkı) maddelerini ekle.
  - Kaynakçadaki ikincil blog linklerini Microsoft Work Trend Index 2023 & Buffer 2024 resmi kaynaklarıyla güçlendir.
- [ ] **7. Açık Kaynak ve GitHub Dokümantasyonu (10 Puan):**
  - `izuverse_hackathon/README.md` dosyasını doldur: proje özeti, sistem mimarisi (Mermaid diyagramı), kurulum/çalıştırma adımları, ekran görüntüleri, test sonuçları (42/42) ve benchmark metrikleri.
  - GitHub reposunun IEEE İZÜ değerlendirme kuruluna açık olduğunu kontrol et.

### C) Kod Dondurma, Sahne Provası ve Yedek Video (Son 4–5 Saat)
- [ ] **8. Kod Dondurma (Feature Freeze):** Sunumdan en az 4 saat önce yeni özellik eklemeyi durdur, sadece hata düzeltme yap.
- [ ] **9. 2 Demo Senaryosu Provası:**
  - Senaryo 1: E-Ticaret Ödeme Akışı (canlı konuşma + sesli düzenleme + Interrupt ile draw.io düzenleme + Devam Et).
  - Senaryo 2: Afet/Kriz Koordinasyon Akışı (toplumsal etki vurgusu) + toplantı sonu özet/eylem listesi + Solveline SMS + PNG/Mermaid dışa aktarma.
- [ ] **10. Yedek Demo Videosu:** Sahne interneti veya gürültü riskine karşı tüm akışı gösteren 2 dakikalık temiz bir ekran kaydı al.
