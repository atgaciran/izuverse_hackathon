# Frontend Session Takip Dosyası — Whiteboard-Live

**Sorumlu:** Tolga (Takım Kaptanı — Frontend + Backend Destek)  
**Çalışma Klasörü:** `izuverse_hackathon/frontend/`  
**Referanslar:** `frontend_sistem_mimarisi.md`, `entegrasyon_analizi.md`

---

## 1. Tamamlanan İşler

- [x] **Proje İskeleti & Açık Tema:** Vite + React 19 + TypeScript + Tailwind CSS v4 (temiz açık tema, mor kaldırıldı) + `react-icons` + `Dockerfile` & `nginx.conf`.
- [x] **React Flow + Dagre Tuvali (`WhiteboardCanvas.tsx`, `layoutDagre.ts`):**
  - `@xyflow/react` + `@dagrejs/dagre` (React Flow v12 `node.measured` dinamik boyutlarıyla doğru merkez → sol üst köşe dönüşümü).
  - MiniMap ve sağ alttaki "React Flow" yazısı kaldırıldı.
- [x] **draw.io Tarzı Görsel Düzenleme (Sadece Interrupt Modunda Aktif):**
  - `ShapePalette.tsx` (6 şekil tipi: sürükle-bırak veya tıkla ekle; `LIVE` modda kilitli).
  - `CustomNodes.tsx` (sade düğümler — isim rozeti kaldırıldı; çift tıkla yerinde metin düzenleme; 4 yönlü bağlantı noktaları).
  - `SelectionInspector.tsx` (seçili kutu başlık/açıklama/tip/silme ve seçili bağlantı etiketi/animasyon/silme).
  - `Delete` / `Backspace` ile silme ve `TopBar.tsx`'te **Interrupt (Düzenle) → Kaydet ve Devam Et / İptal / Hizala / Geri Al**.
- [x] **Sağ Panel Sadeleştirme & Dışa Aktarma (`App.tsx`, `ExportPanel.tsx`, `exportHelpers.ts`):**
  - JSON sekmesi ve Mermaid kod önizlemesi kaldırıldı; sağ panel yalnızca **Transkript** ve **Dışa Aktar** sekmelerinden oluşuyor.
  - 4 dışa aktarma seçeneği çalışıyor: **Tuvali PNG İndir**, **Mermaid Diyagramını PNG İndir** (taint hatası düzeltildi), **JSON İndir**, **Mermaid (.mmd) İndir**.
- [x] **Veri Sözleşmesi & Servis İskeletleri:** `types/graph.ts`, `types/ws.ts`, `patchApplier.ts`, `useWhiteboardStore.ts`, `wsClient.ts`, `audioCapture.ts`, `api.ts` Backend ile tek JSON sözleşmesinde hizalandı (`npm run build` **0 hata**).

---

## 2. Kalan İşler (Tolga Eylem Listesi)

### Yüksek Öncelik (Çoklu Cihaz Canlı Çalışma İçin Zorunlu)
- [ ] **1. Oda Oluştur / Odaya Katıl Giriş Ekranı (`JoinSessionModal.tsx`) + KVKK Onayı:**
  - Açılışta kullanıcıdan **Ad** + **Oda Kodu (`WB-XXXX`)** veya **"Yeni Oda Oluştur"** (`POST /api/sessions`) iste.
  - URL query desteği ekle (`?room=WB-4821` linkiyle gelen kullanıcı oda kodunu otomatik doldursun).
  - Şartname Madde 7 gereği *"Sesin yalnızca anlık işlendiğini ve saklanmadığını"* belirten **KVKK Mikrofon Onay Kutusu** koy.
- [ ] **2. Canlı WebSocket Bağlantısını Store ve UI'a Bağlama:**
  - `wsClient.ts` bağlantısını oda seçildiğinde otomatik başlat (`useWhiteboardStore` veya `App.tsx`).
  - Sunucudan gelen event'leri store'a işle:
    - `state_sync` → tuval, versiyon, mod, katılımcılar ve transkriptleri güncelle.
    - `transcript_added` → sağdaki `TranscriptPanel`'e ekle.
    - `graph_patch` → `applyIncomingPatch` ile tuvali titremeden büyüt.
    - `session_paused` → üst çubukta kilit sahibini göster; kilit başka kullanıcıdaysa kendi Interrupt butonunu pasif yap.
    - `error` → ekranda temiz toast/uyarı göster (ör. `LOCK_CONFLICT`).
  - İstemciden giden aksiyonları bağla:
    - `TopBar`: **Interrupt** → `interrupt_start`, **Kaydet ve Devam Et** → `interrupt_resume(graph, base_version)`, **İptal** → `interrupt_cancel`, **Geri Al** → `undo_request`.
    - `TopBar`: **Mikrofon Aç** → yakalanan `audio_chunk`'ları `wsClient.send(...)` ile gönder.
    - `TranscriptPanel`: metin kutusundan gönderilen cümleyi `wsClient.send({ type: 'transcript_input', text })` ile gönder.
- [ ] **3. LiveKit Ses Odası Entegrasyonu (`livekit-client`):**
  - `npm install livekit-client` ekle.
  - Odaya katılınca Özge'nin `POST /api/livekit/token` ucundan token alıp `wss://grup6.solveline.com.tr/livekit` ses odasına bağlan (farklı cihazlar birbirini duyabilsin).
  - Sahnede yan yana test için **Bas-Konuş (Push-to-Talk)** / **Sürekli Dinleme** anahtarı ekle.

### Orta Öncelik (Demo Etkisi & Jüri Puanı)
- [ ] **4. Tarayıcı Web Speech API (`tr-TR`) Yedek (Fallback) Modu:**
  - `audioCapture.ts` içine tek tıkla açılabilen `webkitSpeechRecognition` (`lang = 'tr-TR'`) fallback'i ekle; STT API kesilirse metni doğrudan `transcript_input` olarak göndersin.
- [ ] **5. Toplantı Özeti, Eylem Maddeleri & Solveline SMS Modalı (`SummaryExportModal.tsx`):**
  - `ExportPanel` veya `TopBar`'a **"Toplantıyı Bitir & Özetle"** butonu ekle (`POST /api/sessions/{id}/summary`).
  - Dönen `summary_md` ve `action_items` listesini şık bir modalda göster, Markdown olarak indirme ve **Solveline SMS ile Paylaş** butonu koy.
- [ ] **6. Bağlantı Durumu & Katılımcı Listesi Göstergesi:**
  - `TopBar`'da bağlı katılımcı sayısı/isimleri (ör. `Tolga, Özge, Naima`) ve WebSocket `Bağlı / Yeniden Bağlanıyor` göstergesi.
- [ ] **7. Kullanılmayan Dosya Temizliği:**
  - JSON sekmesi kaldırıldığı için artık kullanılmayan `JsonEditorPanel.tsx` ve CodeMirror paketleri isteğe bağlı temizlenebilir (bundle boyutunu küçültür).
