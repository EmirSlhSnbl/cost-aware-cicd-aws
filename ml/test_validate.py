import json
from datetime import date, timedelta

import pytest

import validate as va

ECS_PER_DAY = 10.36 / va.DAYS_PER_MONTH  # what Infracost expects for one task


def series(values, start=date(2026, 11, 20)):
    return [(start + timedelta(days=i), v) for i, v in enumerate(values)]


def incident_data():
    """10 days; the task ran on days 4-6 and also cost an IPv4 address."""
    ecs = series([0, 0, 0, ECS_PER_DAY, ECS_PER_DAY, ECS_PER_DAY, 0, 0, 0, 0])
    ipv4 = series([0, 0, 0, 0.12, 0.12, 0.12, 0, 0, 0, 0])
    ecr = series([0.01] * 10)
    return {
        "Amazon Elastic Container Service": ecs,
        "Amazon Virtual Private Cloud": ipv4,
        "Amazon Elastic Container Registry": ecr,
    }


def test_classify_known_and_unknown_services():
    assert va.classify("Amazon Elastic Container Service") == "ecs"
    assert va.classify("Elastic Load Balancing") == "alb"
    assert va.classify("Amazon Relational Database Service") == "rds"
    assert va.classify("AWS Lambda") is None


def test_days_above_ignores_idle_days():
    s = series([0, 0.1, 0.5, 0.5, 0])
    assert len(va.days_above(s, 0.5)) == 2
    assert va.days_above([], 0.5) == []
    assert va.days_above(series([0, 0]), 0.5) == []


def test_estimate_matches_actual_for_fargate_and_exposes_ipv4_gap():
    result = va.validate(incident_data(), {"ecs": 10.36}, p90_ratio=0.5)
    ecs = result["rows"][0]
    assert result["active_days"] == 3 and result["period_days"] == 10
    assert ecs["ratio"] == pytest.approx(1.0, abs=0.01)
    names = {e["service"]: e["per_full_day"] for e in result["extras"]}
    assert names["Amazon Virtual Private Cloud"] == pytest.approx(0.12)
    assert result["extra_per_full_day"] == pytest.approx(0.13, abs=0.001)


def test_usage_ratio_and_p90_coverage():
    result = va.validate(incident_data(), {"ecs": 10.36}, p90_ratio=0.5)
    assert result["usage_ratio"] == pytest.approx(0.3, abs=0.01)
    assert result["covered_by_p90"] is True
    tight = va.validate(incident_data(), {"ecs": 10.36}, p90_ratio=0.2)
    assert tight["covered_by_p90"] is False


def test_no_active_ecs_days_reports_available_services():
    data = {"Amazon Virtual Private Cloud": series([0.1, 0.1])}
    result = va.validate(data, {"ecs": 10.36}, 0.5)
    assert "error" in result
    assert "Amazon Virtual Private Cloud" in va.render_markdown(result)


def test_markdown_mentions_gap_and_caveat():
    result = va.validate(incident_data(), {"ecs": 10.36}, 0.5)
    md = va.render_markdown(result)
    assert "Tahminde olmayan kalemler" in md
    assert "Amazon Virtual Private Cloud" in md
    assert "kapsıyor" in md
    assert "kalibrasyon değil" in md


def test_load_estimate_from_snapshot_and_infracost(tmp_path):
    snap = tmp_path / "snap.json"
    snap.write_text(
        json.dumps(
            {
                "resources": [
                    {"type": "aws_ecs_service", "cost": 10.0},
                    {"type": "aws_lb", "cost": 20.0},
                    {"type": "aws_vpc", "cost": 1.0},
                ]
            }
        ),
        encoding="utf-8",
    )
    assert va.load_estimate(snap) == {"ecs": 10.0, "alb": 20.0}
    infra = tmp_path / "infracost.json"
    infra.write_text(
        json.dumps(
            {
                "projects": [
                    {
                        "breakdown": {
                            "resources": [
                                {
                                    "name": "module.ecs.aws_ecs_service.app",
                                    "monthlyCost": "10.36",
                                }
                            ]
                        }
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert va.load_estimate(infra) == {"ecs": 10.36}


def write_csv(path, data):
    days = sorted({d for s in data.values() for d, _ in s})
    lines = ["Service," + ",".join(d.isoformat() for d in days)]
    for name, s in data.items():
        by_day = dict(s)
        lines.append(f'"{name}",' + ",".join(str(by_day.get(d, 0)) for d in days))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_cli_end_to_end(tmp_path):
    csv_path = tmp_path / "ce.csv"
    write_csv(csv_path, incident_data())
    est = tmp_path / "est.json"
    est.write_text(
        json.dumps({"resources": [{"type": "aws_ecs_service", "cost": 10.36}]})
    )
    out_md, out_json = tmp_path / "r.md", tmp_path / "r.json"
    code = va.main(
        [
            "--csv",
            str(csv_path),
            "--estimate",
            str(est),
            "--out-md",
            str(out_md),
            "--out-json",
            str(out_json),
        ]
    )
    assert code == 0
    assert "Tahmin ile gerçek fatura" in out_md.read_text(encoding="utf-8")
    assert json.loads(out_json.read_text(encoding="utf-8"))["active_days"] == 3


def test_cli_fails_cleanly_on_empty_inputs(tmp_path):
    empty = tmp_path / "e.csv"
    empty.write_text("", encoding="utf-8")
    est = tmp_path / "est.json"
    est.write_text(json.dumps({"resources": []}))
    assert va.main(["--csv", str(empty), "--estimate", str(est)]) == 2


def test_cli_returns_2_when_no_ecs_days(tmp_path):
    csv_path = tmp_path / "ce.csv"
    write_csv(csv_path, {"Amazon Virtual Private Cloud": series([0.1, 0.1])})
    est = tmp_path / "est.json"
    est.write_text(
        json.dumps({"resources": [{"type": "aws_ecs_service", "cost": 10.36}]})
    )
    assert va.main(["--csv", str(csv_path), "--estimate", str(est)]) == 2


def test_validate_cli_with_one_row_per_day_csv_and_missing_folder(tmp_path):
    csv_path = tmp_path / "ce.csv"
    days = [date(2026, 11, 20) + timedelta(days=i) for i in range(6)]
    ecs = [0, 0, ECS_PER_DAY, ECS_PER_DAY, 0, 0]
    lines = [
        '"Hizmet","Amazon Elastic Container Service","EC2 - Other","Hizmet toplam"'
    ]
    for d, e in zip(days, ecs):
        other = 0.12 if e else 0
        lines.append(f'"{d}","{e}","{other}","{e + other}"')
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    est = tmp_path / "est.json"
    est.write_text(
        json.dumps({"resources": [{"type": "aws_ecs_service", "cost": 10.36}]})
    )
    out = tmp_path / "does" / "not" / "exist.md"
    assert (
        va.main(["--csv", str(csv_path), "--estimate", str(est), "--out-md", str(out)])
        == 0
    )
    assert "EC2 - Other" in out.read_text(encoding="utf-8")


def test_partial_days_do_not_drag_the_comparison_down():
    ecs = series(
        [0, ECS_PER_DAY * 0.55, ECS_PER_DAY, ECS_PER_DAY, ECS_PER_DAY * 0.7, 0]
    )
    data = {"Amazon Elastic Container Service": ecs}
    result = va.validate(data, {"ecs": 10.36}, 0.5)
    assert result["full_days"] == 2 and result["active_days"] == 4
    assert result["rows"][0]["ratio"] == pytest.approx(1.0, abs=0.01)


def test_ipv4_charge_is_confirmed_when_hours_match():
    result = va.validate(incident_data(), {"ecs": 10.36}, 0.5)
    ipv4 = result["ipv4"]
    assert ipv4["consistent"] is True
    assert ipv4["ecs_hours"] == pytest.approx(72, abs=0.5)
    assert ipv4["implied_hours"] == pytest.approx(72, abs=0.5)
    assert "IPv4 ücreti doğrulandı" in va.render_markdown(result)


def test_ipv4_check_reports_mismatch():
    data = incident_data()
    data["Amazon Virtual Private Cloud"] = series([0, 0, 0, 0.5, 0.5, 0.5, 0, 0, 0, 0])
    result = va.validate(data, {"ecs": 10.36}, 0.5)
    assert result["ipv4"]["consistent"] is False
    assert "uyuşmuyor" in va.render_markdown(result)


def test_known_service_without_estimate_is_listed_as_extra():
    data = incident_data()
    data["Amazon Relational Database Service"] = series([0.05] * 10)
    result = va.validate(data, {"ecs": 10.36}, 0.5)
    names = [e["service"] for e in result["extras"]]
    assert "RDS" in names


def test_tax_is_not_an_extra_item():
    data = incident_data()
    data["Tax"] = series([0, 0, 0, 0.3, 0, 0, 0, 0, 0, 0])
    result = va.validate(data, {"ecs": 10.36}, 0.5)
    assert all("Tax" not in e["service"] for e in result["extras"])


def test_real_cost_explorer_layout(tmp_path):
    """Header with ($) suffixes, a summary row right under it, one row per day."""
    f = tmp_path / "real.csv"
    f.write_text(
        '"Hizmet","Elastic Container Service($)","VPC($)","Tax($)","Toplam maliyetler($)"\n'
        '"Hizmet toplam","1.0","0.3","0.5","1.8"\n'
        '"2026-11-01","","","0.30","0.30"\n'
        '"2026-11-02","0.34","0.12","","0.46"\n'
        '"2026-11-03","0.34","0.12","","0.46"\n'
        '"2026-11-04","","","",""\n',
        encoding="utf-8",
    )
    est = tmp_path / "est.json"
    est.write_text(
        json.dumps({"resources": [{"type": "aws_ecs_service", "cost": 10.36}]})
    )
    out = tmp_path / "r.md"
    assert va.main(["--csv", str(f), "--estimate", str(est), "--out-md", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "VPC" in text and "Tax" not in text
