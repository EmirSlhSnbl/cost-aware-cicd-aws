import base64
import json

import pytest
from flask import Flask

import admin

SNAP = {
    "generated_at": "2026-12-05 08:30 UTC",
    "source": "infracost",
    "environment": "dev",
    "profile": "solo",
    "static_total": 20.0,
    "p90": 22.0,
    "limit": 30,
    "mode": "block",
    "gate": "max",
    "warn_at_percent": 80,
    "resources": [
        {"name": "small", "type": "aws_s3_bucket", "cost": 1.0},
        {"name": "module.alb[0].aws_lb.this", "type": "aws_lb", "cost": 19.0},
    ],
    "tips": [{"text": "ALB gereksiz olabilir", "saving": 19.0}],
}


def auth(password="s3cret", user="admin"):
    raw = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {raw}"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    snap = tmp_path / "snap.json"
    snap.write_text(json.dumps(SNAP), encoding="utf-8")
    monkeypatch.setenv("COST_SNAPSHOT", str(snap))
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    app = Flask(__name__)
    app.register_blueprint(admin.bp)
    import shop

    app.register_blueprint(shop.bp)
    return app.test_client()


def test_disabled_without_token_is_404(client, monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN")
    assert client.get("/admin", headers=auth()).status_code == 404
    assert client.get("/admin/data.json", headers=auth()).status_code == 404


def test_requires_credentials(client):
    r = client.get("/admin")
    assert r.status_code == 401
    assert "Basic" in r.headers["WWW-Authenticate"]


@pytest.mark.parametrize(
    "headers",
    [auth(password="wrong"), auth(user="root"), {"Authorization": "Bearer s3cret"}],
)
def test_wrong_credentials_rejected(client, headers):
    assert client.get("/admin", headers=headers).status_code == 401


def test_dashboard_shows_numbers(client):
    r = client.get("/admin", headers=auth())
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "22.00" in html and "30.00" in html
    assert "module.alb[0].aws_lb.this" in html
    assert "ALB gereksiz olabilir" in html
    assert "ÖRNEK VERİ" not in html


def test_sample_badge_shown(client, tmp_path, monkeypatch):
    path = tmp_path / "sample.json"
    path.write_text(json.dumps({**SNAP, "source": "sample"}), encoding="utf-8")
    monkeypatch.setenv("COST_SNAPSHOT", str(path))
    assert "ÖRNEK VERİ" in client.get("/admin", headers=auth()).get_data(as_text=True)


def test_resource_names_are_escaped(client, tmp_path, monkeypatch):
    evil = {**SNAP, "resources": [{"name": "<script>alert(1)</script>", "cost": 1}]}
    path = tmp_path / "evil.json"
    path.write_text(json.dumps(evil), encoding="utf-8")
    monkeypatch.setenv("COST_SNAPSHOT", str(path))
    html = client.get("/admin", headers=auth()).get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_missing_snapshot_shows_hint(client, monkeypatch, tmp_path):
    monkeypatch.setenv("COST_SNAPSHOT", str(tmp_path / "none.json"))
    r = client.get("/admin", headers=auth())
    assert r.status_code == 200
    assert "Henüz maliyet verisi yok" in r.get_data(as_text=True)
    assert client.get("/admin/data.json", headers=auth()).status_code == 404


@pytest.mark.parametrize("content", ["not json", "[1, 2]"])
def test_broken_snapshot_does_not_crash(client, monkeypatch, tmp_path, content):
    path = tmp_path / "broken.json"
    path.write_text(content, encoding="utf-8")
    monkeypatch.setenv("COST_SNAPSHOT", str(path))
    r = client.get("/admin", headers=auth())
    assert r.status_code == 200
    assert "Henüz maliyet verisi yok" in r.get_data(as_text=True)


def test_data_json_returns_snapshot(client):
    assert client.get("/admin/data.json", headers=auth()).get_json()["p90"] == 22.0


def test_shop_pages_stay_public(client):
    assert client.get("/").status_code == 200


@pytest.mark.parametrize(
    ("static", "p90", "gate", "status"),
    [
        (10, 5, "total", "ok"),
        (25, 5, "total", "warn"),
        (31, 5, "total", "over"),
        (10, 40, "max", "over"),
        (10, 40, "p90", "over"),
        (10, 5, "weird", "ok"),
    ],
)
def test_status_levels(static, p90, gate, status):
    snap = {"static_total": static, "p90": p90, "gate": gate, "limit": 30}
    assert admin.build_view(snap)["status"] == status


def test_zero_limit_and_bad_numbers_are_safe():
    view = admin.build_view(
        {"static_total": "abc", "limit": 0, "resources": [{"cost": None}]}
    )
    assert view["percent"] == 0.0
    assert view["resources"][0]["share"] == 0.0


def test_snapshot_path_defaults_to_data_folder(monkeypatch):
    monkeypatch.delenv("COST_SNAPSHOT", raising=False)
    assert admin._snapshot_path().name == "cost_snapshot.json"


def test_real_app_hides_admin_by_default(monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    import main

    assert main.app.test_client().get("/admin").status_code == 404


def test_real_app_asks_for_login_when_enabled(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    import main

    client = main.app.test_client()
    assert client.get("/admin").status_code == 401
    assert client.get("/admin", headers=auth()).status_code == 200
    assert client.get("/health").status_code == 200
