# Hafta 14: Şablonlaştırma ve Sıfırdan Depoda Canlı Doğrulama

**Konu:** FinOps Guard korumalarının başka geliştiriciler ve yeni projeler tarafından birkaç dakika içinde kurulabilmesi için yeniden kullanılabilir GitHub Actions iş akışı (`workflow_call`), profil ön ayarları, tek komutluk kurulum betiği (`scripts/bootstrap.ps1`) ve kurulum rehberi oluşturup sıfırdan yeni bir depoda canlı kanıtlamak.

## Özet

Bu hafta (PR #38) proje tek bir depoya bağlı örnek olmaktan çıkarılıp yeniden kullanılabilir bir **Shift-Left FinOps şablon platformuna** dönüştürüldü. Ardından `EmirSlhSnbl/finops-guard-deneme` adlı tamamen boş yeni bir depoda `scripts/bootstrap.ps1` ile kurulum yapıldı ve 1 ucuz PR + 1 pahalı PR ile tüm akış canlı olarak doğrulandı.

| Çıktı | Durum |
|---|---|
| `.github/workflows/finops-guard.yml` (yeniden kullanılabilir `workflow_call` iş akışı) | Tamam |
| `templates/finops-guard.{solo,startup,enterprise}.yml` ve `templates/caller-pr.yml` | Tamam |
| `scripts/bootstrap.ps1` (`-DryRun`, `-Force`, `-ShowOidcIds`, `-SetupGitHub`, UTF-8 BOM'suz) | Tamam |
| `docs/kurulum-rehberi.md` (adım adım kurulum ve sorun giderme rehberi) | Tamam |
| Sıfırdan deneme deposunda (`finops-guard-deneme`) canlı doğrulama (PR #1 yeşil, PR #2 engelli) | Tamam |

## Mimari Ayrıntılar

- **Çift checkout tasarımı:** Başka bir depo `.github/workflows/finops-guard.yml` akışını çağırdığında kendi kodunu indirir; yeniden kullanılabilir akış FinOps Guard'ın `policy/` ve `ml/` motorunu otomatik olarak `.finops-guard/` altına çeker.
- **Kurcalama koruması:** Yeniden kullanılabilir akış `finops-guard.yml` yapılandırmasını öncelikle `base` dalından okur (ilk kurulum PR'ında otomatik `pr` dalına düşer); böylece bir PR kendi bütçe sınırını yükselterek kapıyı atlatamaz.
- **AWS OIDC olmadan hızlı başlangıç:** Çağıran depoda `AWS_PLAN_ROLE_ARN` henüz tanımlı değilse `finops-terraform` işi otomatik atlanır; `finops-cost` (Infracost + P90 + OPA bütçe) ve `finops-security` (Checkov) yalnızca `INFRACOST_API_KEY` ile hemen çalışır.
- **Mevcut Ruleset korunumu:** Ana deponun kendi `pr.yml` iş adları (`app`, `terraform`, `infracost`, `security`) değiştirilmeden korundu.

## Canlı Doğrulama Kanıtları (`EmirSlhSnbl/finops-guard-deneme`)

Sıfırdan oluşturulan `C:\dev\deneme-repo` üzerinde `.\scripts\bootstrap.ps1 -TargetDir C:\dev\deneme-repo -Profile solo -TerraformDir terraform/envs/dev` çalıştırılıp GitHub'a gönderildi:

| Deneme PR | Değişiklik | Infracost / P90 Yorumu | Tasarruf Önerisi | Sonuç |
|---|---|---|---|---|
| **PR #1 (`feature/ucuz-pr`)** | Yalnızca `README.md` | Statik **10,36 $/ay** · P90 **4,76 $/ay** | 7,24 $/ay (mesai dışı kapatma) | `finops-cost` ✅ (18 sn) · `finops-security` ✅ (24 sn) · `finops-terraform` ⏭️ |
| **PR #2 (`feature/pahali-pr`)** | 5 görev, 1 vCPU / 4 GB Fargate | **+$234 (+%2.260) → 244,55 $/ay** · P90 **112,44 $/ay** | 170,85 $/ay (mesai dışı kapatma) | `finops-cost` ❌ (21 sn — $30 `solo` kapısı yakaladı) · `finops-security` ✅ (17 sn) |

## Rapora Aktarım İçin

- "Yeniden kullanılabilirlik ve şablonlaştırma" bölümü: `workflow_call` mimarisi, `solo`/`startup`/`enterprise` ön ayarları, `bootstrap.ps1` tek komut kurulumu ve `finops-guard-deneme` PR #1–#2 canlı kanıt ekran görüntüleri.
