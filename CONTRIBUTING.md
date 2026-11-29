# Katkıda Bulunma Rehberi (Contributing)

**Whiteboard-Live** açık kaynaklı bir projedir ve hata bildirimleri, dokümantasyon iyileştirmeleri ile yeni özellik katkılarına açıktır.

---

## 1. Geliştirme Ortamını Hazırlama

1. Depoyu fork edin ve yerel makinenize klonlayın.
2. `.env.deploy.example` şablonunu kullanarak yerel `.env` dosyanızı oluşturun (`cp .env.deploy.example backend/.env`).
3. Yerel hızlı geliştirme için `STORAGE_MODE=memory`, `USE_MOCK_AI=true` ve `STT_PROVIDER=mock` değerlerini kullanabilirsiniz.
4. Backend ve Frontend kurulum adımları için [README.md](README.md) dosyasına bakın.

---

## 2. Dal (Branch) ve Commit Kuralları

- Doğrudan `main` dalı yerine açıklayıcı bir dal açın:
  - Yeni özellik: `feat/kisa-aciklama`
  - Hata düzeltmesi: `fix/kisa-aciklama`
  - Dokümantasyon: `docs/kisa-aciklama`
- Commit mesajlarında **Conventional Commits** standardını takip edin:
  - `feat(frontend): ...`
  - `fix(backend): ...`
  - `docs(api): ...`
  - `test(backend): ...`
  - `chore(infra): ...`

---

## 3. Göndermeden Önce Doğrulama Kontrol Listesi

Pull Request (PR) açmadan önce aşağıdaki kontrollerin geçtiğinden emin olun:

### Frontend
```bash
cd frontend
npm run build
```

### Backend
```bash
cd backend
USE_MOCK_AI=true STT_PROVIDER=mock STORAGE_MODE=memory python -m pytest tests/test_backend.py -v
```

### Güvenlik ve Gizlilik Kontrolü
- `.env`, `livekit.yaml`, API anahtarı, şifre veya kişisel veri içeren hiçbir dosyanın commit'e eklenmediğini `git status` ile doğrulayın.
- Yeni bir ortam değişkeni eklediyseniz yalnızca örnek şablon olarak `.env.deploy.example` dosyasına ekleyin.

---

## 4. Pull Request (PR) Süreci

- PR açıklamasında yapılan değişikliğin kapsamını, çözdüğü sorunu ve nasıl test edildiğini kısaca özetleyin.
- Mümkünse arayüz değişiklikleri için ekran görüntüsü ekleyin.
- Tüm katkılar projenin [MIT Lisansı](LICENSE) koşulları altında yayımlanır.
