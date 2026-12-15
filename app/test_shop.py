import pytest
from flask import Flask

import shop


@pytest.fixture()
def client():
    app = Flask(__name__)
    app.register_blueprint(shop.bp)
    return app.test_client()


@pytest.mark.parametrize(
    "path", ["/", "/urunler", "/sepet", "/hakkinda", "/urun/1", "/urun/8"]
)
def test_pages_ok(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "Kitap Durağı" in r.get_data(as_text=True)


def test_unknown_product_404(client):
    assert client.get("/urun/999").status_code == 404


def test_api_products(client):
    data = client.get("/api/products").get_json()
    assert len(data) == 8
    assert all(
        {"id", "name", "author", "price", "category", "rating"} <= set(p) for p in data
    )


def test_api_product_detail_and_404(client):
    r = client.get("/api/products/4")
    assert r.status_code == 200
    assert r.get_json()["name"] == "FinOps Rehberi"
    assert client.get("/api/products/999").status_code == 404


def test_filter_by_category_and_query(client):
    by_cat = client.get("/api/products?kategori=DevOps").get_json()
    assert len(by_cat) == 2
    assert all(p["category"] == "DevOps" for p in by_cat)

    by_q = client.get("/api/products?q=terraform").get_json()
    assert len(by_q) == 1 and by_q[0]["id"] == 2

    empty = client.get("/urunler?q=olmayan-kitap-xyz")
    assert empty.status_code == 200
    assert "bulunamadı" in empty.get_data(as_text=True)


def test_sorting_options(client):
    asc = [p["price"] for p in client.get("/api/products?sirala=fiyat-artan").get_json()]
    desc = [
        p["price"] for p in client.get("/api/products?sirala=fiyat-azalan").get_json()
    ]
    top = [p["rating"] for p in client.get("/api/products?sirala=puan").get_json()]
    assert asc == sorted(asc)
    assert desc == sorted(desc, reverse=True)
    assert top == sorted(top, reverse=True)


def test_ids_unique_and_prices_positive():
    ids = [p["id"] for p in shop.PRODUCTS]
    assert len(ids) == len(set(ids))
    assert all(p["price"] > 0 for p in shop.PRODUCTS)


def test_static_assets_served(client):
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/static/cart.js").status_code == 200


def test_version_shown(client, monkeypatch):
    monkeypatch.setenv("APP_VERSION", "sha-abc1234")
    assert "sha-abc1234" in client.get("/").get_data(as_text=True)
