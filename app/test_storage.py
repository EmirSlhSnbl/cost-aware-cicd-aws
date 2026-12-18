import datetime as dt
import io
import sys
import types

import pytest

import storage


class FakeDynamoTable:
    """boto3 DynamoDB Table nesnesini taklit eden hafif bellek içi test çifti."""

    def __init__(self, initial_items=None, paginate=False):
        self.items = {i["pk"]: dict(i) for i in (initial_items or [])}
        self.paginate = paginate

    def scan(self, **kwargs):
        all_items = list(self.items.values())
        if kwargs.get("Limit") == 1:
            return {"Items": all_items[:1]}
        if self.paginate and "ExclusiveStartKey" not in kwargs and len(all_items) > 1:
            return {"Items": all_items[:1], "LastEvaluatedKey": {"pk": all_items[0]["pk"]}}
        if self.paginate and "ExclusiveStartKey" in kwargs:
            return {"Items": all_items[1:]}
        return {"Items": all_items}

    def put_item(self, Item):
        self.items[Item["pk"]] = dict(Item)

    def get_item(self, Key):
        item = self.items.get(Key["pk"])
        return {"Item": dict(item)} if item else {}

    def delete_item(self, Key):
        self.items.pop(Key["pk"], None)


class FakeS3Error(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3Client:
    """boto3 S3 istemcisini taklit eden hafif bellek içi test çifti."""

    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType="application/octet-stream"):
        self.objects[(Bucket, Key)] = {
            "Body": bytes(Body),
            "ContentType": ContentType,
            "LastModified": dt.datetime(2026, 12, 18, 10, 0, tzinfo=dt.timezone.utc),
        }

    def list_objects_v2(self, Bucket, Prefix=""):
        contents = []
        for (b, k), v in self.objects.items():
            if b == Bucket and k.startswith(Prefix):
                contents.append(
                    {
                        "Key": k,
                        "Size": len(v["Body"]),
                        "LastModified": v["LastModified"],
                    }
                )
        return {"Contents": contents}

    def get_object(self, Bucket, Key):
        obj = self.objects.get((Bucket, Key))
        if obj is None:
            raise FakeS3Error("NoSuchKey")
        return {"Body": io.BytesIO(obj["Body"]), "ContentType": obj["ContentType"]}

    def delete_object(self, Bucket, Key):
        self.objects.pop((Bucket, Key), None)


def test_sanitize_filename_accepts_safe_and_rejects_bad():
    assert storage.sanitize_filename("rapor 2026 (v1).pdf") == "rapor_2026_v1_.pdf"
    with pytest.raises(ValueError):
        storage.sanitize_filename("noext")
    with pytest.raises(ValueError):
        storage.sanitize_filename("virus.exe")


@pytest.mark.parametrize(
    "bad_key",
    ["", "../secret.txt", "/etc/passwd", "attachments\\a.txt", "other/a.txt"],
)
def test_validate_file_key_rejects_traversal_and_wrong_prefix(bad_key):
    with pytest.raises(ValueError):
        storage.validate_file_key(bad_key)


def test_build_attachment_key_for_task_and_general():
    k1 = storage.build_attachment_key("not.md", task_id="SF-101")
    assert k1.startswith("attachments/SF-101/") and k1.endswith("_not.md")
    k2 = storage.build_attachment_key("genel.txt")
    assert k2.startswith("attachments/general/")
    with pytest.raises(ValueError):
        storage.build_attachment_key("not.md", task_id="../evil")


def test_dynamo_task_store_seeds_lists_updates_and_deletes():
    fake = FakeDynamoTable(paginate=True)
    store = storage.DynamoTaskStore("demo-table", "eu-central-1", client=fake)

    tasks = store.list_tasks()
    assert len(tasks) >= 6
    assert store.get_task("SF-101")["id"] == "SF-101"
    assert store.get_task("NOPE") is None

    created = store.put_task(
        {"id": "SF-999", "title": "Yeni", "created_at": "2026-12-18T12:00:00Z"}
    )
    assert created["pk"] == "TASK#SF-999"
    assert store.get_task("SF-999")["title"] == "Yeni"

    assert store.delete_task("SF-999") is True
    assert store.delete_task("SF-999") is False


def test_s3_file_store_crud_and_errors():
    fake = FakeS3Client()
    store = storage.S3FileStore("demo-bucket", "eu-central-1", client=fake)

    meta = store.save_file("attachments/SF-101/doc.txt", b"merhaba", "text/plain")
    assert meta["size"] == 7
    assert meta["task_id"] == "SF-101"

    assert len(store.list_files()) == 1
    assert len(store.list_files(task_id="SF-101")) == 1
    assert len(store.list_files(task_id="SF-999")) == 0

    data, ctype, name = store.get_file("attachments/SF-101/doc.txt")
    assert data == b"merhaba" and ctype == "text/plain" and name == "doc.txt"
    assert store.get_file("attachments/SF-101/yok.txt") is None

    assert store.delete_file("attachments/SF-101/doc.txt") is True
    assert store.list_files() == []

    with pytest.raises(ValueError):
        store.save_file("attachments/SF-101/big.txt", b"x" * (storage.MAX_UPLOAD_BYTES + 1))

    # Beklenmeyen S3 hatası yutulmaz
    def broken_get(**kwargs):
        raise FakeS3Error("AccessDenied")

    fake.get_object = broken_get
    with pytest.raises(FakeS3Error):
        store.get_file("attachments/SF-101/doc.txt")


def test_memory_file_store_size_limit():
    mem = storage.MemoryFileStore()
    with pytest.raises(ValueError):
        mem.save_file("reports/big.csv", b"x" * (storage.MAX_UPLOAD_BYTES + 1))


def test_env_selection_switches_between_memory_and_aws(monkeypatch):
    storage.reset_memory_stores()
    monkeypatch.delenv("DYNAMODB_TABLE", raising=False)
    monkeypatch.delenv("S3_BUCKET", raising=False)
    assert storage.get_task_store().backend_name == "memory"
    assert storage.get_file_store().backend_name == "memory"
    assert storage.backend_info()["aws_connected"] is False

    # boto3'ü gerçek ağ çağrısı yapmadan sahte modülle doğrula
    fake_table = FakeDynamoTable()
    fake_s3 = FakeS3Client()
    fake_boto3 = types.ModuleType("boto3")
    fake_boto3.resource = lambda svc, region_name=None: types.SimpleNamespace(
        Table=lambda name: fake_table
    )
    fake_boto3.client = lambda svc, region_name=None: fake_s3
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)

    monkeypatch.setenv("DYNAMODB_TABLE", "finops-dev-orders")
    monkeypatch.setenv("S3_BUCKET", "finops-dev-assets")
    monkeypatch.setenv("AWS_REGION", "eu-central-1")

    t1 = storage.get_task_store()
    t2 = storage.get_task_store()
    assert t1 is t2 and t1.backend_name == "dynamodb"

    f1 = storage.get_file_store()
    f2 = storage.get_file_store()
    assert f1 is f2 and f1.backend_name == "s3"

    info = storage.backend_info()
    assert info["aws_connected"] is True
    assert info["dynamodb_table"] == "finops-dev-orders"
    assert info["s3_bucket"] == "finops-dev-assets"

    storage.reset_memory_stores()
