"""FinOps Guard Geliştirici Canlı CI/CD Kokpiti — Yerel HTTP + SSE Sunucusu.

Kullanım:
    python dev-console/server.py
Varsayılan adres: http://127.0.0.1:5055
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import queue
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from github_client import DEFAULT_REPO, GitHubClient, load_dotenv
from knowledge import describe_job, describe_step, diagnose_failure

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


def _now_hhmmss() -> str:
    return dt.datetime.now().strftime("%H:%M:%S")


def _duration_seconds(start_iso: str, end_iso: str) -> int | None:
    if not start_iso:
        return None
    try:
        t0 = dt.datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
        t1 = (
            dt.datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
            if end_iso
            else dt.datetime.now(dt.timezone.utc)
        )
        return max(0, int((t1 - t0).total_seconds()))
    except ValueError:
        return None


def enrich_run_detail(
    run: dict[str, Any],
    jobs: list[dict[str, Any]],
    comments: dict[str, str],
    log_fetcher=None,
) -> dict[str, Any]:
    """Job ve step listesini Türkçe açıklamalar + anlık durum + hata teşhisiyle zenginleştirir."""
    enriched_jobs: list[dict[str, Any]] = []
    diagnoses: list[dict[str, Any]] = []
    current_activity: dict[str, Any] | None = None

    for job in jobs:
        jmeta = describe_job(job["name"])
        enriched_steps = []
        failed_step_name = ""

        for step in job.get("steps") or []:
            smeta = describe_step(step["name"])
            dur = _duration_seconds(step.get("started_at", ""), step.get("completed_at", ""))
            enriched_step = {
                **step,
                "doing": smeta["doing"],
                "purpose": smeta["purpose"],
                "duration_sec": dur,
            }
            enriched_steps.append(enriched_step)

            if step.get("status") == "in_progress" and current_activity is None:
                current_activity = {
                    "job_name": job["name"],
                    "job_title": jmeta["title"],
                    "step_name": step["name"],
                    "doing": smeta["doing"],
                    "purpose": smeta["purpose"],
                    "started_at": step.get("started_at", ""),
                }
            if step.get("conclusion") == "failure" and not failed_step_name:
                failed_step_name = step["name"]

        if job.get("conclusion") == "failure":
            step_label = failed_step_name or job["name"]
            raw_log = log_fetcher(job["id"]) if callable(log_fetcher) else ""
            diagnoses.append(
                diagnose_failure(
                    job_name=job["name"],
                    step_name=step_label,
                    raw_log=raw_log,
                    advisor_md=comments.get("advisor_md", ""),
                    html_url=job.get("html_url", ""),
                )
            )

        enriched_jobs.append(
            {
                **job,
                "title": jmeta["title"],
                "short": jmeta["short"],
                "purpose": jmeta["purpose"],
                "duration_sec": _duration_seconds(
                    job.get("started_at", ""), job.get("completed_at", "")
                ),
                "steps": enriched_steps,
            }
        )

    if current_activity is None and run.get("status") in ("queued", "in_progress"):
        current_activity = {
            "job_name": run.get("name", ""),
            "job_title": run.get("name", "Pipeline"),
            "step_name": "Runner bekleniyor",
            "doing": "GitHub Actions sanal makinesi (ubuntu-latest) hazırlanıyor ve işler sıraya alınıyor...",
            "purpose": "Her PR için temiz ve izole bir çalışma ortamı oluşturulur.",
            "started_at": run.get("created_at", ""),
        }

    return {
        "run": run,
        "jobs": enriched_jobs,
        "current_activity": current_activity,
        "diagnoses": diagnoses,
        "cost_md": comments.get("cost_md", ""),
        "advisor_md": comments.get("advisor_md", ""),
    }


def diff_events(
    prev_detail: dict[str, Any] | None,
    curr_detail: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """İki anlık görüntü arasındaki aşama/adım değişikliklerinden canlı bildirim üretir."""
    if curr_detail is None:
        return []
    curr_run = curr_detail["run"]
    run_id = curr_run["id"]
    run_title = curr_run.get("display_title") or curr_run.get("name") or f"#{run_id}"
    events: list[dict[str, Any]] = []

    if prev_detail is None or prev_detail["run"]["id"] != run_id:
        sev = "info"
        msg = f"İzleniyor: {curr_run['name']} — {run_title}"
        if curr_run.get("status") in ("queued", "in_progress"):
            msg = f"Canlı akış başladı: {curr_run['name']} ({run_title})"
        elif curr_run.get("conclusion") == "failure":
            sev = "error"
            msg = f"Son akışta hata var: {curr_run['name']} ({run_title})"
        elif curr_run.get("conclusion") == "success":
            sev = "success"
            msg = f"Akış başarıyla tamamlandı: {curr_run['name']} ({run_title})"
        events.append(
            {
                "id": f"ev-{run_id}-{int(time.time() * 1000)}",
                "time": _now_hhmmss(),
                "severity": sev,
                "title": curr_run["name"],
                "message": msg,
                "run_id": run_id,
            }
        )
        return events

    prev_run = prev_detail["run"]
    if prev_run.get("status") != curr_run.get("status") or prev_run.get(
        "conclusion"
    ) != curr_run.get("conclusion"):
        if curr_run.get("conclusion") == "success":
            events.append(
                {
                    "id": f"ev-run-ok-{run_id}-{int(time.time() * 1000)}",
                    "time": _now_hhmmss(),
                    "severity": "success",
                    "title": f"{curr_run['name']} tamamlandı",
                    "message": f"Tüm kapılar başarıyla geçti: {run_title}",
                    "run_id": run_id,
                }
            )
        elif curr_run.get("conclusion") == "failure":
            events.append(
                {
                    "id": f"ev-run-fail-{run_id}-{int(time.time() * 1000)}",
                    "time": _now_hhmmss(),
                    "severity": "error",
                    "title": f"{curr_run['name']} engellendi!",
                    "message": "Bir veya daha fazla kapı hata verdi. Sebep ve çözüm Hata Teşhis Merkezinde.",
                    "run_id": run_id,
                }
            )

    prev_steps: dict[tuple[str, str], tuple[str, str | None]] = {}
    for pj in prev_detail.get("jobs") or []:
        for ps in pj.get("steps") or []:
            prev_steps[(pj["name"], ps["name"])] = (ps.get("status", ""), ps.get("conclusion"))

    for cj in curr_detail.get("jobs") or []:
        for cs in cj.get("steps") or []:
            key = (cj["name"], cs["name"])
            old_status, old_conc = prev_steps.get(key, ("queued", None))
            new_status = cs.get("status", "")
            new_conc = cs.get("conclusion")
            if (old_status, old_conc) == (new_status, new_conc):
                continue

            if new_status == "in_progress":
                events.append(
                    {
                        "id": f"ev-st-{cj['id']}-{cs['number']}-run",
                        "time": _now_hhmmss(),
                        "severity": "info",
                        "title": f"{cj['name']} → {cs['name']}",
                        "message": cs.get("doing") or "Adım çalışıyor...",
                        "run_id": run_id,
                    }
                )
            elif new_conc == "failure":
                events.append(
                    {
                        "id": f"ev-st-{cj['id']}-{cs['number']}-fail",
                        "time": _now_hhmmss(),
                        "severity": "error",
                        "title": f"HATA: {cj['name']} → {cs['name']}",
                        "message": "Adım başarısız oldu! Kök neden ve düzeltme önerisi aşağıda hazır.",
                        "run_id": run_id,
                    }
                )
            elif new_conc == "success" and old_status == "in_progress":
                dur = f" ({cs['duration_sec']}s)" if cs.get("duration_sec") is not None else ""
                events.append(
                    {
                        "id": f"ev-st-{cj['id']}-{cs['number']}-ok",
                        "time": _now_hhmmss(),
                        "severity": "success",
                        "title": f"{cj['name']} → {cs['name']} geçti{dur}",
                        "message": cs.get("purpose") or "Adım tamamlandı.",
                        "run_id": run_id,
                    }
                )
    return events


class PipelineMonitor:
    """GitHub Actions durumunu arka planda izler, olay üretir ve SSE istemcilerine yayar."""

    def __init__(self, client: GitHubClient) -> None:
        self.client = client
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._subscribers: list[queue.Queue[str]] = []

        self.runs: list[dict[str, Any]] = []
        self.selected_run_id: int | None = None
        self.auto_follow_active: bool = True
        self.detail: dict[str, Any] | None = None
        self.events: list[dict[str, Any]] = []
        self.last_sync: str = ""
        self.last_error: str = ""
        self.poll_interval: int = 15
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.refresh()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=32)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def _broadcast(self, event_name: str, payload: Any) -> None:
        data = f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        with self._lock:
            dead = []
            for q in self._subscribers:
                try:
                    q.put_nowait(data)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subscribers.remove(q)

    def _compute_poll_interval(self) -> int:
        # Kota sıfırlandıysa reset zamanına kadar gereksiz istek atma
        rem = self.client.rate_limit.get("remaining")
        rst = self.client.rate_limit.get("reset")
        if rem == 0 and isinstance(rst, int):
            wait = max(30, int(rst - time.time()) + 5)
            return min(wait, 600)
        has_active = any(r.get("status") in ("queued", "in_progress") for r in self.runs[:5])
        if self.client.token:
            return 4 if has_active else 20
        return 20 if has_active else 60

    def _loop(self) -> None:
        while not self._stop.is_set():
            wait_sec = self._compute_poll_interval()
            self.poll_interval = wait_sec
            self._wake.wait(timeout=wait_sec)
            self._wake.clear()
            if self._stop.is_set():
                break
            self.refresh()

    def select_run(self, run_id: int) -> None:
        with self._lock:
            self.selected_run_id = int(run_id)
            self.auto_follow_active = False
        self.refresh()

    def enable_auto_follow(self) -> None:
        with self._lock:
            self.auto_follow_active = True
        self.refresh()

    def set_repo(self, repo: str) -> None:
        self.client.set_repo(repo)
        with self._lock:
            self.selected_run_id = None
            self.auto_follow_active = True
            self.detail = None
            self.runs = []
            self.events = []
        self.refresh()

    def refresh(self) -> dict[str, Any]:
        try:
            runs = self.client.fetch_runs(per_page=14)
            target_run: dict[str, Any] | None = None
            active_run = next(
                (r for r in runs if r.get("status") in ("queued", "in_progress")), None
            )

            with self._lock:
                prev_detail = self.detail
                if self.auto_follow_active and active_run is not None:
                    self.selected_run_id = active_run["id"]
                if self.selected_run_id is not None:
                    target_run = next((r for r in runs if r["id"] == self.selected_run_id), None)
                if target_run is None and runs:
                    target_run = active_run or runs[0]
                    self.selected_run_id = target_run["id"]

            new_detail: dict[str, Any] | None = None
            if target_run is not None:
                # Tamamlanmış ve değişmemiş run için jobs/comments tekrar çekme (kotayı korur)
                already_done = (
                    prev_detail is not None
                    and prev_detail["run"]["id"] == target_run["id"]
                    and prev_detail["run"].get("status") == "completed"
                    and target_run.get("status") == "completed"
                    and prev_detail["run"].get("updated_at") == target_run.get("updated_at")
                )
                if already_done:
                    new_detail = prev_detail
                else:
                    jobs = self.client.fetch_jobs(target_run["id"])
                    # Yorumları yalnızca tamamlanmış PR'da veya yeni seçildiğinde çek
                    fetch_comments = bool(target_run.get("pr_number")) and (
                        target_run.get("status") == "completed"
                        or prev_detail is None
                        or prev_detail["run"]["id"] != target_run["id"]
                        or any(
                            j.get("name") in ("infracost", "notify-telegram")
                            and j.get("status") == "completed"
                            for j in jobs
                        )
                    )
                    if fetch_comments:
                        comments = self.client.fetch_pr_comments(target_run["pr_number"])
                    elif prev_detail and prev_detail["run"]["id"] == target_run["id"]:
                        comments = {
                            "cost_md": prev_detail.get("cost_md", ""),
                            "advisor_md": prev_detail.get("advisor_md", ""),
                        }
                    else:
                        comments = {"cost_md": "", "advisor_md": ""}
                    new_detail = enrich_run_detail(
                        target_run,
                        jobs,
                        comments,
                        log_fetcher=self.client.fetch_job_log,
                    )

            with self._lock:
                new_events = diff_events(self.detail, new_detail)
                self.runs = runs
                self.detail = new_detail
                self.last_sync = _now_hhmmss()
                self.last_error = ""
                self.poll_interval = self._compute_poll_interval()
                if new_events:
                    self.events = (list(reversed(new_events)) + self.events)[:50]
                state = self.snapshot_unlocked()

            self._broadcast("state", state)
            for ev in new_events:
                self._broadcast("notification", ev)
            return state
        except Exception as exc:
            with self._lock:
                self.last_error = str(exc)
                state = self.snapshot_unlocked()
            self._broadcast("state", state)
            return state

    def snapshot_unlocked(self) -> dict[str, Any]:
        return {
            "repo": self.client.repo,
            "rate_limit": dict(self.client.rate_limit),
            "poll_interval": self.poll_interval,
            "auto_follow_active": self.auto_follow_active,
            "selected_run_id": self.selected_run_id,
            "last_sync": self.last_sync,
            "last_error": self.last_error,
            "runs": copy.deepcopy(self.runs),
            "detail": copy.deepcopy(self.detail),
            "events": copy.deepcopy(self.events),
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self.snapshot_unlocked()


def make_handler(monitor: PipelineMonitor):
    class ConsoleHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0 or length > 65_536:
                return {}
            try:
                return json.loads(self.rfile.read(length).decode("utf-8"))
            except ValueError:
                return {}

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                html = (STATIC_DIR / "index.html").read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(html)
                return

            if path == "/api/state":
                self._send_json(monitor.snapshot())
                return

            if path == "/api/stream":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                q = monitor.subscribe()
                try:
                    init = json.dumps(monitor.snapshot(), ensure_ascii=False)
                    self.wfile.write(f"event: state\ndata: {init}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    while True:
                        try:
                            chunk = q.get(timeout=20)
                            self.wfile.write(chunk.encode("utf-8"))
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": keep-alive\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    monitor.unsubscribe(q)
                return

            self._send_json({"error": "Bulunamadı"}, status=404)

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            body = self._read_json()

            if path == "/api/refresh":
                self._send_json(monitor.refresh())
                return

            if path == "/api/select":
                run_id = body.get("run_id")
                if not isinstance(run_id, int):
                    self._send_json({"error": "Geçerli run_id gerekli."}, status=400)
                    return
                monitor.select_run(run_id)
                self._send_json(monitor.snapshot())
                return

            if path == "/api/follow":
                monitor.enable_auto_follow()
                self._send_json(monitor.snapshot())
                return

            if path == "/api/config":
                repo = str(body.get("repo", "")).strip()
                try:
                    monitor.set_repo(repo)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, status=400)
                    return
                self._send_json(monitor.snapshot())
                return

            self._send_json({"error": "Bulunamadı"}, status=404)

    return ConsoleHandler


def main() -> None:
    load_dotenv(BASE_DIR / ".env")
    parser = argparse.ArgumentParser(description="FinOps Guard Geliştirici Canlı CI/CD Kokpiti")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.getenv("DEV_CONSOLE_PORT", "5055")))
    parser.add_argument("--repo", default=os.getenv("GITHUB_REPO", DEFAULT_REPO))
    args = parser.parse_args()

    client = GitHubClient(repo=args.repo)
    monitor = PipelineMonitor(client)
    monitor.start()

    server = ThreadingHTTPServer((args.host, args.port), make_handler(monitor))
    url = f"http://{args.host}:{args.port}"
    mode = "Token Aktif (5000 istek/saat + Ham Loglar)" if client.token else "Public Mod (60 istek/saat)"
    print(f"FinOps Guard Gelistirici Kokpiti hazir: {url}")
    print(f"Izlenen repo : {client.repo}")
    print(f"GitHub modu  : {mode}")
    print("Durdurmak icin Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        monitor.stop()
        server.server_close()


if __name__ == "__main__":
    main()
