import json
from datetime import datetime, timezone

import pytest

import make_snapshot as ms

DOC = {
    "totalMonthlyCost": "30.0",
    "projects": [
        {
            "breakdown": {
                "resources": [
                    {"name": "module.ecs.aws_ecs_service.app", "monthlyCost": "10"},
                    {"name": "module.alb[0].aws_lb.this", "monthlyCost": "20"},
                ]
            }
        }
    ],
}


def test_resolve_defaults_to_solo_profile():
    b = ms.resolve_budget({})
    assert (b["limit"], b["mode"], b["gate"]) == (30, "block", "total")
    assert b["environment"] == "dev"


def test_budget_overrides_profile():
    b = ms.resolve_budget({"profile": "startup", "budget": {"monthly_usd": 60}})
    assert b["limit"] == 60 and b["mode"] == "block"


def test_environment_overrides_budget():
    cfg = {
        "environment": "prod",
        "budget": {"monthly_usd": 30, "mode": "block"},
        "environments": {"prod": {"monthly_usd": 400, "mode": "warn"}},
    }
    b = ms.resolve_budget(cfg)
    assert (b["limit"], b["mode"]) == (400, "warn")


def test_unknown_profile_falls_back_to_solo():
    assert ms.resolve_budget({"profile": "x"})["limit"] == 30


def test_snapshot_contains_numbers_resources_and_tips():
    now = datetime(2026, 12, 5, 8, 30, tzinfo=timezone.utc)
    snap = ms.build_snapshot(DOC, {"budget": {"gate": "max"}}, now=now)
    assert snap["generated_at"] == "2026-12-05 08:30 UTC"
    assert snap["static_total"] == 30
    assert snap["p90"] > 0
    assert snap["gate"] == "max"
    assert {r["type"] for r in snap["resources"]} == {"aws_ecs_service", "aws_lb"}
    assert snap["tips"]
    json.dumps(snap)  # must be serialisable


def test_missing_total_raises():
    with pytest.raises(ValueError):
        ms.build_snapshot({"projects": []}, {})


def test_cli_writes_file(tmp_path):
    src = tmp_path / "in.json"
    src.write_text(json.dumps(DOC))
    cfg = tmp_path / "cfg.yml"
    cfg.write_text("environment: dev\nbudget:\n  monthly_usd: 50\n")
    out = tmp_path / "sub" / "snap.json"
    code = ms.main(["--infracost", str(src), "--config", str(cfg), "--out", str(out)])
    assert code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["limit"] == 50 and data["source"] == "infracost"


def test_cli_fails_without_total(tmp_path):
    src = tmp_path / "bad.json"
    src.write_text("{}")
    out = tmp_path / "snap.json"
    assert ms.main(["--infracost", str(src), "--out", str(out)]) == 2
    assert not out.exists()
