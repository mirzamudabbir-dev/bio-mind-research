"""Offline tests for Tier 1 Step 3: delete docs, remove members, and R2 report archiving."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi.testclient import TestClient

from apps.api.app.main import create_app
from apps.worker.app.job_runner import process_queue_message
from biomind.auth import AuthenticatedUser
from biomind.persistence.r2 import R2Storage


class _FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []

    def head_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            err = Exception("NotFound")
            err.response = {"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}  # type: ignore[attr-defined]
            raise err
        return {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, **kwargs: Any) -> dict[str, Any]:
        self.objects[Key] = Body
        return {}

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        return {"Body": self.objects[Key]}

    def delete_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        self.deleted.append(Key)
        if Key not in self.objects:
            err = Exception("NoSuchKey")
            err.response = {"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}}  # type: ignore[attr-defined]
            raise err
        del self.objects[Key]
        return {}

    def generate_presigned_url(self, client_method: str, *, Params: dict[str, Any], ExpiresIn: int) -> str:
        return f"https://r2.example.com/{Params['Key']}?expires={ExpiresIn}"


class _FakeVerifier:
    def verify_bearer_header(self, header: str | None) -> AuthenticatedUser:
        return AuthenticatedUser(user_id="user-1", email="owner@example.com", display_name="Owner")


class _FakeWorkspace:
    def __init__(self) -> None:
        self.removed: list[tuple[int, str, int]] = []
        self.deleted_docs: list[tuple[int, str]] = []

    def get_or_upsert_profile(self, *, user_id: str, email: str, display_name: str | None = None):
        return {"id": user_id, "email": email, "display_name": display_name}

    def can_view_research(self, *, research_id: str, user_id: str) -> bool:
        return True

    def remove_member(self, *, project_id: int, actor_user_id: str, member_id: int) -> dict[str, Any]:
        if member_id == 1:
            raise ValueError("The project owner cannot be removed from the project.")
        if member_id == 999:
            raise LookupError("Project member not found.")
        self.removed.append((project_id, actor_user_id, member_id))
        return {"deleted": True, "member_id": member_id, "email": "peer@example.com"}

    def delete_document(self, *, document_id: int, user_id: str) -> dict[str, Any]:
        if document_id == 1:
            raise PermissionError("Shared starter sample papers cannot be deleted.")
        self.deleted_docs.append((document_id, user_id))
        return {
            "deleted": True,
            "document_id": document_id,
            "source_key": "notes.pdf",
            "r2_object_key": "uploads/abc_notes.pdf",
        }


class _FakeJobStore:
    def __init__(self, r2_key: str | None = "reports/BIO-1/abc_BIO-1.json") -> None:
        self.r2_key = r2_key

    def get_research_report(self, research_id: str) -> dict[str, Any] | None:
        if research_id == "BIO-MISSING":
            return None
        return {"research_id": research_id, "report_r2_key": self.r2_key, "report": {}}


def test_r2_delete_object_is_idempotent() -> None:
    s3 = _FakeS3()
    storage = R2Storage(s3, "biomind-docs")
    stored = storage.upload_bytes(b"hello", filename="notes.txt", prefix="uploads")
    assert storage.exists(stored.object_key) is True
    storage.delete_object(stored.object_key)
    assert storage.exists(stored.object_key) is False
    # Deleting again succeeds cleanly.
    storage.delete_object(stored.object_key)


def test_api_remove_member_delete_document_and_download_url() -> None:
    s3 = _FakeS3()
    s3.objects["uploads/abc_notes.pdf"] = b"pdf-bytes"
    storage = R2Storage(s3, "biomind-docs")
    ws = _FakeWorkspace()
    app = create_app(
        job_store=_FakeJobStore(),
        workspace_store=ws,
        auth_verifier=_FakeVerifier(),
        r2_storage=storage,
    )
    client = TestClient(app)
    headers = {"Authorization": "Bearer ok"}

    # Cannot remove owner
    assert client.delete("/api/v1/projects/7/members/1", headers=headers).status_code == 422
    # Missing member
    assert client.delete("/api/v1/projects/7/members/999", headers=headers).status_code == 404
    # Normal remove
    ok_rm = client.delete("/api/v1/projects/7/members/42", headers=headers)
    assert ok_rm.status_code == 200
    assert ws.removed == [(7, "user-1", 42)]

    # Shared starter PDF blocked
    assert client.delete("/api/v1/literature/documents/1", headers=headers).status_code == 403
    # Personal doc deleted + R2 object cleaned up
    ok_del = client.delete("/api/v1/literature/documents/9", headers=headers)
    assert ok_del.status_code == 200
    assert "uploads/abc_notes.pdf" not in s3.objects

    # Presigned R2 report download URL
    dl = client.get("/api/v1/research/BIO-1/report/download-url", headers=headers)
    assert dl.status_code == 200
    assert "reports/BIO-1/abc_BIO-1.json" in dl.json()["download_url"]

    # Report without archived R2 copy returns 404 cleanly
    no_arch = TestClient(
        create_app(
            job_store=_FakeJobStore(r2_key=None),
            workspace_store=ws,
            auth_verifier=_FakeVerifier(),
            r2_storage=storage,
        )
    )
    assert no_arch.get("/api/v1/research/BIO-1/report/download-url", headers=headers).status_code == 404


def test_job_runner_archives_report_to_r2_and_survives_r2_failure() -> None:
    @dataclass
    class _Claimed:
        job_id: str = "JOB-1"
        research_session_id: int = 10
        research_id: str = "BIO-R2"
        job_type: str = "research"
        attempt_count: int = 1
        max_attempts: int = 3
        payload_ref: dict[str, Any] = None  # type: ignore[assignment]
        request_payload: dict[str, Any] = None  # type: ignore[assignment]
        user_id: str | None = "u1"
        project_id: int | None = None

        def __post_init__(self) -> None:
            self.payload_ref = {}
            self.request_payload = {"input_type": "sequence", "sequence": "ATGCATGC", "research_question": "q"}

    class _Store:
        def __init__(self) -> None:
            self.saved_key: str | None = None

        def claim_job(self, job_id: str, **kwargs: Any):
            return _Claimed(job_id=job_id)

        def complete_research_job(self, *, report_r2_key: str | None = None, **kwargs: Any) -> None:
            self.saved_key = report_r2_key

        def record_failure(self, **kwargs: Any) -> str:
            raise AssertionError(f"Unexpected failure: {kwargs}")

    class _Graph:
        def invoke(self, state: dict[str, Any], config: dict[str, Any]):
            return {"final_report": {"research_id": "BIO-R2", "verification_passed": True}, "verification_results": []}

    s3 = _FakeS3()
    store = _Store()
    res = process_queue_message(
        lease_id="lease-1",
        body={"job_id": "JOB-1"},
        job_store=store,
        graph_app=_Graph(),
        r2_storage=R2Storage(s3, "biomind-docs"),
    )
    assert res.outcome == "completed"
    assert store.saved_key is not None
    assert store.saved_key.startswith("reports/BIO-R2/")
    assert store.saved_key in s3.objects

    # R2 outage must NOT fail the research job.
    class _BrokenR2:
        def upload_bytes(self, *args: Any, **kwargs: Any):
            raise RuntimeError("R2 temporarily down")

    store2 = _Store()
    res2 = process_queue_message(
        lease_id="lease-2",
        body={"job_id": "JOB-1"},
        job_store=store2,
        graph_app=_Graph(),
        r2_storage=_BrokenR2(),
    )
    assert res2.outcome == "completed"
    assert store2.saved_key is None
