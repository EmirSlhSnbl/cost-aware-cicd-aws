# FinOps Guard — Yerel n8n Orkestrasyonu (Ücretsiz)

Bu klasör, FinOps Guard'a **insan onaylı (Human-in-the-Loop)** otomasyon ve günlük özet bildirimleri ekleyen, tamamen ücretsiz ve yerel Docker üzerinde çalışan **n8n Community Edition** yapılandırmasını ve iki iş akışını içerir.

> **Kapsam Notu (Rapor / Jüri İçin):** Bu entegrasyon yerel Docker üzerinde çalışan bir orkestrasyon prototipidir. Onay bağlantısı (`localhost:5678`) yalnızca n8n konteyneri çalışan makinede geçerlidir; dışa açılacaksa ters vekil/tünel arkasında TLS + güçlü token ile korunmalıdır.

---

## İçerdiği İki Akış

| Dosya | Tetikleyici | Ne Yapar? |
|---|---|---|
| **[sabah-bakisi.json](sabah-bakisi.json)** | Her sabah `09:00` (İstanbul) + Elle Çalıştır | GitHub Actions son 24 saat koşularını çeker; başarısız PR/bütçe engeli, dağıtım hatası veya başarısız gece yıkımı (`nightly-teardown`) varsa ücretsiz **Telegram** bildirimi gönderir. Sorun yoksa sessiz kalır. |
| **[onayli-teardown.json](onayli-teardown.json)** | Webhook (`GET /webhook/finops-teardown`) | Token doğrulaması (**fail-closed**: `TEARDOWN_APPROVAL_TOKEN` boşsa veya yanlışsa HTTP 403) + **iki aşamalı onay sayfası** (link önizleme botlarının yanlışlıkla yıkım başlatmasını önler). Onay düğmesine basılınca GitHub API üzerinden `teardown.yml` iş akışını `confirm=destroy` ile tetikler ve isteğe bağlı Telegram teyidi yollar. |

---

## 3 Dakikada Kurulum (Windows / PowerShell)

1. **Ortam dosyasını oluşturun (`n8n/.env` git'e girmez):**
   ```powershell
   cd n8n
   Copy-Item .env.example .env
   ```
   `n8n/.env` dosyasını açıp doldurun:
   - `TEARDOWN_APPROVAL_TOKEN`: Güçlü rastgele bir metin (ör. PowerShell'de `[Guid]::NewGuid().ToString("N")`).
   - `GITHUB_TOKEN`: Yalnızca **Onaylı Teardown** için gerekir (`GitHub → Settings → Developer settings → Fine-grained tokens → sadece bu depo → Actions: Read and write`). *Sabah Bakışı* herkese açık depoda token olmadan da çalışır.
   - `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID`: İsteğe bağlı; ücretsiz Telegram bildirimi için `@BotFather` ile bot açıp doldurabilirsiniz.

2. **n8n'i başlatın (yalnızca `127.0.0.1:5678`):**
   ```powershell
   docker compose up -d
   ```
   Tarayıcıda `http://127.0.0.1:5678` adresini açıp ücretsiz yerel kurulum ekranını tamamlayın.

3. **Akışları içe aktarın:**
   - n8n arayüzünde **Workflows → Create Workflow → (sağ üst ⋮ menü) → Import from File** yoluyla önce `sabah-bakisi.json`, sonra `onayli-teardown.json` dosyasını seçip **Save** edin.
   - Akış JSON'larında hiçbir sabit parola veya credential ID bulunmaz; tüm değerler Docker ortam değişkenlerinden (`$env.*`) okunur.

---

## Canlı Test / Jüri Demosu

1. **Sabah Bakışı:** `FinOps Guard — Sabah Bakışı` akışını açıp **Execute workflow** düğmesine basın → GitHub Actions koşularının çekilip son 24 saatin analiz edildiğini canlı gösterin.
2. **Onaylı Teardown:** `FinOps Guard — Onaylı Teardown` akışını **Active** yapın ve tarayıcıda şu 3 senaryoyu gösterin:
   - **Yetkisiz istek:** `http://localhost:5678/webhook/finops-teardown` → **HTTP 403 Yetkisiz Erişim** (fail-closed kanıtı).
   - **İki aşamalı onay sayfası:** `http://localhost:5678/webhook/finops-teardown?token=<TOKEN>` → Kırmızı onay düğmeli güvenli HTML sayfası (henüz hiçbir şey silmez).
   - **Onay sonrası tetikleme:** Düğmeye tıklayın → `teardown.yml` (`confirm=destroy`) GitHub Actions'ta otomatik başlar.

## Güvenlik ve Sır Kontrolü

- `n8n/.env` dosyası kök `.gitignore` ile engellidir; yalnızca yer tutucu içeren `.env.example` depoya girer.
- n8n veritabanı ve şifreleme anahtarı depo klasörüne değil, Docker named volume (`finops_n8n_data`) içine yazılır.
- Yeni bir akış ihraç ederseniz commit etmeden önce içinde bot token, PAT veya e-posta kalmadığını kontrol edin.

## Durdurma

```powershell
cd n8n
docker compose down
```
