# FinOps Guard — Yeni Projeye Kurulum Rehberi

Bu rehber, AWS ve Terraform kullanan herhangi bir GitHub deposuna **FinOps Guard** maliyet, politika ve güvenlik kapılarını 5 dakikada eklemenizi sağlar.

---

## 1. Önkoşullar

- GitHub deposu (içinde AWS Terraform kodu bulunan, ör. `terraform/envs/dev`)
- Ücretsiz [Infracost](https://www.infracost.io/) API anahtarı (`INFRACOST_API_KEY`)
- *(Terraform `plan` + OPA kaynak politikaları için)* AWS üzerinde salt-okunur GitHub OIDC rolü (`AWS_PLAN_ROLE_ARN`)
- *(Tek komutluk kurulum için)* Windows PowerShell 5.1+ ve isteğe bağlı [GitHub CLI (`gh`)](https://cli.github.com/)

---

## 2. Profil Seçimi (`solo` | `startup` | `enterprise`)

FinOps Guard politika kodunu değiştirmeden davranışını `finops-guard.yml` dosyasından belirler:

| Profil | Varsayılan Aylık Tavan | Mod | Ne Zaman Seçilmeli? | Şablon |
|---|---|---|---|---|
| **`solo`** | 30 $ (`dev`) | `block` | Bireysel geliştirici, öğrenci projesi, AWS kredi koruması | [finops-guard.solo.yml](../templates/finops-guard.solo.yml) |
| **`startup`** | 150 $ (`dev`), 600 $ (`prod`) | `block` (`dev`), `warn` (`prod`) | 2–15 kişilik ekip, tek PR artış sınırı (%30), kontrollü `aws_lb` izni | [finops-guard.startup.yml](../templates/finops-guard.startup.yml) |
| **`enterprise`** | 300 $ (`dev`), 1500 $ (`prod`), 1000 $ (genel) | `warn` | Mevcut altyapıya kademeli (önce uyarı) geçiş yapan ekipler | [finops-guard.enterprise.yml](../templates/finops-guard.enterprise.yml) |

> **Öncelik sırası:** `environments[ortam]` > `budget` > `profile` > yerleşik varsayılan. Maliyet verisi okunamazsa politika **fail-closed** davranır ve PR'ı reddeder.

---

## 3. Hızlı Kurulum (Tek Komutla — `scripts/bootstrap.ps1`)

Bu depoyu yerelinize indirdikten sonra hedef projenize kurmak için:

```powershell
# Önce ne yapacağını görmek için (hiçbir dosya değiştirmez):
.\scripts\bootstrap.ps1 -TargetDir C:\dev\yeni-proje -Profile solo -TerraformDir terraform/envs/dev -DryRun

# Gerçek kurulum (finops-guard.yml + .github/workflows/finops-guard.yml oluşturur):
.\scripts\bootstrap.ps1 -TargetDir C:\dev\yeni-proje -Profile solo -TerraformDir terraform/envs/dev
```

> **Sürüm sabitleme:** `v1.0` etiketi yayınlandıktan sonra `-GuardRef v1.0` parametresini vererek iş akışını kararlı sürüme sabitleyebilirsiniz.

### İsteğe Bağlı Bayraklar

- `-ShowOidcIds`: Hedef deponun sayısal GitHub `owner_id` ve `repo_id` değerlerini `gh api` ile çekip `terraform/bootstrap/terraform.tfvars` formatında yazdırır.
- `-SetupGitHub`: `INFRACOST_API_KEY`, `AWS_PLAN_ROLE_ARN` (ve `-EnableAdvisor` açıksa `ANTHROPIC_API_KEY`) değerlerini maskeli girdiyle GitHub'a tanımlar; sırları ekrana yazdırmaz.
- `-EnableAdvisor`: Salt-okunur AI Maliyet Danışmanını açar (PR'ı asla engellemez).
- `-Force`: Hedef depoda zaten bulunan `finops-guard.yml` veya workflow dosyasının üzerine yazar.

---

## 4. Manuel Kurulum (Betik Kullanmadan)

1. `templates/finops-guard.<profil>.yml` dosyasını hedef deponuzun kök dizinine `finops-guard.yml` adıyla kopyalayın.
2. Hedef deponuzda `.github/workflows/finops-guard.yml` dosyasını oluşturun:

```yaml
name: FinOps Guard

on:
  pull_request:
    branches: [main]

permissions:
  contents: read
  id-token: write
  pull-requests: write

jobs:
  finops-guard:
    uses: EmirSlhSnbl/cost-aware-cicd-aws/.github/workflows/finops-guard.yml@main
    with:
      terraform_dir: "terraform/envs/dev"
      config_path: "finops-guard.yml"
      aws_region: "eu-central-1"
      aws_plan_role_arn: ${{ vars.AWS_PLAN_ROLE_ARN }}
      run_terraform_plan: true
      run_security: true
      checkov_dir: "terraform"
      enable_advisor: false
    secrets:
      INFRACOST_API_KEY: ${{ secrets.INFRACOST_API_KEY }}
      ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

> **Not:** Henüz AWS OIDC rolünüz yoksa `AWS_PLAN_ROLE_ARN` değişkenini boş bırakabilirsiniz. Bu durumda `finops-terraform` işi otomatik atlanır; **Infracost + P90 + OPA bütçe kapısı (`finops-cost`) ve Checkov (`finops-security`) AWS hesabı gerekmeden hemen çalışır.**

---

## 5. GitHub Ayarları ve Dal Koruması (Ruleset)

1. **Secrets & Variables** (`Settings > Secrets and variables > Actions`):
   | Tür | Ad | Zorunluluk |
   |---|---|---|
   | Secret | `INFRACOST_API_KEY` | Zorunlu |
   | Variable | `AWS_PLAN_ROLE_ARN` | `terraform plan` + OPA plan kuralları için |
   | Secret | `ANTHROPIC_API_KEY` | Yalnızca `enable_advisor: true` ise |

2. **Dal Koruması** (`Settings > Rules > Rulesets` → `main` dalı):
   - *Require a pull request before merging* seçeneğini açın.
   - İlk PR çalıştıktan sonra *Require status checks to pass* listesine şu kontrolleri ekleyin:
     - `finops-cost` (bütçe + P90 kapısı)
     - `finops-security` (Checkov)
     - `finops-terraform` (OIDC `AWS_PLAN_ROLE_ARN` tanımlıysa)

---

## 6. Sıfırdan Deneme Deposunda Doğrulama Senaryosu

Kurulumun çalıştığını 2 küçük PR ile kanıtlayabilirsiniz:

1. **Kurulum PR'ı (Yeşil):** `finops-guard.yml`, `.github/workflows/finops-guard.yml` ve küçük bir Terraform kaynağı (ör. tek bir `aws_s3_bucket` veya 0 görevli ECS) ile PR açın → `finops-cost` yorumunu ve yeşil kapıyı görün, `main`'e birleştirin.
2. **Pahalı Değişiklik PR'ı (Kırmızı):** Yeni bir dalda örneğin `aws_nat_gateway` veya bütçeyi aşan bir RDS/Fargate kaynağı ekleyip PR açın → Infracost + P90 yorumunun geldiğini ve `finops-cost` (veya `finops-terraform`) kapısının merge'i engellediğini doğrulayın, PR'ı birleştirmeden kapatın.

---

## 7. Sık Karşılaşılan Durumlar

| Belirti | Neden | Çözüm |
|---|---|---|
| `finops-terraform` işi çalışmıyor / atlandı | `AWS_PLAN_ROLE_ARN` Variable tanımlı değil | Yalnızca Infracost+Checkov için normaldir; plan kapısı için Variable'ı tanımlayın |
| `AssumeRoleWithWebIdentity` hatası | GitHub OIDC `sub` koşulu sayısal ID bekliyor | `.\scripts\bootstrap.ps1 -ShowOidcIds` ile doğru ID'leri alıp IAM güven politikasını güncelleyin |
| PR'da bütçeyi yükselttim ama yine engellendi | Güvenlik gereği `finops-guard.yml` öncelikle `base` dalından okunur | Bütçe değişikliğini ayrı bir PR ile onaylayıp `main`'e alın |
| `Infracost çıktısında totalMonthlyCost okunamadı` | `terraform_dir` yanlış veya `.tf` dosyası yok | Workflow içindeki `terraform_dir` yolunu kontrol edin |
