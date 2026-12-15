# Hafta 9: P90 Tahmininin PR Yorumuna ve Bütçe Kapısına Bağlanması

**Konu:** Hafta 6–7'de geliştirilen P90 maliyet üst sınırını gerçek Pull Request iş akışına entegre etmek, kural tabanlı tasarruf önerileri üretmek ve OPA bütçe kapısının `total`, `p90` veya `max` ölçütüyle karar vermesini sağlamak.

## Özet

Bu hafta (PR #27) `ml/forecast_pr.py` yazılarak `.github/workflows/pr.yml` içindeki `infracost` işine bağlandı. Artık her PR'da Infracost yorumunun yanında FinOps Guard'ın kendi P90 maliyet tablosu ve kural tabanlı tasarruf fikirleri yorum olarak paylaşılır (tekrar çalışmalarda aynı yorum güncellenir). Üretilen `p90MonthlyCost` alanı OPA bütçe politikasına aktarılır.

| Çıktı | Durum |
|---|---|
| `ml/forecast_pr.py` (P90 hesabı, tasarruf önerileri, Markdown yorum, JSON zenginleştirme) | Tamam |
| `policy/cost/budget.rego` içinde `gate: total \| p90 \| max` desteği | Tamam |
| `pr.yml` entegrasyonu ve aynı PR yorumunu güncelleme (`<!-- finops-guard -->`) | Tamam |
| `ml/test_forecast_pr.py` (13 birim testi) ve genişletilmiş `budget_test.rego` | Tamam |

## Nasıl Hesaplanır?

- **Fargate kalemleri (`aws_ecs_service`):** `statik Infracost maliyeti × ortamın benzetim P90 oranı`.
- **Diğer kaynaklar (ALB, RDS, vb.):** 7/24 çalıştıkları için `statik maliyet × (1 + other_headroom_percent / 100)` (varsayılan +%10).
- **Kapı seçimi (`finops-guard.yml → budget.gate`):**
  - `total`: Yalnızca Infracost statik tahmini.
  - `p90`: Yalnızca P90 üst sınırı.
  - `max`: İkisinden büyük olanı (varsayılan, güvenli taraf).
- **Tasarruf fikirleri:** ALB, NAT Gateway, RDS ve `dev` Fargate servisleri için kural tabanlı yaklaşık aylık tasarruf ($/ay) hesaplanıp en yüksek 3 öneri PR yorumuna eklenir.

## Karşılaşılan Sorunlar ve Çözümleri

| Sorun | Neden | Çözüm |
|---|---|---|
| `to_number("abc")` Conftest'te kural reddi yerine çalışma zamanı hatası fırlattı | OPA `to_number` sayı olmayan metinde hata üretir | `is_numeric_text(x)` regex doğrulaması eklendi (`^[0-9]+(\.[0-9]+)?$`); bozuk metin güvenli biçimde `deny` üretir |
