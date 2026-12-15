# Hafta 6–7: Veri Katmanı, Maliyet Benzetimi ve P90 Tahmin Modelleri

**Konu:** Infracost'un 7/24 sabit varsayımını aşmak için benzetilmiş Fargate fatura verisi oluşturma, yük/metrik toplama araçları ve P90 aylık maliyet üst sınırı modellerinin karşılaştırılması.

## Özet

Gerçek bir öğrenci projesinde yüzlerce aylık AWS faturası bulunmadığı için bu iki haftada (PR #19 ve model deneyleri) açıkça belgelenmiş varsayımlarla çalışan deterministik bir Fargate fatura benzetici (`ml/simulate.py`), fiyat formülleri (`ml/pricing.py`), taban değerlendirme (`ml/evaluate.py`), yük üreteci (`ml/loadgen.py`) ve CloudWatch metrik toplayıcı (`ml/collect_metrics.py`) geliştirildi. Ardından statik tahmin, oran-kantil kuralı ve gradyan artırma kantil regresyonu (GBM) karşılaştırıldı.

| Çıktı | Durum |
|---|---|
| `ml/pricing.py` (eu-central-1 Fargate vCPU, RAM, genel IPv4, egress formülleri) | Tamam |
| `ml/simulate.py` (`dev`, `staging`, `prod` profilleriyle deterministik fatura üretici) | Tamam |
| `ml/evaluate.py` (MAE, MAPE, eksik tahmin oranı, P90 kapsama raporu) | Tamam |
| `ml/loadgen.py` ve `ml/collect_metrics.py` (gerçek yük ve CloudWatch CPU/RAM toplama) | Tamam |
| P90 model karşılaştırması (Statik vs. Oran-kantil vs. GBM kantil regresyonu) | Tamam |
| CI'da Trivy kurulumunun checksum + yeniden deneme ile sağlamlaştırılması | Tamam |

## Tasarım Kararları

- **Bilgi sızıntısını (data leakage) önleme:** Model girdisi yalnızca PR anında bilinen alanlardır (`env`, `vcpu`, `memory_gb`, `desired_count`, `public_ip`). Ay sonunda ortaya çıkan `duty_cycle`, `task_multiplier` ve `egress_gb` yalnızca benzetimde hedef (`actual_cost`) üretmek için kullanılır, modele verilmez.
- **Basitlik ve açıklanabilirlik:** Test kümesinde (n = 400 benzetim satırı) statik 730 saatlik tahmin genel ortalamada %80,8 kapsıyor görünse de `prod` ortamında yalnızca **%4,1** kapsama sağlamıştır (`dev`'de aşırı, `prod`'da yetersiz).

### Model Karşılaştırması (Benzetim Test Kümesi, n = 400)

| Model | P90 Kapsama (%) | Pinball Kaybı | Yorum |
|---|---:|---:|---|
| Statik (730 saat) | 80,8 | 9,100 | `prod` ortamında yalnızca %4,1 kapsama |
| **Oran-kantil kuralı** | **88,0** | **1,962** | En düşük pinball kaybı, tamamen açıklanabilir |
| GBM kantil regresyonu | 87,5 | 2,348 | Daha karmaşık, ek bağımlılık gerektirir |

Basit **oran-kantil kuralı** hem daha düşük kayıp verdiği hem de sıfır ağır ML kütüphanesi gerektirdiği için Hafta 9'da PR bütçe kapısına bağlanacak ana yöntem olarak seçilmiştir.

## Sınırlamalar

- Tüm model metrikleri benzetim verisine dayanır; gerçek AWS faturalarını temsil etmez.
- Gerçek fatura ile doğrulama Hafta 12'de (`ml/validate.py`) eklenmiştir.
