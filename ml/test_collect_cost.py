"""Unit tests for ml/collect_cost.py (no AWS calls)."""

import json
from datetime import date, datetime, timezone

import anomaly
import collect_cost as cc


def test_cost_explorer_to_rows_parses_grouped_services_and_feeds_anomaly(tmp_path):
    payload = {
        "ResultsByTime": [
            {
                "TimePeriod": {
                    "Start": f"2026-12-{d:02d}",
                    "End": f"2026-12-{d + 1:02d}",
                },
                "Groups": [
                    {
                        "Keys": ["Amazon Elastic Container Service"],
                        "Metrics": {"UnblendedCost": {"Amount": "0.50"}},
                    },
                    {
                        "Keys": ["Amazon Simple Storage Service"],
                        "Metrics": {"UnblendedCost": {"Amount": "0.02"}},
                    },
                ],
            }
            for d in range(1, 10)
        ]
        + [
            {
                "TimePeriod": {"Start": "2026-12-10", "End": "2026-12-11"},
                "Groups": [
                    {
                        "Keys": ["Amazon Elastic Container Service"],
                        "Metrics": {"UnblendedCost": {"Amount": "6.50"}},
                    }
                ],
            }
        ]
    }

    rows = cc.cost_explorer_to_rows(payload)
    assert len(rows) == 19
    csv_path = tmp_path / "ce.csv"
    cc.write_cost_csv(rows, csv_path)

    parsed = anomaly.parse_csv(csv_path)
    result = anomaly.analyse(parsed, limit=150.0)
    assert len(result["recent"]) >= 1
    assert result["recent"][0]["day"] == "2026-12-10"
    assert result["burn"]["limit"] == 150.0


def test_cost_explorer_to_rows_handles_empty_groups_with_total():
    payload = {
        "ResultsByTime": [
            {
                "TimePeriod": {"Start": "2026-12-01", "End": "2026-12-02"},
                "Groups": [],
                "Total": {"UnblendedCost": {"Amount": "0.00"}},
            }
        ]
    }
    assert cc.cost_explorer_to_rows(payload) == [("2026-12-01", "0.00", "TOTAL")]


def test_collect_cost_explorer_uses_exclusive_end_date():
    seen = {}

    def fake_runner(cmd):
        seen["cmd"] = cmd
        return {"ResultsByTime": []}, None

    rows, err = cc.collect_cost_explorer(
        days=7, today=date(2026, 12, 16), runner=fake_runner
    )
    assert err is None
    assert rows == []
    assert "Start=2026-12-09,End=2026-12-17" in seen["cmd"]


def test_collect_aws_inventory_clean_zero_cost():
    def fake_runner(cmd):
        if "list-clusters" in cmd:
            return {"clusterArns": ["arn:aws:ecs:eu-central-1:123:cluster/dev"]}, None
        if "list-tasks" in cmd:
            return {"taskArns": []}, None
        if "describe-load-balancers" in cmd:
            return {"LoadBalancers": []}, None
        if "describe-db-instances" in cmd:
            return {"DBInstances": []}, None
        if "describe-nat-gateways" in cmd:
            return {"NatGateways": []}, None
        raise AssertionError(cmd)

    inv = cc.collect_aws_inventory(
        region="eu-central-1",
        runner=fake_runner,
        now=datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc),
    )
    assert inv["has_active_paid_resources"] is False
    assert inv["ecs_running_tasks"] == 0
    assert inv["errors"] == []


def test_collect_aws_inventory_flags_active_paid_resources_and_errors():
    def fake_runner(cmd):
        if "list-clusters" in cmd:
            return {"clusterArns": ["arn:aws:ecs:eu-central-1:123:cluster/dev"]}, None
        if "list-tasks" in cmd:
            return {"taskArns": ["arn:task/1", "arn:task/2"]}, None
        if "describe-load-balancers" in cmd:
            return {"LoadBalancers": [{"LoadBalancerName": "finops-alb"}]}, None
        if "describe-db-instances" in cmd:
            return {
                "DBInstances": [
                    {
                        "DBInstanceIdentifier": "finops-db",
                        "DBInstanceStatus": "available",
                    }
                ]
            }, None
        if "describe-nat-gateways" in cmd:
            return None, "AccessDenied"
        raise AssertionError(cmd)

    inv = cc.collect_aws_inventory(region="eu-central-1", runner=fake_runner)
    assert inv["has_active_paid_resources"] is True
    assert inv["ecs_running_tasks"] == 2
    assert inv["albs"] == ["finops-alb"]
    assert inv["rds_instances"] == ["finops-db (available)"]
    assert inv["errors"] == ["nat: AccessDenied"]


def test_cli_skip_ce_resolves_budget_from_config(tmp_path, monkeypatch):
    cfg = tmp_path / "finops-guard.yml"
    cfg.write_text(
        "profile: startup\nenvironment: dev\nenvironments:\n  dev: { monthly_usd: 150, mode: block }\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        cc,
        "collect_aws_inventory",
        lambda region: {
            "region": region,
            "checked_at": "2026-12-16 06:00 UTC",
            "ecs_clusters": [],
            "ecs_running_tasks": 0,
            "albs": [],
            "rds_instances": [],
            "nat_gateways": [],
            "has_active_paid_resources": False,
            "errors": [],
        },
    )
    out_csv = tmp_path / "ce.csv"
    out_aws = tmp_path / "aws.json"
    out_meta = tmp_path / "meta.json"

    rc = cc.main(
        [
            "--config",
            str(cfg),
            "--out-csv",
            str(out_csv),
            "--out-aws-json",
            str(out_aws),
            "--out-meta-json",
            str(out_meta),
            "--skip-ce",
        ]
    )
    assert rc == 0
    meta = json.loads(out_meta.read_text(encoding="utf-8"))
    assert meta["profile"] == "startup"
    assert meta["limit"] == 150
    assert meta["ce_status"] == "skipped"
    assert not out_csv.exists()
