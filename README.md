# FinOps Guard

**Yapay zekâ destekli, maliyet farkındalıklı CI/CD platformu (AWS & Terraform)**

[![PR checks](https://github.com/EmirSlhSnbl/cost-aware-cicd-aws/actions/workflows/pr.yml/badge.svg)](https://github.com/EmirSlhSnbl/cost-aware-cicd-aws/actions/workflows/pr.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Beykoz Üniversitesi, Mühendislik ve Mimarlık Fakültesi bitirme projesi (2026).

> Bulutta bir ayarı değiştirdiğinizde faturanın ne kadar artacağını ay sonunda değil, **değişikliği yaptığınız anda (Pull Request)** görün. Bütçeyi veya mimari kuralları aşan değişiklik birleştirilmeden otomatik olarak durdurulur.

*English summary: FinOps Guard is an AI-assisted Shift-Left FinOps CI/CD platform for AWS and Terraform. On every pull request it computes the monthly cost diff (Infracost), predicts a P90 upper bound with savings tips, runs a read-only hallucination-filtered AI cost advisor, enforces configurable OPA/Conftest budget and guardrail policies, and scans infrastructure and container images (Checkov, Trivy). After merge it deploys to ECS Fargate with health checks, automatic rollback, a zero-IAM `/admin` cost dashboard, and nightly dev teardown—and can be adopted by any repository via a reusable GitHub Actions workflow (`workflow_call`) and `scripts/bootstrap.ps1`.*

---

## İçindekiler

1. [Problem](#problem)
2. [Nasıl çalışır](#nasıl-çalışır)
3. [Proje durumu](#proje-durumu)
4. [Özellikler](#özellikler)
5. [Depo yapısı](#depo-yapısı)
6. [Yeni bir projeye kurulum (Şablon)](#yeni-bir-projeye-kurulum-şablon)
7. [Bu deponun kurulumu](#bu-deponun-kurulumu)
8. [Kullanım ve kanıtlanan demo senaryoları](#kullanım-ve-kanıtlanan-demo-senaryoları)
9. [Yapılandırma (`finops-guard.yml`)](#yapılandırma-finops-guardyml)
10. [Yapay zekâ, tahmin ve anomali katmanı](#yapay-zekâ-tahmin-ve-anomali-katmanı)
11. [Güvenlik](#güvenlik)
12. [Maliyet uyarısı](#maliyet-uyarısı)
13. [Testler](#testler)
14. [Sınırlılıklar](#sınırlılıklar)

---

## Problem

Bulut esnektir; ancak bu esneklik, tek bir yapılandırma satırının (örneğin bir Fargate görevinin vCPU/bellek değeri, görev sayısı veya yanlışlıkla eklenen bir NAT Gateway/RDS) aylık faturayı katlayabilmesi anlamına gelir. Fatura çoğu zaman ay sonunda fark edilir; değişikliği yapan geliştirici ile sonucu gören ekip arasında haftalar geçer.

**FinOps Guard** bu geri bildirim gecikmesini kapatır (**Shift-Left FinOps**): maliyet tahminini, bütçe kapısını ve güvenlik kontrollerini değişikliğin yapıldığı ana (Pull Request) taşır.

## Nasıl çalışır

```mermaid
flowchart LR
    A[Geliştirici PR açar] --> B[app: Ruff + Pytest ≥%90 + Docker smoke + ML test]
    A --> C[terraform: OIDC plan + OPA etiket/yasak/boyut]
    A --> D[infracost: Fark + P90 + OPA bütçe kapısı]
    A --> E[security: Checkov + Trivy]
    B & C & D & E --> F[AI FinOps & PR Danışmanı + 7/24 Telegram özeti]
    B & C & D & E -->|4/4 yeşil değil| X[Ruleset: Merge engellenir]
    B & C & D & E -->|4/4 yeşil| G[Merge → main]
    G --> H[deploy.yml: /admin snapshot + ECR push + ECS Fargate]
    H --> J{Sağlık & sürüm testi}
    J -- başarılı --> K[Telegram & E-posta + Çalışan servis]
    J -- başarısız --> L[ECS Circuit Breaker + Terraform Rollback + Telegram]
    K -. 23:30 TR .-> M[nightly-teardown.yml: terraform destroy]
    K -. 09:00 TR .-> N[daily-anomaly.yml: AWS kaynak + Medyan/MAD + Telegram]
```

Örnek: demo PR'larında görev boyutu artırıldığında Infracost tahmini **10,36 $ → 244,55 $ (+%2.260)** olmuş, 30 $'lık `solo` bütçe politikası birleştirmeyi merge öncesi otomatik engellemiştir.

## Proje durumu

| Hafta | Alan | Durum |
|---|---|---|
| 1 | AWS güvenlik temeli, bütçe alarmı, Flask uygulaması, multi-stage Docker | ✅ Tamamlandı |
| 2 | Modüler Terraform altyapısı (`network`, `ecr`, `ecs`) ve GitHub OIDC (`plan`/`apply`) | ✅ Tamamlandı |
| 3 | PR iş akışı, Infracost maliyet yorumu, sayısal ID'li OIDC, `main` Ruleset | ✅ Tamamlandı |
| 4 | OPA/Conftest bütçe ve Terraform politikaları, Checkov, Trivy, 4 demo PR | ✅ Tamamlandı |
| 5 | Otomatik dağıtım (`deploy.yml`), sağlık/sürüm testi, otomatik rollback, `teardown.yml` | ✅ Tamamlandı |
| 6–7 | Maliyet benzetici, yük/CloudWatch metrik araçları ve P90 tahmin modelleri (`ml/`) | ✅ Tamamlandı |
| 8 | `finops-guard.yml` yapılandırılabilir bütçe, Kitap Durağı sitesi, ALB/RDS/S3+DynamoDB anahtarları | ✅ Tamamlandı |
| 9 | P90 tahmininin PR yorumuna ve bütçe kapısına (`gate: max`) bağlanması, tasarruf önerileri | ✅ Tamamlandı |
| 10 | Gece otomatik kapatma (`nightly-teardown.yml`) ve yapılandırılabilir yasaklı kaynak korumaları | ✅ Tamamlandı |
| 11 | Sıfır-izinli `/admin` maliyet panosu ve CI `cost_snapshot.json` üretimi | ✅ Tamamlandı |
| 12 | Günlük anomali tespiti (Medyan+MAD, burn-rate) ve gerçek fatura doğrulama (`anomaly.py`, `validate.py`) | ✅ Tamamlandı |
| 13 | Salt-okunur, prompt-injection ve halüsinasyon filtreli AI Maliyet Danışmanı (`advisor.py`) | ✅ Tamamlandı |
| 14 | Şablonlaştırma (`workflow_call`, `templates/`, `bootstrap.ps1`), sıfırdan depoda canlı test ve yerel `n8n` Telegram FinOps Botu | ✅ Tamamlandı |
| Canlı Startup | **SprintFlow** Mini-SaaS (`ALB + ECS Fargate + DynamoDB + S3`, en az yetkili Task Role) ve yerel **Geliştirici Canlı CI/CD Kokpiti (`dev-console/`)** | ✅ Tamamlandı |

## Özellikler

**Maliyet kontrolü ve politika**
- Her PR'da Infracost ile önce/sonra aylık maliyet farkı yorumu ve FinOps Guard P90 üst sınır tablosu + kural tabanlı tasarruf önerileri.
- `finops-guard.yml` ile politika koduna dokunmadan profil (`solo`, `startup`, `enterprise`), ortam, bütçe tavanı, `block`/`warn` modu, kapı ölçütü (`total`/`p90`/`max`), artış yüzdesi ve yasaklı kaynak istisnaları yönetimi.
- Fail-closed OPA/Conftest bütçe ve Terraform plan kuralları (`tags`, `forbidden`, `sizing`) ve 41 Rego birim testi.

**Güvenlik**
- AWS'ye kalıcı anahtar olmadan GitHub OIDC ile bağlanma; sayısal GitHub owner/repo ID'sine kilitli ayrı `plan` (salt-okunur) ve `apply` (`main`) rolleri.
- Checkov ile katı mod (`soft_fail: false`) Terraform taraması ve `.checkov.yaml` içinde gerekçeli risk kabulleri.
- Trivy (SHA256 doğrulamalı kurulum) ile CRITICAL/HIGH Docker imaj taraması; root olmayan (`appuser`) multi-stage imaj.
- `main` dalında 4 zorunlu Ruleset denetimi: `app`, `terraform`, `infracost`, `security`.

**Dağıtım, güvenilirlik ve maliyet sızıntısı koruması**
- Değişmez `sha-<7>` ECR imaj etiketleri, ECS devre kesicisi (circuit breaker), `/health` + `/version` duman testi ve hatalı sürümde otomatik önceki sürüme rollback.
- Her gece 23:30 (İstanbul) çalışan `nightly-teardown.yml` ile unutulan `dev` kaynaklarının otomatik silinmesi (`KEEP_DEV_UP=true` ile demo duraklatması) ve elle onaylı `teardown.yml`.
- AWS'e bağlanmadan CI anlık görüntüsüyle çalışan Basic Auth korumalı `/admin` maliyet panosu.

**Yapay zekâ ve analitik**
- Benzetilmiş fatura verisiyle kalibre edilmiş P90 oran-kantil tahmini ve kural tabanlı tasarruf fikirleri (`ml/forecast_pr.py`).
- Salt-okunur, araçsız, prompt-injection korumalı ve tüm dolar tutarlarını doğrulayan **AI FinOps & PR Danışmanı** (`ml/advisor.py`) — 4 kapı bittikten sonra çalışır, kırılan kapı varsa nedenini ve çözüm adımlarını Türkçe özetleyip hem PR yorumuna hem Telegram'a basar; asla PR engellemez.
- AWS Cost Explorer CSV verisinde Medyan + MAD anomali tespiti, ay sonu burn-rate projeksiyonu (`ml/anomaly.py`) ve gerçek fatura karşılaştırması (`ml/validate.py`).

**Yeniden kullanılabilir şablon, canlı kokpit ve Telegram bildirimleri**
- Herhangi bir AWS + Terraform deposundan tek blokla çağrılabilen `.github/workflows/finops-guard.yml` (`workflow_call`), `templates/` profil ön ayarları ve tek komutluk `scripts/bootstrap.ps1`.
- **Geliştirici Canlı CI/CD Kokpiti (`dev-console/`):** Harici paket gerektirmeyen (%100 Python stdlib, \$0) yerel SSE arayüzü (`http://127.0.0.1:5055`). 4 kapı + Telegram kapısını yan yana gösterir, her adımın ne yaptığını anlık Türkçe açıklar, ETag (`304`) ile GitHub API kotasını korur, hata anında ham log + kök neden + kopyalanabilir çözüm komutu ve masaüstü/toast bildirimi üretir.
- **Günlük anomali, burn-rate ve 7/24 proaktif Telegram bildirimleri (`.github/workflows/daily-anomaly.yml`, `ml/collect_cost.py`, `ml/notify_telegram.py`):** Bilgisayar kapalıyken bile GitHub Actions üzerinden her PR'da (4 kapı + maliyet/P90), her AWS dağıtım/rollback'te, her gece yıkımında ve her sabah `09:00` (TR) canlı AWS kaynak + Cost Explorer anomali kontrolünde otomatik Telegram bildirimi gönderir (`TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` tanımlı değilse `fail-open` atlar).
- Sıfır maliyetli (\$0), tünelsiz/ngrok'suz yerel Docker **n8n Telegram FinOps Botu** (`n8n/telegram-finops-bot.json`): etkileşimli `/durum`, `/24s`, `/hafta`, `/ay`, `/ozet` komutları ve yerel zamanlı özetler.

## Depo yapısı

```text
.
├── .github/
│   ├── CODEOWNERS             # Politika, bütçe ve workflow değişiklikleri için sahip incelemesi
│   └── workflows/
│       ├── pr.yml                 # PR denetimleri (app, terraform, infracost, security) + AI PR danışmanı + Telegram
│       ├── finops-guard.yml       # Başka depolar için yeniden kullanılabilir workflow (workflow_call)
│       ├── deploy.yml             # main'e merge sonrası /admin snapshot, ECR, ECS, sağlık testi, rollback + Telegram
│       ├── teardown.yml           # Elle onaylı ("destroy") dev ortamı temizliği + Telegram
│       ├── nightly-teardown.yml   # Her gece 23:30 TR otomatik dev ortamı yıkımı + Telegram
│       └── daily-anomaly.yml      # Her sabah 09:00 TR canlı AWS kaynak + Cost Explorer anomali/burn-rate + Telegram
├── app/                       # SprintFlow Startup Mini-SaaS (Flask, DynamoDB+S3 / bellek, /admin, Dockerfile, 60 test, %99,5 kapsama)
├── dev-console/               # Yerel ($0, stdlib) Geliştirici Canlı CI/CD Kokpiti (SSE, 5 kapı yan yana, hata teşhis motoru)
├── terraform/
│   ├── bootstrap/             # S3 remote state, OIDC sağlayıcısı ve plan/apply rolleri
│   ├── modules/               # network, ecr, ecs (Task Role destekli) + alb, rds, storage (S3 + DynamoDB)
│   └── envs/dev/              # dev ortamı (yalın startup: ALB + ECS Fargate + DynamoDB + S3 + en az yetkili Task Role)
├── policy/
│   ├── cost/                  # OPA bütçe politikası (budget.rego) ve 23 birim testi
│   └── terraform/             # tags, forbidden, sizing politikaları ve 18 birim testi
├── ml/                        # pricing, simulate, forecast_pr, anomaly, collect_cost, notify_telegram, advisor (119 test)
├── templates/                 # solo / startup / enterprise finops-guard.yml ön ayarları + caller-pr.yml
├── scripts/
│   └── bootstrap.ps1          # Yeni projeye tek komutluk kurulum betiği (-DryRun, -ShowOidcIds, -SetupGitHub)
├── n8n/                       # Yerel Docker n8n + salt-okunur $0 Telegram FinOps Botu (telegram-finops-bot.json)
├── docs/                      # Hafta 1–14 geliştirme notları ve kurulum-rehberi.md
├── finops-guard.yml           # Politika ve tahmin yapılandırması
├── .checkov.yaml              # Gerekçeli Checkov risk kabulleri
└── .trivyignore               # Geçici CVE kaydı
```

## Yeni bir projeye kurulum (Şablon)

Başka bir AWS + Terraform deposuna FinOps Guard'ı tek komutla kurmak için:

```powershell
# Önce ne yapacağını görmek için:
.\scripts\bootstrap.ps1 -TargetDir C:\dev\yeni-proje -Profile solo -TerraformDir terraform/envs/dev -DryRun

# Kurulumu uygula (finops-guard.yml + .github/workflows/finops-guard.yml üretir):
.\scripts\bootstrap.ps1 -TargetDir C:\dev\yeni-proje -Profile solo -TerraformDir terraform/envs/dev
```

Ayrıntılı adımlar, manuel `workflow_call` kullanımı, OIDC kurulumu ve sorun giderme için **[docs/kurulum-rehberi.md](docs/kurulum-rehberi.md)** dosyasına bakın.

> Bu şablon, sıfırdan oluşturulan `EmirSlhSnbl/finops-guard-deneme` deposunda canlı test edilmiştir: ucuz PR (#1) 18 saniyede yeşil geçerken, 5 görevli Fargate PR'ı (#2, +234 $ → 244,55 $/ay) 21 saniyede 30 $ `solo` kapısına takılarak engellenmiştir.

## Bu deponun kurulumu

> Bu depo bir AWS hesabına bağlanır. Yanlış yapılandırma ücret doğurabilir; önce [Maliyet uyarısı](#maliyet-uyarısı) bölümünü okuyun.

**Önkoşullar:** AWS hesabı (bütçe uyarısı açık), GitHub hesabı, Terraform ≥ 1.10, Python 3.12, Docker, Infracost hesabı (ücretsiz API anahtarı).

1. Depoyu çatallayın ya da kopyalayın.
2. `terraform/bootstrap` ile S3 state bucket'ını ve OIDC rollerini (`plan`/`apply`) oluşturun. Rol güven ilkeleri GitHub `sub` kimliğini **sayısal owner/repo ID** ile doğrular (`.\scripts\bootstrap.ps1 -ShowOidcIds` ile öğrenebilirsiniz).
3. GitHub deposunda şunları tanımlayın:

   | Tür | Ad | Açıklama |
   |---|---|---|
   | Repository **Variable** | `AWS_PLAN_ROLE_ARN` | PR'larda kullanılan salt-okunur plan rolü |
   | Repository **Variable** | `AWS_APPLY_ROLE_ARN` | `main` için apply rolü |
   | Repository **Secret** | `INFRACOST_API_KEY` | Infracost API anahtarı |
   | Repository **Secret** | `ANTHROPIC_API_KEY` | *(İsteğe bağlı)* AI Maliyet Danışmanı için |
   | Repository **Secret** | `MAIL_USERNAME` / `MAIL_APP_PASSWORD` | *(İsteğe bağlı)* Dağıtım/yıkım/anomali e-posta bildirimi |
   | Repository **Secret** | `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | *(İsteğe bağlı)* 7/24 proaktif PR, dağıtım, teardown ve sabah AWS/anomali Telegram bildirimleri |

4. `main` dalı için bir Ruleset oluşturun ve dört denetimi zorunlu kılın: `app`, `terraform`, `infracost`, `security`.
5. İlk PR'ı açın; Infracost, P90 ve bütçe kapısı otomatik çalışır.

## Kullanım ve kanıtlanan demo senaryoları

| Senaryo | Değişiklik | Gözlenen Sonuç |
|---|---|---|
| **1. Bütçe aşımı** | `desired_count = 5`, 1 vCPU / 4 GB Fargate | Infracost **11 $ → 245 $ (+%2.260)**; OPA 30 $ kapısı merge'i kilitledi |
| **2. Yasaklı kaynak** | `aws_lb` (ALB, ~$20, bütçe altı) | Hem `terraform` (OPA) hem `security` (Checkov) yakaladı (**çok katmanlı savunma**) |
| **3. Eksik etiket** | `Owner` etiketi kaldırıldı | OPA etiket politikası 13 kaynağın tamamını reddetti |
| **4. Hatalı sürüm geri alma** | `CHAOS_UNHEALTHY=1` dağıtımı | `/health` 503 → ECS circuit breaker + Terraform rollback önceki sürüme döndü |
| **5. Normal PR** | Küçük kod/doküman değişikliği | 4/4 kontrol yeşil; merge sonrası otomatik ECR + ECS Fargate dağıtımı |
| **6. Şablon canlı testi** | Sıfırdan `finops-guard-deneme` deposu | `bootstrap.ps1` kurulumu sonrası PR #1 (10,36 $) ✅ (18sn), PR #2 (244,55 $) ❌ (21sn) |
| **7. Startup canlı doğrulaması** | PR #45 (ALB+S3+DDB), PR #46 (RDS), PR #47 (4× Fargate) | #45 (30,07 $) **4/4 ✅**, #46 (26,97 $) **`terraform` ❌**, #47 (215,35 $) **`infracost` ❌** — 3/3 canlı AI Danışman |
| **8. Etiket, %80 uyarı, Checkov & Kapsama** | PR #49 (%82,9 bütçe + boyut), #50 (eksik `Owner`), #51 (SSH 22), #52 (<%90 kapsama) | #49 **4/4 ✅ (uyarı)**, #50 `terraform` ❌, #51 `security` ❌, #52 `app` ❌ — 4/4 proaktif Telegram ✅ |
| **9. Anti-Tampering (Kurcalama)** | `finops-guard-deneme` PR #3 (`30$ → 9999$`, `warn`) | Şablon `base/` dosyasını okuyarak 19 sn'de **`finops-cost` ❌** engelledi |
| **10. Canlı Rollback, Teardown & Sabah Botu** | `simulate_failure=true` (`Run 49894517079`), `Tear down dev`, `daily-anomaly` | `Deploy` ❌ → **`Roll back` ✅** + Telegram ✅; `Teardown` ✅ (0 \$); `daily-anomaly` ✅ |

Uygulama uçları (**SprintFlow**): `/` (Kanban Panosu), `/gorev/<id>` (Görev Detay, Yorum & S3 Ekleri), `/dosyalar` (S3 Deposu & CSV/JSON Sprint Rapor Arşivi), `/mimari` (Canlı AWS Telemetrisi), `/api/tasks`, `/api/files`, `/api/reports/export`, `/api/stats`, `/health`, `/version`, `/work?ms=1..500`, `/admin` (`ADMIN_TOKEN` tanımlıysa).

Yerel Geliştirici Canlı CI/CD Kokpiti: `.\dev-console\start.ps1` → `http://127.0.0.1:5055` (ayrıntılar: [dev-console/README.md](dev-console/README.md)).

## Yapılandırma (`finops-guard.yml`)

Politika **kodu** ile politika **değerleri** ayrıdır:

```yaml
profile: startup         # solo | startup | enterprise
environment: dev

budget:
  monthly_usd: 150       # aylık tavan (startup profili)
  mode: block            # block = engelle, warn = yalnızca uyar
  warn_at_percent: 80
  gate: max              # total (Infracost) | p90 (model) | max (büyüğü)

environments:
  dev:     { monthly_usd: 150, mode: block }
  staging: { monthly_usd: 250, mode: block }
  prod:    { monthly_usd: 600, mode: warn }

rules:
  max_increase_percent: 30   # tek PR'da %30 üzeri artış engeli

forecast:
  other_headroom_percent: 10

guardrails:
  allowed_resource_types: [aws_lb]
```

Öncelik: `environments` > `budget` > `profile` > yerleşik varsayılan. Maliyet verisi okunamazsa politika **fail-closed** davranır ve PR'ı reddeder.

## Yapay zekâ, tahmin ve anomali katmanı

- **P90 maliyet üst sınırı (`ml/forecast_pr.py`):** PR anında bilinen özelliklerle (ortam, vCPU, bellek, görev sayısı) faturanın %90 olasılıkla aşmayacağı üst sınırı hesaplar. Gizli çalışma süresi modele verilmez (bilgi sızıntısı önlenir). Benzetim test kümesinde (n = 400):

  | Model | P90 kapsama (%) | Pinball kaybı |
  |---|---:|---:|
  | Statik (730 saat) | 80,8 *(prod: %4,1)* | 9,100 |
  | **Oran-kantil kuralı** | **88,0** | **1,962** |
  | GBM kantil regresyonu | 87,5 | 2,348 |

  Daha düşük kayıp verdiği ve tamamen açıklanabilir olduğu için oran-kantil yöntemi (+ Fargate dışı kalemlere %10 headroom) seçilmiştir.
- **Salt-okunur AI FinOps & PR Danışmanı (`ml/advisor.py`):** 4 kapı tamamlandıktan sonra tek çağrıyla çalışır; araçsızdır ve asla PR engellemez (`fail-open`). Maliyet sürücülerine ek olarak kırılan kapının teşhis özetini ve çözüm adımlarını Türkçe yazar, hem PR yorumuna hem Telegram'a eklenir. Prompt injection'a karşı PR verilerini temizler; çıktıda geçen her dolar tutarını sistem sayılarıyla doğrular, uydurma sayı/link/HTML içeren yanıtları atar.
- **Günlük anomali tespiti (`ml/anomaly.py`):** Cost Explorer CSV'sinden vergi kalemlerini ayırarak **Medyan + MAD** ile çok günlük maliyet sızıntılarını yakalar ve ay sonu burn-rate tahmini çıkarır.
- **Gerçek fatura doğrulama (`ml/validate.py`):** Gerçek AWS faturasını Infracost tahmini, genel IPv4 saatlik ücreti ($0.005/saat) ve P90 kapsamasıyla karşılaştırır.

## Güvenlik

- Kalıcı AWS anahtarı yoktur (GitHub OIDC + sayısal owner/repo ID kilidi); PR için salt-okunur `plan`, `main` için `apply` rolü.
- Checkov (katı mod), Trivy (CRITICAL/HIGH) ve OPA politika testleri zorunludur.
- Yeniden kullanılabilir şablon (`finops-guard.yml`) yapılandırmayı kurcalamaya karşı öncelikle `base` dalından okur.
- `.github/CODEOWNERS` ile `policy/`, `finops-guard.yml`, `.checkov.yaml`, `.trivyignore` ve `.github/workflows/` değişiklikleri depo sahibi incelemesine bağlanmıştır.
- **Bilinen not:** `apply` rolü geliştirme kolaylığı için geçici olarak geniş yetkidedir (`CKV_AWS_274`); üretimde en az yetkili (least privilege) özel IAM politikasına daraltılmalıdır.

## Maliyet uyarısı

Aktif yalın startup `dev` konfigürasyonu (`enable_alb = true`, `enable_storage = true`, `desired_count = 1`, `enable_rds = false`): ALB + 0,25 vCPU / 512 MB Fargate + 1 Public IPv4 + on-demand DynamoDB/S3 ≈ **günde ~1,16 \$** (KDV dahil ~1,40 \$/gün; 1 haftalık canlı test ~9,80 \$).

- `nightly-teardown.yml` her gece **23:30 (İstanbul)** dev ortamını otomatik yıkar (1 haftalık canlı testlerde `KEEP_DEV_UP=true` Variable'ı ile duraklatılabilir).
- İstediğiniz an `GitHub → Actions → Tear down dev` iş akışını `destroy` onayıyla çalıştırarak AWS kaynaklarını **0 \$** seviyesine indirebilirsiniz.
- `enable_rds` bayrağı varsayılan olarak kapalıdır ve `startup` profilinde OPA tarafından engellenir.

## Testler

Toplam **224 otomatik test vakası** yerelde ve CI'da çalışır:

| Küme | Kapsam |
|---|---|
| **Uygulama (`app/`)** | **60 pytest test vakası** (`main.py`, `saas.py`, `storage.py`, `admin.py` — **%99,5 kapsama**, zorunlu kapı: **≥%90**) |
| **ML, AI & Bildirim (`ml/`)** | **119 pytest test vakası** (`pricing`, `simulate`, `evaluate`, `forecast_pr`, `anomaly`, `collect_cost`, `notify_telegram`, `validate`, `advisor`, `make_snapshot`) |
| **Politika (`policy/`)** | **41 Rego testi** (`budget_test`: 23, `forbidden_test`: 10, `policy_test`: 8) — `conftest verify` |
| **Geliştirici Kokpiti (`dev-console/`)** | **4 pytest test vakası** (aşama bilgi tabanı, ham log teşhisi, SSE olay farkı, ETag 304 önbelleği) |
| **Boru hattı & n8n** | Konteyner duman testi, Terraform `fmt`/`validate`/`plan`, Checkov, Trivy, `n8n` JSON/YAML doğrulaması |

Yerelde (Windows/PowerShell, sanal ortam etkinken):

```powershell
cd app
python -m ruff check .
python -m pytest --cov=main --cov=saas --cov=storage --cov=admin --cov-fail-under=90 -q
```

> Windows Uygulama Denetimi `.exe` dosyalarını engelliyorsa `pytest` ve `ruff` yerine `python -m pytest` / `python -m ruff` kullanın.

## Sınırlılıklar

- Tahmin kesin fatura değildir; trafiğe bağlı kalemler (veri aktarımı, günlükleme, I/O) önceden kesin bilinemez.
- P90 oranları şu an benzetim verisiyle kalibre edilmiştir; çok-aylı gerçek AWS faturalarıyla kalibrasyon gerektirir.
- `/admin` panosu gerçek zamanlı AWS canlı akışı değil, dağıtım anında CI tarafından üretilen salt-okunur anlık görüntüdür.
- Yalnızca **AWS + Terraform** ve tek hesaplı yapı üzerinde sınanmıştır; fiyat verisi Infracost veritabanına bağlıdır.
- `daily-anomaly.yml` Cost Explorer API'sini günde 1 kez çağırır (AWS çağrı ücreti 0,01 \$ → ayda ~0,30 \$); elle çalıştırırken `skip_cost_explorer=true` ile 0 \$ yalnızca canlı AWS kaynak denetimi yapılabilir.
- Yerel `n8n` etkileşimli botu bilgisayar açıkken `/durum`, `/24s`, `/hafta`, `/ay` komutlarına yanıt verir; bilgisayar kapalıyken bile tüm proaktif PR/deploy/teardown/anomali bildirimleri GitHub Actions (`ml/notify_telegram.py`) tarafından **7/24 ücretsiz** gönderilir.

## Lisans

Bu proje [MIT Lisansı](LICENSE) altında açık kaynak olarak sunulmaktadır.
