"""Compares the static cost estimate with what AWS really billed.

Inputs : --csv       Cost Explorer export (daily, grouped by service); see anomaly.py
         --estimate  app/data/cost_snapshot.json or an Infracost JSON for the setup that ran
Output : per-service table (estimate vs actual per full day), items the estimate
         does not contain, and whether the real usage ratio is covered by the model's P90.

Method, kept simple so it can be explained:
    * "full days" are the days on which the ECS/Fargate service cost at least 90% of its
      most expensive day (the task ran all 24 hours). Days between 50% and 90% are
      partial days (the task was started or stopped that day) and are only counted.
    * estimate per day = Infracost monthly cost / 30.42 (730 h / 24).
    * actual per day  = average cost on full days.
    * usage ratio     = actual cost of the whole period / what a 24/7 month would have
      cost for the same number of days. This is the quantity the P90 model predicts.
A single observation window is an anecdote, not a calibration; the report says so.
"""

import argparse
import json
import sys
from pathlib import Path

import anomaly
import forecast_pr as fp

DAYS_PER_MONTH = 730 / 24  # 30.42
IPV4_PER_HOUR = 0.005  # AWS charge per public IPv4 address per hour
IPV4_TOLERANCE = 0.15

TYPE_TO_KEY = {
    "aws_ecs_service": "ecs",
    "aws_lb": "alb",
    "aws_alb": "alb",
    "aws_db_instance": "rds",
    "aws_s3_bucket": "s3",
    "aws_dynamodb_table": "dynamodb",
}
KEY_PATTERNS = {
    "ecs": ("container service", "fargate"),
    "alb": ("load balancing",),
    "rds": ("relational database",),
    "s3": ("simple storage",),
    "dynamodb": ("dynamodb",),
}
KEY_LABEL = {
    "ecs": "ECS / Fargate",
    "alb": "Yük dengeleyici",
    "rds": "RDS",
    "s3": "S3",
    "dynamodb": "DynamoDB",
}


def load_estimate(path: Path) -> dict[str, float]:
    """Monthly estimate per service key (ecs, alb, ...); other types are ignored."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(doc.get("resources"), list) and "projects" not in doc:
        resources = [
            {"type": r.get("type", ""), "cost": fp._num(r.get("cost"))}
            for r in doc["resources"]
        ]
    else:
        resources = fp.resource_costs(doc)
    out: dict[str, float] = {}
    for res in resources:
        key = TYPE_TO_KEY.get(res["type"])
        if key:
            out[key] = out.get(key, 0.0) + res["cost"]
    return out


def classify(service: str) -> str | None:
    name = service.lower()
    for key, patterns in KEY_PATTERNS.items():
        if any(p in name for p in patterns):
            return key
    return None


def days_above(series: list[tuple], share: float) -> list:
    if not series:
        return []
    peak = max(cost for _, cost in series)
    if peak <= 0:
        return []
    return [day for day, cost in series if cost >= share * peak]


def validate(data: dict, estimate: dict[str, float], p90_ratio: float) -> dict:
    services = {
        name: s
        for name, s in data.items()
        if name != anomaly.TOTAL and not anomaly._is_tax(name)
    }
    grouped: dict[str, dict] = {}
    other: dict[str, dict] = {}
    for name, series in services.items():
        key = classify(name)
        bucket = grouped.setdefault(key, {}) if key else other.setdefault(name, {})
        for day, cost in series:
            bucket[day] = bucket.get(day, 0.0) + cost

    ecs = sorted(grouped.get("ecs", {}).items())
    active = set(days_above(ecs, 0.5))
    full = set(days_above(ecs, 0.9))
    if not full:
        return {
            "error": "no active ECS/Fargate days found",
            "services": sorted(services),
        }

    period = sorted({d for series in services.values() for d, _ in series})
    period_days = (period[-1] - period[0]).days + 1

    def per_full_day(by_day: dict) -> float:
        return sum(c for d, c in by_day.items() if d in full) / len(full)

    rows = []
    for key, monthly in estimate.items():
        est_day = monthly / DAYS_PER_MONTH
        actual = per_full_day(grouped.get(key, {}))
        rows.append(
            {
                "service": KEY_LABEL[key],
                "estimate_per_day": round(est_day, 3),
                "actual_per_full_day": round(actual, 3),
                "difference": round(actual - est_day, 3),
                "ratio": round(actual / est_day, 2) if est_day > 0 else None,
            }
        )

    # everything the estimate does not contain: unknown services and known ones without an estimate
    unestimated = dict(other)
    for key, by_day in grouped.items():
        if key not in estimate:
            unestimated[KEY_LABEL[key]] = by_day
    extras = sorted(
        (
            {
                "service": name,
                "per_full_day": round(per_full_day(by_day), 3),
                "period_total": round(sum(by_day.values()), 3),
            }
            for name, by_day in unestimated.items()
            if per_full_day(by_day) >= 0.005 or sum(by_day.values()) >= 0.05
        ),
        key=lambda e: e["period_total"],
        reverse=True,
    )

    ecs_total = sum(grouped["ecs"].values())
    ecs_est_day = estimate.get("ecs", 0.0) / DAYS_PER_MONTH
    usage = ecs_total / (ecs_est_day * period_days) if ecs_est_day > 0 else None
    ecs_hours = ecs_total / (ecs_est_day / 24) if ecs_est_day > 0 else None

    ipv4 = None
    for name, by_day in unestimated.items():
        lowered = name.lower()
        if ecs_hours and ("vpc" in lowered or "virtual private cloud" in lowered):
            implied = sum(by_day.values()) / IPV4_PER_HOUR
            ipv4 = {
                "service": name,
                "implied_hours": round(implied, 1),
                "ecs_hours": round(ecs_hours, 1),
                "consistent": abs(implied - ecs_hours) / ecs_hours <= IPV4_TOLERANCE,
            }
    return {
        "period_days": period_days,
        "active_days": len(active),
        "full_days": len(full),
        "rows": rows,
        "extras": extras,
        "extra_per_full_day": round(sum(e["per_full_day"] for e in extras), 3),
        "usage_ratio": round(usage, 3) if usage is not None else None,
        "p90_ratio": round(p90_ratio, 3),
        "covered_by_p90": usage <= p90_ratio if usage is not None else None,
        "ipv4": ipv4,
        "services_seen": sorted(services),
    }


def render_markdown(result: dict) -> str:
    if "error" in result:
        names = ", ".join(result["services"]) or "-"
        return f"Doğrulama yapılamadı: ECS/Fargate günü bulunamadı. CSV'deki hizmetler: {names}\n"
    partial = result["active_days"] - result["full_days"]
    lines = [
        "### Tahmin ile gerçek fatura",
        "",
        f"Dönem: {result['period_days']} gün. Görev {result['full_days']} tam gün "
        f"ve {partial} kısmi gün çalıştı.",
        "",
        "| Kalem | Tahmin ($/gün) | Gerçek ($/tam gün) | Fark | Oran |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in result["rows"]:
        ratio = f"{r['ratio']:.2f}" if r["ratio"] is not None else "-"
        lines.append(
            f"| {r['service']} | {r['estimate_per_day']:.3f} | "
            f"{r['actual_per_full_day']:.3f} | {r['difference']:+.3f} | {ratio} |"
        )
    lines.append("")
    if result["extras"]:
        lines.append(
            f"**Tahminde olmayan kalemler** (tam gün başına toplam {result['extra_per_full_day']:.3f} $):"
        )
        lines.append("")
        for e in result["extras"]:
            lines.append(
                f"- {e['service']}: {e['per_full_day']:.3f} $/tam gün, dönemde {e['period_total']:.3f} $"
            )
        lines.append("")
    ipv4 = result.get("ipv4")
    if ipv4:
        if ipv4["consistent"]:
            lines.append(
                f"**Genel IPv4 ücreti doğrulandı:** {ipv4['service']} kalemi, saatte "
                f"{IPV4_PER_HOUR} $ ücretle tutarlı (ECS'ten çıkan çalışma süresi "
                f"{ipv4['ecs_hours']:.0f} saat, {ipv4['service']}'den çıkan {ipv4['implied_hours']:.0f} saat)."
            )
        else:
            lines.append(
                f"{ipv4['service']} kalemi IPv4 ücretiyle uyuşmuyor (ECS {ipv4['ecs_hours']:.0f} saat, "
                f"{ipv4['implied_hours']:.0f} saat). Başka bir kaynaktan kaynaklanıyor olabilir."
            )
        lines.append("")
    if result["usage_ratio"] is not None:
        verdict = "kapsıyor" if result["covered_by_p90"] else "KAPSAMIYOR"
        lines.append(
            f"Kullanım oranı (gerçek / 7/24 açık): **{result['usage_ratio']:.2f}**; "
            f"modelin P90 oranı {result['p90_ratio']:.2f}: P90 gözlemi {verdict}."
        )
        lines.append("")
    lines.append(
        "<sub>Tek bir gözlem penceresi kalibrasyon değil, örnektir; "
        "birkaç dağıtım döngüsü biriktikçe anlam kazanır.</sub>"
    )
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--estimate", type=Path, required=True)
    parser.add_argument("--env", default="dev")
    parser.add_argument("--out-md", type=Path, default=None)
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args(argv)

    data = anomaly.parse_csv(args.csv)
    estimate = load_estimate(args.estimate)
    if not data or not estimate:
        print(
            "error: empty CSV or no priceable resources in the estimate",
            file=sys.stderr,
        )
        return 2
    result = validate(data, estimate, fp.fargate_ratio(args.env))
    report = render_markdown(result)
    print(report)
    for target in (args.out_md, args.out_json):
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
    if args.out_md:
        args.out_md.write_text(report, encoding="utf-8")
    if args.out_json:
        args.out_json.write_text(
            json.dumps(result, indent=2, default=str), encoding="utf-8"
        )
    return 2 if "error" in result else 0


if __name__ == "__main__":
    sys.exit(main())
