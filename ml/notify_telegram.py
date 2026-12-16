"""Fail-open Telegram notifier for FinOps Guard CI/CD workflows (stdlib only).

Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from environment variables.
If either is missing, exits cleanly with code 0 so forks and repos without
Telegram configured are never broken. Never prints the bot token.
"""

import argparse
import html
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

MAX_MESSAGE_LEN = 3900  # safely below Telegram's 4096-character limit
TIMEOUT_SECONDS = 12


def _esc(value) -> str:
    return html.escape(str(value or ""), quote=False)


def _status_icon(status: str) -> str:
    s = (status or "").strip().lower()
    if s in {"success", "passed", "ok"}:
        return "✅"
    if s in {"failure", "failed", "error"}:
        return "❌"
    if s in {"cancelled", "canceled"}:
        return "⏹️"
    if s in {"skipped", "neutral"}:
        return "⏭️"
    return "❔"


def _fmt_usd(val) -> str:
    try:
        return f"{float(val):.2f} $"
    except (TypeError, ValueError):
        return "-"


def _extract_advisor_bullets(path: Path | None, max_chars: int = 650) -> str:
    """Pull plain bullet lines from advisor.md for Telegram summary."""
    if not path or not path.exists():
        return ""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    kept = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("###") or s.startswith("<sub"):
            continue
        kept.append(s)
    joined = "\n".join(kept).strip()
    if len(joined) > max_chars:
        joined = joined[:max_chars].rstrip() + "…"
    return joined


def format_pr_message(
    repo: str,
    pr_number: str,
    pr_title: str,
    pr_author: str,
    pr_branch: str,
    pr_url: str,
    jobs: dict[str, str],
    total_usd: str = "",
    p90_usd: str = "",
    limit_usd: str = "",
    profile: str = "",
    environment: str = "",
    advisor_text: str = "",
) -> str:
    statuses = [v.lower() for v in jobs.values()]
    all_ok = bool(statuses) and all(s in {"success", "skipped"} for s in statuses)
    any_fail = any(s == "failure" for s in statuses)
    if all_ok:
        header = f"✅ <b>PR #{_esc(pr_number)} — Tüm Kapılar Geçti</b>"
    elif any_fail:
        header = f"❌ <b>PR #{_esc(pr_number)} — Birleştirme Engellendi</b>"
    else:
        header = f"⚠️ <b>PR #{_esc(pr_number)} — Denetim Tamamlandı</b>"

    lines = [
        header,
        f"📦 <b>Depo:</b> <code>{_esc(repo)}</code>",
        f"📝 <b>Başlık:</b> {_esc(pr_title)}",
        f"👤 <b>Geliştirici:</b> {_esc(pr_author)} · <code>{_esc(pr_branch)}</code>",
        "",
        "<b>Kapı Sonuçları:</b>",
    ]
    for name in ("app", "terraform", "infracost", "security"):
        if name in jobs:
            st = jobs[name]
            lines.append(f"  {_status_icon(st)} <code>{name}</code>: {_esc(st)}")

    if total_usd or p90_usd or limit_usd:
        lines.append("")
        lines.append("<b>Maliyet Özeti:</b>")
        if total_usd:
            lines.append(f"  💵 Infracost (7/24): <b>{_fmt_usd(total_usd)}/ay</b>")
        if p90_usd:
            lines.append(f"  📊 FinOps P90: <b>{_fmt_usd(p90_usd)}/ay</b>")
        if limit_usd:
            tag = (
                f" ({_esc(profile)} / {_esc(environment)})"
                if profile or environment
                else ""
            )
            lines.append(f"  🎯 Limit{tag}: <b>{_fmt_usd(limit_usd)}/ay</b>")

    if advisor_text:
        lines.append("")
        lines.append("<b>🤖 AI FinOps &amp; PR Danışmanı:</b>")
        lines.append(_esc(advisor_text))

    if pr_url:
        lines.append("")
        lines.append(
            f"🔗 <a href=\"{html.escape(pr_url, quote=True)}\">PR'ı GitHub'da Aç</a>"
        )

    return "\n".join(lines)


def format_daily_message(
    repo: str,
    aws_status: dict | None,
    anomaly_data: dict | None,
    meta: dict | None,
    run_url: str = "",
) -> str:
    aws = aws_status or {}
    anom = anomaly_data or {}
    info = meta or {}

    burn = anom.get("burn") or None
    recent = anom.get("recent") or []
    has_active_aws = bool(aws.get("has_active_paid_resources"))
    burn_over = bool(burn and burn.get("over"))
    alert = bool(recent or burn_over or has_active_aws)

    header = (
        "🚨 <b>FinOps Guard — Günlük Uyarı!</b>"
        if alert
        else "🌅 <b>FinOps Guard — Günlük AWS &amp; Maliyet Özeti</b>"
    )
    lines = [
        header,
        f"📦 <b>Depo:</b> <code>{_esc(repo)}</code>",
    ]
    if info.get("profile") or info.get("limit"):
        lines.append(
            f"🎯 <b>Profil:</b> <code>{_esc(info.get('profile', '-'))}</code> / "
            f"<code>{_esc(info.get('environment', 'dev'))}</code> · "
            f"Limit: <b>{_fmt_usd(info.get('limit'))}/ay</b>"
        )

    lines.append("")
    lines.append(
        f"<b>☁️ AWS Canlı Kaynaklar ({_esc(aws.get('region', 'eu-central-1'))}):</b>"
    )
    if aws:
        ecs_n = int(aws.get("ecs_running_tasks") or 0)
        albs = aws.get("albs") or []
        rds = aws.get("rds_instances") or []
        nats = aws.get("nat_gateways") or []
        if not has_active_aws:
            lines.append(
                "  ✅ Açık ücretli kaynak yok (ECS: 0, ALB: 0, RDS: 0, NAT: 0)"
            )
        else:
            lines.append("  ⚠️ <b>Aktif ücretli kaynak tespit edildi!</b>")
            lines.append(f"  • ECS Fargate çalışan görev: <b>{ecs_n}</b>")
            if albs:
                lines.append(
                    f"  • ALB: <b>{len(albs)}</b> ({_esc(', '.join(albs[:3]))})"
                )
            if rds:
                lines.append(f"  • RDS: <b>{len(rds)}</b> ({_esc(', '.join(rds[:3]))})")
            if nats:
                lines.append(f"  • NAT Gateway: <b>{len(nats)}</b>")
        if aws.get("errors"):
            lines.append(
                f"  ℹ️ Kısmi sorgu uyarısı: {_esc('; '.join(aws['errors'][:2]))}"
            )
    else:
        lines.append("  ℹ️ AWS durum verisi bulunamadı.")

    lines.append("")
    lines.append("<b>📈 Maliyet Anomalisi &amp; Burn-Rate:</b>")
    ce_status = info.get("ce_status")
    if burn:
        flag = "🚨 SINIR AŞILACAK" if burn_over else "✅ sınır içinde"
        lines.append(
            f"  • Ay içi harcama ({_esc(burn.get('month'))}): "
            f"<b>{_fmt_usd(burn.get('spent'))}</b>"
        )
        lines.append(
            f"  • Ay sonu tahmini: <b>{_fmt_usd(burn.get('projected'))}</b> / "
            f"{_fmt_usd(burn.get('limit'))} ({flag})"
        )
        if recent:
            lines.append(f"  • 🚨 Son 3 günde <b>{len(recent)} anomali</b> bulundu:")
            for item in recent[:4]:
                lines.append(
                    f"    - {_esc(item.get('day'))} | {_esc(item.get('series'))}: "
                    f"<b>{_fmt_usd(item.get('cost'))}</b> (normal: {_fmt_usd(item.get('baseline'))})"
                )
        else:
            lines.append("  • ✅ Yakın dönemde maliyet anomalisi yok.")
    elif ce_status == "skipped":
        lines.append(
            "  • ⏭️ Cost Explorer atlandı (yalnızca canlı AWS kontrolü yapıldı)."
        )
    elif ce_status == "error":
        lines.append(
            f"  • ⚠️ Cost Explorer okunamadı: {_esc(info.get('ce_error', 'bilinmeyen hata'))}"
        )
    else:
        lines.append(
            "  • ℹ️ Cost Explorer'da henüz günlük fatura verisi yok (0 $ hesap)."
        )

    if run_url:
        lines.append("")
        lines.append(
            f'🔗 <a href="{html.escape(run_url, quote=True)}">Detaylı Raporu Aç</a>'
        )

    return "\n".join(lines)


def format_event_message(
    event_type: str,
    status: str,
    repo: str,
    details: list[str],
    run_url: str = "",
) -> str:
    ok = (status or "").strip().lower() in {"success", "ok", "passed"}
    titles = {
        "deploy": (
            "🚀 <b>AWS Dağıtımı Başarılı</b>"
            if ok
            else "↩️ <b>AWS Dağıtımı Başarısız — Rollback Devrede</b>"
        ),
        "nightly-teardown": (
            "🌙 <b>Gece Yıkımı Tamamlandı (23:30)</b>"
            if ok
            else "🚨 <b>Gece Yıkımı Başarısız!</b>"
        ),
        "teardown": (
            "🧹 <b>Elle Teardown Tamamlandı</b>"
            if ok
            else "🚨 <b>Elle Teardown Başarısız!</b>"
        ),
    }
    header = titles.get(
        event_type, f"{_status_icon(status)} <b>FinOps Guard — {_esc(event_type)}</b>"
    )
    lines = [
        header,
        f"📦 <b>Depo:</b> <code>{_esc(repo)}</code>",
    ]
    for item in details:
        if item.strip():
            lines.append(f"• {_esc(item.strip())}")
    if run_url:
        lines.append("")
        lines.append(
            f'🔗 <a href="{html.escape(run_url, quote=True)}">GitHub Actions Kaydını Aç</a>'
        )
    return "\n".join(lines)


def send_telegram(
    text: str, token: str, chat_id: str, parse_mode: str = "HTML"
) -> bool:
    """Send a Telegram message via Bot API. Returns True on success, False otherwise."""
    if not token or not chat_id:
        return False
    body = text if len(text) <= MAX_MESSAGE_LEN else text[:MAX_MESSAGE_LEN] + "\n…"
    payload = json.dumps(
        {
            "chat_id": chat_id,
            "text": body,
            "parse_mode": parse_mode,
            "disable_web_page_preview": True,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            doc = json.loads(raw) if raw else {}
            if doc.get("ok"):
                return True
            desc = doc.get("description", "unknown error")
            print(
                f"notify_telegram: Telegram API rejected message ({desc})",
                file=sys.stderr,
            )
            return False
    except urllib.error.HTTPError as exc:
        print(
            f"notify_telegram: Telegram HTTP {exc.code} (bildirim atlandı)",
            file=sys.stderr,
        )
        return False
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        print(
            f"notify_telegram: network/parse error ({type(exc).__name__}); bildirim atlandı",
            file=sys.stderr,
        )
        return False


def _load_json(path: Path | None) -> dict | None:
    if not path or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mode", choices=["pr", "daily", "event"], required=True)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--run-url", default="")

    # PR mode args
    parser.add_argument("--pr-number", default="")
    parser.add_argument("--pr-title", default="")
    parser.add_argument("--pr-author", default="")
    parser.add_argument("--pr-branch", default="")
    parser.add_argument("--pr-url", default="")
    parser.add_argument("--job-app", default="")
    parser.add_argument("--job-terraform", default="")
    parser.add_argument("--job-infracost", default="")
    parser.add_argument("--job-security", default="")
    parser.add_argument("--total-usd", default="")
    parser.add_argument("--p90-usd", default="")
    parser.add_argument("--limit-usd", default="")
    parser.add_argument("--profile", default="")
    parser.add_argument("--environment", default="")
    parser.add_argument("--advisor-md", type=Path, default=None)

    # Daily mode args
    parser.add_argument("--aws-json", type=Path, default=None)
    parser.add_argument("--anomaly-json", type=Path, default=None)
    parser.add_argument("--meta-json", type=Path, default=None)

    # Event mode args
    parser.add_argument("--event-type", default="")
    parser.add_argument("--status", default="")
    parser.add_argument("--detail", action="append", default=[])
    parser.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)

    if args.mode == "pr":
        jobs = {}
        for k, v in (
            ("app", args.job_app),
            ("terraform", args.job_terraform),
            ("infracost", args.job_infracost),
            ("security", args.job_security),
        ):
            if v:
                jobs[k] = v
        text = format_pr_message(
            repo=args.repo,
            pr_number=args.pr_number,
            pr_title=args.pr_title,
            pr_author=args.pr_author,
            pr_branch=args.pr_branch,
            pr_url=args.pr_url,
            jobs=jobs,
            total_usd=args.total_usd,
            p90_usd=args.p90_usd,
            limit_usd=args.limit_usd,
            profile=args.profile,
            environment=args.environment,
            advisor_text=_extract_advisor_bullets(args.advisor_md),
        )
    elif args.mode == "daily":
        text = format_daily_message(
            repo=args.repo,
            aws_status=_load_json(args.aws_json),
            anomaly_data=_load_json(args.anomaly_json),
            meta=_load_json(args.meta_json),
            run_url=args.run_url,
        )
    else:
        text = format_event_message(
            event_type=args.event_type or "event",
            status=args.status or "unknown",
            repo=args.repo,
            details=args.detail,
            run_url=args.run_url,
        )

    if args.dry_run:
        print(text)
        return 0

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("notify_telegram: TELEGRAM_BOT_TOKEN veya TELEGRAM_CHAT_ID yok; atlandı.")
        return 0

    sent = send_telegram(text, token, chat_id)
    if sent:
        print("notify_telegram: Telegram bildirimi gönderildi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
