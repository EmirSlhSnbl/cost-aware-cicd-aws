"""SprintFlow — Startup Ekip Görev & Proje Takip Mini-SaaS Blueprint'i.

Gerçek AWS DynamoDB (görev & yorum kalıcılığı) ve AWS S3 (ek dosyalar & sprint
rapor arşivi) entegrasyonuyla çalışır; yerelde ve CI'da bellek içi yedek moda geçer.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import uuid
from typing import Any

from flask import (
    Blueprint,
    Response,
    abort,
    jsonify,
    render_template,
    request,
)
from storage import (
    MAX_UPLOAD_BYTES,
    backend_info,
    build_attachment_key,
    get_file_store,
    get_task_store,
    new_task_id,
    utc_now_iso,
)

bp = Blueprint(
    "saas",
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/static",
)

STATUS_META: list[tuple[str, str]] = [
    ("todo", "Yapılacak"),
    ("in_progress", "Devam Ediyor"),
    ("review", "İncelemede"),
    ("done", "Tamamlandı"),
]
VALID_STATUSES = {k for k, _ in STATUS_META}
STATUS_LABELS = dict(STATUS_META)

PRIORITY_META: list[tuple[str, str]] = [
    ("low", "Düşük"),
    ("medium", "Orta"),
    ("high", "Yüksek"),
    ("urgent", "Acil"),
]
VALID_PRIORITIES = {k for k, _ in PRIORITY_META}
PRIORITY_LABELS = dict(PRIORITY_META)

PROJECTS = [
    "Platform Çekirdeği",
    "FinOps & Altyapı",
    "Müşteri Paneli",
    "Mobil & API",
]

TEAM_MEMBERS = [
    "Emir S.",
    "Deniz K.",
    "Mert A.",
    "Zeynep Y.",
    "Selin T.",
]


@bp.app_context_processor
def inject_globals() -> dict[str, Any]:
    return {
        "version": os.getenv("APP_VERSION", "dev"),
        "cloud": backend_info(),
        "status_meta": STATUS_META,
        "status_labels": STATUS_LABELS,
        "priority_meta": PRIORITY_META,
        "priority_labels": PRIORITY_LABELS,
        "projects": PROJECTS,
        "team_members": TEAM_MEMBERS,
    }


def is_task_overdue(task: dict[str, Any], today: dt.date | None = None) -> bool:
    """Tamamlanmamış ve hedef tarihi bugünden eski olan görevleri tespit eder."""
    if task.get("status") == "done":
        return False
    raw = str(task.get("due_date") or "").strip()
    if not raw:
        return False
    try:
        due = dt.date.fromisoformat(raw[:10])
    except ValueError:
        return False
    ref = today or dt.datetime.now(dt.timezone.utc).date()
    return due < ref


def _filter_tasks(
    tasks: list[dict[str, Any]],
    *,
    project: str = "",
    status: str = "",
    priority: str = "",
    assignee: str = "",
    query: str = "",
    overdue_only: bool = False,
) -> list[dict[str, Any]]:
    result = tasks
    if project:
        result = [t for t in result if t.get("project") == project]
    if status:
        result = [t for t in result if t.get("status") == status]
    if priority:
        result = [t for t in result if t.get("priority") == priority]
    if assignee:
        result = [t for t in result if t.get("assignee") == assignee]
    if query:
        q = query.strip().lower()
        result = [
            t
            for t in result
            if q in str(t.get("title", "")).lower()
            or q in str(t.get("description", "")).lower()
            or q in str(t.get("id", "")).lower()
            or any(q in str(tag).lower() for tag in t.get("tags", []))
        ]
    if overdue_only:
        result = [t for t in result if is_task_overdue(t)]
    return result


def _compute_stats(
    tasks: list[dict[str, Any]], files: list[dict[str, Any]]
) -> dict[str, Any]:
    by_status = {k: 0 for k, _ in STATUS_META}
    by_priority = {k: 0 for k, _ in PRIORITY_META}
    by_project: dict[str, int] = {}
    proj_acc: dict[str, dict[str, int]] = {}
    team_acc: dict[str, dict[str, int]] = {}
    overdue = 0
    for t in tasks:
        st = t.get("status", "todo")
        pr = t.get("priority", "medium")
        proj = t.get("project", "Diğer")
        member = t.get("assignee", "Atanmamış")
        if is_task_overdue(t):
            overdue += 1
        if st in by_status:
            by_status[st] += 1
        if pr in by_priority:
            by_priority[pr] += 1
        by_project[proj] = by_project.get(proj, 0) + 1
        acc = proj_acc.setdefault(proj, {"total": 0, "done": 0, "urgent": 0})
        acc["total"] += 1
        if st == "done":
            acc["done"] += 1
        if pr == "urgent":
            acc["urgent"] += 1
        tm = team_acc.setdefault(member, {"active": 0, "done": 0, "urgent": 0})
        if st == "done":
            tm["done"] += 1
        else:
            tm["active"] += 1
        if pr == "urgent":
            tm["urgent"] += 1
    project_progress = [
        {
            "project": name,
            "total": acc["total"],
            "done": acc["done"],
            "urgent": acc["urgent"],
            "percent": round((acc["done"] / acc["total"] * 100), 1) if acc["total"] else 0.0,
        }
        for name, acc in sorted(proj_acc.items())
    ]
    total = len(tasks)
    done = by_status["done"]
    completion = round((done / total * 100), 1) if total else 0.0
    return {
        "total_tasks": total,
        "done_tasks": done,
        "in_progress_tasks": by_status["in_progress"],
        "urgent_tasks": by_priority["urgent"],
        "overdue_tasks": overdue,
        "completion_percent": completion,
        "total_files": len(files),
        "by_status": by_status,
        "by_priority": by_priority,
        "by_project": by_project,
        "project_progress": project_progress,
        "team_workload": [
            {"member": name, **vals} for name, vals in sorted(team_acc.items())
        ],
        "backend": backend_info(),
    }


def _clean_tags(raw_tags: Any) -> list[str]:
    if isinstance(raw_tags, str):
        parts = [p.strip() for p in raw_tags.split(",")]
    elif isinstance(raw_tags, list):
        parts = [str(p).strip() for p in raw_tags]
    else:
        return []
    return [p[:24] for p in parts if p][:6]


# ---------------------------------------------------------------------------
# Web Sayfaları
# ---------------------------------------------------------------------------


@bp.get("/")
def board():
    all_tasks = get_task_store().list_tasks()
    all_files = get_file_store().list_files()
    project = request.args.get("project", "").strip()
    priority = request.args.get("priority", "").strip()
    assignee = request.args.get("assignee", "").strip()
    q = request.args.get("q", "").strip()
    overdue_only = request.args.get("overdue", "").strip().lower() in ("1", "true", "yes")

    filtered = _filter_tasks(
        all_tasks,
        project=project,
        priority=priority,
        assignee=assignee,
        query=q,
        overdue_only=overdue_only,
    )
    overdue_ids = {t["id"] for t in filtered if is_task_overdue(t)}
    columns = {k: [] for k, _ in STATUS_META}
    for task in filtered:
        col = task.get("status", "todo")
        columns.setdefault(col, []).append(task)

    return render_template(
        "board.html",
        columns=columns,
        stats=_compute_stats(all_tasks, all_files),
        active_project=project,
        active_priority=priority,
        active_assignee=assignee,
        query=q,
        overdue_only=overdue_only,
        overdue_ids=overdue_ids,
        filtered_count=len(filtered),
    )


@bp.get("/gorev/<task_id>")
def task_detail(task_id: str):
    task = get_task_store().get_task(task_id)
    if task is None:
        abort(404)
    attachments = get_file_store().list_files(task_id=task_id)
    return render_template(
        "task_detail.html",
        task=task,
        attachments=attachments,
        is_overdue=is_task_overdue(task),
    )


@bp.get("/dosyalar")
def files_page():
    files = get_file_store().list_files()
    reports = [f for f in files if f["key"].startswith("reports/")]
    attachments = [f for f in files if f["key"].startswith("attachments/")]
    return render_template(
        "files.html",
        files=files,
        reports=reports,
        attachments=attachments,
        max_upload_kb=MAX_UPLOAD_BYTES // 1024,
    )


@bp.get("/mimari")
@bp.get("/hakkinda")
def architecture():
    tasks = get_task_store().list_tasks()
    files = get_file_store().list_files()
    return render_template(
        "architecture.html",
        stats=_compute_stats(tasks, files),
    )


# ---------------------------------------------------------------------------
# JSON REST API (Görevler, Yorumlar, Dosyalar, Raporlar, İstatistikler)
# ---------------------------------------------------------------------------


@bp.get("/api/tasks")
def api_list_tasks():
    tasks = get_task_store().list_tasks()
    overdue_only = request.args.get("overdue", "").strip().lower() in ("1", "true", "yes")
    filtered = _filter_tasks(
        tasks,
        project=request.args.get("project", "").strip(),
        status=request.args.get("status", "").strip(),
        priority=request.args.get("priority", "").strip(),
        assignee=request.args.get("assignee", "").strip(),
        query=request.args.get("q", "").strip(),
        overdue_only=overdue_only,
    )
    return jsonify(filtered)


@bp.post("/api/tasks")
def api_create_task():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", "")).strip()
    if len(title) < 3 or len(title) > 140:
        return jsonify(error="Başlık 3 ile 140 karakter arasında olmalıdır."), 400

    status = str(payload.get("status", "todo")).strip() or "todo"
    if status not in VALID_STATUSES:
        return jsonify(error="Geçersiz görev durumu."), 400

    priority = str(payload.get("priority", "medium")).strip() or "medium"
    if priority not in VALID_PRIORITIES:
        return jsonify(error="Geçersiz öncelik seviyesi."), 400

    project = str(payload.get("project", PROJECTS[0])).strip() or PROJECTS[0]
    assignee = str(payload.get("assignee", TEAM_MEMBERS[0])).strip() or TEAM_MEMBERS[0]
    description = str(payload.get("description", "")).strip()[:2000]
    due_date = str(payload.get("due_date", "")).strip()[:20]
    tags = _clean_tags(payload.get("tags", []))

    now = utc_now_iso()
    task_id = new_task_id()
    task = {
        "pk": f"TASK#{task_id}",
        "id": task_id,
        "title": title,
        "description": description,
        "project": project[:60],
        "status": status,
        "priority": priority,
        "assignee": assignee[:40],
        "due_date": due_date,
        "tags": tags,
        "comments": [],
        "created_at": now,
        "updated_at": now,
    }
    saved = get_task_store().put_task(task)
    return jsonify(saved), 201


@bp.get("/api/tasks/<task_id>")
def api_get_task(task_id: str):
    task = get_task_store().get_task(task_id)
    if task is None:
        return jsonify(error="Görev bulunamadı."), 404
    return jsonify(task)


@bp.patch("/api/tasks/<task_id>")
def api_update_task(task_id: str):
    store = get_task_store()
    task = store.get_task(task_id)
    if task is None:
        return jsonify(error="Görev bulunamadı."), 404

    payload = request.get_json(silent=True) or {}
    if "title" in payload:
        title = str(payload["title"]).strip()
        if len(title) < 3 or len(title) > 140:
            return jsonify(error="Başlık 3 ile 140 karakter arasında olmalıdır."), 400
        task["title"] = title
    if "description" in payload:
        task["description"] = str(payload["description"]).strip()[:2000]
    if "status" in payload:
        st = str(payload["status"]).strip()
        if st not in VALID_STATUSES:
            return jsonify(error="Geçersiz görev durumu."), 400
        task["status"] = st
    if "priority" in payload:
        pr = str(payload["priority"]).strip()
        if pr not in VALID_PRIORITIES:
            return jsonify(error="Geçersiz öncelik seviyesi."), 400
        task["priority"] = pr
    if "project" in payload:
        proj = str(payload["project"]).strip()
        if proj:
            task["project"] = proj[:60]
    if "assignee" in payload:
        assignee = str(payload["assignee"]).strip()
        if assignee:
            task["assignee"] = assignee[:40]
    if "due_date" in payload:
        task["due_date"] = str(payload["due_date"]).strip()[:20]
    if "tags" in payload:
        task["tags"] = _clean_tags(payload["tags"])

    task["updated_at"] = utc_now_iso()
    saved = store.put_task(task)
    return jsonify(saved)


@bp.delete("/api/tasks/<task_id>")
def api_delete_task(task_id: str):
    deleted = get_task_store().delete_task(task_id)
    if not deleted:
        return jsonify(error="Görev bulunamadı."), 404
    return jsonify(deleted=True, id=task_id)


@bp.post("/api/tasks/<task_id>/clone")
def api_clone_task(task_id: str):
    store = get_task_store()
    original = store.get_task(task_id)
    if original is None:
        return jsonify(error="Kopyalanacak görev bulunamadı."), 404
    now = utc_now_iso()
    clone_id = new_task_id()
    cloned = {
        "pk": f"TASK#{clone_id}",
        "id": clone_id,
        "title": f"[Kopya] {original.get('title', '')}"[:140],
        "description": original.get("description", ""),
        "project": original.get("project", PROJECTS[0]),
        "status": "todo",
        "priority": original.get("priority", "medium"),
        "assignee": original.get("assignee", TEAM_MEMBERS[0]),
        "due_date": original.get("due_date", ""),
        "tags": list(original.get("tags") or []),
        "comments": [],
        "created_at": now,
        "updated_at": now,
    }
    saved = store.put_task(cloned)
    return jsonify(saved), 201


@bp.post("/api/tasks/<task_id>/comments")
def api_add_comment(task_id: str):
    store = get_task_store()
    task = store.get_task(task_id)
    if task is None:
        return jsonify(error="Görev bulunamadı."), 404

    payload = request.get_json(silent=True) or {}
    text = str(payload.get("text", "")).strip()
    if len(text) < 2 or len(text) > 1000:
        return jsonify(error="Yorum 2 ile 1000 karakter arasında olmalıdır."), 400
    author = str(payload.get("author", "Ekip Üyesi")).strip()[:40] or "Ekip Üyesi"

    comment = {
        "id": f"c-{uuid.uuid4().hex[:8]}",
        "author": author,
        "text": text,
        "created_at": utc_now_iso(),
    }
    comments = list(task.get("comments") or [])
    comments.append(comment)
    task["comments"] = comments
    task["updated_at"] = utc_now_iso()
    store.put_task(task)
    return jsonify(comment), 201


@bp.get("/api/files")
def api_list_files():
    task_id = request.args.get("task_id", "").strip() or None
    return jsonify(get_file_store().list_files(task_id=task_id))


@bp.post("/api/files")
def api_upload_file():
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify(error="Yüklenecek dosya seçilmedi."), 400

    task_id = request.form.get("task_id", "").strip()
    data = upload.read(MAX_UPLOAD_BYTES + 1)
    if not data:
        return jsonify(error="Boş dosya yüklenemez."), 400
    if len(data) > MAX_UPLOAD_BYTES:
        return jsonify(error="Dosya boyutu 1 MB sınırını aşıyor."), 413

    try:
        key = build_attachment_key(upload.filename, task_id=task_id)
        meta = get_file_store().save_file(
            key,
            data,
            content_type=upload.mimetype or "application/octet-stream",
        )
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(meta), 201


@bp.get("/api/files/download/<path:key>")
def api_download_file(key: str):
    try:
        found = get_file_store().get_file(key)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    if found is None:
        return jsonify(error="Dosya bulunamadı."), 404
    data, content_type, filename = found
    return Response(
        data,
        status=200,
        mimetype=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@bp.delete("/api/files/<path:key>")
def api_delete_file(key: str):
    try:
        deleted = get_file_store().delete_file(key)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    if not deleted:
        return jsonify(error="Dosya bulunamadı."), 404
    return jsonify(deleted=True, key=key)


@bp.post("/api/reports/export")
def api_export_report():
    """Aktif sprint görevlerini CSV veya JSON olarak S3/bellek arşivine kaydeder."""
    payload = request.get_json(silent=True) or {}
    fmt = str(payload.get("format", "csv")).strip().lower()
    if fmt not in ("csv", "json"):
        return jsonify(error="Format yalnızca 'csv' veya 'json' olabilir."), 400

    tasks = get_task_store().list_tasks()
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    if fmt == "json":
        body = json.dumps(
            {
                "exported_at": utc_now_iso(),
                "total_tasks": len(tasks),
                "backend": backend_info(),
                "tasks": tasks,
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        key = f"reports/sprint-raporu-{stamp}.json"
        ctype = "application/json; charset=utf-8"
    else:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            ["ID", "Baslik", "Proje", "Durum", "Oncelik", "Sorumlu", "Teslim", "Guncelleme"]
        )
        for t in tasks:
            writer.writerow(
                [
                    t.get("id", ""),
                    t.get("title", ""),
                    t.get("project", ""),
                    STATUS_LABELS.get(t.get("status", ""), t.get("status", "")),
                    PRIORITY_LABELS.get(t.get("priority", ""), t.get("priority", "")),
                    t.get("assignee", ""),
                    t.get("due_date", ""),
                    t.get("updated_at", ""),
                ]
            )
        body = buf.getvalue().encode("utf-8-sig")
        key = f"reports/sprint-raporu-{stamp}.csv"
        ctype = "text/csv; charset=utf-8"

    meta = get_file_store().save_file(key, body, content_type=ctype)
    return jsonify(meta), 201


@bp.get("/api/stats")
def api_stats():
    tasks = get_task_store().list_tasks()
    files = get_file_store().list_files()
    return jsonify(_compute_stats(tasks, files))
