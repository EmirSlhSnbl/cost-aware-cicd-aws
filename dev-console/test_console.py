import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import knowledge  # noqa: E402
import server  # noqa: E402


def test_describe_job_and_step_known_and_unknown():
    assert "Uygulama" in knowledge.describe_job("app")["title"]
    assert "Bütçe" in knowledge.describe_job("infracost")["title"]
    assert knowledge.describe_job("custom-job")["short"] == "custom-job"

    s = knowledge.describe_step("Checkov (Terraform)")
    assert "Checkov" in s["doing"]
    assert s["fixes"]

    unknown = knowledge.describe_step("Bilinmeyen Adım")
    assert "Bilinmeyen Adım" in unknown["doing"]


def test_diagnose_failure_detects_exact_root_causes():
    # 1. AWS Security Group description apostrophe bug
    d_sg = knowledge.diagnose_failure(
        job_name="deploy",
        step_name="Deploy (terraform apply)",
        raw_log="2026-12-18T11:00:00.000Z Error: api error InvalidParameterValue: Invalid security group description.",
    )
    assert "Güvenlik Grubu" in d_sg["tag"]
    assert "kesme işareti" in d_sg["root_cause"]
    assert d_sg["log_lines"]

    # 2. Checkov rule code extraction
    d_ckv = knowledge.diagnose_failure(
        job_name="security",
        step_name="Checkov (Terraform)",
        raw_log="Check: CKV_AWS_111: 'Ensure IAM policies does not allow write access without constraints'\nFAILED for resource: aws_iam_policy.bad",
    )
    assert "CKV_AWS_111" in d_ckv["tag"]
    assert "CKV_AWS_111" in d_ckv["root_cause"]

    # 3. OPA forbidden resource
    d_opa = knowledge.diagnose_failure(
        job_name="terraform",
        step_name="Policy check (plan)",
        raw_log="FAIL - plan.json - aws_nat_gateway.nat: resource type aws_nat_gateway is forbidden by the cost guardrails",
    )
    assert "aws_nat_gateway" in d_opa["tag"]
    assert "allowed_resource_types" in " ".join(d_opa["fixes"])

    # 4. Trivy CVE extraction
    d_cve = knowledge.diagnose_failure(
        job_name="security",
        step_name="Trivy image scan",
        raw_log="CRITICAL CVE-2025-99999 in urllib3",
    )
    assert "CVE-2025-99999" in d_cve["tag"]

    # 5. Coverage failure
    d_cov = knowledge.diagnose_failure(
        job_name="app",
        step_name="Test (coverage gate)",
        raw_log="FAIL Required test coverage of 90% not reached. Total coverage: 82.10%",
    )
    assert "Kapsama" in d_cov["tag"]
    assert d_cov["commands"]


def test_enrich_and_diff_events_emit_live_notifications():
    run_running = {
        "id": 9001,
        "name": "PR checks",
        "display_title": "feat: yeni api",
        "status": "in_progress",
        "conclusion": None,
        "branch": "feat/test",
        "sha": "abc1234",
        "actor": "emir",
        "pr_number": 57,
        "created_at": "2026-12-18T11:00:00Z",
        "html_url": "https://github.com/example/repo/actions/runs/9001",
    }
    jobs_step1 = [
        {
            "id": 101,
            "name": "app",
            "status": "in_progress",
            "conclusion": None,
            "started_at": "2026-12-18T11:00:05Z",
            "completed_at": "",
            "html_url": "https://github.com/example/repo/runs/101",
            "steps": [
                {
                    "number": 1,
                    "name": "Lint (ruff)",
                    "status": "in_progress",
                    "conclusion": None,
                    "started_at": "2026-12-18T11:00:06Z",
                    "completed_at": "",
                }
            ],
        }
    ]
    d1 = server.enrich_run_detail(run_running, jobs_step1, {"cost_md": "", "advisor_md": ""})
    assert d1["current_activity"]["step_name"] == "Lint (ruff)"
    assert "Ruff" in d1["current_activity"]["doing"]

    ev1 = server.diff_events(None, d1)
    assert len(ev1) == 1
    assert "Canlı akış başladı" in ev1[0]["message"]

    # Adım hata verdiğinde hata bildirimi ve teşhis oluşmalı
    run_failed = {**run_running, "status": "completed", "conclusion": "failure"}
    jobs_failed = [
        {
            **jobs_step1[0],
            "status": "completed",
            "conclusion": "failure",
            "completed_at": "2026-12-18T11:00:15Z",
            "steps": [
                {
                    "number": 1,
                    "name": "Lint (ruff)",
                    "status": "completed",
                    "conclusion": "failure",
                    "started_at": "2026-12-18T11:00:06Z",
                    "completed_at": "2026-12-18T11:00:14Z",
                }
            ],
        }
    ]
    d2 = server.enrich_run_detail(run_failed, jobs_failed, {"cost_md": "", "advisor_md": ""})
    assert len(d2["diagnoses"]) == 1
    assert d2["diagnoses"][0]["step_name"] == "Lint (ruff)"

    ev2 = server.diff_events(d1, d2)
    assert any(e["severity"] == "error" and "Lint (ruff)" in e["title"] for e in ev2)


def test_github_client_uses_etag_304_without_burning_quota():
    import github_client

    cli = github_client.GitHubClient(repo="owner/repo", token="")
    calls = []

    def fake_request(url, timeout=12, etag=None):
        calls.append(etag)
        if etag == '"abc123"':
            return None, {"etag": '"abc123"'}, 304
        return b'{"workflow_runs": []}', {"etag": '"abc123"'}, 200

    cli._request_raw = fake_request
    first = cli._get_json("/repos/owner/repo/actions/runs")
    second = cli._get_json("/repos/owner/repo/actions/runs")
    assert first == {"workflow_runs": []}
    assert second == {"workflow_runs": []}
    assert calls == [None, '"abc123"']
