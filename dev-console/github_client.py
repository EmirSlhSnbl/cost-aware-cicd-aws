"""FinOps Guard Geliştirici Konsolu — GitHub REST API İstemcisi.

Standart Python kütüphanesi (urllib.request) ile çalışır; harici paket gerektirmez.
- GITHUB_TOKEN tanımlıysa saatte 5.000 istek ve başarısız adım ham logları açılır.
- Token yoksa herkese açık (public) repolar için saatte 60 istek ile doğrudan çalışır.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_REPO = "EmirSlhSnbl/cost-aware-cicd-aws"
API_BASE = "https://api.github.com"


def load_dotenv(env_path: Path) -> None:
    """Basit .env okuyucu (yalnızca ortamda henüz tanımlı olmayan anahtarları yükler)."""
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


class _SafeAuthRedirectHandler(urllib.request.HTTPRedirectHandler):
    """GitHub log yönlendirmesinde (302 → Azure Blob) Authorization başlığını düşürür."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is not None:
            old_host = urllib.parse.urlparse(req.full_url).netloc
            new_host = urllib.parse.urlparse(newurl).netloc
            if old_host != new_host:
                new_req.headers.pop("Authorization", None)
                new_req.unredirected_hdrs.pop("Authorization", None)
        return new_req


class GitHubClient:
    """GitHub Actions runs, jobs, PR yorumları ve ham hata logları istemcisi."""

    def __init__(self, repo: str = DEFAULT_REPO, token: str | None = None) -> None:
        self.repo = repo.strip() or DEFAULT_REPO
        self.token = (token if token is not None else os.getenv("GITHUB_TOKEN", "")).strip()
        self.rate_limit: dict[str, Any] = {
            "remaining": None,
            "limit": 5000 if self.token else 60,
            "reset": None,
            "has_token": bool(self.token),
        }
        self._opener = urllib.request.build_opener(_SafeAuthRedirectHandler())
        self._log_cache: dict[int, tuple[float, str]] = {}
        self._etag_cache: dict[str, tuple[str, Any]] = {}

    def set_repo(self, repo: str) -> None:
        cleaned = repo.strip().strip("/")
        if "/" not in cleaned:
            raise ValueError("Repo 'kullanici/repo-adi' biçiminde olmalıdır.")
        self.repo = cleaned
        self._log_cache.clear()
        self._etag_cache.clear()

    def _headers(
        self, accept: str = "application/vnd.github+json", etag: str | None = None
    ) -> dict[str, str]:
        headers = {
            "Accept": accept,
            "User-Agent": "FinOps-Guard-DevConsole/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if etag:
            headers["If-None-Match"] = etag
        return headers

    def _request_raw(
        self, url: str, timeout: int = 12, etag: str | None = None
    ) -> tuple[bytes | None, dict[str, str], int]:
        req = urllib.request.Request(url, headers=self._headers(etag=etag))
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                self._update_rate_limit(hdrs)
                return resp.read(), hdrs, resp.status
        except urllib.error.HTTPError as exc:
            hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
            self._update_rate_limit(hdrs)
            if exc.code == 304:
                return None, hdrs, 304
            if exc.code == 403 and self.rate_limit.get("remaining") == 0:
                reset_ts = self.rate_limit.get("reset")
                reset_str = ""
                if isinstance(reset_ts, int):
                    reset_str = f" (sıfırlanma: {time.strftime('%H:%M:%S', time.localtime(reset_ts))})"
                raise RuntimeError(
                    f"GitHub API kotası doldu (0/{self.rate_limit.get('limit', 60)}){reset_str}. "
                    "Saatte 5.000 istek ve ham loglar için dev-console/.env içine GITHUB_TOKEN ekleyin."
                ) from exc
            raise RuntimeError(f"GitHub API HTTP {exc.code}: {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"GitHub bağlantı hatası: {exc.reason}") from exc

    def _update_rate_limit(self, headers: dict[str, str]) -> None:
        rem = headers.get("x-ratelimit-remaining")
        lim = headers.get("x-ratelimit-limit")
        rst = headers.get("x-ratelimit-reset")
        if rem is not None and rem.isdigit():
            self.rate_limit["remaining"] = int(rem)
        if lim is not None and lim.isdigit():
            self.rate_limit["limit"] = int(lim)
        if rst is not None and rst.isdigit():
            self.rate_limit["reset"] = int(rst)

    def _get_json(self, path: str) -> Any:
        cached_etag, cached_data = self._etag_cache.get(path, (None, None))
        data, hdrs, status = self._request_raw(f"{API_BASE}{path}", etag=cached_etag)
        if status == 304 and cached_data is not None:
            return cached_data
        parsed = json.loads((data or b"{}").decode("utf-8"))
        new_etag = hdrs.get("etag")
        if new_etag:
            self._etag_cache[path] = (new_etag, parsed)
        return parsed

    def fetch_runs(self, per_page: int = 14) -> list[dict[str, Any]]:
        payload = self._get_json(f"/repos/{self.repo}/actions/runs?per_page={per_page}")
        runs = []
        for r in payload.get("workflow_runs") or []:
            prs = r.get("pull_requests") or []
            pr_number = prs[0].get("number") if prs else None
            runs.append(
                {
                    "id": r["id"],
                    "run_number": r.get("run_number"),
                    "name": r.get("name") or "Workflow",
                    "display_title": r.get("display_title") or r.get("head_branch") or "",
                    "event": r.get("event") or "",
                    "status": r.get("status") or "queued",
                    "conclusion": r.get("conclusion"),
                    "branch": r.get("head_branch") or "",
                    "sha": (r.get("head_sha") or "")[:7],
                    "actor": (r.get("actor") or {}).get("login") or "",
                    "pr_number": pr_number,
                    "created_at": r.get("created_at") or "",
                    "updated_at": r.get("updated_at") or "",
                    "html_url": r.get("html_url") or "",
                }
            )
        return runs

    def fetch_jobs(self, run_id: int) -> list[dict[str, Any]]:
        payload = self._get_json(f"/repos/{self.repo}/actions/runs/{run_id}/jobs?per_page=30")
        jobs = []
        for j in payload.get("jobs") or []:
            steps = []
            for s in j.get("steps") or []:
                steps.append(
                    {
                        "number": s.get("number", 0),
                        "name": s.get("name") or "",
                        "status": s.get("status") or "queued",
                        "conclusion": s.get("conclusion"),
                        "started_at": s.get("started_at") or "",
                        "completed_at": s.get("completed_at") or "",
                    }
                )
            jobs.append(
                {
                    "id": j["id"],
                    "name": j.get("name") or "",
                    "status": j.get("status") or "queued",
                    "conclusion": j.get("conclusion"),
                    "started_at": j.get("started_at") or "",
                    "completed_at": j.get("completed_at") or "",
                    "html_url": j.get("html_url") or "",
                    "steps": steps,
                }
            )
        return jobs

    def fetch_pr_comments(self, pr_number: int) -> dict[str, str]:
        """PR'daki FinOps Guard maliyet ve AI Danışman yorumlarını ayıklar."""
        if not pr_number:
            return {"cost_md": "", "advisor_md": ""}
        comments = self._get_json(f"/repos/{self.repo}/issues/{pr_number}/comments?per_page=30")
        cost_md = ""
        advisor_md = ""
        for c in comments or []:
            body = str(c.get("body") or "")
            if "<!-- finops-guard-advisor -->" in body:
                advisor_md = body.replace("<!-- finops-guard-advisor -->", "").strip()
            elif "<!-- finops-guard -->" in body:
                cost_md = body.replace("<!-- finops-guard -->", "").strip()
        return {"cost_md": cost_md, "advisor_md": advisor_md}

    def fetch_job_log(self, job_id: int) -> str:
        """Token tanımlıysa başarısız job'un ham metin logunu çeker (5 dk önbellekli)."""
        if not self.token:
            return ""
        now = time.time()
        cached = self._log_cache.get(job_id)
        if cached and now - cached[0] < 300:
            return cached[1]
        try:
            raw, _, _ = self._request_raw(
                f"{API_BASE}/repos/{self.repo}/actions/jobs/{job_id}/logs",
                timeout=15,
            )
            text = (raw or b"").decode("utf-8", errors="replace")
            # Çok büyük loglarda son 160 KB yeterlidir
            if len(text) > 160_000:
                text = text[-160_000:]
            self._log_cache[job_id] = (now, text)
            return text
        except RuntimeError:
            return ""
