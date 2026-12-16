"""Collects AWS Cost Explorer daily spend and live AWS resource status (stdlib + aws CLI).

Used by `.github/workflows/daily-anomaly.yml` so `ml/anomaly.py` can run on a
schedule and proactive Telegram notifications can report both live paid AWS
resources and Cost Explorer spend/anomalies without adding boto3.
"""

import argparse
import csv
import json
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import forecast_pr as fp
import make_snapshot as ms


def _run_aws(cmd: list[str], timeout: int = 30) -> tuple[dict | None, str | None]:
    """Run an `aws ... --output json` command and return (parsed_json, error)."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return None, "aws CLI not found"
    except subprocess.TimeoutExpired:
        return None, f"aws command timed out: {' '.join(cmd[:3])}"
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "unknown aws error").strip().splitlines()
        return None, err[-1] if err else f"exit code {proc.returncode}"
    text = (proc.stdout or "").strip()
    if not text:
        return {}, None
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON from aws CLI: {exc}"


def cost_explorer_to_rows(payload: dict) -> list[tuple[str, str, str]]:
    """Convert `aws ce get-cost-and-usage` JSON into (date, cost, service) rows."""
    rows: list[tuple[str, str, str]] = []
    for period in payload.get("ResultsByTime") or []:
        day = ((period.get("TimePeriod") or {}).get("Start") or "").strip()
        if not day:
            continue
        groups = period.get("Groups") or []
        if groups:
            for grp in groups:
                keys = grp.get("Keys") or []
                service = keys[0].strip() if keys and keys[0] else "Other"
                amount = (
                    ((grp.get("Metrics") or {}).get("UnblendedCost") or {}).get(
                        "Amount"
                    )
                    or "0"
                ).strip()
                rows.append((day, amount, service))
        else:
            total = (
                ((period.get("Total") or {}).get("UnblendedCost") or {}).get("Amount")
                or "0"
            ).strip()
            rows.append((day, total, "TOTAL"))
    rows.sort(key=lambda r: (r[0], r[2]))
    return rows


def write_cost_csv(rows: list[tuple[str, str, str]], out_path: Path) -> None:
    """Write long-format CSV compatible with `ml/anomaly.py`."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "cost", "service"])
        writer.writerows(rows)


def collect_cost_explorer(
    days: int = 30,
    today: date | None = None,
    runner=_run_aws,
) -> tuple[list[tuple[str, str, str]] | None, str | None]:
    """Fetch last N days of daily unblended cost grouped by AWS service."""
    ref = today or datetime.now(timezone.utc).date()
    start = (ref - timedelta(days=max(days, 1))).isoformat()
    end = (ref + timedelta(days=1)).isoformat()  # Cost Explorer End is exclusive
    cmd = [
        "aws",
        "ce",
        "get-cost-and-usage",
        "--time-period",
        f"Start={start},End={end}",
        "--granularity",
        "DAILY",
        "--metrics",
        "UnblendedCost",
        "--group-by",
        "Type=DIMENSION,Key=SERVICE",
        "--output",
        "json",
    ]
    payload, err = runner(cmd)
    if err or payload is None:
        return None, err or "empty Cost Explorer response"
    return cost_explorer_to_rows(payload), None


def collect_aws_inventory(
    region: str = "eu-central-1",
    runner=_run_aws,
    now: datetime | None = None,
) -> dict:
    """Inspect free read-only AWS endpoints for active paid resources."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    errors: list[str] = []

    ecs_clusters: list[str] = []
    ecs_running_tasks = 0
    clusters_doc, err = runner(
        ["aws", "ecs", "list-clusters", "--region", region, "--output", "json"]
    )
    if err:
        errors.append(f"ecs: {err}")
    else:
        for arn in (clusters_doc or {}).get("clusterArns") or []:
            name = arn.rsplit("/", 1)[-1]
            ecs_clusters.append(name)
            tasks_doc, terr = runner(
                [
                    "aws",
                    "ecs",
                    "list-tasks",
                    "--region",
                    region,
                    "--cluster",
                    arn,
                    "--desired-status",
                    "RUNNING",
                    "--output",
                    "json",
                ]
            )
            if terr:
                errors.append(f"ecs tasks ({name}): {terr}")
            else:
                ecs_running_tasks += len((tasks_doc or {}).get("taskArns") or [])

    albs: list[str] = []
    alb_doc, err = runner(
        [
            "aws",
            "elbv2",
            "describe-load-balancers",
            "--region",
            region,
            "--output",
            "json",
        ]
    )
    if err:
        errors.append(f"elbv2: {err}")
    else:
        albs = [
            lb.get("LoadBalancerName", "unknown")
            for lb in (alb_doc or {}).get("LoadBalancers") or []
        ]

    rds_instances: list[str] = []
    rds_doc, err = runner(
        [
            "aws",
            "rds",
            "describe-db-instances",
            "--region",
            region,
            "--output",
            "json",
        ]
    )
    if err:
        errors.append(f"rds: {err}")
    else:
        rds_instances = [
            f"{db.get('DBInstanceIdentifier', 'unknown')} ({db.get('DBInstanceStatus', '?')})"
            for db in (rds_doc or {}).get("DBInstances") or []
        ]

    nat_gateways: list[str] = []
    nat_doc, err = runner(
        [
            "aws",
            "ec2",
            "describe-nat-gateways",
            "--region",
            region,
            "--filter",
            "Name=state,Values=available,pending",
            "--output",
            "json",
        ]
    )
    if err:
        errors.append(f"nat: {err}")
    else:
        nat_gateways = [
            ng.get("NatGatewayId", "unknown")
            for ng in (nat_doc or {}).get("NatGateways") or []
        ]

    has_active = bool(ecs_running_tasks or albs or rds_instances or nat_gateways)
    return {
        "region": region,
        "checked_at": stamp,
        "ecs_clusters": ecs_clusters,
        "ecs_running_tasks": ecs_running_tasks,
        "albs": albs,
        "rds_instances": rds_instances,
        "nat_gateways": nat_gateways,
        "has_active_paid_resources": has_active,
        "errors": errors,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--region", default="eu-central-1")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--out-csv", type=Path, required=True)
    parser.add_argument("--out-aws-json", type=Path, required=True)
    parser.add_argument("--out-meta-json", type=Path, required=True)
    parser.add_argument("--skip-ce", action="store_true")
    args = parser.parse_args(argv)

    cfg = fp._read_config(args.config)
    budget = ms.resolve_budget(cfg)

    inventory = collect_aws_inventory(region=args.region)
    args.out_aws_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_aws_json.write_text(
        json.dumps(inventory, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    ce_status = "skipped"
    ce_error: str | None = None
    row_count = 0
    if not args.skip_ce:
        rows, err = collect_cost_explorer(days=args.days)
        if err or rows is None:
            ce_status = "error"
            ce_error = err
            print(f"collect_cost: Cost Explorer unavailable ({err})", file=sys.stderr)
        else:
            write_cost_csv(rows, args.out_csv)
            row_count = len(rows)
            ce_status = "ok" if row_count > 0 else "empty"

    meta = {
        "profile": cfg.get("profile", "solo"),
        "environment": budget["environment"],
        "limit": budget["limit"],
        "mode": budget["mode"],
        "ce_status": ce_status,
        "ce_error": ce_error,
        "row_count": row_count,
    }
    args.out_meta_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_meta_json.write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"collect_cost: limit={meta['limit']} ce={ce_status} "
        f"rows={row_count} active_aws={inventory['has_active_paid_resources']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
