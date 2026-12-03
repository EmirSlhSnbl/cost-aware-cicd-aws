import json

import pytest

import forecast_pr as fp


def make_doc(ecs=10.6, lb=0.0, rds=0.0, nat=0.0):
    resources = [{"name": "module.ecs.aws_ecs_service.app", "monthlyCost": str(ecs)}]
    if lb:
        resources.append({"name": "module.alb[0].aws_lb.this", "monthlyCost": str(lb)})
    if rds:
        resources.append(
            {"name": "module.rds[0].aws_db_instance.this", "monthlyCost": str(rds)}
        )
    if nat:
        resources.append(
            {"name": "module.network.aws_nat_gateway.this", "monthlyCost": str(nat)}
        )
    total = ecs + lb + rds + nat
    return {
        "totalMonthlyCost": str(total),
        "projects": [{"breakdown": {"resources": resources}}],
    }


def test_resource_costs_extracts_type_from_name():
    res = fp.resource_costs(make_doc(lb=20))
    assert {r["type"] for r in res} == {"aws_ecs_service", "aws_lb"}


def test_resource_type_field_is_preferred():
    doc = {
        "projects": [
            {
                "breakdown": {
                    "resources": [
                        {"name": "x", "resourceType": "aws_lb", "monthlyCost": "5"}
                    ]
                }
            }
        ]
    }
    assert fp.resource_costs(doc)[0]["type"] == "aws_lb"


def test_ratio_is_deterministic_and_env_specific():
    assert fp.fargate_ratio("dev") == fp.fargate_ratio("dev")
    assert fp.fargate_ratio("prod") > fp.fargate_ratio("dev")


def test_higher_quantile_rounds_up_to_observed_value():
    assert fp._higher_quantile([1.0, 2.0, 3.0, 4.0], 0.5) == 3.0
    assert fp._higher_quantile([5.0], 0.9) == 5.0


def test_unknown_env_uses_global_ratio():
    assert fp.fargate_ratio("zzz") > 0


def test_p90_combines_ratio_and_headroom():
    fc = fp.forecast(make_doc(ecs=10, lb=20), env="prod", headroom_pct=10)
    expected = 10 * fc["fargate_ratio"] + 20 * 1.10
    assert fc["p90"] == pytest.approx(expected, abs=0.01)
    assert fc["static_total"] == 30


def test_no_fargate_means_headroom_only():
    doc = {"totalMonthlyCost": "20", "projects": []}
    fc = fp.forecast(doc, headroom_pct=10)
    assert fc["p90"] == 22.0
    assert fc["method"] == "headroom only"


def test_missing_total_raises():
    with pytest.raises(ValueError):
        fp.forecast({"projects": []})


def test_tips_sorted_and_limited():
    fc = fp.forecast(make_doc(ecs=10, lb=20, rds=16, nat=38))
    tips = fp.savings_tips(fc)
    assert len(tips) == 3
    assert tips[0]["saving"] == 38
    assert [t["saving"] for t in tips] == sorted(
        (t["saving"] for t in tips), reverse=True
    )


def test_tips_empty_when_cheap():
    fc = fp.forecast(make_doc(ecs=0.5), env="prod")
    assert fp.savings_tips(fc) == []


def test_markdown_has_marker_and_numbers():
    fc = fp.forecast(make_doc(ecs=10, lb=20))
    md = fp.render_markdown(fc, fp.savings_tips(fc))
    assert md.startswith(fp.MARKER)
    assert f"{fc['p90']:.2f}" in md
    assert "Tasarruf" in md


def test_cli_writes_enriched_json_and_markdown(tmp_path):
    src = tmp_path / "infracost.json"
    src.write_text(json.dumps(make_doc(ecs=10, lb=20)))
    cfg = tmp_path / "cfg.yml"
    cfg.write_text("environment: prod\nforecast:\n  other_headroom_percent: 20\n")
    out_json, out_md = tmp_path / "out.json", tmp_path / "out.md"
    code = fp.main(
        [
            "--infracost",
            str(src),
            "--config",
            str(cfg),
            "--out-json",
            str(out_json),
            "--out-md",
            str(out_md),
        ]
    )
    assert code == 0
    data = json.loads(out_json.read_text())
    assert data["totalMonthlyCost"] == "30.0"
    assert float(data["p90MonthlyCost"]) == pytest.approx(
        10 * fp.fargate_ratio("prod") + 20 * 1.2, abs=0.01
    )
    assert data["finopsForecast"]["environment"] == "prod"
    assert out_md.read_text().startswith(fp.MARKER)


def test_cli_fails_loudly_without_total(tmp_path):
    src = tmp_path / "bad.json"
    src.write_text("{}")
    code = fp.main(
        [
            "--infracost",
            str(src),
            "--out-json",
            str(tmp_path / "o.json"),
            "--out-md",
            str(tmp_path / "o.md"),
        ]
    )
    assert code == 2
    assert not (tmp_path / "o.json").exists()
