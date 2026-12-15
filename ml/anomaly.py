"""Daily cost anomaly detection and budget burn rate (standard library only).

Input : a daily cost series, e.g. the CSV downloaded from AWS Cost Explorer
        (wide: one row per service, one column per day) or a long CSV with
        the columns date,cost[,service].
Output: findings (days that look abnormal) and a month-end projection.

Why robust statistics: a forgotten task makes several expensive days in a row.
A mean/standard-deviation rule gets pulled up by those very days; the median and
MAD (median absolute deviation) stay near the normal level, so day 2 and day 3
of a leak are still flagged. A minimum absolute increase keeps cents-level noise
from raising alarms on a small account.
"""

import argparse
import csv
import json
import re
import statistics
import sys
from calendar import monthrange
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

MAD_SCALE = 1.4826  # makes MAD comparable to a standard deviation for normal data
TOTAL = "TOTAL"


@dataclass
class Finding:
    series: str
    day: str
    cost: float
    baseline: float
    threshold: float


def _money(text) -> float:
    cleaned = str(text).replace("$", "").replace(" ", "").strip()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", cleaned):  # 1,234.56
        cleaned = cleaned.replace(",", "")
    elif re.fullmatch(r"-?\d+,\d+", cleaned):  # 0,45 (decimal comma)
        cleaned = cleaned.replace(",", ".")
    try:
        return float(cleaned) if cleaned else 0.0
    except ValueError:
        return 0.0


def _day(text) -> date | None:
    try:
        return datetime.strptime(str(text).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _is_total(name: str) -> bool:
    lowered = name.lower()
    return "total" in lowered or "toplam" in lowered  # English and Turkish consoles


def _clean(name: str) -> str:
    return re.sub(r"\s*\(\$\)\s*$", "", name.strip())  # Cost Explorer appends "($)"


def _is_tax(name: str) -> bool:
    lowered = name.lower()
    return lowered.startswith("tax") or lowered.startswith("vergi")


def parse_csv(path: Path) -> dict[str, list[tuple[date, float]]]:
    """{"TOTAL": [(day, cost), ...], "<service>": [...]}, sorted by day.

    Three layouts are understood:
      long   : columns date,cost[,service]
      rows   : one row per day, one column per service (Cost Explorer export)
      columns: one row per service, one column per day
    """
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        rows = [r for r in csv.reader(handle) if r]
    if not rows:
        return {}
    header = [h.strip().lower() for h in rows[0]]
    series: dict[str, dict[date, float]] = {}

    def add(name: str, day: date, value: float) -> None:
        series.setdefault(name, {})
        series[name][day] = series[name].get(day, 0.0) + value

    if "date" in header and "cost" in header:  # long format
        d_i, c_i = header.index("date"), header.index("cost")
        s_i = header.index("service") if "service" in header else None
        for row in rows[1:]:
            day = _day(row[d_i])
            if day is None:
                continue
            name = row[s_i].strip() if s_i is not None and row[s_i].strip() else TOTAL
            add(name, day, _money(row[c_i]))
    else:
        days_in_rows = sum(_day(r[0]) is not None for r in rows[1:])
        days_in_header = sum(_day(h) is not None for h in rows[0][1:])
        if days_in_rows > days_in_header:  # one row per day, one column per service
            names = [_clean(h) for h in rows[0]]
            for row in rows[1:]:
                day = _day(row[0])
                if day is None:  # e.g. the "Hizmet toplam" summary row
                    continue
                for i, name in enumerate(names[1:], start=1):
                    if name and i < len(row):
                        add(TOTAL if _is_total(name) else name, day, _money(row[i]))
        else:  # one row per service, one column per day
            days = {i: _day(h) for i, h in enumerate(rows[0]) if i > 0}
            for row in rows[1:]:
                name = _clean(row[0])
                if not name:
                    continue
                target = TOTAL if _is_total(name) else name
                for i, day in days.items():
                    if day is not None and i < len(row):
                        add(target, day, _money(row[i]))
    if TOTAL not in series and series:  # no total found: sum the services
        for per_day in list(series.values()):
            for day, value in per_day.items():
                add(TOTAL, day, value)
    return {name: sorted(per_day.items()) for name, per_day in series.items()}


def detect(
    series: list[tuple[date, float]],
    name: str = TOTAL,
    window: int = 14,
    k: float = 4.0,
    min_abs: float = 0.25,
    min_history: int = 5,
) -> list[Finding]:
    """Days whose cost is far above the recent median (robust z-score + absolute floor)."""
    values = [cost for _, cost in series]
    found = []
    for i in range(min_history, len(values)):
        history = values[max(0, i - window) : i]
        median = statistics.median(history)
        mad = statistics.median(abs(x - median) for x in history)
        scale = max(mad * MAD_SCALE, 0.05 * median, 0.02)
        threshold = median + k * scale
        if values[i] > threshold and values[i] - median >= min_abs:
            found.append(
                Finding(
                    name,
                    series[i][0].isoformat(),
                    round(values[i], 2),
                    round(median, 2),
                    round(threshold, 2),
                )
            )
    return found


def burn_rate(series: list[tuple[date, float]], limit: float) -> dict | None:
    """Month-end projection from the latest month in the series."""
    if not series:
        return None
    last = series[-1][0]
    month = [(d, c) for d, c in series if (d.year, d.month) == (last.year, last.month)]
    spent = sum(c for _, c in month)
    days_in_month = monthrange(last.year, last.month)[1]
    projected = spent / last.day * days_in_month
    return {
        "month": f"{last.year}-{last.month:02d}",
        "spent": round(spent, 2),
        "projected": round(projected, 2),
        "limit": limit,
        "over": projected > limit,
    }


def strip_tax(data: dict) -> dict:
    """Tax is posted in lumps (usually on the 1st of the month): not a usage anomaly."""
    taxes = [name for name in data if _is_tax(name)]
    if not taxes:
        return data
    kept = {n: s for n, s in data.items() if n != TOTAL and n not in taxes}
    merged: dict[date, float] = {}
    for series in kept.values():
        for day, value in series:
            merged[day] = merged.get(day, 0.0) + value
    kept[TOTAL] = sorted(merged.items())
    return kept


def analyse(data: dict, limit: float, recent_days: int = 3, **kwargs) -> dict:
    billed_total = data.get(TOTAL, [])  # includes tax: this is what the bill says
    data = strip_tax(data)
    total = data.get(TOTAL, [])
    findings = []
    for name, series in data.items():
        findings += detect(series, name, **kwargs)
    last_day = total[-1][0] if total else None
    recent = [
        f
        for f in findings
        if last_day is not None
        and (last_day - date.fromisoformat(f.day)).days < recent_days
    ]
    return {
        "findings": [asdict(f) for f in findings],
        "recent": [asdict(f) for f in recent],
        "burn": burn_rate(billed_total, limit),
    }


def render_markdown(result: dict) -> str:
    lines = ["### Maliyet anomalisi raporu", ""]
    burn = result["burn"]
    if burn:
        flag = "SINIR AŞILACAK" if burn["over"] else "sınır içinde"
        lines.append(
            f"Ay sonu tahmini ({burn['month']}): **{burn['projected']:.2f} $** / "
            f"{burn['limit']:.2f} $ ({flag}). Şimdiye kadar: {burn['spent']:.2f} $."
        )
        lines.append("")
    if result["findings"]:
        lines += [
            "| Seri | Gün | Maliyet | Normal | Eşik |",
            "|---|---|---:|---:|---:|",
        ]
        for f in result["findings"]:
            lines.append(
                f"| {f['series']} | {f['day']} | {f['cost']:.2f} | "
                f"{f['baseline']:.2f} | {f['threshold']:.2f} |"
            )
    else:
        lines.append("Anomali bulunmadı.")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument(
        "--limit", type=float, default=30.0, help="monthly budget (USD)"
    )
    parser.add_argument("--recent-days", type=int, default=3)
    parser.add_argument("--out-md", type=Path, default=None)
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args(argv)

    data = parse_csv(args.csv)
    if not data:
        print("error: no data rows found in the CSV", file=sys.stderr)
        return 2
    result = analyse(data, args.limit, args.recent_days)
    report = render_markdown(result)
    print(report)
    for target in (args.out_md, args.out_json):
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
    if args.out_md:
        args.out_md.write_text(report, encoding="utf-8")
    if args.out_json:
        args.out_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 1 if result["recent"] else 0


if __name__ == "__main__":
    sys.exit(main())
