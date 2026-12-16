# FinOps Guard — Yerel n8n Telegram FinOps Botu (Ücretsiz)

Bu klasör, FinOps Guard için **sıfır maliyetli (\$0)**, tünelsiz/ngrok'suz, yerel Docker üzerinde çalışan **n8n Community Edition** yapılandırmasını ve tek birleşik Telegram bildirim/komut iş akışını ([telegram-finops-bot.json](telegram-finops-bot.json)) içerir.

> **Kapsam Notu (Rapor / Jüri İçin):** Bu bot tamamen **salt-okunur** olarak çalışır (AWS anahtarı veya GitHub yazma yetkisi gerektirmez). İşlem geçmişi ve maliyet özetleri GitHub Actions koşuları, PR `<!-- finops-guard -->` Infracost/P90 yorumları ve `/admin` `cost_snapshot.json` üzerinden ücretsiz okunur.
>
> **7/24 Bulut Bildirimleriyle Birlikte Kullanım:** GitHub Actions iş akışları (`pr.yml`, `deploy.yml`, `teardown.yml`, `nightly-teardown.yml`, `daily-anomaly.yml`) `TELEGRAM_BOT_TOKEN` ve `TELEGRAM_CHAT_ID` GitHub Secrets tanımlıysa **bilgisayarınız kapalıyken bile 7/24** otomatik bildirim gönderir. Yerel `n8n` botu ise bilgisayarınız açıkken `/durum`, `/24s`, `/hafta`, `/ay`, `/ozet` gibi **etkileşimli komutlar** ve haftalık/aylık özetler için tamamlayıcı olarak çalışır.

---

## Otomatik Bildirim Takvimi

| Zamanlama | Rapor | Neden Değerli? |
|---|---|---|
| **Her gece `01:00`** (İstanbul) | Son 24 Saat + Gece Yıkımı Teyidi | `23:30` `nightly-teardown.yml` koşusunun başarıyla bitip AWS `dev` ortamını temizlediğini teyit eder; başarısızsa uyarır. |
| **Her Pazartesi `09:00`** | Haftalık Rapor (Son 7 Gün) | Pazartesiden Pazartesiye toplam işlem, başarı oranı, engellenen PR sayısı ve önlenen potansiyel maliyet. |
| **Her ayın 1'i `09:05`** | Aylık Değerlendirme (Son 30 Gün) | Aylık genel FinOps özeti ve `/admin` bütçe doluluk oranı. |
| **Her 15 dakikada bir** | Proaktif Kritik Hata İzleyici *(Watchdog)* | Yalnızca **yeni** bir hata oluştuğunda (bütçe/PR kapısı engeli, dağıtım rollback'i veya gece yıkımı hatası) doğrudan GitHub bağlantısıyla anlık uyarı gönderir; aynı hatayı asla tekrarlamaz. |

---

## İnteraktif Telegram Komutları

Bot `getUpdates` polling (10 sn) ile yalnızca kendi `TELEGRAM_CHAT_ID` sohbetinden gelen komutlara yanıt verir:

- `/durum` — Genel sağlık rozeti, son dağıtım, 23:30 gece yıkımı teyidi ve anlık bütçe doluluk oranı
- `/24s` *(veya `/gunluk`)* — Son 24 saat raporu + başarısız koşu bağlantıları
- `/hafta` *(veya `/7g`)* — Son 7 gün (haftalık) raporu
- `/ay` *(veya `/30g`)* — Son 30 gün (aylık) raporu
- `/ozet` — 24s / 7g / 30g üç dönem birleşik özet
- `/yardim` *(veya `/start`)* — Komut ve takvim listesi

---

## 2 Dakikada Kurulum (Windows / PowerShell)

1. **`@BotFather`** ile ücretsiz bot açıp `TELEGRAM_BOT_TOKEN` alın, bota `/start` yazın ve `https://api.telegram.org/bot<TOKEN>/getUpdates` üzerinden `TELEGRAM_CHAT_ID` numaranızı öğrenin.
2. `n8n/.env` dosyasını oluşturup doldurun (`n8n/.env` `.gitignore` ile engellidir):
   ```powershell
   cd n8n
   Copy-Item .env.example .env
   # TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID alanlarını doldurun
   docker compose up -d --force-recreate
   ```
3. `http://127.0.0.1:5678` adresinde **Import from File...** ile `n8n/telegram-finops-bot.json` dosyasını içeri aktarın, **Save** edip **Publish / Active** yapın.
4. Eski bir akış (varsa) yüklüyse n8n arayüzünden silebilirsiniz; tek bu akış tüm zamanlı raporları ve komutları kapsar.

## Güvenlik ve Sır Kontrolü

- **Salt-okunur tasarım:** Hiçbir yıkım/değişiklik yetkisi veya AWS anahtarı taşımaz.
- **Sohbet kilidi:** Yalnızca `TELEGRAM_CHAT_ID` eşleşen kullanıcıya yanıt verir.
- **Sıfır gömülü sır:** JSON içinde hiçbir token veya credential ID bulunmaz; tüm değerler `$env.*` ile okunur.
