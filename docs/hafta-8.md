# Hafta 8: Yapılandırılabilir Politika, Örnek Site ve Modüler AWS Anahtarları

**Konu:** Bütçe kurallarını Rego kodundan ayırıp `finops-guard.yml` dosyasına taşımak, durumsuz bir örnek kitap mağazası eklemek ve ALB, RDS, S3/DynamoDB kaynaklarını özellik bayraklarıyla (toggle) açılabilir Terraform modülleri hâline getirmek.

## Özet

Bu hafta üç aşamada (PR #20, #23, #24, #25) projenin esnekliği büyük ölçüde artırıldı:
1. **Yapılandırılabilir politika (`finops-guard.yml`):** Profil (`solo`, `startup`, `enterprise`), ortam (`dev`, `prod`), aylık tavan, `block`/`warn` modu ve artış yüzdesi kuralı politika koduna dokunmadan yönetilebilir oldu.
2. **Örnek web uygulaması (`app/shop.py`):** "Kitap Durağı" adlı durumsuz (stateless) Flask kitap mağazası (tarayıcı `localStorage` sepeti, ürün sayfaları, `/api/products`) eklendi.
3. **Opsiyonel altyapı modülleri:** `terraform/modules/alb`, `rds` (PostgreSQL 16, Secrets Manager yönetimli parola) ve `storage` (S3 + DynamoDB on-demand) modülleri varsayılanı kapalı (`enable_alb`, `enable_rds`, `enable_storage = false`) olarak dev ortamına bağlandı; ALB açıkken hedef grubu ECS servisine otomatik eklenir.

| Çıktı | Durum |
|---|---|
| `finops-guard.yml` ve yeniden yazılan fail-closed `policy/cost/budget.rego` | Tamam |
| `app/shop.py`, HTML şablonları, statik CSS/JS ve testler | Tamam |
| `terraform/modules/{alb,rds,storage}` ve `enable_*` değişkenleri | Tamam |
| Demo istisnalarının `.checkov.yaml` içinde gerekçelendirilmesi | Tamam |

## Alınan Kararlar ve Gerekçeleri

- **Öncelik sırası:** `environments[ortam] > budget > profile > yerleşik varsayılan`. Bilinmeyen profil güvenli tarafta kalıp `solo` varsayılanına düşer.
- **Fail-closed bütçe kapısı:** OPA'da `to_number(null)` sessizce `0` döndürdüğü için `totalMonthlyCost` açık tür kontrolüyle doğrulanır; okunamazsa PR otomatik reddedilir.
- **Durumsuz (stateless) sepet:** Sepet tarayıcıda tutulduğu için birden fazla Fargate görevi çalışsa da oturum paylaşımı gerekmez.
- **Özellik bayrakları varsayılan `false`:** Normal çalışmada ALB ve RDS sıfır maliyetle kapalı kalır; yalnızca demo ve kaynak bazlı fiyatlandırma testlerinde açılır.

## Karşılaşılan Sorunlar ve Çözümleri

| Sorun | Neden | Çözüm |
|---|---|---|
| Trivy taraması üst akış Debian `zlib1g` CVE'sine takıldı | Taban imaj yansısında yama henüz yayımlanmamıştı | `Dockerfile`'da `apt-get upgrade` eklendi ve geçici olarak `.trivyignore` ile kayıt altına alındı |
| Yeni ALB/RDS/S3 modülleri çok sayıda Checkov uyarısı üretti | Üretim ayarları (WAF, Multi-AZ, KMS, silme koruması) demo maliyetini katlıyor | Demo ortamına özgü 19 istisna gerekçeleriyle `.checkov.yaml` içine eklendi (üretimde kapatılır notuyla) |
