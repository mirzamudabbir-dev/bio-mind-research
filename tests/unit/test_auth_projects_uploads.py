"""Unit tests for user profiles, collaborative projects, and async RAG uploads."""

from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from apps.api.app.main import create_app
from apps.worker.app.job_runner import process_queue_message
from biomind.auth import AuthenticatedUser, AuthenticationError, SupabaseTokenVerifier
from biomind.models.config import TEXT_EMBEDDING_DIM
from biomind.persistence.jobs import ClaimedJob, CreatedResearchJob


@dataclass
class _FakeAuthResponse:
    status_code: int = 200
    payload: dict[str, Any] | None = None

    def json(self) -> dict[str, Any]:
        return self.payload or {}


class _FakeAuthVerifier(SupabaseTokenVerifier):
    def __init__(self, users: dict[str, AuthenticatedUser]) -> None:
        super().__init__(supabase_url="https://example.supabase.co", publishable_key="pk_test")
        self._users = users

    def verify_token(self, access_token: str) -> AuthenticatedUser:
        if access_token not in self._users:
            raise AuthenticationError("Invalid token")
        return self._users[access_token]


class _FakeWorkspaceStore:
    def __init__(self) -> None:
        self.profiles: dict[str, dict[str, Any]] = {}
        self.projects: dict[int, dict[str, Any]] = {}
        self.members: dict[int, list[dict[str, Any]]] = {}
        self.sessions: list[dict[str, Any]] = []
        self.docs: list[dict[str, Any]] = []
        self._next_pid = 1

    def get_or_upsert_profile(self, *, user_id: str, email: str, display_name: str | None = None):
        prof = self.profiles.setdefault(
            user_id,
            {"id": user_id, "email": email, "display_name": display_name or email.split("@")[0], "institution": None},
        )
        return prof

    def update_profile(self, *, user_id: str, display_name: str | None = None, institution: str | None = None):
        prof = self.profiles.get(user_id)
        if not prof:
            return None
        if display_name:
            prof["display_name"] = display_name
        if institution is not None:
            prof["institution"] = institution
        return prof

    def create_project(self, *, owner_id: str, owner_email: str, name: str, description: str | None = None):
        pid = self._next_pid
        self._next_pid += 1
        proj = {"id": pid, "name": name, "description": description, "owner_id": owner_id, "role": "owner"}
        self.projects[pid] = proj
        self.members[pid] = [{"id": 1, "email": owner_email, "role": "owner", "status": "active", "user_id": owner_id}]
        return proj

    def list_user_projects(self, user_id: str):
        out = []
        for pid, mems in self.members.items():
            for m in mems:
                if m.get("user_id") == user_id and m["status"] == "active":
                    out.append({**self.projects[pid], "role": m["role"], "member_count": len(mems), "session_count": 0, "document_count": 0})
        return out

    def get_user_project_role(self, *, project_id: int, user_id: str):
        for m in self.members.get(project_id, []):
            if m.get("user_id") == user_id and m["status"] == "active":
                return m["role"]
        return None

    def get_project_detail(self, *, project_id: int, user_id: str):
        role = self.get_user_project_role(project_id=project_id, user_id=user_id)
        if role is None:
            return None
        return {**self.projects[project_id], "role": role, "members": self.members[project_id], "sessions": [], "documents": []}

    def invite_member(self, *, project_id: int, inviter_user_id: str, email: str, role: str = "editor"):
        if self.get_user_project_role(project_id=project_id, user_id=inviter_user_id) not in {"owner", "editor"}:
            raise PermissionError("Forbidden")
        entry = {"id": len(self.members[project_id]) + 1, "email": email.lower(), "role": role, "status": "invited", "user_id": None}
        self.members[project_id].append(entry)
        return entry

    def list_research_sessions(self, *, user_id: str, project_id: int | None = None, limit: int = 50):
        return [s for s in self.sessions if s["owner_id"] == user_id or (project_id is not None and s["project_id"] == project_id)]

    def can_view_research(self, *, research_id: str, user_id: str) -> bool:
        for s in self.sessions:
            if s["research_id"] == research_id:
                return s["owner_id"] == user_id or (s["project_id"] is not None and self.get_user_project_role(project_id=s["project_id"], user_id=user_id) is not None)
        return False

    def get_active_project_ids(self, user_id: str):
        return [p["id"] for p in self.list_user_projects(user_id)]

    def list_accessible_documents(self, *, user_id: str, project_id: int | None = None):
        return list(self.docs)


class _FakeJobStore:
    def __init__(self, workspace: _FakeWorkspaceStore) -> None:
        self._ws = workspace
        self.jobs: dict[str, dict[str, Any]] = {}
        self.completed: list[str] = []

    def create_research_job(self, *, input_type, research_question, request_payload, organism=None, genome_assembly=None, user_id=None, project_id=None):
        rid = f"BIO-{len(self._ws.sessions) + 1}"
        jid = f"JOB-{len(self.jobs) + 1}"
        self._ws.sessions.append({"research_id": rid, "owner_id": user_id, "project_id": project_id, "input_type": input_type, "research_question": research_question, "status": "queued"})
        self.jobs[jid] = {"job_id": jid, "status": "queued", "job_type": "research", "payload_ref": {"job_id": jid, "research_id": rid, "user_id": user_id, "project_id": project_id}}
        return CreatedResearchJob(rid, 1, jid, "queued")

    def create_ingest_job(self, *, uploaded_file_id, object_key, filename, content_type, checksum_sha256, user_id=None, project_id=None):
        jid = f"ING-{len(self.jobs) + 1}"
        self.jobs[jid] = {
            "job_id": jid,
            "job_type": "literature_ingest",
            "status": "queued",
            "attempt_count": 0,
            "max_attempts": 3,
            "payload_ref": {
                "job_id": jid,
                "uploaded_file_id": uploaded_file_id,
                "object_key": object_key,
                "filename": filename,
                "user_id": user_id,
                "project_id": project_id,
            },
        }
        return jid

    def claim_job(self, job_id: str, *, worker_id: str, lease_seconds: int = 300):
        j = self.jobs.get(job_id)
        if not j or j["status"] != "queued":
            return None
        j["status"] = "running"
        j["attempt_count"] += 1
        ref = j["payload_ref"]
        return ClaimedJob(
            job_id=job_id,
            research_session_id=None,
            research_id=None,
            job_type=j["job_type"],
            attempt_count=j["attempt_count"],
            max_attempts=j["max_attempts"],
            payload_ref=ref,
            request_payload={},
            user_id=ref.get("user_id"),
            project_id=ref.get("project_id"),
        )

    def complete_simple_job(self, *, job_id: str, message: str = ""):
        self.jobs[job_id]["status"] = "completed"
        self.completed.append(job_id)

    def get_job_status(self, job_id: str):
        return self.jobs.get(job_id)

    def get_research_status(self, research_id: str):
        for s in self._ws.sessions:
            if s["research_id"] == research_id:
                return s
        return None


class _FakeR2:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def upload_bytes(self, data: bytes, *, filename: str, prefix: str = "documents", content_type: str | None = None):
        key = f"{prefix}/{filename}"
        self.files[key] = data
        from biomind.persistence.r2 import StoredObject

        return StoredObject("biomind-docs", key, filename, content_type or "text/plain", len(data), "sha256fake")

    def download_bytes(self, object_key: str) -> bytes:
        return self.files[object_key]


class _FakeRagStore:
    def __init__(self) -> None:
        self.ingested: list[dict[str, Any]] = []

    def upsert_uploaded_file(self, **kwargs):
        return 42

    def ingest_document(self, parsed, chunks, embedder, **kwargs):
        self.ingested.append({"source_key": parsed.source_key, "chunks": len(chunks), **kwargs})
        from biomind.rag.retrieval.postgres_store import IngestResult

        return IngestResult(document_id=7, source_key=parsed.source_key, chunk_count=len(chunks), skipped_duplicate=False, status="completed")


class _FakeEmbedder:
    model_id = "BAAI/bge-small-en-v1.5"
    revision = "test"
    dimension = TEXT_EMBEDDING_DIM

    def embed_texts(self, texts):
        return [[0.01] * TEXT_EMBEDDING_DIM for _ in texts]

    def embed_query(self, query):
        return [0.01] * TEXT_EMBEDDING_DIM


def test_supabase_token_verifier_header_and_error_handling() -> None:
    verifier = SupabaseTokenVerifier(
        supabase_url="https://example.supabase.co",
        publishable_key="pk",
        http_get=lambda url, headers, timeout: _FakeAuthResponse(
            payload={"id": "u1", "email": "alice@example.com", "user_metadata": {"display_name": "Alice"}}
        ),
    )
    user = verifier.verify_bearer_header("Bearer good-token")
    assert user.user_id == "u1" and user.email == "alice@example.com" and user.display_name == "Alice"

    with pytest.raises(AuthenticationError):
        verifier.verify_bearer_header(None)


def test_profiles_projects_invites_and_access_isolation() -> None:
    alice = AuthenticatedUser("u-alice", "alice@example.com", "Alice")
    bob = AuthenticatedUser("u-bob", "bob@example.com", "Bob")
    ws = _FakeWorkspaceStore()
    js = _FakeJobStore(ws)
    published: list[dict[str, Any]] = []
    app = create_app(
        job_store=js,
        workspace_store=ws,
        auth_verifier=_FakeAuthVerifier({"tok-a": alice, "tok-b": bob}),
        queue_publisher=published.append,
    )
    client = TestClient(app)

    # Unauthenticated request rejected
    assert client.get("/api/v1/me").status_code == 401

    # Alice updates profile & creates a team project
    hdr_a = {"Authorization": "Bearer tok-a"}
    hdr_b = {"Authorization": "Bearer tok-b"}
    assert client.patch("/api/v1/me", json={"display_name": "Dr. Alice", "institution": "BioLab"}, headers=hdr_a).json()["display_name"] == "Dr. Alice"

    proj = client.post("/api/v1/projects", json={"name": "TP53 Study"}, headers=hdr_a).json()
    assert proj["role"] == "owner"

    # Bob cannot access Alice's project before being invited
    assert client.get(f"/api/v1/projects/{proj['id']}", headers=hdr_b).status_code == 404

    # Alice invites a teammate email
    inv = client.post(
        f"/api/v1/projects/{proj['id']}/members",
        json={"email": "teammate@example.com", "role": "editor"},
        headers=hdr_a,
    )
    assert inv.status_code == 201 and inv.json()["status"] == "invited"

    # Alice submits a research run inside the project; Bob cannot read it
    sub = client.post(
        "/api/v1/research",
        json={"input_type": "sequence", "sequence": "ATGCATGC", "research_question": "Test", "project_id": proj["id"]},
        headers=hdr_a,
    )
    assert sub.status_code == 202
    rid = sub.json()["research_id"]
    assert client.get(f"/api/v1/research/{rid}", headers=hdr_b).status_code == 404
    assert len(client.get("/api/v1/research", headers=hdr_a).json()["sessions"]) == 1


def test_web_upload_queues_and_worker_ingests_scoped_document() -> None:
    alice = AuthenticatedUser("u-alice", "alice@example.com", "Alice")
    ws = _FakeWorkspaceStore()
    js = _FakeJobStore(ws)
    r2 = _FakeR2()
    rag = _FakeRagStore()
    published: list[dict[str, Any]] = []

    app = create_app(
        job_store=js,
        workspace_store=ws,
        auth_verifier=_FakeAuthVerifier({"tok-a": alice}),
        queue_publisher=published.append,
        r2_storage=r2,
        rag_store=rag,
        embedder=_FakeEmbedder(),
    )
    client = TestClient(app)
    hdr_a = {"Authorization": "Bearer tok-a"}
    proj = client.post("/api/v1/projects", json={"name": "Lab RAG"}, headers=hdr_a).json()

    # Unsupported extension rejected
    bad = client.post(
        "/api/v1/literature/ingest",
        files={"file": ("virus.exe", b"nope", "application/octet-stream")},
        headers=hdr_a,
    )
    assert bad.status_code == 422

    # Valid TXT upload saved to R2 & queued with project_id
    ok = client.post(
        "/api/v1/literature/ingest",
        files={"file": ("notes.txt", b"# Study\nTP53 regulates DNA repair pathways.", "text/plain")},
        data={"project_id": str(proj["id"])},
        headers=hdr_a,
    )
    assert ok.status_code == 202
    job_id = ok.json()["job_id"]
    assert published[0]["job_type"] == "literature_ingest"

    # Worker pulls the message, downloads from R2, parses, chunks, embeds, stores scoped to project!
    res = process_queue_message(
        lease_id="lease-ing-1",
        body=published[0],
        job_store=js,  # type: ignore[arg-type]
        r2_storage=r2,
        rag_store=rag,
        embedder=_FakeEmbedder(),
    )
    assert res.outcome == "completed"
    assert rag.ingested[0]["project_id"] == proj["id"]
    assert rag.ingested[0]["user_id"] == "u-alice"
    assert rag.ingested[0]["is_shared_sample"] is False
    assert client.get(f"/api/v1/literature/ingest/{job_id}", headers=hdr_a).json()["status"] == "completed"
