"""FinOps Guard Geliştirici Konsolu — Aşama Bilgi Tabanı ve Hata Teşhis Motoru.

Her GitHub Actions işinin (job) ve adımının (step) ne iş yaptığını sade Türkçe
olarak açıklar; bir adım hata verdiğinde ham logları, PR'daki AI Danışman
yorumunu ve kural tabanlı reçeteleri birleştirerek kök neden + düzeltme adımı üretir.
"""

from __future__ import annotations

import re
from typing import Any

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_TS_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+Z\s*")

# ---------------------------------------------------------------------------
# İş (Job) Seviyesi Açıklamalar
# ---------------------------------------------------------------------------
JOB_CATALOG: dict[str, dict[str, str]] = {
    "app": {
        "title": "1. Uygulama Kalite, Kapsama & Docker",
        "short": "Uygulama & Test",
        "purpose": (
            "Python kod stilini (Ruff), uygulama birim testlerini (%90+ kapsama kapısı), "
            "ML veri katmanı testlerini ve gerçek Docker konteyner duman testini doğrular."
        ),
    },
    "terraform": {
        "title": "2. Terraform Plan & OPA Politika Kapısı",
        "short": "Altyapı & OPA",
        "purpose": (
            "Terraform dosyalarının biçimini ve geçerliliğini kontrol eder, AWS OIDC ile "
            "gerçek plan üretir ve OPA/Conftest kurallarıyla yasaklı kaynak, etiket ve boyut denetimi yapar."
        ),
    },
    "infracost": {
        "title": "3. Infracost Maliyet & P90 Bütçe Kapısı",
        "short": "FinOps & Bütçe",
        "purpose": (
            "PR'ın AWS faturasına aylık etkisini hesaplar, P90 üst sınır tahminini üretir, "
            "PR'a maliyet raporu yazar ve bütçe tavanı / %30 artış kuralını uygular."
        ),
    },
    "security": {
        "title": "4. Güvenlik Kapısı (Checkov + Trivy)",
        "short": "Güvenlik",
        "purpose": (
            "Terraform kodunda IAM, şifreleme ve ağ güvenlik açıklarını (Checkov); "
            "Docker imajında ise CRITICAL/HIGH seviye CVE zafiyetlerini (Trivy) tarar."
        ),
    },
    "notify-telegram": {
        "title": "5. AI Danışman & Canlı Telegram Özeti",
        "short": "AI & Bildirim",
        "purpose": (
            "Tüm kapıların sonuçlarını ve hata çıktılarını birleştirir, AI Danışman ile "
            "PR yorumu üretir ve geliştiriciye proaktif Telegram özeti gönderir."
        ),
    },
    "deploy": {
        "title": "Canlı AWS Dağıtımı & Otomatik Geri Alma",
        "short": "AWS Deploy",
        "purpose": (
            "Yeni sürüm Docker imajını ECR'a yükler, Terraform apply ile AWS altyapısını günceller "
            "ve ALB/ECS üzerinde canlı duman testi yapar; sorun çıkarsa önceki sürüme otomatik döner."
        ),
    },
    "teardown": {
        "title": "AWS Ortam Yıkımı (Teardown)",
        "short": "Teardown",
        "purpose": (
            "Dev ortamındaki tüm AWS kaynaklarını (ECS, ALB, DynamoDB, S3, VPC) güvenli şekilde "
            "silerek günlük maliyeti $0 seviyesine indirir."
        ),
    },
    "nightly": {
        "title": "Gece Otomatik Kapatma Kontrolü",
        "short": "Gece Koruması",
        "purpose": (
            "KEEP_DEV_UP değişkenini kontrol eder; açık değilse gece 23:30'da dev ortamını "
            "otomatik kapatarak unutulan AWS kaynaklarının fatura yazmasını önler."
        ),
    },
    "anomaly": {
        "title": "Günlük AWS Maliyet & Anomali Denetimi",
        "short": "Maliyet Anomalisi",
        "purpose": (
            "Canlı AWS envanterini sayar, Cost Explorer'dan son günlerin harcamasını çeker, "
            "EWMA/IQR anomali kontrolü yapar ve Telegram'a günlük özet gönderir."
        ),
    },
}

# ---------------------------------------------------------------------------
# Adım (Step) Seviyesi Açıklamalar ve Varsayılan Hata Reçeteleri
# (Anahtarlar küçük harfli alt dize eşleşmesiyle çalışır)
# ---------------------------------------------------------------------------
STEP_RULES: list[dict[str, Any]] = [
    {
        "match": ["lint (ruff)", "ruff"],
        "doing": "Python kodunda stil, kullanılmayan import ve sözdizimi hatalarını (Ruff) tarıyor...",
        "purpose": "Kod tabanının tutarlı ve temiz kalmasını sağlar; küçük hataları merge öncesi yakalar.",
        "cause": "Python dosyalarında Ruff kod stili veya kullanılmayan değişken/import hatası tespit edildi.",
        "fixes": [
            "Yerelde `ruff check .` çalıştırarak tam satır ve kural kodunu görün.",
            "Otomatik düzeltilebilen kurallar için `ruff check --fix .` komutunu çalıştırın.",
            "Değişikliği commit edip aynı PR dalına pushlayın.",
        ],
        "commands": ["cd app; ruff check --fix ."],
    },
    {
        "match": ["test (coverage gate)", "coverage"],
        "doing": "Uygulama birim testlerini koşuyor ve %90 test kapsama eşiğini doğruluyor...",
        "purpose": "Tüm API uç noktalarının ve iş mantığının kırılmadığını ve en az %90 test edildiğini garantiler.",
        "cause": "Bir veya daha fazla pytest testi başarısız oldu ya da toplam kapsama oranı %90 sınırının altında kaldı.",
        "fixes": [
            "Yerelde eksik satırları görmek için kapsama raporlu pytest komutunu çalıştırın.",
            "Kırılan testin beklentisini veya bozulan uygulama kodunu düzeltin; kapsama düşükse yeni dallar için test ekleyin.",
            "Testler 0 hata ve >=%90 kapsama ile geçince tekrar pushlayın.",
        ],
        "commands": [
            "cd app; pytest --cov=main --cov=saas --cov=storage --cov=admin --cov-report=term-missing --cov-fail-under=90"
        ],
    },
    {
        "match": ["build docker image", "build image for scanning", "build and push the image"],
        "doing": "Uygulamanın çok aşamalı (multi-stage) Docker imajını oluşturuyor...",
        "purpose": "Uygulamanın üretimdeki Linux konteyner ortamında temiz şekilde derlendiğini doğrular.",
        "cause": "Dockerfile içindeki COPY yolu, bağımlılık kurulumu (`requirements.txt`) veya taban imaj komutu başarısız oldu.",
        "fixes": [
            "`app/Dockerfile` içindeki COPY satırlarının mevcut dosya adlarıyla eşleştiğini doğrulayın.",
            "`app/requirements.txt` içindeki paket sürümlerinin geçerli olduğunu kontrol edin.",
            "Yerelde Docker derlemesini çalıştırıp hatayı doğrudan görün.",
        ],
        "commands": ["docker build -t finops-app:local ./app"],
    },
    {
        "match": ["container smoke test"],
        "doing": "Derlenen Docker konteynerini ayağa kaldırıp `/health`, `/version`, `/api/stats` ve `/work` uçlarını canlı test ediyor...",
        "purpose": "İmajın yalnızca derlenmesini değil, gerçekten çalışıp HTTP 200 döndüğünü kanıtlar.",
        "cause": "Konteyner başlangıçta çöktü (eksik modül/import hatası) veya `/health` uç noktası 200 dönmedi.",
        "fixes": [
            "Konteyneri yerelde çalıştırıp başlangıç loglarını inceleyin.",
            "Yeni eklenen bir Python dosyası varsa `app/Dockerfile` içindeki `COPY` satırına eklendiğinden emin olun.",
        ],
        "commands": [
            "docker run --rm -p 8080:8080 finops-app:local",
            "curl http://127.0.0.1:8080/health",
        ],
    },
    {
        "match": ["ml data layer"],
        "doing": "ML maliyet tahmini, anomali ve Telegram bildirim modüllerinin lint, format ve pytest testlerini koşuyor...",
        "purpose": "FinOps hesaplama, P90 modeli, AI danışman ve bildirim betiklerinin hatasız çalıştığını doğrular.",
        "cause": "`ml/` klasöründe Ruff stil/format uyumsuzluğu veya kırılan bir pytest testi var.",
        "fixes": [
            "`ml/` klasöründe Ruff format ve lint düzeltmelerini uygulayın.",
            "Pytest ile hangi ML testinin kaldığını görüp düzeltin.",
        ],
        "commands": ["cd ml; ruff check --fix .; ruff format .; pytest -q"],
    },
    {
        "match": ["format check"],
        "doing": "Terraform (.tf) dosyalarının standart HCL girinti ve biçimine uygunluğunu kontrol ediyor...",
        "purpose": "Tüm altyapı kodunun tek tip ve okunabilir olmasını sağlar.",
        "cause": "Bir veya daha fazla `.tf` dosyası `terraform fmt` standardına uygun biçimlendirilmemiş.",
        "fixes": [
            "Kök dizinde tek komutla tüm Terraform dosyalarını otomatik biçimlendirin.",
            "Değişen dosyaları commit edip PR dalına pushlayın.",
        ],
        "commands": ["terraform fmt -recursive terraform/"],
    },
    {
        "match": ["configure aws credentials"],
        "doing": "GitHub OIDC üzerinden geçici AWS kimliği alıyor (statik anahtar kullanılmıyor)...",
        "purpose": "Kalıcı erişim anahtarı saklamadan yalnızca ilgili IAM rolüne kısa süreli oturum açar.",
        "cause": "GitHub Repository Variables içindeki `AWS_PLAN_ROLE_ARN` / `AWS_APPLY_ROLE_ARN` eksik veya IAM Trust Policy bu dalı kabul etmiyor.",
        "fixes": [
            "GitHub → Settings → Variables → Actions altında `AWS_PLAN_ROLE_ARN` ve `AWS_APPLY_ROLE_ARN` değerlerini doğrulayın.",
            "AWS IAM rolünün OIDC trust policy ayarında bu repo adının izinli olduğunu kontrol edin.",
        ],
        "commands": [],
    },
    {
        "match": ["terraform init"],
        "doing": "Terraform sağlayıcılarını (AWS provider) ve uzak S3 state arka ucunu başlatıyor...",
        "purpose": "Terraform'un AWS kaynaklarını ve mevcut state durumunu okuyabilmesi için çalışma ortamını hazırlar.",
        "cause": "Uzak S3 state kovasına erişim izni reddedildi veya provider sürüm kısıtı uyuşmadı.",
        "fixes": [
            "OIDC rolünün S3 state kovasına erişebildiğini kontrol edin.",
            "Provider sürüm değişikliği yaptıysanız `terraform init -upgrade` ile lock dosyasını güncelleyin.",
        ],
        "commands": ["terraform -chdir=terraform/envs/dev init -input=false"],
    },
    {
        "match": ["terraform validate"],
        "doing": "Terraform modüllerinde sözdizimi, değişken tipi ve referans tutarlılığını doğruluyor...",
        "purpose": "AWS'e gitmeden önce geçersiz kaynak argümanlarını ve eksik değişkenleri yakalar.",
        "cause": "Bir `.tf` dosyasında yazım hatası, tanımlanmamış değişken veya yanlış modül çıktısı referansı var.",
        "fixes": [
            "Hata mesajındaki dosya ve satır numarasını açıp eksik/yanlış değişken veya output adını düzeltin.",
            "Yerelde `terraform validate` ile doğrulayıp pushlayın.",
        ],
        "commands": ["terraform -chdir=terraform/envs/dev validate"],
    },
    {
        "match": ["terraform plan"],
        "doing": "AWS mevcut durumu ile kod arasındaki farkı hesaplayıp uygulanacak değişiklik planını üretiyor...",
        "purpose": "Hiçbir kaynağı değiştirmeden tam olarak nelerin oluşturulacağını/silineceğini önceden gösterir.",
        "cause": "Terraform planı sırasında eksik değişken, devlet kilidi (state lock) veya AWS okuma yetkisi hatası oluştu.",
        "fixes": [
            "Aynı anda başka bir deploy/teardown çalışmıyorsa state kilidinin açılmasını bekleyin.",
            "`terraform.tfvars` ve `variables.tf` içindeki zorunlu değişkenlerin verildiğini kontrol edin.",
        ],
        "commands": [],
    },
    {
        "match": ["policy unit tests"],
        "doing": "OPA/Rego politika kurallarının kendi birim testlerini (`conftest verify`) çalıştırıyor...",
        "purpose": "Güvenlik ve bütçe kurallarının kendisinde mantık hatası olmadığını güvenceye alır.",
        "cause": "`policy/` altındaki bir `.rego` dosyasında yapılan değişiklik mevcut politika testlerinden birini kırdı.",
        "fixes": [
            "`policy/` içindeki `.rego` ve `*_test.rego` dosyalarını kontrol edip kural/test uyumunu sağlayın.",
        ],
        "commands": ["conftest verify --policy policy"],
    },
    {
        "match": ["policy check (plan)"],
        "doing": "Üretilen Terraform planını OPA kurallarına (yasaklı kaynaklar, zorunlu etiketler, Fargate boyutu) göre denetliyor...",
        "purpose": "NAT Gateway, RDS gibi maliyetli yasaklı kaynakları veya etiketsiz kaynakları merge öncesi engeller.",
        "cause": "Plan içinde `forbidden.rego` tarafından yasaklanan bir kaynak tipi (örn. `aws_nat_gateway`, `aws_db_instance`) veya `tags.rego` zorunlu etiketlerinden eksik olan biri var.",
        "fixes": [
            "Yasaklı bir kaynak yanlışlıkla eklendiyse Terraform kodundan kaldırın.",
            "Startup/enterprise ortamında bu kaynak bilinçli gerekiyorsa `finops-guard.yml` → `guardrails.allowed_resource_types` listesine ekleyin.",
            "Etiket hatasıysa `provider \"aws\" { default_tags { ... } }` bloğunda `Project`, `Owner`, `Environment` bulunduğundan emin olun.",
        ],
        "commands": [],
    },
    {
        "match": ["cost of base branch", "cost difference of pr", "infracost"],
        "doing": "Infracost ile taban dal ve PR arasındaki aylık AWS maliyet farkını hesaplıyor...",
        "purpose": "Kod birleşmeden önce AWS faturasına ne kadar ek yük geleceğini dolar bazında görünür kılar.",
        "cause": "Infracost API anahtarı (`INFRACOST_API_KEY`) eksik/geçersiz veya Terraform modülünde çözümlenemeyen bir blok var.",
        "fixes": [
            "GitHub Secrets içinde `INFRACOST_API_KEY` değerinin tanımlı olduğunu kontrol edin.",
            "`terraform/envs/dev` altında sözdizimi hatası olmadığını doğrulayın.",
        ],
        "commands": [],
    },
    {
        "match": ["p90 forecast"],
        "doing": "İstatistiksel P90 üst sınır maliyet tahmin modelini çalıştırıp PR özet raporunu hazırlıyor...",
        "purpose": "Statik Infracost tahminine gerçekçi trafik ve operasyonel dalgalanma payı ekleyerek iyimser sürprizleri önler.",
        "cause": "`ml/forecast_pr.py` veya `finops-guard.yml` yapılandırma dosyasında geçersiz alan/biçim var.",
        "fixes": [
            "`finops-guard.yml` YAML sözdizimini ve `ml/forecast_pr.py` testlerini kontrol edin.",
        ],
        "commands": ["cd ml; pytest -q"],
    },
    {
        "match": ["budget policy check"],
        "doing": "Hesaplanan maliyet ve P90 tahminini `finops-guard.yml` bütçe tavanı ve %30 artış kuralıyla karşılaştırıyor...",
        "purpose": "Bütçeyi aşan veya tek PR'da maliyeti ani sıçratan değişikliklerin `main`'e girmesini otomatik engeller.",
        "cause": "PR'ın tahmini aylık maliyeti (veya P90 üst sınırı) `finops-guard.yml` bütçe limitini ya da `max_increase_percent` (%30) artış sınırını aştı.",
        "fixes": [
            "PR'daki Infracost/FinOps Guard yorumundan en pahalı kaynağı bulun (örn. büyük Fargate CPU/RAM, ekstra task, RDS, NAT Gateway).",
            "Kaynağı küçültün (örn. `cpu = 256`, `memory = 512`, `desired_count = 1`) veya gereksiz servisi kapatın.",
            "Maliyet artışı gerçekten iş gereği onaylıysa `finops-guard.yml` dosyasındaki ortam bütçesini veya artış limitini bilinçli güncelleyin.",
        ],
        "commands": [],
    },
    {
        "match": ["checkov"],
        "doing": "Checkov ile tüm Terraform kaynaklarını AWS güvenlik ve uyumluluk kurallarına (`CKV_AWS_*`) karşı tarıyor...",
        "purpose": "Açık S3 kovası, wildcard (`*`) IAM izni veya şifresiz veri tabanı gibi güvenlik açıklarını engeller.",
        "cause": "Bir Terraform kaynağı Checkov güvenlik kurallarından birini (`CKV_AWS_*`) ihlal etti (`soft_fail: false`).",
        "fixes": [
            "Hata çıktısındaki `CKV_AWS_...` kural kodunu ve kaynak adını kontrol edin.",
            "IAM politikasıysa `Resource = \"*\"` yerine spesifik ARN kullanın; S3/DynamoDB ise şifreleme ve public access block açın.",
            "Kural yalnızca demo/maliyet nedeniyle bilinçli atlanacaksa gerekçesiyle `.checkov.yaml` dosyasına ekleyin.",
        ],
        "commands": ["checkov -d terraform --framework terraform --config-file .checkov.yaml"],
    },
    {
        "match": ["trivy"],
        "doing": "Trivy ile oluşturulan Docker imajındaki işletim sistemi ve Python paketlerini CRITICAL/HIGH CVE'lere karşı tarıyor...",
        "purpose": "Bilinen yüksek riskli güvenlik açığı taşıyan konteyner imajının AWS'e çıkmasını engeller.",
        "cause": "Docker imajında yaması yayınlanmış CRITICAL veya HIGH seviye bir güvenlik açığı (CVE) bulundu.",
        "fixes": [
            "Etkilenen Python paketini (`app/requirements.txt`) güncel güvenli sürüme yükseltin.",
            "OS paketi kaynaklıysa `app/Dockerfile` içindeki `python:3.12-slim` ve `apt-get upgrade` adımlarını kontrol edin.",
        ],
        "commands": [],
    },
    {
        "match": ["ai finops & pr advisor"],
        "doing": "AI FinOps & PR Danışmanı tüm kapı sonuçlarını inceleyip Türkçe teşhis ve tasarruf önerisi hazırlıyor...",
        "purpose": "Geliştiriciye PR üzerinde doğrudan okunabilir maliyet ve hata çözüm özeti sunar (asla merge engellemez).",
        "cause": "Anthropic API anahtarı eksik/kota dışı olabilir; bu adım advisory (engelleyici olmayan) moddadır.",
        "fixes": [
            "`ANTHROPIC_API_KEY` secret'ının geçerli olduğunu kontrol edin.",
        ],
        "commands": [],
    },
    {
        "match": ["send proactive pr summary", "notify telegram"],
        "doing": "PR veya dağıtım sonucunu anlık olarak Telegram botuna iletiyor...",
        "purpose": "Geliştiricinin GitHub ekranını takip etmeden telefondan anlık durum haberi almasını sağlar.",
        "cause": "`TELEGRAM_BOT_TOKEN` veya `TELEGRAM_CHAT_ID` geçersiz/eksik olabilir.",
        "fixes": [
            "GitHub Secrets'ta `TELEGRAM_BOT_TOKEN` ve `TELEGRAM_CHAT_ID` değerlerini kontrol edin.",
        ],
        "commands": [],
    },
    {
        "match": ["deploy (terraform apply)"],
        "doing": "Terraform apply ile AWS üzerinde VPC, ALB, ECS Fargate, DynamoDB ve S3 kaynaklarını canlı oluşturuyor/güncelliyor...",
        "purpose": "Onaylanmış `main` kodunu gerçek AWS `dev` ortamına sıfır manuel müdahaleyle taşır.",
        "cause": "AWS API bir kaynak parametresini reddetti (örn. geçersiz karakter, çakışan isim, yetki veya ECS servis başlatma hatası).",
        "fixes": [
            "Aşağıdaki hata satırındaki AWS kaynak adresini (`module...`) inceleyin.",
            "Security Group açıklaması hatasıysa kesme işareti (`'`) ve Türkçe karakterleri kaldırın.",
            "ECS servisi sağlıklı olamadıysa CloudWatch `/ecs/finops-guard-dev` loglarını kontrol edin.",
        ],
        "commands": [],
    },
    {
        "match": ["smoke test the running service"],
        "doing": "Canlı ALB/ECS adresinden `/health` ve `/version` uçlarını sorgulayarak yeni sürümün sağlıklı çalıştığını doğruluyor...",
        "purpose": "Hatalı sürümün canlıda kalmasını önler; başarısız olursa bir sonraki adımda otomatik geri almayı tetikler.",
        "cause": "Canlı servis 5 dakika içinde HTTP 200 dönmedi veya beklenen commit sürümü (`sha-...`) yerine eski sürüm yanıt verdi.",
        "fixes": [
            "ECS görevlerinin `RUNNING` durumuna geçip geçmediğini ve `/health` yanıtını kontrol edin.",
            "`simulate_failure` açık değilse konteyner başlangıç loglarında (`CloudWatch Logs`) uygulama hatası arayın.",
            "Merak etmeyin: `Roll back` adımı ortamı otomatik olarak son çalışan sürüme döndürür.",
        ],
        "commands": [],
    },
    {
        "match": ["roll back"],
        "doing": "Dağıtım başarısız olduğu için ortamı otomatik olarak önceki çalışan sürüme (veya 0 göreve) geri alıyor...",
        "purpose": "Hatalı bir sürüm sonrası canlı ortamı kendi kendine kurtarır (Self-Healing CD).",
        "cause": "Önceki sürüm geri yüklenirken Terraform/AWS hatası oluştu.",
        "fixes": [
            "Terraform state durumunu kontrol edin ve gerekirse `Tear down dev` ile temiz başlangıç yapın.",
        ],
        "commands": [],
    },
    {
        "match": ["terraform destroy"],
        "doing": "Dev ortamındaki tüm AWS kaynaklarını güvenli şekilde siliyor (maliyeti $0'a indiriyor)...",
        "purpose": "Çalışmayan veya test biten ortamların gereksiz AWS faturası üretmesini tamamen durdurur.",
        "cause": "Bir AWS kaynağı bağımlılık veya silme koruması nedeniyle silinemedi.",
        "fixes": [
            "Hata veren kaynağın AWS konsolunda bağlı alt kaynağı (ENI, hedef grubu vb.) olup olmadığını kontrol edip yıkımı tekrar tetikleyin.",
        ],
        "commands": [],
    },
    {
        "match": ["checkout", "setup python", "setup-terraform", "setup infracost", "install ", "log in to ecr", "download"],
        "doing": "Çalışma ortamını ve gerekli CLI araçlarını hazırlıyor...",
        "purpose": "Bir sonraki denetim veya dağıtım adımının sorunsuz koşması için araçları kurar.",
        "cause": "Ağ kesintisi, indirilen paket/checksum hatası veya eksik secret oluştu.",
        "fixes": [
            "Geçici bir ağ hatasıysa GitHub Actions üzerinden 'Re-run failed jobs' ile tekrar deneyin.",
        ],
        "commands": [],
    },
]


def describe_job(job_name: str) -> dict[str, str]:
    key = (job_name or "").strip().lower()
    for catalog_key, info in JOB_CATALOG.items():
        if catalog_key in key:
            return info
    return {
        "title": job_name or "Pipeline Aşaması",
        "short": job_name or "Aşama",
        "purpose": "Bu CI/CD aşaması otomasyon adımlarını sırayla çalıştırır.",
    }


def describe_step(step_name: str) -> dict[str, Any]:
    lower = (step_name or "").strip().lower()
    for rule in STEP_RULES:
        if any(token in lower for token in rule["match"]):
            return rule
    return {
        "doing": f"'{step_name}' adımı yürütülüyor...",
        "purpose": "Workflow tanımındaki bu adım pipeline akışının bir parçası olarak çalışır.",
        "cause": f"'{step_name}' adımı sıfırdan farklı çıkış koduyla sonlandı.",
        "fixes": [
            "GitHub Actions adım çıktısını inceleyin.",
            "Hatayı yerelde tekrar üretip düzelttikten sonra PR dalına yeni commit gönderin.",
        ],
        "commands": [],
    }


def clean_log_line(line: str) -> str:
    text = _ANSI_RE.sub("", line)
    text = _TS_PREFIX_RE.sub("", text)
    return text.rstrip()


def extract_error_lines(raw_log: str, limit: int = 18) -> list[str]:
    """Ham GitHub Actions logundan en anlamlı hata satırlarını ayıklar."""
    if not raw_log:
        return []
    lines = [clean_log_line(ln) for ln in raw_log.splitlines()]
    keywords = (
        "error:",
        "error ",
        "fail ",
        "fail -",
        "failed",
        "ckv_aws_",
        "ckv2_aws_",
        "critical",
        "high",
        "cve-",
        "assertionerror",
        "invalidparametervalue",
        "denied",
        "traceback",
        "exit code 1",
        "missing required tags",
        "forbidden by the cost guardrails",
        "required test coverage",
    )
    hits: list[str] = []
    for idx, ln in enumerate(lines):
        low = ln.lower()
        if any(k in low for k in keywords) and not low.startswith("##[debug]"):
            # Hata satırından sonraki 1-2 bağlam satırını da yakala
            for offset in range(0, 2):
                if idx + offset < len(lines):
                    cand = lines[idx + offset].strip()
                    if cand and cand not in hits:
                        hits.append(cand[:260])
        if len(hits) >= limit:
            break
    if not hits:
        tail = [ln.strip()[:260] for ln in lines[-limit:] if ln.strip()]
        return tail
    return hits[:limit]


def diagnose_failure(
    *,
    job_name: str,
    step_name: str,
    raw_log: str = "",
    advisor_md: str = "",
    html_url: str = "",
) -> dict[str, Any]:
    """Başarısız bir adım için kök neden, çözüm adımları ve komutları üretir."""
    step_info = describe_step(step_name)
    matched_lines = extract_error_lines(raw_log)
    joined = "\n".join(matched_lines)

    root_cause = step_info["cause"]
    fixes = list(step_info["fixes"])
    commands = list(step_info["commands"])
    detected_tag = "Kural Tabanlı Teşhis"

    # --- Ham log desenlerinden nokta atışı teşhis ---
    if re.search(r"Invalid security group description", joined, re.I):
        detected_tag = "AWS EC2 Güvenlik Grubu Karakter Hatası"
        root_cause = (
            "AWS EC2 Security Group `description` alanında kesme işareti (`'`) veya "
            "desteklenmeyen özel/Türkçe karakter bulundu."
        )
        fixes = [
            "Hata satırında belirtilen `.tf` dosyasındaki `description = \"...\"` alanından kesme işareti (`'`) ve Türkçe karakterleri kaldırın.",
            "`terraform fmt -recursive terraform/` çalıştırıp PR açarak birleştirin.",
        ]
        commands = ["terraform fmt -recursive terraform/"]

    elif re.search(r"CKV2?_AWS_\d+", joined):
        codes = sorted(set(re.findall(r"CKV2?_AWS_\d+", joined)))[:5]
        detected_tag = f"Checkov Güvenlik İhlali ({', '.join(codes)})"
        root_cause = (
            f"Terraform kodunuz şu Checkov güvenlik kurallarını ihlal etti: {', '.join(codes)}. "
            "Güvenlik kapısı (`soft_fail: false`) bu nedenle PR'ı engelledi."
        )
        fixes = [
            f"İlgili kaynakta {', '.join(codes)} kuralının gerektirdiği güvenlik ayarını (en az yetkili IAM ARN, şifreleme, public block vb.) ekleyin.",
            "Kural yalnızca demo/maliyet kısıtı nedeniyle bilinçli atlanacaksa gerekçeli yorumla `.checkov.yaml` içine ekleyin.",
        ]
        commands = ["checkov -d terraform --framework terraform --config-file .checkov.yaml"]

    elif re.search(r"forbidden by the cost guardrails", joined, re.I):
        m = re.search(r"resource type ([a-z0-9_]+)", joined, re.I)
        rtype = m.group(1) if m else "yasaklı kaynak"
        detected_tag = f"OPA Maliyet Koruması ({rtype})"
        root_cause = (
            f"Terraform planı `{rtype}` tipinde yüksek sabit maliyetli bir kaynak oluşturmaya çalıştı. "
            "`policy/terraform/forbidden.rego` bu kaynağa mevcut profilde izin vermiyor."
        )
        fixes = [
            f"`{rtype}` kaynağı yanlışlıkla eklendiyse Terraform kodundan kaldırın.",
            f"Startup/enterprise ortamı için bilinçli gerekiyorsa `finops-guard.yml` → `guardrails.allowed_resource_types` listesine `{rtype}` ekleyin.",
        ]
        commands = []

    elif re.search(r"missing required tags", joined, re.I):
        detected_tag = "OPA Zorunlu Etiket İhlali"
        root_cause = (
            "Bir AWS kaynağında zorunlu maliyet takip etiketlerinden (`Project`, `Owner`, `Environment`) "
            "en az biri eksik."
        )
        fixes = [
            "`terraform/envs/dev/main.tf` içindeki `provider \"aws\" { default_tags { ... } }` bloğunun bozulmadığını doğrulayın.",
            "Özel kaynak etiketleri varsa zorunlu 3 etiketi koruyun.",
        ]
        commands = []

    elif re.search(r"(monthly budget|exceeds|max_increase_percent|budget limit|artış)", joined, re.I):
        detected_tag = "FinOps Bütçe Kapısı Engeli"
        root_cause = (
            "PR'ın tahmini aylık maliyeti (Infracost veya P90 üst sınırı) `finops-guard.yml` "
            "dosyasındaki bütçe tavanını veya tek PR %30 artış sınırını aştı."
        )
        fixes = [
            "PR yorumundaki kaynak maliyet dökümünden en maliyetli kaynağı inceleyin.",
            "Fargate CPU/RAM, görev sayısı (`desired_count`) veya ek servisleri (`enable_rds`, `enable_alb`) küçültün.",
            "Artış iş gereği onaylıysa `finops-guard.yml` bütçe/artış limitini bilinçli güncelleyin.",
        ]
        commands = []

    elif re.search(r"CVE-\d{4}-\d+", joined):
        cves = sorted(set(re.findall(r"CVE-\d{4}-\d+", joined)))[:5]
        detected_tag = f"Trivy İmaj Zafiyeti ({', '.join(cves)})"
        root_cause = (
            f"Docker imajında CRITICAL/HIGH seviye güvenlik açıkları tespit edildi: {', '.join(cves)}."
        )
        fixes = [
            "Etkilenen Python kütüphanesini `app/requirements.txt` içinde güvenli yeni sürüme yükseltin.",
            "İşletim sistemi paketi açığıysa `app/Dockerfile` içindeki `apt-get upgrade` ve taban imaj sürümünü güncelleyin.",
        ]
        commands = ["docker build -t finops-app:scan ./app"]

    elif re.search(r"Required test coverage of \d+% not reached", joined, re.I):
        detected_tag = "Pytest Kapsama Kapısı (<%90)"
        root_cause = "Uygulama test kapsaması zorunlu %90 eşiğinin altında kaldı."
        fixes = [
            "Aşağıdaki komutla test edilmeyen satır numaralarını (`Missing`) görün ve yeni test senaryoları ekleyin.",
        ]
        commands = [
            "cd app; pytest --cov=main --cov=saas --cov=storage --cov=admin --cov-report=term-missing --cov-fail-under=90"
        ]

    elif re.search(r"Error acquiring the state lock", joined, re.I):
        detected_tag = "Terraform State Kilidi Çakışması"
        root_cause = "Aynı anda başka bir Terraform işlemi `dev` state dosyasını kilitli tutuyor."
        fixes = [
            "Diğer çalışan Deploy/Teardown işinin bitmesini bekleyip 'Re-run failed jobs' yapın.",
        ]
        commands = []

    return {
        "job_name": job_name,
        "step_name": step_name,
        "tag": detected_tag,
        "root_cause": root_cause,
        "fixes": fixes,
        "commands": commands,
        "log_lines": matched_lines,
        "advisor_excerpt": advisor_md.strip()[:1600] if advisor_md else "",
        "html_url": html_url,
    }
