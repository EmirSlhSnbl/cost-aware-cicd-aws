"""FinOps Guard maliyet panosu: /admin

Uygulama yalnızca hazır bir JSON anlık görüntüsünü (cost_snapshot.json) okur.
Anlık görüntüyü CI üretir (ml/make_snapshot.py); uygulama AWS'e hiç bağlanmaz,
bu yüzden panoyu açmak için ek IAM izni gerekmez.

Güvenlik:
- ADMIN_TOKEN ortam değişkeni tanımlı değilse /admin yoktur (404). Varsayılan: kapalı.
- Tanımlıysa HTTP Basic doğrulaması istenir (kullanıcı: admin, parola: ADMIN_TOKEN).
- Not: HTTPS olmadan Basic parolası ağda açık gider. Gerçek parola kullanmayın;
  üretimde TLS (ALB + ACM sertifikası) gerekir.
"""

import hmac
import json
import os
from pathlib import Path

from flask import Blueprint, Response, abort, jsonify, render_template, request

bp = Blueprint("admin", __name__, template_folder="templates")

DEFAULT_SNAPSHOT = Path(__file__).parent / "data" / "cost_snapshot.json"


def _snapshot_path() -> Path:
    return Path(os.getenv("COST_SNAPSHOT", str(DEFAULT_SNAPSHOT)))


def load_snapshot() -> dict | None:
    """Anlık görüntüyü okur; dosya yok ya da bozuksa None döner."""
    try:
        data = json.loads(_snapshot_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _num(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def build_view(snap: dict) -> dict:
    """Şablonun kullanacağı hazır değerler."""
    static = _num(snap.get("static_total"))
    p90 = _num(snap.get("p90"))
    limit = _num(snap.get("limit"), 30.0)
    warn_at = _num(snap.get("warn_at_percent"), 80.0)
    gate = snap.get("gate") if snap.get("gate") in ("total", "p90", "max") else "total"
    cost = {"total": static, "p90": p90, "max": max(static, p90)}[gate]
    percent = (cost / limit * 100) if limit > 0 else 0.0
    if cost > limit:
        status = "over"
    elif percent > warn_at:
        status = "warn"
    else:
        status = "ok"

    resources = []
    for res in snap.get("resources") or []:
        value = _num(res.get("cost"))
        resources.append(
            {
                "name": str(res.get("name", "")),
                "type": str(res.get("type", "")),
                "cost": value,
                "share": (value / static * 100) if static > 0 else 0.0,
            }
        )
    resources.sort(key=lambda r: r["cost"], reverse=True)

    tips = [
        {"text": str(t.get("text", "")), "saving": _num(t.get("saving"))}
        for t in snap.get("tips") or []
    ]
    return {
        "static": static,
        "p90": p90,
        "limit": limit,
        "cost": cost,
        "gate": gate,
        "mode": snap.get("mode", "block"),
        "percent": percent,
        "bar": min(percent, 100.0),
        "status": status,
        "environment": snap.get("environment", "?"),
        "profile": snap.get("profile", "?"),
        "generated_at": snap.get("generated_at", "?"),
        "is_sample": snap.get("source") == "sample",
        "resources": resources,
        "tips": tips,
    }


@bp.before_request
def _guard():
    token = os.getenv("ADMIN_TOKEN", "")
    if not token:
        abort(404)
    auth = request.authorization
    if auth is not None and auth.type == "basic":
        user_ok = hmac.compare_digest((auth.username or "").encode(), b"admin")
        pass_ok = hmac.compare_digest((auth.password or "").encode(), token.encode())
        if user_ok and pass_ok:
            return None
    return Response(
        "Giriş gerekli", 401, {"WWW-Authenticate": 'Basic realm="FinOps Guard"'}
    )


@bp.get("/admin")
def dashboard():
    snap = load_snapshot()
    view = build_view(snap) if snap else None
    return render_template("admin.html", view=view)


@bp.get("/admin/data.json")
def data():
    snap = load_snapshot()
    if snap is None:
        return jsonify({"error": "no snapshot"}), 404
    return jsonify(snap)
