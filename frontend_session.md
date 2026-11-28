# Frontend Session Takip Dosyası — Whiteboard-Live

**Sorumlu:** Tolga (Takım Kaptanı — Frontend + Backend Destek)  
**Çalışma Klasörü:** `izuverse_hackathon/frontend/`  
**Referanslar:** `frontend_sistem_mimarisi.md`, `entegrasyon_analizi.md`  
**Son Güncelleme:** 2026-11-28 22:45

---

## 1. Tamamlanan İşler

- [x] **Proje İskeleti & Açık Tema:** Vite + React 19 + TypeScript + Tailwind CSS v4 (açık tema, mor kaldırıldı) + `react-icons` + `Dockerfile` & `nginx.conf`.
- [x] **React Flow + Dagre Tuvali (`WhiteboardCanvas.tsx`, `layoutDagre.ts`):**
  - `@xyflow/react` + `@dagrejs/dagre` (React Flow v12 `node.measured` dinamik boyutlarıyla merkez → sol üst köşe dönüşümü).
  - MiniMap ve sağ alttaki "React Flow" yazısı kaldırıldı.
- [x] **draw.io Tarzı Görsel Düzenleme (Sadece Interrupt Modunda + Kilit Sahibine Aktif):**
  - `ShapePalette.tsx`, `CustomNodes.tsx` (sade düğümler — isim rozeti yok; çift tıkla yerinde metin düzenleme), `SelectionInspector.tsx`, `Delete`/`Backspace` silme.
- [x] **Oda Girişi, Canlı WebSocket & LiveKit Ses Odası (`JoinSessionModal.tsx`, `wsClient.ts`, `livekitClient.ts`, `useWhiteboardStore.ts`, `TopBar.tsx`):**
  - Yeni Oda Oluştur (`POST /api/sessions`), Oda Koduyla Katıl (`?room=WB-XXXX` davet linki kopyalama), 6698 KVKK onay kutusu.
  - 25 sn `ping/pong` heartbeat, canlı `state_sync` / `transcript_added` / `graph_patch` / `session_paused` / `error` senkronizasyonu.
  - Çoklu kullanıcı Interrupt kilidi (*"X Düzenliyor"* durumu) ve `livekit-client` v2 ses odası bağlantısı.
- [x] **Ses Yakalama Optimizasyonu (`audioCapture.ts`):**
  - Groq ücretsiz planı (`20 istek/dk`) için **4.5 saniyelik bağımsız tam WebM başlıklı** klipler + **Web Audio VAD sessizlik filtresi** (sessizlikte 0 istek).
- [x] **Sağ Panel Sadeleştirme & Dışa Aktarma (`App.tsx`, `ExportPanel.tsx`, `exportHelpers.ts`):**
  - Yalnızca **Transkript** ve **Dışa Aktar** sekmeleri; 4 dışa aktarma (**Tuval PNG**, **Mermaid PNG** [taint hatası çözüldü], **JSON**, **Mermaid `.mmd`**).
- [x] **Canlı Deploy & Doğrulama:** `https://grup6.solveline.com.tr` HTTPS üzerinden sıfır JS hatasıyla çalışıyor (`npm run build` 0 hata).

---

## 2. Bilinen Sorunlar ve Gözlemler

1. **Ad Soyad Placeholder'ı:** `JoinSessionModal.tsx` içinde şu an `"Örn: Tolga"` yazıyor; bunun yerine genel `"Ad Soyad"` yazmalı.
2. **Özel Oda Kodu Belirleme Eksik:** "Yeni Oda Oluştur" ekranında kullanıcı kendi özel oda kodunu yazamıyor (yalnızca backend'in rastgele ürettiği `WB-XXXX` geliyor).
3. **Katılımcı Listesi Görünürlüğü Zayıf:** `TopBar`'da yalnızca kişi sayısı (`👥 2`) görünüyor, isimler sadece hover tooltip'inde kalıyor. Çok cihazlı iş birliğini net göstermek için katılımcı isimleri/avatarları görünür olmalı.
4. **Diyagramda Ham Cümle & Tek Tip (`process`) Görünmesi (Frontend Hatası Değil):** Şu an sunucuda `USE_MOCK_AI=true` çalıştığı için mock servis söylenen her cümleyi özetlemeden `process` olarak ekliyor. Nihan & Naima'nın gerçek Claude `delta_service`'i devreye girince otomatik çözülecek.
5. **Üst Çubuktaki `v1, v2, v3` Göstergesi:** Bu düğüm sayısı değil, çakışma önleme ve Undo için **graf sürüm numarasıdır**; kafa karışıklığı yaratmaması için açıklayıcı tooltip (`"Graf sürümü (senkronizasyon & geri alma)"`) veya daha sade bir etiket verilebilir.
6. **Küçük Kozmetik Notlar:** `favicon.ico` 404 uyarısı ve kullanılmayan eski `JsonEditorPanel.tsx` + CodeMirror paketleri bundle'da duruyor.

---

## 3. Kalan İşler (Neler Yapılmalı — Öncelik Sırasıyla)

### Yüksek Öncelik
- [ ] **1. `JoinSessionModal.tsx` İyileştirmeleri:**
  - İsim alanının etiketini ve placeholder'ını **"Ad Soyad"** yap (`"Örn: Tolga"` kaldır).
  - "Yeni Oda Oluştur" sekmesine opsiyonel **"Özel Oda Kodu (boş bırakılırsa rastgele üretilir)"** input'u ekle ve `POST /api/sessions` gövdesinde `room_code` olarak gönder (Backend ile eşzamanlı).
- [ ] **2. Katılımcılar Paneli / Dropdown (`TopBar.tsx`):**
  - Üst çubuktaki `👥 N` butonunu tıklanabilir yap → açılan şık popover/listede odadaki tüm kişileri (`Ad Soyad`, renkli nokta, `(Sen)` etiketi ve o an düzenleyen kişi rozeti) göster.
- [ ] **3. Toplantı Özeti, Eylem Maddeleri & Solveline SMS Modalı (`SummaryExportModal.tsx`):**
  - `ExportPanel` veya `TopBar`'a **"Toplantıyı Bitir & Özetle"** butonu ekle (`POST /api/sessions/{id}/summary`).
  - Dönen `summary_md` ve `action_items` listesini modalda göster, Markdown indir ve **Solveline SMS ile Paylaş** butonu koy.
- [ ] **4. Simultane AI Durumu Göstergesi ("AI Analiz Ediyor..."):**
  - Backend'den tercüman tarzı tamponlu AI güncellemesi geldiğinde kullanıcıya tuval üzerinde küçük bir *"Konuşma analiz ediliyor..."* durum göstergesi sun.

### Orta Öncelik
- [ ] **5. Bas-Konuş (Push-to-Talk) & Web Speech API (`tr-TR`) Yedek Modu:**
  - Aynı masada/sahnede yan yana demo yaparken yankıyı önlemek için Bas-Konuş seçeneği + STT API kesintisi için tek tıkla tarayıcı `webkitSpeechRecognition` yedek anahtarı.
- [ ] **6. Temizlik:** `favicon.ico` ekle, kullanılmayan `JsonEditorPanel.tsx` ve `@uiw/react-codemirror` bağımlılıklarını temizle (build süresini ve bundle boyutunu düşürür).

### Final, Sunum & Kaptan Görevleri (Son 4–5 Saat)
- [ ] **7. Çoklu Cihaz Canlı Testi:** `USE_MOCK_AI=false` sonrası 2–3 farklı laptop/telefondan `https://grup6.solveline.com.tr` üzerinde canlı ses + gerçek Claude şema + Interrupt kilit + PNG/Mermaid/JSON dışa aktarma akışını doğrula.
- [ ] **8. Rapor ve Sunum Düzeltmeleri (`05_Whiteboard-Live_Sunum.pptx` & Rapor):**
  - Tüm `48 saat` ifadelerini **`36 saat`** yap (Slayt 1, Slayt 11).
  - Slayt 10 ekip görev dağılımını gerçek ekibe (Tolga [Kaptan], Özge, Naima, Nihan) göre güncelle.
  - Şartname Madde 6 gereği yapılmayacak **"görüntülü konuşma"** ve **"zihin haritası"** vaatlerini çıkar.
  - **Problem Tanımına Uygunluk (20 Puan) & Toplumsal Etki (10 Puan):** `%90+` veri trafiği/bant genişliği tasarrufu (`<5 KB` JSON delta) + **Afet/Kriz Koordinasyon Akışı** senaryosu + **6698 Sayılı KVKK** (ham ses saklanmaz, açık rıza, silme hakkı) + birincil kaynakça (Microsoft Work Trend Index 2023 & Buffer 2024) ekle.
- [ ] **9. Kök `README.md` Birleştirme (10 Puan):** Proje özeti, sistem mimarisi (Mermaid diyagramı), canlı ekran görüntüleri, kurulum adımları, test sonuçları ve benchmark metrikleriyle doldur.
- [ ] **10. Kod Dondurma, Sahne Provası & Yedek Video:**
  - Sunumdan en az 4 saat önce **Kod Dondurma (Feature Freeze)** uygula.
  - 2 sahne senaryosunu prova et: (1) **E-Ticaret Ödeme Akışı**, (2) **Afet/Kriz Koordinasyon Akışı** (canlı konuşma + sesli düzenleme + Interrupt draw.io düzenleme + özet/SMS/PNG dışa aktarma).
  - Sahne interneti/gürültü riskine karşı 2 dakikalık temiz **yedek demo videosu** kaydet.
