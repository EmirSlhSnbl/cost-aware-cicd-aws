# FinOps Guard — Yerel n8n Orkestrasyonu ve Telegram Botu (Ücretsiz)

Bu klasör, FinOps Guard'a **insan onaylı (Human-in-the-Loop)** otomasyon ve **son 24 saat / 7 gün / 30 gün işlem + maliyet bildirimli Telegram botu** ekleyen, tamamen ücretsiz ve yerel Docker üzerinde çalışan **n8n Community Edition** yapılandırmasını ve 3 iş akışını içerir.

> **Kapsam Notu (Rapor / Jüri İçin):** Bu entegrasyon yerel Docker üzerinde çalışan, sıfır maliyetli (\$0) bir orkestrasyon prototipidir. Telegram botu `getUpdates` polling ile tünelsiz/ngrok'suz çalışır; maliyet verileri ek AWS API ücreti doğurmamak için GitHub Actions + PR Infracost/P90 yorumları + `cost_snapshot.json` üzerinden okunur.

---

## İçerdiği Akışlar

| Dosya | Tetikleyici | Ne Yapar? |
|---|---|---|
| **[telegram-finops-bot.json](telegram-finops-bot.json)** | 10 sn Telegram polling + Günlük (`09:00`), Haftalık (`Pzt 09:05`), Aylık (`Ayın 1'i 09:10`) + Elle Çalıştır | Yalnızca kendi `TELEGRAM_CHAT_ID`'nden gelen `/24s`, `/hafta`, `/ay`, `/ozet`, `/teardown`, `/yardim` komutlarına anında yanıt verir ve zamanlı rapor gönderir. Toplam işlem, engellenen PR, dağıtım/rollback, teardown sayısı, PR Infracost/P90 tahminleri, önlenen bütçe aşımı ve güncel `/admin` snapshot özetini sunar. |
| **[sabah-bakisi.json](sabah-bakisi.json)** | Her sabah `09:00` + Elle Çalıştır | Son 24 saatte başarısız PR/bütçe engeli, dağıtım hatası veya başarısız gece yıkımı varsa Telegram uyarısı gönderir; sorun yoksa sessiz kalır. |
| **[onayli-teardown.json](onayli-teardown.json)** | Webhook (`GET /webhook/finops-teardown`) | Token doğrulaması (**fail-closed** HTTP 403) + **iki aşamalı HTML onay sayfası** → onay düğmesine basılınca GitHub API ile `teardown.yml` (`confirm=destroy`) iş akışını tetikler. |

---

## 1. Ücretsiz Telegram Botu Açma (1 Dakika)

1. Telegram'da **`@BotFather`** sohbetini açın ve `/newbot` yazın.
2. Botunuza bir ad ve `..._bot` ile biten kullanıcı adı verin → BotFather'ın verdiği **`TELEGRAM_BOT_TOKEN`** değerini kopyalayın.
3. Yeni açtığınız bota Telegram'dan girip **`/start`** yazın (bu adım önemlidir, yoksa bot size mesaj atamaz).
4. Kendi `TELEGRAM_CHAT_ID` numaranızı öğrenmek için tarayıcıda şu adresi açın (`<TOKEN>` yerine kendi token'ınızı yazın):
   `https://api.telegram.org/bot<TOKEN>/getUpdates`  
   JSON çıktısındaki `"chat":{"id": 123456789}` sayısını kopyalayın.

---

## 2. Kurulum ve Çalıştırma (Windows / PowerShell)

1. `n8n/.env` dosyasını oluşturup doldurun (`n8n/.env` `.gitignore` ile engellidir, git'e girmez):
   ```powershell
   cd n8n
   Copy-Item .env.example .env
   ```
   `n8n/.env` içinde dolduracağınız alanlar:
   - `TELEGRAM_BOT_TOKEN` ve `TELEGRAM_CHAT_ID` (Telegram botu ve bildirimler için)
   - `TEARDOWN_APPROVAL_TOKEN` (Onaylı Teardown güvenliği için rastgele uzun parola)
   - `GITHUB_TOKEN` *(yalnızca Onaylı Teardown'ın `teardown.yml` tetiklemesi için gerekir: Fine-grained token → sadece bu depo → `Actions: Read and write`)*

2. n8n konteynerini başlatın (veya `.env` güncellediyseniz yeniden oluşturun):
   ```powershell
   docker compose up -d --force-recreate
   ```

3. `http://127.0.0.1:5678` adresinde **Import from File...** ile `telegram-finops-bot.json` (ve isterseniz `sabah-bakisi.json`, `onayli-teardown.json`) akışlarını içe aktarıp **Save** ve **Active / Publish** yapın.

---

## 3. Telegram Bot Komutları

Akış **Active** olduktan sonra Telegram'da kendi botunuza yazabilirsiniz (en geç 10 saniye içinde yanıt verir):

- `/yardim` veya `/start` — Komut menüsü
- `/24s` (veya `/gunluk`) — Son 24 saat işlem + PR maliyet tahmini + güncel bütçe
- `/hafta` (veya `/7g`) — Son 7 gün işlem + maliyet raporu
- `/ay` (veya `/30g`) — Son 30 gün işlem + maliyet raporu
- `/ozet` — 24s / 7g / 30g üç dönem birleşik özet + `/admin` snapshot
- `/teardown` — Güvenli iki aşamalı yerel AWS `dev` yıkım bağlantısı

## Güvenlik ve Sır Kontrolü

- Bot yalnızca `TELEGRAM_CHAT_ID` ile eşleşen sohbeti dinler; başka Telegram kullanıcılarının mesajlarını sessizce yok sayar.
- `n8n/.env` git'e girmez; tüm JSON akışları sıfır gömülü credential/token ile `$env.*` okur.
- n8n verisi Docker named volume (`finops_n8n_data`) içinde tutulur.

## Durdurma

```powershell
cd n8n
docker compose down
```
