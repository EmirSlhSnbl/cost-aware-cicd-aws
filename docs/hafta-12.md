# Hafta 12: Günlük Maliyet Anomalisi Tespiti ve Gerçek Fatura Doğrulaması

**Konu:** AWS Cost Explorer günlük harcama verisinde anormal artışları erken yakalamak (`ml/anomaly.py`) ve tahmin modelinin gerçek AWS faturasıyla ne kadar uyuştuğunu ölçmek (`ml/validate.py`).

## Özet

Bu hafta (PR #33) tamamen Python standart kütüphanesiyle (sıfır dış bağımlılık) iki analiz modülü yazıldı ve 39 birim testiyle doğrulandı:
1. **`ml/anomaly.py`:** Türkçe ve İngilizce Cost Explorer CSV formatlarını (uzun, satır-bazlı, sütun-bazlı) otomatik okuyup vergi kalemlerini ayırır; **Medyan + MAD** (dayanıklı istatistik) ile anormal günleri tespit eder ve ay sonu harcama projeksiyonu (burn-rate) çıkarır.
2. **`ml/validate.py`:** Gerçek günlük AWS faturasını `cost_snapshot.json` veya Infracost JSON tahminiyle karşılaştırır; tam/kısmi gün ayrımı yapar, tahminde olmayan kalemleri listeler, genel IPv4 saatlik ücretini ($0.005/saat) ECS çalışma süresiyle doğrular ve gözlenen kullanım oranının P90 içinde kalıp kalmadığını raporlar.

| Çıktı | Durum |
|---|---|
| `ml/anomaly.py` + `ml/test_anomaly.py` (22 birim testi) | Tamam |
| `ml/validate.py` + `ml/test_validate.py` (17 birim testi) | Tamam |
| Türkçe/İngilizce Cost Explorer CSV, `$` ve ondalık virgül desteği | Tamam |

## Neden Ortalama/Standart Sapma Değil, Medyan + MAD?

Unutulan bir Fargate görevi veya RDS örneği tek bir gün değil, **art arda 2–3 gün** yüksek maliyet yazar. Klasik ortalama + standart sapma kuralı ilk pahalı günden sonra hızla yukarı çekilerek 2. ve 3. gündeki sızıntıyı "normal" sanabilir. Medyan ve MAD (Median Absolute Deviation) uç değerlere karşı dayanıklı olduğu için çok günlük sızıntıları kaçırmaz; ayrıca `min_abs = 0.25 $` tabanı küçük bir hesaptaki sent düzeyindeki gürültünün yanlış alarm üretmesini önler.

## Sınırlamalar

- Şu an yerel CLI betiği olarak Cost Explorer'dan indirilen CSV ile çalışır (zamanlanmış CI akışına bağlanması gelecek çalışmadır).
- Tek bir gözlem penceresi istatistiksel kalibrasyon değil, yalnızca örnekleme doğrulamasıdır (`validate.py` raporunda da açıkça belirtilir).
