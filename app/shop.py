"""FinOps Guard örnek web sitesi: Kitap Durağı (Startup E-Ticaret Vitrini).

Bilerek durumsuz (stateless) tutuldu: sepet ve indirim durumu tarayıcıda
(localStorage) durur. Böylece birden fazla ECS Fargate görevi arkada çalışsa
da oturum paylaşımı gerekmez.
"""

import os

from flask import Blueprint, abort, jsonify, render_template, request

bp = Blueprint(
    "shop",
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/static",
)

PRODUCTS = [
    {
        "id": 1,
        "name": "Bulut Mimarisi 101",
        "author": "Dr. Selim Karahan",
        "price": 229.90,
        "category": "Bulut",
        "pages": 342,
        "year": 2026,
        "isbn": "978-605-0101-01-4",
        "rating": 4.8,
        "reviews": 128,
        "badge": "Çok Satan",
        "cover_from": "#0f172a",
        "cover_to": "#1d4ed8",
        "desc": "Yüksek erişilebilirlik, ağ tasarımı ve ölçeklenebilir AWS mimarisine pratik giriş.",
        "highlights": [
            "VPC, alt ağ ve güvenlik duvarı tasarım kalıpları",
            "Durumsuz servisler ve yatay ölçekleme prensipleri",
            "Gerçek üretim mimarisi vaka analizleri",
        ],
    },
    {
        "id": 2,
        "name": "Terraform ile Altyapı",
        "author": "Zeynep Aksoy",
        "price": 279.00,
        "category": "DevOps",
        "pages": 416,
        "year": 2026,
        "isbn": "978-605-0101-02-1",
        "rating": 4.9,
        "reviews": 194,
        "badge": "Editör Seçimi",
        "cover_from": "#312e81",
        "cover_to": "#6d28d9",
        "desc": "Modüler IaC, uzak state yönetimi ve ekip ölçeğinde güvenli bulut otomasyonu.",
        "highlights": [
            "Yeniden kullanılabilir modül ve ortam ayrımı",
            "S3 remote state kilitleme ve sürümleme stratejileri",
            "OPA/Conftest ile politika doğrulaması",
        ],
    },
    {
        "id": 3,
        "name": "CI/CD Uygulamaları",
        "author": "Mert Demirtaş",
        "price": 249.50,
        "category": "DevOps",
        "pages": 368,
        "year": 2025,
        "isbn": "978-605-0101-03-8",
        "rating": 4.7,
        "reviews": 92,
        "badge": "",
        "cover_from": "#064e3b",
        "cover_to": "#0f766e",
        "desc": "GitHub Actions, değişmez imaj etiketleri, sağlık testi ve otomatik geri alma rehberi.",
        "highlights": [
            "GitHub OIDC ile kalıcı anahtarsız dağıtım",
            "Deployment circuit breaker ve sıfır kesinti",
            "Yeniden kullanılabilir workflow_call şablonları",
        ],
    },
    {
        "id": 4,
        "name": "FinOps Rehberi",
        "author": "Ece Yılmaz & Can Arslan",
        "price": 319.00,
        "category": "Bulut",
        "pages": 390,
        "year": 2026,
        "isbn": "978-605-0101-04-5",
        "rating": 4.9,
        "reviews": 163,
        "badge": "Yeni Baskı",
        "cover_from": "#7c2d12",
        "cover_to": "#d97706",
        "desc": "Shift-Left maliyet kontrolü, bütçe politikaları ve bulut harcama optimizasyonu.",
        "highlights": [
            "Pull Request anında Infracost ile fiyat tahmini",
            "P90 bütçe üst sınırı ve anomali tespiti",
            "Startup'tan kurumsala FinOps kültür dönüşümü",
        ],
    },
    {
        "id": 5,
        "name": "Python ile Veri Analizi",
        "author": "Burak Özkan",
        "price": 219.00,
        "category": "Veri & AI",
        "pages": 324,
        "year": 2025,
        "isbn": "978-605-0101-05-2",
        "rating": 4.6,
        "reviews": 84,
        "badge": "",
        "cover_from": "#134e4a",
        "cover_to": "#0284c7",
        "desc": "Gerçek zamanlı log, metrik ve fatura verilerinden istatistiksel içgörü çıkarma.",
        "highlights": [
            "Dayanıklı istatistikler: Medyan ve MAD ile anomali",
            "Zaman serilerinde burn-rate projeksiyonları",
            "Temiz ve test edilebilir Python veri boru hatları",
        ],
    },
    {
        "id": 6,
        "name": "Üretimde Yapay Zekâ Sistemleri",
        "author": "Doç. Dr. Deniz Aydın",
        "price": 339.90,
        "category": "Veri & AI",
        "pages": 448,
        "year": 2026,
        "isbn": "978-605-0101-06-9",
        "rating": 4.9,
        "reviews": 141,
        "badge": "Çok Satan",
        "cover_from": "#1e1b4b",
        "cover_to": "#2563eb",
        "desc": "Kantil regresyon, güvenilir LLM entegrasyonu, halüsinasyon ve prompt-injection savunması.",
        "highlights": [
            "P90 tahmini ve pinball kaybı değerlendirmesi",
            "Salt-okunur, fail-open LLM danışman mimarisi",
            "Girdi temizleme ve sayısal çıktı doğrulama",
        ],
    },
    {
        "id": 7,
        "name": "DevSecOps ve Konteyner Güvenliği",
        "author": "Kaan Çelik",
        "price": 289.00,
        "category": "Güvenlik",
        "pages": 356,
        "year": 2026,
        "isbn": "978-605-0101-07-6",
        "rating": 4.8,
        "reviews": 107,
        "badge": "Yeni Baskı",
        "cover_from": "#7f1d1d",
        "cover_to": "#b91c1c",
        "desc": "Checkov, Trivy, en az yetki ilkesi ve root olmayan multi-stage konteyner sertleştirme.",
        "highlights": [
            "IaC taramalarında gerekçeli risk kabulü yönetimi",
            "İmaj zafiyet taraması ve değiştirilemez etiketler",
            "Tedarik zinciri ve sır yönetimi en iyi pratikleri",
        ],
    },
    {
        "id": 8,
        "name": "Platform Mühendisliği El Kitabı",
        "author": "Ayşe Kaya",
        "price": 299.00,
        "category": "Güvenlik",
        "pages": 380,
        "year": 2026,
        "isbn": "978-605-0101-08-3",
        "rating": 4.8,
        "reviews": 76,
        "badge": "Editör Seçimi",
        "cover_from": "#1e293b",
        "cover_to": "#0f766e",
        "desc": "Geliştirici deneyimi (IDP), altın yollar (golden paths) ve kurumsal güvenlik korkulukları.",
        "highlights": [
            "Tek komutla self-servis proje kurulum şablonları",
            "Politika kodu ve yapılandırma ayrımı",
            "Ekip verimliliği ve güvenilirlik metrikleri",
        ],
    },
]

CATEGORIES = sorted({p["category"] for p in PRODUCTS})


@bp.app_context_processor
def inject_globals():
    return {
        "version": os.getenv("APP_VERSION", "dev"),
        "categories": CATEGORIES,
    }


def _find(product_id: int):
    return next((p for p in PRODUCTS if p["id"] == product_id), None)


def _filter_products(query: str = "", category: str = "", sort: str = "") -> list[dict]:
    items = list(PRODUCTS)
    if category:
        items = [p for p in items if p["category"].lower() == category.lower()]
    if query:
        q = query.lower()
        items = [
            p
            for p in items
            if q in p["name"].lower()
            or q in p["author"].lower()
            or q in p["desc"].lower()
            or q in p["category"].lower()
        ]
    if sort == "fiyat-artan":
        items.sort(key=lambda p: p["price"])
    elif sort == "fiyat-azalan":
        items.sort(key=lambda p: p["price"], reverse=True)
    elif sort == "puan":
        items.sort(key=lambda p: (p["rating"], p["reviews"]), reverse=True)
    return items


@bp.get("/")
def index():
    featured = [p for p in PRODUCTS if p["badge"]][:4]
    return render_template(
        "index.html",
        featured=featured,
        total_books=len(PRODUCTS),
        total_reviews=sum(p["reviews"] for p in PRODUCTS),
    )


@bp.get("/urunler")
def products():
    q = request.args.get("q", "").strip()
    cat = request.args.get("kategori", "").strip()
    sort = request.args.get("sirala", "").strip()
    items = _filter_products(q, cat, sort)
    return render_template(
        "products.html",
        products=items,
        q=q,
        active_category=cat,
        active_sort=sort,
    )


@bp.get("/urun/<int:product_id>")
def product(product_id: int):
    item = _find(product_id)
    if item is None:
        abort(404)
    related = [
        p for p in PRODUCTS if p["id"] != item["id"] and p["category"] == item["category"]
    ]
    if len(related) < 3:
        extras = [p for p in PRODUCTS if p["id"] != item["id"] and p not in related]
        related.extend(extras[: 3 - len(related)])
    return render_template("product.html", p=item, related=related[:3])


@bp.get("/sepet")
def cart():
    return render_template("cart.html")


@bp.get("/hakkinda")
def about():
    return render_template("about.html", total_books=len(PRODUCTS))


@bp.get("/api/products")
def api_products():
    q = request.args.get("q", "").strip()
    cat = request.args.get("kategori", "").strip()
    sort = request.args.get("sirala", "").strip()
    return jsonify(_filter_products(q, cat, sort))


@bp.get("/api/products/<int:product_id>")
def api_product_detail(product_id: int):
    item = _find(product_id)
    if item is None:
        return jsonify(error="product not found"), 404
    return jsonify(item)



def _evaluate_campaign_discount(code: str, subtotal: float, is_student: bool = False) -> dict:
    """Campaign discount calculator added without unit tests (demo coverage gate)."""
    normalized = (code or "").strip().upper()
    if subtotal <= 0:
        return {"valid": False, "discount": 0.0, "reason": "Sepet bos"}
    if normalized == "FINOPS10":
        rate = 0.10
    elif normalized == "STARTUP20" and subtotal >= 500:
        rate = 0.20
    elif normalized == "OGRENCI15" and is_student:
        rate = 0.15
    elif normalized == "VIP25" and subtotal >= 1500:
        rate = 0.25
    else:
        return {"valid": False, "discount": 0.0, "reason": "Gecersiz veya kosulsuz kupon"}
    discount = round(subtotal * rate, 2)
    final_total = round(max(subtotal - discount, 0.0), 2)
    shipping = 0.0 if final_total >= 500 else 49.90
    return {
        "valid": True,
        "code": normalized,
        "rate": rate,
        "discount": discount,
        "shipping": shipping,
        "grand_total": round(final_total + shipping, 2),
    }


@bp.post("/api/coupon/preview")
def api_coupon_preview():
    payload = request.get_json(silent=True) or {}
    code = str(payload.get("code", ""))
    try:
        subtotal = float(payload.get("subtotal", 0))
    except (TypeError, ValueError):
        return jsonify(error="invalid subtotal"), 400
    is_student = bool(payload.get("is_student", False))
    result = _evaluate_campaign_discount(code, subtotal, is_student=is_student)
    status = 200 if result["valid"] else 422
    return jsonify(result), status
