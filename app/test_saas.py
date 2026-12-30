import datetime as dt
import io

import pytest

import main
import saas
import storage


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.delenv("DYNAMODB_TABLE", raising=False)
    monkeypatch.delenv("S3_BUCKET", raising=False)
    storage.reset_memory_stores()
    return main.app.test_client()


@pytest.mark.parametrize("path", ["/", "/gorev/SF-101", "/dosyalar", "/mimari", "/hakkinda"])
def test_pages_render_200(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "SprintFlow" in r.get_data(as_text=True)


def test_task_detail_404_for_missing_id(client):
    assert client.get("/gorev/SF-YOK").status_code == 404


def test_board_filters(client):
    r = client.get("/?project=FinOps+%26+Altyapı&priority=high&assignee=Emir+S.&q=ALB")
    assert r.status_code == 200
    assert "SF-101" in r.get_data(as_text=True)


def test_api_task_full_crud_and_comments(client):
    # Listeleme ve filtreler
    all_tasks = client.get("/api/tasks").get_json()
    assert len(all_tasks) >= 6
    assert client.get("/api/tasks?status=done").get_json()[0]["status"] == "done"
    assert client.get("/api/tasks?q=dynamodb").get_json()

    # Oluşturma (geçersiz + geçerli)
    assert client.post("/api/tasks", json={"title": "ab"}).status_code == 400
    assert (
        client.post("/api/tasks", json={"title": "Geçerli başlık", "status": "bad"}).status_code
        == 400
    )
    assert (
        client.post(
            "/api/tasks", json={"title": "Geçerli başlık", "priority": "bad"}
        ).status_code
        == 400
    )

    created = client.post(
        "/api/tasks",
        json={
            "title": "Canlı startup yük testi hazırla",
            "description": "ALB üzerinden 10 dakika trafik simülasyonu",
            "project": "FinOps & Altyapı",
            "status": "todo",
            "priority": "urgent",
            "assignee": "Emir S.",
            "tags": "aws, yük-testi",
        },
    )
    assert created.status_code == 201
    tid = created.get_json()["id"]
    assert created.get_json()["tags"] == ["aws", "yük-testi"]

    # Tekil okuma
    assert client.get(f"/api/tasks/{tid}").status_code == 200
    assert client.get("/api/tasks/SF-YOK").status_code == 404

    # Güncelleme (geçersiz + geçerli)
    assert client.patch("/api/tasks/SF-YOK", json={"status": "done"}).status_code == 404
    assert client.patch(f"/api/tasks/{tid}", json={"title": "x"}).status_code == 400
    assert client.patch(f"/api/tasks/{tid}", json={"status": "wrong"}).status_code == 400
    assert client.patch(f"/api/tasks/{tid}", json={"priority": "wrong"}).status_code == 400

    updated = client.patch(
        f"/api/tasks/{tid}",
        json={
            "title": "Güncel başlık",
            "description": "Yeni açıklama",
            "status": "in_progress",
            "priority": "high",
            "project": "Platform Çekirdeği",
            "assignee": "Deniz K.",
            "due_date": "2026-12-30",
            "tags": ["ecs", "alb"],
        },
    )
    assert updated.status_code == 200
    body = updated.get_json()
    assert body["status"] == "in_progress"
    assert body["priority"] == "high"
    assert body["tags"] == ["ecs", "alb"]

    # Yorum ekleme
    assert client.post("/api/tasks/SF-YOK/comments", json={"text": "selam"}).status_code == 404
    assert client.post(f"/api/tasks/{tid}/comments", json={"text": "a"}).status_code == 400
    c_resp = client.post(
        f"/api/tasks/{tid}/comments",
        json={"author": "Emir S.", "text": "ALB üzerinde doğrulandı."},
    )
    assert c_resp.status_code == 201
    assert len(client.get(f"/api/tasks/{tid}").get_json()["comments"]) == 1

    # Kopyalama (v2.3)
    assert client.post("/api/tasks/SF-YOK/clone").status_code == 404
    cl = client.post(f"/api/tasks/{tid}/clone")
    assert cl.status_code == 201
    assert cl.get_json()["title"].startswith("[Kopya]")
    assert cl.get_json()["status"] == "todo"

    # Silme
    assert client.delete(f"/api/tasks/{tid}").status_code == 200
    assert client.delete(f"/api/tasks/{tid}").status_code == 404


def test_api_files_upload_download_delete_and_security(client):
    # Geçersiz yüklemeler
    assert client.post("/api/files", data={}).status_code == 400
    assert (
        client.post(
            "/api/files",
            data={"file": (io.BytesIO(b""), "bos.txt")},
            content_type="multipart/form-data",
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/files",
            data={"file": (io.BytesIO(b"x" * (storage.MAX_UPLOAD_BYTES + 1)), "dev.txt")},
            content_type="multipart/form-data",
        ).status_code
        == 413
    )
    assert (
        client.post(
            "/api/files",
            data={"file": (io.BytesIO(b"abc"), "script.exe")},
            content_type="multipart/form-data",
        ).status_code
        == 400
    )

    # Geçerli yükleme
    up = client.post(
        "/api/files",
        data={"file": (io.BytesIO(b"sprint notu"), "notlar.md"), "task_id": "SF-101"},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    key = up.get_json()["key"]
    assert key.startswith("attachments/SF-101/")

    # Listeleme & indirme
    listed = client.get("/api/files?task_id=SF-101").get_json()
    assert any(f["key"] == key for f in listed)

    dl = client.get(f"/api/files/download/{key}")
    assert dl.status_code == 200
    assert dl.data == b"sprint notu"
    assert "attachment" in dl.headers["Content-Disposition"]

    assert client.get("/api/files/download/attachments/SF-101/yok.txt").status_code == 404
    assert client.get("/api/files/download/forbidden/secret.txt").status_code == 400

    # Silme
    assert client.delete("/api/files/forbidden/secret.txt").status_code == 400
    assert client.delete(f"/api/files/{key}").status_code == 200
    assert client.delete(f"/api/files/{key}").status_code == 404


def test_api_report_export_and_stats(client):
    assert client.post("/api/reports/export", json={"format": "xml"}).status_code == 400

    r_csv = client.post("/api/reports/export", json={"format": "csv"})
    assert r_csv.status_code == 201
    assert r_csv.get_json()["key"].startswith("reports/sprint-raporu-")

    r_json = client.post("/api/reports/export", json={"format": "json"})
    assert r_json.status_code == 201

    stats = client.get("/api/stats").get_json()
    assert stats["total_tasks"] >= 6
    assert stats["total_files"] >= 3
    assert stats["backend"]["tasks_backend"] == "memory"
    assert len(stats["project_progress"]) >= 3
    assert len(stats["team_workload"]) >= 3
    assert "overdue_tasks" in stats


def test_overdue_detection_and_filters(client):
    ref = dt.date(2026, 12, 30)
    assert saas.is_task_overdue({"status": "todo", "due_date": "2026-12-20"}, today=ref) is True
    assert saas.is_task_overdue({"status": "done", "due_date": "2026-12-20"}, today=ref) is False
    assert saas.is_task_overdue({"status": "todo", "due_date": "2027-01-10"}, today=ref) is False
    assert saas.is_task_overdue({"status": "todo", "due_date": ""}, today=ref) is False
    assert saas.is_task_overdue({"status": "todo", "due_date": "gecersiz"}, today=ref) is False

    # Açık ve geçmiş tarihli yeni görev + gelecek tarihli görev oluştur
    past_resp = client.post(
        "/api/tasks",
        json={
            "title": "Geciken görev doğrulama",
            "status": "in_progress",
            "priority": "high",
            "due_date": "2020-01-01",
        },
    )
    assert past_resp.status_code == 201
    past_id = past_resp.get_json()["id"]

    future_resp = client.post(
        "/api/tasks",
        json={
            "title": "Gelecek dönem görevi",
            "status": "todo",
            "priority": "low",
            "due_date": "2099-01-01",
        },
    )
    assert future_resp.status_code == 201
    future_id = future_resp.get_json()["id"]

    overdue_list = client.get("/api/tasks?overdue=1").get_json()
    overdue_ids = {t["id"] for t in overdue_list}
    assert past_id in overdue_ids
    assert future_id not in overdue_ids

    stats = client.get("/api/stats").get_json()
    assert stats["overdue_tasks"] == len(overdue_list)

    board_html = client.get("/?overdue=1").get_data(as_text=True)
    assert "Sprint Panosu · Canlı v2.5" in board_html
    assert past_id in board_html
    assert future_id not in board_html
    assert "Gecikti" in board_html

    detail_html = client.get(f"/gorev/{past_id}").get_data(as_text=True)
    assert "Gecikti" in detail_html
