"""SprintFlow kalıcı veri ve dosya katmanı (AWS DynamoDB + S3 / Yerel Bellek).

Ortam değişkenleri:
- DYNAMODB_TABLE tanımlıysa görevler gerçek AWS DynamoDB tablosunda saklanır.
- S3_BUCKET tanımlıysa ek dosyalar ve sprint raporları gerçek AWS S3 kovasında saklanır.
- Tanımlı değilse (yerel geliştirme ve CI testleri) AWS çağrısı yapılmaz; iş parçacığı
  güvenli bellek içi (in-memory) depolar kullanılır.
"""

from __future__ import annotations

import copy
import datetime as dt
import os
import re
import threading
import uuid
from typing import Any

MAX_UPLOAD_BYTES = 1_048_576  # 1 MiB (maliyet ve güvenlik sınırı)
ALLOWED_EXTENSIONS = {
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".log",
    ".yaml",
    ".yml",
}
VALID_PREFIXES = ("attachments/", "reports/")

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,40}$")


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sanitize_filename(filename: str) -> str:
    """Dosya adını güvenli karaktere indirger; uzantıyı doğrular."""
    base = os.path.basename((filename or "").strip())
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    if not cleaned or "." not in cleaned:
        raise ValueError("Geçerli bir dosya adı ve uzantısı gerekli.")
    ext = "." + cleaned.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise ValueError(f"Desteklenmeyen dosya uzantısı ({ext}). İzin verilenler: {allowed}")
    return cleaned[:80]


def validate_file_key(key: str) -> str:
    """S3 anahtarının yol geçişi (path traversal) içermediğini doğrular."""
    if not key or ".." in key or key.startswith("/") or "\\" in key:
        raise ValueError("Geçersiz dosya anahtarı.")
    if not key.startswith(VALID_PREFIXES):
        raise ValueError("Dosya anahtarı yalnızca attachments/ veya reports/ altında olabilir.")
    return key


def seed_tasks() -> list[dict[str, Any]]:
    """İlk açılışta panoyu canlı göstermek için gerçekçi startup sprint görevleri."""
    now = utc_now_iso()
    return [
        {
            "pk": "TASK#SF-101",
            "id": "SF-101",
            "title": "ALB üzerinden HTTPS ve ACM sertifika geçiş planı",
            "description": "Özel alan adı bağlandığında HTTP->HTTPS yönlendirmesi ve TLS 1.3 politikasını devreye alma hazırlığı.",
            "project": "FinOps & Altyapı",
            "status": "in_progress",
            "priority": "high",
            "assignee": "Emir S.",
            "due_date": "2026-12-22",
            "tags": ["aws", "alb", "güvenlik"],
            "comments": [
                {
                    "id": "c-101",
                    "author": "Emir S.",
                    "text": "ALB sağlık kontrolü /health uç noktasında 15 sn aralıkla aktif.",
                    "created_at": now,
                }
            ],
            "created_at": now,
            "updated_at": now,
        },
        {
            "pk": "TASK#SF-102",
            "id": "SF-102",
            "title": "DynamoDB görev kalıcılığı ve S3 dosya ekleri entegrasyonu",
            "description": "ECS Fargate görev rolüne en az yetkili IAM politikası ile DynamoDB CRUD ve S3 belge yükleme akışı.",
            "project": "Platform Çekirdeği",
            "status": "done",
            "priority": "urgent",
            "assignee": "Emir S.",
            "due_date": "2026-12-19",
            "tags": ["dynamodb", "s3", "iam"],
            "comments": [
                {
                    "id": "c-102",
                    "author": "Deniz K.",
                    "text": "Checkov ve OPA kapıları wildcard olmadan geçti.",
                    "created_at": now,
                }
            ],
            "created_at": now,
            "updated_at": now,
        },
        {
            "pk": "TASK#SF-103",
            "id": "SF-103",
            "title": "7 günlük gerçek Cost Explorer verisiyle P90 model kalibrasyonu",
            "description": "Canlı startup ortamından 1 hafta boyunca günlük maliyet toplayıp ml/validate.py doğrulama raporu üretme.",
            "project": "FinOps & Altyapı",
            "status": "todo",
            "priority": "high",
            "assignee": "Mert A.",
            "due_date": "2026-12-25",
            "tags": ["finops", "ml", "cost-explorer"],
            "comments": [],
            "created_at": now,
            "updated_at": now,
        },
        {
            "pk": "TASK#SF-104",
            "id": "SF-104",
            "title": "Müşteri paneli sprint raporu CSV/JSON dışa aktarım",
            "description": "Aktif sprint görev durumlarını tek tıkla S3 rapor arşivine kaydetme ve indirme özelliği.",
            "project": "Müşteri Paneli",
            "status": "review",
            "priority": "medium",
            "assignee": "Zeynep Y.",
            "due_date": "2026-12-21",
            "tags": ["rapor", "s3", "ui"],
            "comments": [],
            "created_at": now,
            "updated_at": now,
        },
        {
            "pk": "TASK#SF-105",
            "id": "SF-105",
            "title": "Mobil API hız sınırı ve yapısal JSON log doğrulaması",
            "description": "CloudWatch Logs üzerinde yavaş istekleri (duration_ms > 200) izlemek için sorgu şablonları oluşturma.",
            "project": "Mobil & API",
            "status": "in_progress",
            "priority": "medium",
            "assignee": "Selin T.",
            "due_date": "2026-12-23",
            "tags": ["api", "cloudwatch", "performans"],
            "comments": [],
            "created_at": now,
            "updated_at": now,
        },
        {
            "pk": "TASK#SF-106",
            "id": "SF-106",
            "title": "Hafta sonu otomatik maliyet anomalisi Telegram testi",
            "description": "Günlük 09:00 UTC Cost Explorer iş akışının Telegram özetini ve canlı envanter sayısını doğrulama.",
            "project": "FinOps & Altyapı",
            "status": "todo",
            "priority": "low",
            "assignee": "Deniz K.",
            "due_date": "2026-12-24",
            "tags": ["telegram", "anomali"],
            "comments": [],
            "created_at": now,
            "updated_at": now,
        },
    ]


class MemoryTaskStore:
    """Yerel geliştirme ve CI testleri için bellek içi görev deposu."""

    backend_name = "memory"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, dict[str, Any]] = {}
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._items = {t["id"]: copy.deepcopy(t) for t in seed_tasks()}

    def list_tasks(self) -> list[dict[str, Any]]:
        with self._lock:
            items = [copy.deepcopy(v) for v in self._items.values()]
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            item = self._items.get(task_id)
            return copy.deepcopy(item) if item else None

    def put_task(self, task: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._items[task["id"]] = copy.deepcopy(task)
        return copy.deepcopy(task)

    def delete_task(self, task_id: str) -> bool:
        with self._lock:
            return self._items.pop(task_id, None) is not None


class DynamoTaskStore:
    """AWS DynamoDB destekli görev deposu (tek tablo, pk = TASK#<id>)."""

    backend_name = "dynamodb"

    def __init__(self, table_name: str, region: str, client: Any = None) -> None:
        self.table_name = table_name
        self.region = region
        if client is not None:
            self._table = client
        else:
            import boto3

            self._table = boto3.resource("dynamodb", region_name=region).Table(table_name)
        self._seeded = False
        self._seed_lock = threading.Lock()

    def _ensure_seeded(self) -> None:
        if self._seeded:
            return
        with self._seed_lock:
            if self._seeded:
                return
            resp = self._table.scan(Limit=1)
            if not resp.get("Items"):
                for item in seed_tasks():
                    self._table.put_item(Item=item)
            self._seeded = True

    def list_tasks(self) -> list[dict[str, Any]]:
        self._ensure_seeded()
        items: list[dict[str, Any]] = []
        params: dict[str, Any] = {}
        while True:
            resp = self._table.scan(**params)
            for raw in resp.get("Items", []):
                if str(raw.get("pk", "")).startswith("TASK#"):
                    items.append(dict(raw))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            params["ExclusiveStartKey"] = last_key
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        self._ensure_seeded()
        resp = self._table.get_item(Key={"pk": f"TASK#{task_id}"})
        item = resp.get("Item")
        return dict(item) if item else None

    def put_task(self, task: dict[str, Any]) -> dict[str, Any]:
        item = copy.deepcopy(task)
        item["pk"] = f"TASK#{item['id']}"
        self._table.put_item(Item=item)
        self._seeded = True
        return item

    def delete_task(self, task_id: str) -> bool:
        existing = self.get_task(task_id)
        if existing is None:
            return False
        self._table.delete_item(Key={"pk": f"TASK#{task_id}"})
        return True


class MemoryFileStore:
    """Yerel geliştirme ve CI testleri için bellek içi dosya deposu."""

    backend_name = "memory"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._files: dict[str, dict[str, Any]] = {}
        self.reset()

    def reset(self) -> None:
        now = utc_now_iso()
        welcome = (
            "# SprintFlow Canlı Startup Notu\n"
            "Bu dosya örnek başlangıç ekidir. AWS üzerinde S3_BUCKET aktifken\n"
            "tüm yüklenen belgeler ve sprint raporları gerçek AWS S3 kovasında saklanır.\n"
        ).encode("utf-8")
        with self._lock:
            self._files = {
                "attachments/SF-101/mimari-notu.md": {
                    "key": "attachments/SF-101/mimari-notu.md",
                    "name": "mimari-notu.md",
                    "task_id": "SF-101",
                    "size": len(welcome),
                    "content_type": "text/markdown; charset=utf-8",
                    "last_modified": now,
                    "data": welcome,
                }
            }

    def list_files(self, task_id: str | None = None) -> list[dict[str, Any]]:
        prefix = f"attachments/{task_id}/" if task_id else ""
        with self._lock:
            result = []
            for key, meta in self._files.items():
                if prefix and not key.startswith(prefix):
                    continue
                result.append(
                    {
                        "key": meta["key"],
                        "name": meta["name"],
                        "task_id": meta["task_id"],
                        "size": meta["size"],
                        "content_type": meta["content_type"],
                        "last_modified": meta["last_modified"],
                    }
                )
        result.sort(key=lambda x: x["last_modified"], reverse=True)
        return result

    def save_file(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> dict[str, Any]:
        validate_file_key(key)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError("Dosya boyutu 1 MB sınırını aşıyor.")
        parts = key.split("/")
        task_id = parts[1] if parts[0] == "attachments" and len(parts) >= 3 else ""
        meta = {
            "key": key,
            "name": parts[-1],
            "task_id": task_id,
            "size": len(data),
            "content_type": content_type,
            "last_modified": utc_now_iso(),
            "data": bytes(data),
        }
        with self._lock:
            self._files[key] = meta
        return {k: v for k, v in meta.items() if k != "data"}

    def get_file(self, key: str) -> tuple[bytes, str, str] | None:
        validate_file_key(key)
        with self._lock:
            meta = self._files.get(key)
            if not meta:
                return None
            return meta["data"], meta["content_type"], meta["name"]

    def delete_file(self, key: str) -> bool:
        validate_file_key(key)
        with self._lock:
            return self._files.pop(key, None) is not None


class S3FileStore:
    """AWS S3 destekli dosya ve sprint raporu deposu."""

    backend_name = "s3"

    def __init__(self, bucket: str, region: str, client: Any = None) -> None:
        self.bucket = bucket
        self.region = region
        if client is not None:
            self._s3 = client
        else:
            import boto3

            self._s3 = boto3.client("s3", region_name=region)

    def list_files(self, task_id: str | None = None) -> list[dict[str, Any]]:
        prefixes = [f"attachments/{task_id}/"] if task_id else list(VALID_PREFIXES)
        items: list[dict[str, Any]] = []
        for prefix in prefixes:
            resp = self._s3.list_objects_v2(Bucket=self.bucket, Prefix=prefix)
            for obj in resp.get("Contents", []):
                key = obj["Key"]
                parts = key.split("/")
                tid = parts[1] if parts[0] == "attachments" and len(parts) >= 3 else ""
                lm = obj.get("LastModified")
                lm_str = (
                    lm.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if hasattr(lm, "astimezone")
                    else str(lm or "")
                )
                items.append(
                    {
                        "key": key,
                        "name": parts[-1],
                        "task_id": tid,
                        "size": int(obj.get("Size", 0)),
                        "content_type": "application/octet-stream",
                        "last_modified": lm_str,
                    }
                )
        items.sort(key=lambda x: x["last_modified"], reverse=True)
        return items

    def save_file(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> dict[str, Any]:
        validate_file_key(key)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError("Dosya boyutu 1 MB sınırını aşıyor.")
        self._s3.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        parts = key.split("/")
        task_id = parts[1] if parts[0] == "attachments" and len(parts) >= 3 else ""
        return {
            "key": key,
            "name": parts[-1],
            "task_id": task_id,
            "size": len(data),
            "content_type": content_type,
            "last_modified": utc_now_iso(),
        }

    def get_file(self, key: str) -> tuple[bytes, str, str] | None:
        validate_file_key(key)
        try:
            resp = self._s3.get_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404"):
                return None
            raise
        body = resp["Body"].read()
        ctype = resp.get("ContentType", "application/octet-stream")
        return body, ctype, key.rsplit("/", 1)[-1]

    def delete_file(self, key: str) -> bool:
        validate_file_key(key)
        self._s3.delete_object(Bucket=self.bucket, Key=key)
        return True


def build_attachment_key(filename: str, task_id: str = "") -> str:
    safe_name = sanitize_filename(filename)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    if task_id:
        if not _TASK_ID_RE.match(task_id):
            raise ValueError("Geçersiz görev kimliği.")
        return f"attachments/{task_id}/{stamp}_{safe_name}"
    return f"attachments/general/{stamp}_{safe_name}"


def new_task_id() -> str:
    return f"SF-{uuid.uuid4().hex[:6].upper()}"


# Süreç içi tekil (singleton) depo önbelleği: ortam değişkeni değişirse yeniden seçilir.
_MEM_TASKS = MemoryTaskStore()
_MEM_FILES = MemoryFileStore()
_CACHED_DYNAMO: tuple[str, str, DynamoTaskStore] | None = None
_CACHED_S3: tuple[str, str, S3FileStore] | None = None


def get_task_store() -> MemoryTaskStore | DynamoTaskStore:
    global _CACHED_DYNAMO
    table = os.getenv("DYNAMODB_TABLE", "").strip()
    if not table:
        return _MEM_TASKS
    region = os.getenv("AWS_REGION", "eu-central-1").strip() or "eu-central-1"
    if _CACHED_DYNAMO and _CACHED_DYNAMO[0] == table and _CACHED_DYNAMO[1] == region:
        return _CACHED_DYNAMO[2]
    store = DynamoTaskStore(table, region)
    _CACHED_DYNAMO = (table, region, store)
    return store


def get_file_store() -> MemoryFileStore | S3FileStore:
    global _CACHED_S3
    bucket = os.getenv("S3_BUCKET", "").strip()
    if not bucket:
        return _MEM_FILES
    region = os.getenv("AWS_REGION", "eu-central-1").strip() or "eu-central-1"
    if _CACHED_S3 and _CACHED_S3[0] == bucket and _CACHED_S3[1] == region:
        return _CACHED_S3[2]
    store = S3FileStore(bucket, region)
    _CACHED_S3 = (bucket, region, store)
    return store


def reset_memory_stores() -> None:
    """Testler arasında bellek depolarını ve önbelleği sıfırlar."""
    global _CACHED_DYNAMO, _CACHED_S3
    _CACHED_DYNAMO = None
    _CACHED_S3 = None
    _MEM_TASKS.reset()
    _MEM_FILES.reset()


def backend_info() -> dict[str, Any]:
    table = os.getenv("DYNAMODB_TABLE", "").strip()
    bucket = os.getenv("S3_BUCKET", "").strip()
    region = os.getenv("AWS_REGION", "eu-central-1").strip() or "eu-central-1"
    return {
        "tasks_backend": "dynamodb" if table else "memory",
        "files_backend": "s3" if bucket else "memory",
        "aws_connected": bool(table and bucket),
        "dynamodb_table": table or "yerel-bellek",
        "s3_bucket": bucket or "yerel-bellek",
        "region": region,
    }
