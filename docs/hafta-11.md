# Hafta 11: Sıfır-İzinli `/admin` Maliyet Panosu ve CI Anlık Görüntüsü

**Konu:** Uygulamanın çalışma zamanında AWS'e hiç bağlanmadan aylık bütçe durumunu, kaynak dağılımını ve tasarruf fikirlerini gösteren güvenli bir `/admin` maliyet panosu kurmak.

## Özet

Bu hafta (PR #31 ve #32) iki parça geliştirildi:
1. **`app/admin.py` ve `app/templates/admin.html`:** Hazır JSON anlık görüntüsünü (`app/data/cost_snapshot.json`) okuyup bütçe ilerleme çubuğu, Infracost vs. P90 kartları, kaynak bazlı pay tablosu ve tasarruf önerilerini gösteren web panosu ile `/admin/data.json` API ucu.
2. **`ml/make_snapshot.py` + `deploy.yml` entegrasyonu:** Her dağıtımda CI üzerinde Infracost breakdown + `finops-guard.yml` birleştirilerek güncel `cost_snapshot.json` üretilir ve Docker imajına gömülür.

| Çıktı | Durum |
|---|---|
| `app/admin.py`, `app/templates/admin.html`, `app/static/admin.css` | Tamam |
| `ml/make_snapshot.py` ve `ml/test_make_snapshot.py` (8 test) | Tamam |
| `app/test_admin.py` (15 test: kimlik doğrulama, XSS kaçışı, bozuk dosya, 404 varsayılanı) | Tamam |
| `deploy.yml` içinde isteğe bağlı (non-blocking) snapshot üretimi | Tamam |

## Güvenlik ve Mimari Kararlar

- **Ek IAM izni yok:** Uygulama konteyneri AWS Cost Explorer veya STS API'sine bağlanmaz; yalnızca imaj içine derlenen salt-okunur JSON dosyasını okur.
- **Varsayılan kapalı (404):** `ADMIN_TOKEN` ortam değişkeni tanımlı değilse `/admin` ve `/admin/data.json` HTTP 404 döner. Tanımlıysa sabit zamanlı karşılaştırma (`hmac.compare_digest`) ile HTTP Basic doğrulaması istenir.
- **Dağıtımı bozmaz (fail-open):** `deploy.yml` içindeki snapshot adımı `continue-on-error: true` ile çalışır; Infracost geçici olarak erişilemez olsa bile uygulama dağıtımı durmaz, örnek anlık görüntüyle devam edilir ve arayüzde `ÖRNEK VERİ` rozeti gösterilir.
- **Bütçe öncelik senkronu:** `ml/make_snapshot.py` içindeki `resolve_budget()` işlevi `policy/cost/budget.rego` ile birebir aynı önceliği (`environments > budget > profile`) uygular.

## Sınırlamalar

- Gerçek zamanlı AWS canlı akışı değil, dağıtım anındaki statik+P90 anlık görüntüsüdür.
- Üretim ortamında HTTP Basic kimlik doğrulaması mutlaka HTTPS (ALB + ACM TLS sertifikası) arkasında kullanılmalıdır.
