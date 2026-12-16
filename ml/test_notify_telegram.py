"""Unit tests for ml/notify_telegram.py (fail-open, HTML escaping, zero network)."""

import json
import urllib.error

import notify_telegram as nt


def test_format_pr_message_passed_and_escapes_html():
    msg = nt.format_pr_message(
        repo="EmirSlhSnbl/cost-aware-cicd-aws",
        pr_number="45",
        pr_title="feat: <ALB> & S3 stack",
        pr_author="EmirSlhSnbl",
        pr_branch="test/startup-alb",
        pr_url="https://github.com/EmirSlhSnbl/cost-aware-cicd-aws/pull/45",
        jobs={
            "app": "success",
            "terraform": "success",
            "infracost": "success",
            "security": "success",
        },
        total_usd="30.07",
        p90_usd="26.45",
        limit_usd="150",
        profile="startup",
        environment="dev",
    )
    assert "Tüm Kapılar Geçti" in msg
    assert "&lt;ALB&gt; &amp; S3 stack" in msg
    assert "30.07 $/ay" in msg
    assert "26.45 $/ay" in msg
    assert "150.00 $/ay" in msg


def test_format_pr_message_blocked():
    msg = nt.format_pr_message(
        repo="owner/repo",
        pr_number="47",
        pr_title="over budget",
        pr_author="dev",
        pr_branch="feat/big",
        pr_url="https://example.com/pr/47",
        jobs={
            "app": "success",
            "terraform": "success",
            "infracost": "failure",
            "security": "success",
        },
        total_usd="215.35",
        limit_usd="150",
    )
    assert "Birleştirme Engellendi" in msg
    assert "❌ <code>infracost</code>: failure" in msg


def test_format_daily_message_alert_on_active_aws_and_anomaly():
    aws = {
        "region": "eu-central-1",
        "ecs_running_tasks": 1,
        "albs": ["finops-alb"],
        "rds_instances": [],
        "nat_gateways": [],
        "has_active_paid_resources": True,
        "errors": [],
    }
    anom = {
        "burn": {
            "month": "2026-12",
            "spent": 45.0,
            "projected": 180.0,
            "limit": 150.0,
            "over": True,
        },
        "recent": [
            {
                "series": "TOTAL",
                "day": "2026-12-15",
                "cost": 12.5,
                "baseline": 0.5,
                "threshold": 1.2,
            }
        ],
    }
    meta = {"profile": "startup", "environment": "dev", "limit": 150, "ce_status": "ok"}
    msg = nt.format_daily_message("owner/repo", aws, anom, meta, "https://example.com")
    assert "Günlük Uyarı" in msg
    assert "Aktif ücretli kaynak tespit edildi" in msg
    assert "SINIR AŞILACAK" in msg
    assert "12.50 $" in msg


def test_format_daily_message_clean_when_skipped_ce_and_zero_aws():
    aws = {
        "region": "eu-central-1",
        "ecs_running_tasks": 0,
        "albs": [],
        "rds_instances": [],
        "nat_gateways": [],
        "has_active_paid_resources": False,
        "errors": [],
    }
    meta = {
        "profile": "startup",
        "environment": "dev",
        "limit": 150,
        "ce_status": "skipped",
    }
    msg = nt.format_daily_message("owner/repo", aws, None, meta)
    assert "Günlük AWS &amp; Maliyet Özeti" in msg
    assert "Açık ücretli kaynak yok" in msg
    assert "Cost Explorer atlandı" in msg


def test_format_event_message_deploy_and_rollback():
    ok_msg = nt.format_event_message(
        "deploy",
        "success",
        "owner/repo",
        ["Sürüm: sha-1234567", "URL: http://1.2.3.4:8080"],
    )
    assert "AWS Dağıtımı Başarılı" in ok_msg

    fail_msg = nt.format_event_message(
        "deploy", "failure", "owner/repo", ["Kurtarma: rolled back to sha-0000000"]
    )
    assert "Rollback Devrede" in fail_msg


def test_cli_skips_cleanly_without_secrets(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    rc = nt.main(
        [
            "--mode",
            "event",
            "--event-type",
            "teardown",
            "--status",
            "success",
            "--repo",
            "owner/repo",
        ]
    )
    assert rc == 0


def test_send_telegram_never_leaks_token_on_http_error(monkeypatch, capsys):
    secret_token = "999999:SUPER_SECRET_BOT_TOKEN"

    def fake_urlopen(req, timeout):
        raise urllib.error.HTTPError(
            req.full_url, 401, "Unauthorized", hdrs=None, fp=None
        )

    monkeypatch.setattr(nt.urllib.request, "urlopen", fake_urlopen)
    ok = nt.send_telegram("hello", secret_token, "12345")
    assert ok is False
    err = capsys.readouterr().err
    assert "401" in err
    assert secret_token not in err


def test_send_telegram_success_payload_and_truncation(monkeypatch):
    captured = {}

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"ok": True}).encode("utf-8")

    def fake_urlopen(req, timeout):
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return FakeResp()

    monkeypatch.setattr(nt.urllib.request, "urlopen", fake_urlopen)
    long_text = "x" * 5000
    assert nt.send_telegram(long_text, "tok", "chat-1") is True
    assert captured["body"]["chat_id"] == "chat-1"
    assert len(captured["body"]["text"]) <= nt.MAX_MESSAGE_LEN + 5


def test_pr_message_includes_advisor_bullets(tmp_path):
    adv = tmp_path / "advisor.md"
    adv.write_text(
        "### Yapay zekâ FinOps & PR danışmanı (bilgi amaçlı)\n\n"
        "- Maliyet 30.07 $ ve limit altında.\n"
        "- security kapısında Port 22 kuralını kapatın.\n\n"
        "<sub>Model: claude-haiku-5-5.</sub>\n",
        encoding="utf-8",
    )
    bullets = nt._extract_advisor_bullets(adv)
    assert "###" not in bullets
    assert "<sub>" not in bullets
    assert "Port 22" in bullets
    msg = nt.format_pr_message(
        repo="owner/repo",
        pr_number="51",
        pr_title="ssh fix",
        pr_author="dev",
        pr_branch="feat/sg",
        pr_url="https://example.com/pr/51",
        jobs={"security": "failure"},
        advisor_text=bullets,
    )
    assert "AI FinOps &amp; PR Danışmanı" in msg
    assert "Port 22" in msg
