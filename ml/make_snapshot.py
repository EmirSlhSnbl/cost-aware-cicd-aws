"""Builds the cost snapshot that the /admin dashboard reads.

Input : Infracost JSON (breakdown or diff) + finops-guard.yml
Output: one small JSON file (app/data/cost_snapshot.json)

The dashboard never talks to AWS; CI runs this script and bakes the file into the image.
Budget resolution mirrors policy/cost/budget.rego (environment > budget > profile).
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import forecast_pr as fp

PROFILES = {
    "solo": {"monthly_usd": 30, "mode": "block"},
    "startup": {"monthly_usd": 150, "mode": "block"},
    "enterprise": {"monthly_usd": 1000, "mode": "warn"},
}


def resolve_budget(cfg: dict) -> dict:
    """limit / mode / gate / warn_at_percent, with the same precedence as the Rego policy."""
    base = PROFILES.get(cfg.get("profile", "solo"), PROFILES["solo"])
    env = cfg.get("environment", "dev")
    env_cfg = (cfg.get("environments") or {}).get(env) or {}
    budget = cfg.get("budget") or {}
    return {
        "environment": env,
        "limit": env_cfg.get(
            "monthly_usd", budget.get("monthly_usd", base["monthly_usd"])
        ),
        "mode": env_cfg.get("mode", budget.get("mode", base["mode"])),
        "gate": budget.get("gate", "total"),
        "warn_at_percent": budget.get("warn_at_percent", 80),
    }


def build_snapshot(doc: dict, cfg: dict, source: str = "infracost", now=None) -> dict:
    budget = resolve_budget(cfg)
    headroom = float((cfg.get("forecast") or {}).get("other_headroom_percent", 10))
    fc = fp.forecast(doc, budget["environment"], headroom)
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    return {
        "generated_at": stamp,
        "source": source,
        "environment": budget["environment"],
        "profile": cfg.get("profile", "solo"),
        "static_total": fc["static_total"],
        "p90": fc["p90"],
        "fargate_ratio": fc["fargate_ratio"],
        "method": fc["method"],
        "limit": budget["limit"],
        "mode": budget["mode"],
        "gate": budget["gate"],
        "warn_at_percent": budget["warn_at_percent"],
        "resources": fc["resources"],
        "tips": fp.savings_tips(fc),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--infracost", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--source", default="infracost")
    args = parser.parse_args(argv)

    cfg = fp._read_config(args.config)
    doc = json.loads(args.infracost.read_text(encoding="utf-8"))
    try:
        snap = build_snapshot(doc, cfg, args.source)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(snap, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"snapshot: static={snap['static_total']} p90={snap['p90']} limit={snap['limit']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
