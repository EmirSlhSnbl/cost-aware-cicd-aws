# Hafta 10: Gece Otomatik Kapatma ve Yapılandırılabilir Kaynak Korumaları

**Konu:** `dev` ortamında açık unutulan AWS kaynaklarının gece boyu fatura yazmasını önlemek (`nightly-teardown.yml`) ve yasaklı kaynak listesini Rego koduna dokunmadan `finops-guard.yml` üzerinden özelleştirilebilir kılmak.

## Özet

Bu hafta (PR #26 ve #29) iki önemli FinOps koruması eklendi:
1. **Gece otomatik yıkım (`.github/workflows/nightly-teardown.yml`):** Her gece saat 23:30 (İstanbul / 20:30 UTC) `terraform state list` ile çalışan kaynakları sayar; kaynak varsa `terraform destroy` ile temizler ve e-posta bildirimi atar. Demo günlerinde GitHub Variable `KEEP_DEV_UP = true` tanımlanarak güvenle duraklatılabilir.
2. **Yapılandırılabilir yasaklı kaynak korumaları (`policy/terraform/forbidden.rego`):** Varsayılan yasaklı liste korunurken `finops-guard.yml → guardrails.allowed_resource_types` ile belirli tiplere (ör. `aws_lb`) izin verilebilir veya `forbidden_resource_types` ile ek yasak eklenebilir.

| Çıktı | Durum |
|---|---|
| `.github/workflows/nightly-teardown.yml` (cron + `workflow_dispatch` + `KEEP_DEV_UP`) | Tamam |
| `policy/terraform/forbidden.rego` yapılandırılabilir izin/yasak listeleri | Tamam |
| `policy/terraform/forbidden_test.rego` (10 birim testi) | Tamam |
| Bütçe ihlal mesajlarında 2 ondalığa yuvarlama | Tamam |

## Alınan Kararlar ve Gerekçeleri

- **Aynı concurrency grubu:** `nightly-teardown.yml`, `deploy.yml` ve `teardown.yml` aynı `dev-environment` grubunu paylaşır; gece yıkımı ile canlı dağıtım asla çakışmaz.
- **Boş ortamda sessiz çalışma:** Yönetilen kaynak sayısı `0` ise `terraform destroy` ve başarı bildirimi atlanır; gereksiz e-posta gürültüsü oluşmaz.
- **Güvenli çakışma kuralı (`forbidden.rego`):** Açıkça `forbidden_resource_types` içine yazılan bir tip, `allowed_resource_types` içinde bulunsa bile yasak kalır; geçersiz (liste olmayan) yapılandırma yok sayılarak varsayılan korumalar sürer.
