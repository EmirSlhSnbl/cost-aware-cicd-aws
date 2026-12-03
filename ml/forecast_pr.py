"""Turns an Infracost result into a P90 monthly cost upper bound for a pull request.

How the P90 is built (simple on purpose, so it can be explained and challenged):
    Fargate part  : static Infracost cost x the 90th percentile of (actual / static)
                    seen for this environment in the simulated bills.
    Everything else (ALB, RDS, ...): static cost + a flat headroom (default 10%),
                    because those resources run around the clock and bill almost
                    exactly what the static estimate says.

The ratios come from simulated data (see simulate.py). Treat the result as a guide
until it has been checked against real bills.

Outputs:
    --out-json  the Infracost JSON plus "p90MonthlyCost" (read by the OPA budget policy)
    --out-md    a pull request comment (Markdown)
"""

import argparse
import json
import math
import re
import sys
from pathlib import Path

from simulate import generate

MARKER = "<!-- finops-guard -->"
WORKING_HOURS_SHARE = 220 / 730  # ~10 working hours x 22 days out of 730 hours


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def resource_costs(doc: dict) -> list[dict]:
    """Flat list of {name, type, cost} from the Infracost JSON (current state)."""
    found = []
    for project in doc.get("projects") or []:
        for res in (project.get("breakdown") or {}).get("resources") or []:
            name = res.get("name", "")
            kind = res.get("resourceType") or ""
            if not kind:
                match = re.search(r"aws_[a-z0-9_]+", name)
                kind = match.group(0) if match else ""
            found.append(
                {"name": name, "type": kind, "cost": _num(res.get("monthlyCost"))}
            )
    return found


def _higher_quantile(values: list[float], q: float) -> float:
    """q-quantile that rounds up to an observed value (same as numpy's method="higher")."""
    ordered = sorted(values)
    return ordered[math.ceil((len(ordered) - 1) * q)]


def fargate_ratio(env: str, q: float = 0.9, seed: int = 42, rows: int = 2000) -> float:
    """q-quantile of (actual / static) for one environment in the simulated bills."""
    per_env: dict[str, list[float]] = {}
    everything: list[float] = []
    for row in generate(rows, seed):
        value = float(row["actual_cost"]) / float(row["static_estimate"])
        per_env.setdefault(row["env"], []).append(value)
        everything.append(value)
    return _higher_quantile(per_env.get(env) or everything, q)


def forecast(
    doc: dict, env: str = "dev", headroom_pct: float = 10.0, q: float = 0.9
) -> dict:
    if doc.get("totalMonthlyCost") in (None, ""):
        raise ValueError("totalMonthlyCost not found in the Infracost JSON")
    total = _num(doc["totalMonthlyCost"])
    resources = resource_costs(doc)
    fargate = sum(r["cost"] for r in resources if r["type"] == "aws_ecs_service")
    fargate = min(fargate, total)
    other = max(0.0, total - fargate)
    ratio = fargate_ratio(env, q)
    p90 = fargate * ratio + other * (1 + headroom_pct / 100)
    return {
        "environment": env,
        "static_total": round(total, 2),
        "fargate_static": round(fargate, 2),
        "other_static": round(other, 2),
        "fargate_ratio": round(ratio, 3),
        "headroom_pct": headroom_pct,
        "p90": round(p90, 2),
        "method": "ratio-quantile (Fargate) + headroom (other)"
        if fargate
        else "headroom only",
        "resources": resources,
    }


def savings_tips(fc: dict, limit: int = 3) -> list[dict]:
    """Rule-based savings ideas, each with a rough monthly saving computed from Infracost numbers."""
    tips = []
    for res in fc["resources"]:
        cost, kind = res["cost"], res["type"]
        if kind in ("aws_lb", "aws_alb"):
            tips.append(
                {
                    "text": f"Yük dengeleyici ({res['name']}) tek görev için gereksiz olabilir; görevleri doğrudan genel IP ile sunmayı düşünün",
                    "saving": cost,
                }
            )
        elif kind == "aws_nat_gateway":
            tips.append(
                {
                    "text": f"NAT ağ geçidi ({res['name']}) pahalıdır; genel IP veya VPC endpoint kullanın",
                    "saving": cost,
                }
            )
        elif kind in ("aws_db_instance", "aws_rds_cluster_instance"):
            tips.append(
                {
                    "text": f"Veritabanı ({res['name']}) dev ortamında yalnızca mesai saatinde çalıştırılabilir (gece kapatma)",
                    "saving": cost * (1 - WORKING_HOURS_SHARE),
                }
            )
        elif kind == "aws_ecs_service" and fc["environment"] == "dev":
            tips.append(
                {
                    "text": f"Fargate servisi ({res['name']}) dev ortamında mesai dışında kapatılabilir",
                    "saving": cost * (1 - WORKING_HOURS_SHARE),
                }
            )
    tips = [t for t in tips if t["saving"] >= 1.0]
    tips.sort(key=lambda t: t["saving"], reverse=True)
    return tips[:limit]


def render_markdown(fc: dict, tips: list[dict]) -> str:
    lines = [
        MARKER,
        "### FinOps Guard maliyet tahmini",
        "",
        "| Ölçü | Aylık (USD) |",
        "|---|---:|",
        f"| Infracost (statik, 7/24 açık varsayımı) | {fc['static_total']:.2f} |",
        f"| **P90 üst sınır** (ortam: `{fc['environment']}`) | **{fc['p90']:.2f}** |",
        "",
        f"P90: gerçekçi kullanımda faturanın %90 olasılıkla aşmayacağı tutar. Yöntem: {fc['method']}.",
    ]
    if fc["p90"] < fc["static_total"]:
        lines.append(
            "Bu ortam genelde 7/24 açık kalmadığı için P90 statik tahminden düşük çıkabilir. "
            "Bütçe kapısı `gate: max` ise yine büyük olan değeri kullanır."
        )
    if tips:
        lines += ["", "**Tasarruf fikirleri** (kural tabanlı, yaklaşık):", ""]
        lines += [f"- {t['text']}: yaklaşık **{t['saving']:.2f} $/ay**" for t in tips]
    lines += [
        "",
        "<sub>Oranlar benzetim verisiyle kalibre edilmiştir; gerçek faturayla doğrulanana kadar yol göstericidir. "
        "Karar için `infracost` denetimine bakın.</sub>",
    ]
    return "\n".join(lines) + "\n"


def _read_config(path: Path | None) -> dict:
    if not path or not path.exists():
        return {}
    import yaml

    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--infracost", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=None, help="finops-guard.yml")
    parser.add_argument("--env", default=None)
    parser.add_argument("--out-json", type=Path, required=True)
    parser.add_argument("--out-md", type=Path, required=True)
    args = parser.parse_args(argv)

    cfg = _read_config(args.config)
    env = args.env or cfg.get("environment", "dev")
    headroom = float((cfg.get("forecast") or {}).get("other_headroom_percent", 10))

    doc = json.loads(args.infracost.read_text(encoding="utf-8"))
    try:
        fc = forecast(doc, env, headroom)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    doc["p90MonthlyCost"] = f"{fc['p90']:.2f}"
    doc["finopsForecast"] = {k: v for k, v in fc.items() if k != "resources"}
    args.out_json.write_text(json.dumps(doc), encoding="utf-8")
    args.out_md.write_text(render_markdown(fc, savings_tips(fc)), encoding="utf-8")
    print(f"static={fc['static_total']} p90={fc['p90']} env={env}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
