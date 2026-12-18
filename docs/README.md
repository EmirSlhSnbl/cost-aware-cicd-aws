# FinOps Guard: Proje Dokümantasyonu

**Yapay Zekâ Destekli, Maliyet Farkındalıklı CI/CD Platformu (AWS)**

Bu klasör, projenin haftalık geliştirme notlarını ve yeni projeler için kurulum rehberini içerir. Notlar, bitirme raporuna doğrudan aktarılabilecek biçimde yazılmıştır: her aşama için amaç, yapılanlar, alınan kararların gerekçesi, karşılaşılan hatalar ve çözümleri, kanıtlar ve bilinen sınırlamalar yer alır.

## Proje ne yapıyor?

Bulut maliyetleri genellikle para harcandıktan sonra, ay sonu faturası geldiğinde fark edilir. **FinOps Guard** bu sırayı tersine çevirir (**Shift-Left FinOps**): bir altyapı değişikliği (Pull Request) henüz `main` dalına birleştirilmeden önce aylık maliyet farkını (Infracost), gerçekçi P90 üst sınırını, tasarruf fikirlerini ve güvenlik/politika kurallarını otomatik olarak değerlendirir. Bütçe, etiket, yasaklı kaynak veya güvenlik kurallarını ihlal eden değişiklik birleştirilemez.

Dağıtım sonrasında ise ECS devre kesicisi + otomatik geri alma (rollback), her gece 23:30 otomatik `dev` temizliği, AWS'e bağlanmadan CI anlık görüntüsüyle çalışan `/admin` maliyet panosu, Medyan+MAD tabanlı günlük anomali tespiti ve gerçek fatura doğrulama araçları devrededir.

## Genel mimari

```text
Geliştirici ── PR açar ──► GitHub Actions (pr.yml / finops-guard.yml)
                              │
                              ├─ app        : ruff, pytest (≥%90 kapsama), Docker smoke, ml testleri
                              ├─ terraform  : OIDC plan rolü -> fmt, validate, plan -> Conftest
                              │               (etiket, yapılandırılabilir yasaklı kaynak, boyut)
                              ├─ infracost  : maliyet farkı -> P90 tahmini + tasarruf önerisi -> OPA bütçe kapısı
                              └─ security   : Checkov (Terraform katı mod), Trivy (Docker CVE)
                                    │
                                    └─► notify-telegram (4 kapı sonrası):
                                        AI FinOps & PR Danışmanı (hata teşhisi + çözüm) -> PR yorumu + 7/24 Telegram

   4 zorunlu kontrolün tamamı yeşil olmadan main dalına birleştirme yapılamaz.

main dalına birleşince (deploy.yml):
   cost_snapshot (/admin) ─► ECR (sha-<7>) ─► terraform apply ─► /health & /version
                                                                     └─ hata -> otomatik rollback

Dağıtım sonrası, Zamanlanmış İzleme & Şablonlaştırma:
   nightly-teardown.yml (23:30 TR) · daily-anomaly.yml (09:00 TR AWS + Medyan/MAD + Telegram) · workflow_call + bootstrap.ps1 · yerel n8n Telegram Bot ($0)
```

## Rehberler ve Haftalık Notlar

- **Yeni Projeye Kurulum Rehberi:** [kurulum-rehberi.md](kurulum-rehberi.md) (`workflow_call`, `solo`/`startup`/`enterprise` ön ayarları, `scripts/bootstrap.ps1`)
- **Geliştirici Canlı CI/CD Kokpiti:** [../dev-console/README.md](../dev-console/README.md) (yerel `http://127.0.0.1:5055` SSE arayüzü, 5 kapı yan yana, anlık adım açıklamaları ve ham log hata teşhis motoru)
- **Yerel n8n Telegram FinOps Botu:** [../n8n/README.md](../n8n/README.md) (`01:00` günlük, Pazartesi haftalık, aylık, 15 dk hata izleyicisi ve `/durum`, `/24s`, `/hafta`, `/ay`, `/ozet` komutları)

| Hafta | Konu | Durum | Belge |
|---|---|---|---|
| 1 | AWS hesap güvenliği, bütçe alarmı, Flask uygulaması, Docker | ✅ Tamam | [hafta-1.md](hafta-1.md) |
| 2 | Terraform, uzak S3 state, GitHub OIDC rolleri, dev ortamı (VPC, ECR, ECS Fargate) | ✅ Tamam | [hafta-2.md](hafta-2.md) |
| 3 | Pull request iş akışı, Infracost maliyet yorumu, sayısal ID'li OIDC, Ruleset | ✅ Tamam | [hafta-3.md](hafta-3.md) |
| 4 | Politika kuralları (Conftest/OPA), Checkov, Trivy, 4 demo PR | ✅ Tamam | [hafta-4.md](hafta-4.md) |
| 5 | Sertleştirilmiş uygulama, otomatik dağıtım, sağlık testi, rollback, teardown | ✅ Tamam | [hafta-5.md](hafta-5.md) |
| 6–7 | Veri katmanı, Fargate maliyet benzetici, yük/metrik toplama, P90 model karşılaştırması | ✅ Tamam | [hafta-6-7.md](hafta-6-7.md) |
| 8 | `finops-guard.yml` yapılandırılabilir bütçe, Kitap Durağı sitesi, ALB/RDS/storage bayrakları | ✅ Tamam | [hafta-8.md](hafta-8.md) |
| 9 | P90 tahmininin PR yorumuna ve OPA bütçe kapısına (`gate: max`) bağlanması, tasarruf fikirleri | ✅ Tamam | [hafta-9.md](hafta-9.md) |
| 10 | Gece otomatik kapatma (`nightly-teardown.yml`) ve yapılandırılabilir kaynak korumaları | ✅ Tamam | [hafta-10.md](hafta-10.md) |
| 11 | Sıfır-izinli `/admin` maliyet panosu ve CI `cost_snapshot.json` üretimi | ✅ Tamam | [hafta-11.md](hafta-11.md) |
| 12 | Günlük maliyet anomalisi tespiti (Medyan+MAD, burn-rate) ve gerçek fatura doğrulama | ✅ Tamam | [hafta-12.md](hafta-12.md) |
| 13 | Salt-okunur AI Maliyet Danışmanı (prompt injection ve halüsinasyon filtreli) | ✅ Tamam | [hafta-13.md](hafta-13.md) |
| 14 | Şablonlaştırma (`workflow_call`, `templates/`, `bootstrap.ps1`), sıfırdan depoda canlı test ve yerel `n8n` Telegram Botu | ✅ Tamam | [hafta-14.md](hafta-14.md) |

## Kullanılan araçlar ve sürümler

| Araç | Sürüm | Nerede |
|---|---|---|
| Terraform | 1.10.5 (CI), en az 1.10 | Altyapı kodu (`terraform/`) |
| AWS provider | `~> 6.0` | Terraform modülleri |
| Python, Flask, Gunicorn, Boto3 | 3.12, 3.0.3, 22.0.0, 1.45.3 | SprintFlow SaaS (`app/` — DynamoDB+S3) ve ML katmanı (`ml/`) |
| Docker taban imajı | `python:3.12-slim` | Multi-stage, non-root (`appuser`) |
| GitHub Actions | `checkout@v4`, `setup-python@v5`, `setup-terraform@v3`, `configure-aws-credentials@v4` | CI/CD ve `workflow_call` şablonu |
| Infracost | `infracost/actions/setup@v3` | Statik maliyet tahmini ve PR diff yorumu |
| Conftest (OPA) | v0.56.0 | Bütçe ve Terraform plan politikaları (`policy/`) |
| Checkov | `bridgecrewio/checkov-action@v12` | Terraform güvenlik taraması (`.checkov.yaml`) |
| Trivy | v0.70.0 (SHA256 doğrulamalı) + `trivy-action@v0.36.0` | Docker imaj zafiyet taraması |
| AI FinOps & PR Danışmanı | Anthropic `claude-haiku-5-5` (`ml/advisor.py`) | 4 kapı sonrası maliyet + hata teşhisi + PR özeti (`fail-open`) |
| 7/24 İzleme & Bildirim | `daily-anomaly.yml`, `ml/collect_cost.py`, `ml/notify_telegram.py`, yerel `n8n` | Sabah 09:00 canlı AWS + anomali ve her olayda proaktif Telegram |

## Temel kavramlar sözlüğü

| Kavram | Açıklama |
|---|---|
| **FinOps** | Bulut harcamalarını mühendislik, finans ve iş tarafının birlikte yönettiği disiplin |
| **Shift-Left FinOps** | Maliyet kontrolünü ay sonu faturasından kod inceleme (PR) anına çekmek |
| **IaC (Infrastructure as Code)** | Altyapıyı elle değil kodla tanımlamak (Terraform) |
| **Policy as Code** | Bütçe ve mimari kurallarını test edilebilir kod olarak yazmak (OPA/Rego) |
| **Fail-Closed / Fail-Open** | Belirsizlikte güvenli tarafta durup engelleme (OPA bütçe) / yalnızca bilgi verip engellememe (AI Danışman) |
| **OIDC** | GitHub'ın AWS'e kalıcı anahtar olmadan geçici JWT kimliğiyle bağlanması |
| **P90 Üst Sınırı** | Gerçekçi kullanımda aylık faturanın %90 olasılıkla aşmayacağı tutar |
| **MAD (Median Absolute Deviation)** | Uç değerlere dayanıklı yayılım ölçüsü (çok günlük maliyet sızıntılarını yakalamak için) |
