# FinOps Guard — Geliştirici Canlı CI/CD Kokpiti (`dev-console`)

Yalnızca yerel makinede (`http://127.0.0.1:5055`) çalışan, harici bağımlılık gerektirmeyen (**%100 Python standart kütüphanesi**) canlı PR ve dağıtım izleme arayüzüdür. AWS'te ek maliyet oluşturmaz (**$0**).

## Ne Sağlar?
- **Anlık PR & Workflow Takibi (SSE):** PR açtığınız andan itibaren tüm işleri (`app`, `terraform`, `infracost`, `security`, `notify-telegram`, `deploy`) ve her adımı canlı gösterir.
- **Görev Başlıkları & Anlık Açıklama:** O saniye çalışan adımın ne iş yaptığını ve neden gerekli olduğunu sade Türkçe olarak gösterir.
- **Canlı Bildirimler:** Her aşama başlangıcı, başarısı ve hatası sağdaki canlı akışa, ekran toast bildirimiyle ve isteğe bağlı Windows masaüstü bildirimiyle düşer.
- **Hata Teşhis & Çözüm Merkezi:** Bir adım hata verdiğinde kök nedenini, adım adım düzeltme talimatlarını, kopyalanabilir yerel komutları, PR'daki **AI FinOps & PR Danışmanı** yorumunu ve (token tanımlıysa) ham GitHub hata satırlarını tek ekranda toplar.

## Hızlı Başlatma

```powershell
.\dev-console\start.ps1
```

veya doğrudan Python ile:

```powershell
python dev-console/server.py
```

Tarayıcıda otomatik açılan adres: `http://127.0.0.1:5055`

## İsteğe Bağlı: Ham Log Analizi ve 5.000 İstek/Saat Limiti

Public repolarda hiçbir ayar yapmadan doğrudan çalışır (saatte 60 istek).  
Başarısız adımların **ham GitHub log satırlarını** da çekmek ve 4 saniyelik hızlı takip açmak için:

```powershell
Copy-Item dev-console\.env.example dev-console\.env
```

`dev-console/.env` içine salt-okunur (`Actions: Read`, `Issues: Read`) bir `GITHUB_TOKEN` ekleyin (`.env` dosyası `.gitignore` ile korunur, asla commit edilmez).
