# Hafta 5: Otomatik Dağıtım, Sağlık Kontrolü, Rollback ve Teardown

**Konu:** `main` dalına birleşen değişikliklerin insan müdahalesi olmadan AWS ECS Fargate ortamına dağıtılması, canlı sağlık kontrolü, hatalı sürümde otomatik geri alma (rollback), e-posta bildirimi ve tek tıkla kaynak temizliği (`teardown`).

## Özet

Hafta 1–4'te PR denetimleri ve politika kapıları kurulmuştu. Bu hafta (PR #15–#18) sürekli teslim (CD) döngüsü tamamlandı: uygulama gözlemlenebilirlik ve kaos testi uçlarıyla sertleştirildi; `deploy.yml` ile değişmez `sha-<7>` etiketli imaj derleme, ECR gönderimi, Terraform apply, canlı `/health` + `/version` duman testi ve hata hâlinde önceki sürüme otomatik rollback eklendi. Maliyet güvenliği için elle onaylı `teardown.yml` oluşturuldu.

| Çıktı | Durum |
|---|---|
| Sertleştirilmiş Flask uygulaması (`/version`, `/work`, `CHAOS_UNHEALTHY`, JSON log) | Tamam |
| `.github/workflows/deploy.yml` (OIDC `apply`, ECR, ECS, smoke test, rollback, bildirim) | Tamam |
| `.github/workflows/teardown.yml` (`destroy` onay metinli tam temizlik) | Tamam |
| ECS deployment circuit breaker + Terraform state hizalama geri alması | Tamam |

## Yapılanlar

### 1. Uygulama Sertleştirme (`app/main.py`)
- **Gözlemlenebilirlik:** `GET /version` (dağıtılan `APP_VERSION` ve `uptime_seconds`), tek satır JSON formatlı CloudWatch günlükleri (`/health` çağrıları log kirliliği yapmaması için sessiz tutulur).
- **Kaos testi:** `CHAOS_UNHEALTHY=1` ortam değişkeniyle `/health` ucunun bilinçli olarak HTTP 503 dönmesi sağlandı (`workflow_dispatch` üzerinden `simulate_failure` ile rollback provası).
- **Yük testi ucu:** `GET /work?ms=1..500` üst sınırlı CPU yükü üretir (Hafta 6 ölçüm deneyleri için).
- **Güvenlik başlıkları:** `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`.

### 2. Otomatik Dağıtım ve Rollback (`.github/workflows/deploy.yml`)
- **Çakışma önleme:** `concurrency: group: dev-environment` ile dağıtım ve yıkım işleri aynı anda çalışmaz, sıraya girer.
- **Önceki sürümü hatırlama:** Dağıtımdan önce `terraform output -json` üzerinden mevcut `deployed_image_tag` okunur ve güvenli karakter deseniyle doğrulanır (PR #17).
- **Değişmez imaj etiketi:** `sha-<7 karakter>` etiketi ECR'da zaten varsa yeniden gönderim atlanır.
- **Canlı duman testi:** Çalışan ECS görevinin genel IP'si bulunup `/health` (200) ve `/version` (beklenen `TAG`) doğrulanır.
- **Otomatik geri alma:** ECS devre kesicisi görevi geri alsa bile Terraform state'i yeni etikette kalabileceği için `rollback` adımı (yalnızca `deploy` adımına ulaşıldıysa, PR #16) önceki iyi sürüme yeniden `terraform apply` yapar; önceki sürüm yoksa `desired_count=0` ile güvenli kapatma yapar.
- **E-posta bildirimi:** `MAIL_USERNAME` ve `MAIL_APP_PASSWORD` tanımlıysa başarı/hata durumlarında Gmail SMTPS ile özet gönderir; boşsa adımlar sessizce atlanır.

### 3. Elle Temizlik (`.github/workflows/teardown.yml`)
- Yalnızca `main` dalından ve onay alanına tam olarak `destroy` yazıldığında çalışır; `terraform/envs/dev` altındaki tüm kaynakları kaldırır, `bootstrap` kaynaklarına dokunmaz.

## Karşılaşılan Sorunlar ve Çözümleri

| Sorun | Neden | Çözüm |
|---|---|---|
| `deploy` adımına gelmeden hata oluştuğunda rollback tetikleniyordu | `if: failure()` koşulu önceki adımları ayırt etmiyordu | PR #16: `if: failure() && steps.deploy.conclusion != 'skipped'` eklendi |
| Boş/bozuk `terraform output` çıktısı `previous.tag` adımını bozabiliyordu | İlk dağıtımda henüz çıktı yok | PR #17: `^[A-Za-z0-9._-]{1,128}$` doğrulaması eklendi |

## Sınırlamalar

- Bildirim yalnızca SMTP (Gmail) ile sınırlıdır; ileride Slack/Teams webhook eklenebilir.
- `apply` rolü hâlâ geliştirme kolaylığı için `AdministratorAccess` kullanır (en az yetkiye daraltma planlıdır).
