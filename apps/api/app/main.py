"""BioMind FastAPI application (versioned /api/v1 contract, NO Redis, NO Celery).

Features:
- Supabase Auth token verification (`Authorization: Bearer <token>`)
- User profiles & saved research history (`/api/v1/me`, `GET /api/v1/research`)
- Collaborative team workspaces (`/api/v1/projects`, teammate invites)
- Async document uploads (`.pdf`, `.xml`, `.txt`, `.md`) -> R2 -> Cloudflare Queue
  -> Python pull worker -> Postgres/pgvector (`/api/v1/literature/ingest`)
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError

from biomind.auth import AuthenticatedUser, AuthenticationError, SupabaseTokenVerifier
from biomind.bioinformatics.errors import ExternalServiceError
from biomind.bioinformatics.sequence import SequenceValidationError, parse_multi_fasta_sequences
from biomind.email import GmailInviteMailer, build_invite_url
from biomind.env import load_dotenv
from biomind.models.config import get_model_registry
from biomind.rag.ingestion.europepmc import EuropePmcAdapter
from biomind.rag.parsing import SUPPORTED_EXTENSIONS
from biomind.schemas import CompareRequest, ResearchRequestAdapter, SequenceRequest, VariantRequest

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB cap per uploaded paper


class JobAcceptedResponse(BaseModel):
    research_id: str
    job_id: str
    status: str = "queued"
    queue_published: bool = False
    project_id: int | None = None


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    institution: str | None = Field(default=None, max_length=160)


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class ProjectInviteRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    role: str = Field(default="editor")


class UploadUrlRequest(BaseModel):
    filename: str = Field(min_length=1)
    content_type: str = Field(default="application/octet-stream")


class PaperImportRequest(BaseModel):
    identifier: str = Field(min_length=3, max_length=128)
    project_id: int | None = None
    access_scope: str | None = None


class DocumentAccessUpdateRequest(BaseModel):
    access_scope: str = Field(description="One of: personal, projects, shared_all")
    project_ids: list[int] = Field(default_factory=list)


class StandaloneSequenceRequest(BaseModel):
    sequence: str = Field(min_length=1)
    sequence_format: str = Field(default="auto")
    organism: str | None = None
    genome_assembly: str | None = None
    research_question: str = Field(
        default="Analyze this DNA sequence and report verified genomic matches and evidence."
    )
    project_id: int | None = None


class StandaloneVariantRequest(BaseModel):
    variant: dict[str, Any]
    research_question: str = Field(
        default="Annotate this genetic variant across Ensembl, ClinVar, and gnomAD."
    )
    project_id: int | None = None


class StandaloneCompareRequest(BaseModel):
    sequences: list[dict[str, Any]] | None = None
    multi_fasta: str | None = None
    research_question: str = Field(
        default="Compare these DNA sequences, determine if they are identical, and summarize similarities and differences."
    )
    project_id: int | None = None


def _extract_request_fields(parsed: Any) -> tuple[str, str, str | None, str | None]:
    input_type = parsed.input_type
    question = parsed.research_question
    if input_type == "sequence":
        return input_type, question, parsed.organism, parsed.genome_assembly
    if input_type == "variant":
        return (
            input_type,
            question,
            getattr(parsed.variant, "organism", None),
            getattr(parsed.variant, "genome_assembly", None),
        )
    if input_type == "compare":
        organisms = sorted({s.organism for s in parsed.sequences if s.organism})
        assemblies = sorted({s.genome_assembly for s in parsed.sequences if s.genome_assembly})
        return (
            input_type,
            question,
            ", ".join(organisms) if organisms else None,
            assemblies[0] if len(assemblies) == 1 else None,
        )
    return (
        input_type,
        question,
        parsed.sequence.organism or getattr(parsed.variant, "organism", None),
        parsed.sequence.genome_assembly or getattr(parsed.variant, "genome_assembly", None),
    )


def create_app(
    *,
    job_store: Any = None,
    workspace_store: Any = None,
    auth_verifier: SupabaseTokenVerifier | None = None,
    queue_publisher: Callable[[dict[str, Any]], None] | None = None,
    r2_storage: Any = None,
    rag_store: Any = None,
    embedder: Any = None,
    reranker: Any = None,
    europepmc_adapter: Any = None,
    search_handler: Callable[..., dict[str, Any]] | None = None,
    email_mailer: Any = None,
) -> FastAPI:
    """Create the BioMind FastAPI app with injectable stores for clean testing."""
    app = FastAPI(
        title="BioMind API",
        version="0.2.0",
        description=(
            "Research-support genomic intelligence API with user profiles, team projects, "
            "and RAG document uploads (Supabase + pgvector + Cloudflare Queues/R2; "
            "no Redis, no Celery). Not a clinical diagnostic tool."
        ),
    )

    cors_raw = os.environ.get(
        "BIOMIND_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,https://biomind-lab.pages.dev,https://biomind-edge-gateway.mirzamudabbir04.workers.dev",
    )
    cors_origins = [o.strip() for o in cors_raw.split(",") if o.strip()]
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
        )

    def _require_user(authorization: str | None) -> AuthenticatedUser | None:
        """Verify Supabase JWT whenever auth_verifier is configured."""
        if auth_verifier is None:
            return None
        try:
            user = auth_verifier.verify_bearer_header(authorization)
        except AuthenticationError as error:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(error),
            ) from error
        if workspace_store is not None:
            workspace_store.get_or_upsert_profile(
                user_id=user.user_id,
                email=user.email,
                display_name=user.display_name,
            )
        return user

    def _check_research_access(research_id: str, user: AuthenticatedUser | None) -> None:
        if user is None or workspace_store is None:
            return
        if not workspace_store.can_view_research(research_id=research_id, user_id=user.user_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Research session '{research_id}' not found.",
            )

    def _publish_job_or_fail(
        message: dict[str, Any],
        *,
        job_id: str,
        research_session_id: int | None = None,
    ) -> bool:
        """Publish to queue; if publishing fails, mark the DB job failed instead of leaving it orphaned."""
        if queue_publisher is None:
            return False
        try:
            queue_publisher(message)
            return True
        except Exception as error:
            if job_store is not None and hasattr(job_store, "record_failure"):
                try:
                    job_store.record_failure(
                        job_id=job_id,
                        error_message=f"Queue publish failed: {type(error).__name__}: {error}",
                        error_category="queue_publish_error",
                        retryable=False,
                        attempt_count=1,
                        max_attempts=1,
                        research_session_id=research_session_id,
                    )
                except Exception:
                    pass
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Job could not be enqueued for background execution. Please retry.",
            ) from error

    # ------------------------------------------------------------------
    # Health & models
    # ------------------------------------------------------------------
    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, Any]:
        db_configured = job_store is not None or bool(os.environ.get("DATABASE_URL", "").strip())
        return {
            "status": "ready" if db_configured else "degraded",
            "database_configured": db_configured,
            "auth_enabled": auth_verifier is not None,
            "uploads_enabled": r2_storage is not None and rag_store is not None,
            "redis": False,
            "celery": False,
        }

    @app.get("/api/v1/models")
    def list_models() -> dict[str, Any]:
        registry = get_model_registry()
        return {
            "device": registry.device,
            "models": {
                "dna": {
                    "model_id": registry.dna.model_id,
                    "revision": registry.dna.revision,
                    "dtype": registry.dna.dtype_name,
                    "output_dim": registry.dna.output_dim,
                },
                "llm": {
                    "model_id": registry.llm.model_id,
                    "revision": registry.llm.revision,
                    "dtype": registry.llm.dtype_name,
                },
                "embeddings": {
                    "model_id": registry.embeddings.model_id,
                    "revision": registry.embeddings.revision,
                    "dtype": registry.embeddings.dtype_name,
                    "output_dim": registry.embeddings.output_dim,
                },
                "reranker": {
                    "model_id": registry.reranker.model_id,
                    "revision": registry.reranker.revision,
                    "dtype": registry.reranker.dtype_name,
                },
            },
        }

    # ------------------------------------------------------------------
    # User profile
    # ------------------------------------------------------------------
    @app.get("/api/v1/me")
    def get_me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="User auth is not configured.")
        return workspace_store.get_or_upsert_profile(
            user_id=user.user_id, email=user.email, display_name=user.display_name
        )

    @app.patch("/api/v1/me")
    def update_me(
        body: ProfileUpdateRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="User auth is not configured.")
        updated = workspace_store.update_profile(
            user_id=user.user_id,
            display_name=body.display_name,
            institution=body.institution,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Profile not found.")
        return updated

    # ------------------------------------------------------------------
    # Team Projects (collaboration)
    # ------------------------------------------------------------------
    @app.get("/api/v1/projects")
    def list_projects(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        return {"projects": workspace_store.list_user_projects(user.user_id)}

    @app.post("/api/v1/projects", status_code=status.HTTP_201_CREATED)
    def create_project(
        body: ProjectCreateRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        try:
            return workspace_store.create_project(
                owner_id=user.user_id,
                owner_email=user.email,
                name=body.name,
                description=body.description,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.get("/api/v1/projects/{project_id}")
    def get_project(
        project_id: int,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        detail = workspace_store.get_project_detail(project_id=project_id, user_id=user.user_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Project not found or access denied.")
        return detail

    def _dispatch_invite_email(
        record: dict[str, Any],
        *,
        inviter: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Send invite link via Gmail SMTP and strip raw token from response when emailed."""
        payload = {k: v for k, v in record.items() if k not in {"_raw_token", "project_name"}}
        raw_token = record.get("_raw_token")
        if record.get("already_active") or not raw_token:
            payload.update(
                {
                    "email_sent": False,
                    "email_error": None,
                    "invite_url": None,
                }
            )
            return payload

        invite_url = (
            email_mailer.build_invite_url(raw_token)
            if email_mailer is not None and hasattr(email_mailer, "build_invite_url")
            else build_invite_url(raw_token)
        )
        if email_mailer is None:
            send_result = {
                "sent": False,
                "error": "Gmail SMTP is not configured (set GMAIL_SMTP_USER and GMAIL_SMTP_APP_PASSWORD).",
            }
        else:
            inviter_label = inviter.display_name or inviter.email
            send_result = email_mailer.send_project_invite(
                to_email=str(record["email"]),
                project_name=str(record.get("project_name") or "BioMind Project"),
                role=str(record["role"]),
                inviter_name=inviter_label,
                invite_url=invite_url,
                expires_at=str(record.get("expires_at") or ""),
            )

        email_sent = bool(send_result.get("sent"))
        payload.update(
            {
                "email_sent": email_sent,
                "email_error": None if email_sent else send_result.get("error"),
                # Only expose fallback URL if email delivery did not succeed; when emailed,
                # keep the secret token exclusively inside the invitee's Gmail inbox.
                "invite_url": None if email_sent else invite_url,
            }
        )
        return payload

    @app.post("/api/v1/projects/{project_id}/members", status_code=status.HTTP_201_CREATED)
    def invite_project_member(
        project_id: int,
        body: ProjectInviteRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        try:
            record = workspace_store.invite_member(
                project_id=project_id,
                inviter_user_id=user.user_id,
                email=body.email,
                role=body.role,
            )
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return _dispatch_invite_email(record, inviter=user)

    @app.post("/api/v1/projects/{project_id}/members/{member_id}/resend")
    def resend_project_invite(
        project_id: int,
        member_id: int,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        try:
            record = workspace_store.resend_invite(
                project_id=project_id,
                inviter_user_id=user.user_id,
                member_id=member_id,
            )
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return _dispatch_invite_email(record, inviter=user)

    @app.get("/api/v1/invites/{token}")
    def preview_project_invite(token: str) -> dict[str, Any]:
        if workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        preview = workspace_store.get_invite_preview(token)
        if preview is None:
            raise HTTPException(
                status_code=404,
                detail="This invite link is invalid, was already used, or has been revoked.",
            )
        if preview.get("expired"):
            raise HTTPException(
                status_code=410,
                detail="This invite link has expired. Ask the project owner to send a new invitation.",
            )
        return preview

    @app.post("/api/v1/invites/{token}/accept")
    def accept_project_invite(
        token: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        try:
            return workspace_store.accept_invite(
                raw_token=token,
                user_id=user.user_id,
                user_email=user.email,
                email_verified=bool(getattr(user, "email_verified", False)),
            )
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=410, detail=str(error)) from error

    @app.delete("/api/v1/projects/{project_id}/members/{member_id}")
    def remove_project_member(
        project_id: int,
        member_id: int,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        try:
            return workspace_store.remove_member(
                project_id=project_id,
                actor_user_id=user.user_id,
                member_id=member_id,
            )
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    # ------------------------------------------------------------------
    # Research runs & history
    # ------------------------------------------------------------------
    @app.get("/api/v1/research")
    def list_research(
        project_id: int | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        try:
            sessions = workspace_store.list_research_sessions(
                user_id=user.user_id, project_id=project_id
            )
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        return {"sessions": sessions}

    @app.post(
        "/api/v1/research",
        response_model=JobAcceptedResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def submit_research(
        raw_payload: dict[str, Any],
        authorization: str | None = Header(default=None),
    ) -> JobAcceptedResponse:
        user = _require_user(authorization)
        payload = dict(raw_payload)
        raw_project_id = payload.pop("project_id", None)
        project_id: int | None = int(raw_project_id) if raw_project_id not in (None, "") else None

        if project_id is not None and user is not None and workspace_store is not None:
            role = workspace_store.get_user_project_role(project_id=project_id, user_id=user.user_id)
            if role not in {"owner", "editor"}:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only project owners or editors can start runs in this project.",
                )

        try:
            parsed = ResearchRequestAdapter.validate_python(payload)
        except ValidationError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=error.errors(include_url=False),
            ) from error

        if job_store is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database job store is not configured yet (set DATABASE_URL).",
            )

        input_type, question, organism, assembly = _extract_request_fields(parsed)
        create_kwargs: dict[str, Any] = {
            "input_type": input_type,
            "research_question": question,
            "request_payload": payload,
            "organism": organism,
            "genome_assembly": assembly,
        }
        if user is not None or project_id is not None:
            create_kwargs["user_id"] = user.user_id if user else None
            create_kwargs["project_id"] = project_id
        created = job_store.create_research_job(**create_kwargs)

        published = _publish_job_or_fail(
            {
                "job_id": created.job_id,
                "research_id": created.research_id,
                "job_type": "research",
                "input_type": input_type,
            },
            job_id=created.job_id,
            research_session_id=getattr(created, "research_session_id", None),
        )

        return JobAcceptedResponse(
            research_id=created.research_id,
            job_id=created.job_id,
            status=created.status,
            queue_published=published,
            project_id=project_id,
        )

    @app.get("/api/v1/research/{research_id}")
    def get_research(
        research_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if job_store is None:
            raise HTTPException(status_code=503, detail="Database job store is not configured.")
        _check_research_access(research_id, user)
        info = job_store.get_research_status(research_id)
        if info is None:
            raise HTTPException(status_code=404, detail=f"Research session '{research_id}' not found.")
        return info

    @app.get("/api/v1/research/{research_id}/events")
    def get_research_events(
        research_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if job_store is None:
            raise HTTPException(status_code=503, detail="Database job store is not configured.")
        _check_research_access(research_id, user)
        if job_store.get_research_status(research_id) is None:
            raise HTTPException(status_code=404, detail=f"Research session '{research_id}' not found.")
        return {"research_id": research_id, "events": job_store.get_research_events(research_id)}

    @app.get("/api/v1/research/{research_id}/report")
    def get_research_report(
        research_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if job_store is None:
            raise HTTPException(status_code=503, detail="Database job store is not configured.")
        _check_research_access(research_id, user)
        report = job_store.get_research_report(research_id)
        if report is not None:
            return report
        info = job_store.get_research_status(research_id)
        if info is None:
            raise HTTPException(status_code=404, detail=f"Research session '{research_id}' not found.")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Report not ready yet (current status: {info['status']}).",
        )

    @app.get("/api/v1/research/{research_id}/report/download-url")
    def get_report_download_url(
        research_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if job_store is None or r2_storage is None:
            raise HTTPException(status_code=503, detail="Report archive storage is not configured.")
        _check_research_access(research_id, user)
        report = job_store.get_research_report(research_id)
        if report is None:
            raise HTTPException(status_code=404, detail=f"No report found for '{research_id}'.")
        r2_key = report.get("report_r2_key")
        if not r2_key:
            raise HTTPException(
                status_code=404,
                detail="No archived R2 copy exists for this older report (use in-browser download buttons instead).",
            )
        url = r2_storage.create_presigned_download_url(str(r2_key), expires_in_seconds=300)
        return {
            "research_id": research_id,
            "object_key": str(r2_key),
            "download_url": url,
            "expires_in_seconds": 300,
        }

    @app.post("/api/v1/research/{research_id}/cancel")
    def cancel_research(
        research_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if job_store is None:
            raise HTTPException(status_code=503, detail="Database job store is not configured.")
        _check_research_access(research_id, user)
        cancelled = job_store.cancel_research(research_id)
        if not cancelled:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No queued or running session found for '{research_id}'.",
            )
        return {"research_id": research_id, "status": "cancelled"}

    # ------------------------------------------------------------------
    # Knowledge base & async document upload (R2 + Queue -> Worker)
    # ------------------------------------------------------------------
    @app.get("/api/v1/literature/documents")
    def list_documents(
        project_id: int | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        try:
            docs = workspace_store.list_accessible_documents(
                user_id=user.user_id, project_id=project_id
            )
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        return {"documents": docs}

    @app.patch("/api/v1/literature/documents/{document_id}/access")
    def update_document_access(
        document_id: int,
        body: DocumentAccessUpdateRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        try:
            return workspace_store.update_document_access(
                document_id=document_id,
                user_id=user.user_id,
                access_scope=body.access_scope,
                project_ids=body.project_ids,
            )
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.delete("/api/v1/literature/documents/{document_id}")
    def delete_document(
        document_id: int,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        try:
            result = workspace_store.delete_document(
                document_id=document_id, user_id=user.user_id
            )
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

        r2_key = result.get("r2_object_key")
        if r2_key and r2_storage is not None:
            try:
                r2_storage.delete_object(str(r2_key))
            except Exception:
                result["r2_cleanup_warning"] = "Database entry removed; R2 object cleanup failed."
        return result

    @app.post("/api/v1/literature/ingest", status_code=status.HTTP_202_ACCEPTED)
    async def upload_document(
        file: UploadFile = File(...),
        project_id: str | None = Form(default=None),
        access_scope: str | None = Form(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if r2_storage is None or rag_store is None or job_store is None:
            raise HTTPException(
                status_code=503,
                detail="Document upload storage is not configured (check R2 and DATABASE_URL).",
            )

        filename = Path(file.filename or "upload").name
        suffix = Path(filename).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Unsupported file type '{suffix}'. Allowed: "
                    f"{', '.join(sorted(SUPPORTED_EXTENSIONS))}."
                ),
            )

        parsed_project_id: int | None = None
        if project_id not in (None, ""):
            try:
                parsed_project_id = int(str(project_id))
            except ValueError as error:
                raise HTTPException(status_code=422, detail="Invalid project_id.") from error
            if user is not None and workspace_store is not None:
                role = workspace_store.get_user_project_role(
                    project_id=parsed_project_id, user_id=user.user_id
                )
                if role not in {"owner", "editor"}:
                    raise HTTPException(
                        status_code=403,
                        detail="Only project owners or editors can upload documents here.",
                    )

        data = await file.read()
        if not data:
            raise HTTPException(status_code=422, detail="Uploaded file is empty.")
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail="File is too large (maximum 20 MB per document).",
            )

        resolved_scope = (access_scope or "").strip().lower() or (
            "projects" if parsed_project_id is not None else "personal"
        )
        if resolved_scope not in {"personal", "projects", "shared_all"}:
            raise HTTPException(status_code=422, detail="Invalid access_scope.")
        if resolved_scope != "projects":
            parsed_project_id = None

        prefix = (
            f"projects/{parsed_project_id}"
            if parsed_project_id is not None
            else f"users/{user.user_id}" if user else "uploads"
        )
        stored = r2_storage.upload_bytes(
            data,
            filename=filename,
            prefix=prefix,
            content_type=file.content_type or None,
        )
        uploaded_file_id = rag_store.upsert_uploaded_file(
            bucket_name=stored.bucket_name,
            object_key=stored.object_key,
            original_filename=stored.original_filename,
            content_type=stored.content_type,
            size_bytes=stored.size_bytes,
            checksum_sha256=stored.checksum_sha256,
            user_id=user.user_id if user else None,
            project_id=parsed_project_id,
        )
        ingest_kwargs: dict[str, Any] = {
            "uploaded_file_id": uploaded_file_id,
            "object_key": stored.object_key,
            "filename": stored.original_filename,
            "content_type": stored.content_type,
            "checksum_sha256": stored.checksum_sha256,
            "user_id": user.user_id if user else None,
            "project_id": parsed_project_id,
        }
        if resolved_scope == "shared_all":
            ingest_kwargs["access_scope"] = resolved_scope
        job_id = job_store.create_ingest_job(**ingest_kwargs)

        published = _publish_job_or_fail(
            {
                "job_id": job_id,
                "job_type": "literature_ingest",
                "uploaded_file_id": uploaded_file_id,
                "project_id": parsed_project_id,
            },
            job_id=job_id,
        )

        return {
            "job_id": job_id,
            "uploaded_file_id": uploaded_file_id,
            "filename": stored.original_filename,
            "project_id": parsed_project_id,
            "status": "queued",
            "queue_published": published,
        }

    @app.get("/api/v1/literature/ingest/{job_id}")
    def get_ingest_status(
        job_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_user(authorization)
        if job_store is None:
            raise HTTPException(status_code=503, detail="Database job store is not configured.")
        info = job_store.get_job_status(job_id)
        if info is None:
            raise HTTPException(status_code=404, detail=f"Ingest job '{job_id}' not found.")
        return info

    @app.get("/api/v1/literature/europepmc/search")
    def search_europepmc(
        q: str = Query(min_length=2),
        limit: int = Query(default=8, ge=1, le=20),
        open_access_only: bool = Query(default=True),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_user(authorization)
        adapter = europepmc_adapter or EuropePmcAdapter()
        try:
            hits = adapter.search(q, limit=limit, open_access_only=open_access_only)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except ExternalServiceError as error:
            raise HTTPException(status_code=502, detail=f"Europe PMC error: {error}") from error
        return {"query": q, "results": [h.__dict__ for h in hits]}

    @app.post("/api/v1/literature/import", status_code=status.HTTP_202_ACCEPTED)
    def import_europepmc_paper(
        body: PaperImportRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if r2_storage is None or rag_store is None or job_store is None:
            raise HTTPException(
                status_code=503,
                detail="Document import storage is not configured (check R2 and DATABASE_URL).",
            )
        if body.project_id is not None and user is not None and workspace_store is not None:
            role = workspace_store.get_user_project_role(project_id=body.project_id, user_id=user.user_id)
            if role not in {"owner", "editor"}:
                raise HTTPException(
                    status_code=403,
                    detail="Only project owners or editors can import papers into this project.",
                )

        adapter = europepmc_adapter or EuropePmcAdapter()
        try:
            paper = adapter.fetch_paper(body.identifier)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ExternalServiceError as error:
            raise HTTPException(status_code=502, detail=f"Europe PMC error: {error}") from error

        prefix = f"projects/{body.project_id}" if body.project_id else f"users/{user.user_id if user else 'anon'}"
        stored = r2_storage.upload_bytes(
            paper.content_bytes,
            filename=paper.filename,
            prefix=prefix,
            content_type=paper.content_type,
        )
        uploaded_file_id = rag_store.upsert_uploaded_file(
            bucket_name=stored.bucket_name,
            object_key=stored.object_key,
            original_filename=stored.original_filename,
            content_type=stored.content_type,
            size_bytes=stored.size_bytes,
            checksum_sha256=stored.checksum_sha256,
            user_id=user.user_id if user else None,
            project_id=body.project_id,
            metadata=paper.metadata,
        )
        import_scope = (body.access_scope or "").strip().lower() or (
            "projects" if body.project_id is not None else "personal"
        )
        if import_scope not in {"personal", "projects", "shared_all"}:
            raise HTTPException(status_code=422, detail="Invalid access_scope.")
        import_pid = body.project_id if import_scope == "projects" else None
        import_kwargs: dict[str, Any] = {
            "uploaded_file_id": uploaded_file_id,
            "object_key": stored.object_key,
            "filename": stored.original_filename,
            "content_type": stored.content_type,
            "checksum_sha256": stored.checksum_sha256,
            "user_id": user.user_id if user else None,
            "project_id": import_pid,
        }
        if import_scope == "shared_all":
            import_kwargs["access_scope"] = import_scope
        job_id = job_store.create_ingest_job(**import_kwargs)
        published = _publish_job_or_fail(
            {
                "job_id": job_id,
                "job_type": "literature_ingest",
                "object_key": stored.object_key,
                "uploaded_file_id": uploaded_file_id,
            },
            job_id=job_id,
        )
        return {
            "job_id": job_id,
            "uploaded_file_id": uploaded_file_id,
            "filename": stored.original_filename,
            "content_mode": paper.content_mode,
            "metadata": paper.metadata,
            "project_id": body.project_id,
            "status": "queued",
            "queue_published": published,
        }

    @app.get("/api/v1/literature/search")
    def search_literature(
        q: str = Query(min_length=1),
        top_k: int = Query(default=5, ge=1, le=20),
        project_id: int | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        allowed_projects: list[int] | None = None
        if project_id is not None:
            if user is not None and workspace_store is not None:
                if workspace_store.get_user_project_role(project_id=project_id, user_id=user.user_id) is None:
                    raise HTTPException(status_code=403, detail="No access to this project.")
            allowed_projects = [project_id]
        elif user is not None and workspace_store is not None:
            allowed_projects = workspace_store.get_active_project_ids(user.user_id)

        scoped_owner_id = user.user_id if (user and project_id is None) else None
        if search_handler is not None:
            return search_handler(
                query=q,
                top_k=top_k,
                owner_user_id=scoped_owner_id,
                allowed_project_ids=allowed_projects,
            )

        if rag_store is None or embedder is None:
            raise HTTPException(
                status_code=503,
                detail="Literature search store is not configured yet.",
            )

        res = rag_store.hybrid_search(
            q,
            embedder,
            reranker=reranker,
            final_top_k=top_k,
            owner_user_id=scoped_owner_id,
            allowed_project_ids=allowed_projects,
            include_shared_samples=True,
        )
        return {
            "retrieval_run_id": res.retrieval_run_id,
            "query": res.query_text,
            "duration_ms": res.duration_ms,
            "passages": [p.__dict__ for p in res.passages],
        }

    # ------------------------------------------------------------------
    # Standalone Sequence, Variant & File endpoints (Build Guide Sec. 10)
    # ------------------------------------------------------------------
    @app.post(
        "/api/v1/sequences/analyze",
        response_model=JobAcceptedResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def analyze_sequence(
        body: StandaloneSequenceRequest,
        authorization: str | None = Header(default=None),
    ) -> JobAcceptedResponse:
        user = _require_user(authorization)
        if body.project_id is not None and user is not None and workspace_store is not None:
            role = workspace_store.get_user_project_role(project_id=body.project_id, user_id=user.user_id)
            if role not in {"owner", "editor"}:
                raise HTTPException(status_code=403, detail="Only project owners or editors can submit runs.")
        payload = {
            "input_type": "sequence",
            "sequence": body.sequence,
            "sequence_format": body.sequence_format,
            "organism": body.organism,
            "genome_assembly": body.genome_assembly,
            "research_question": body.research_question,
        }
        try:
            parsed = SequenceRequest.model_validate(payload)
        except ValidationError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=error.errors(include_url=False),
            ) from error
        if job_store is None:
            raise HTTPException(status_code=503, detail="Database job store is not configured.")
        created = job_store.create_research_job(
            input_type="sequence",
            research_question=parsed.research_question,
            request_payload=payload,
            organism=parsed.organism,
            genome_assembly=parsed.genome_assembly,
            user_id=user.user_id if user else None,
            project_id=body.project_id,
        )
        published = _publish_job_or_fail(
            {"job_id": created.job_id, "research_id": created.research_id, "job_type": "research", "input_type": "sequence"},
            job_id=created.job_id,
            research_session_id=getattr(created, "research_session_id", None),
        )
        return JobAcceptedResponse(
            research_id=created.research_id,
            job_id=created.job_id,
            status=created.status,
            queue_published=published,
            project_id=body.project_id,
        )

    @app.post(
        "/api/v1/sequences/compare",
        response_model=JobAcceptedResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def compare_sequences(
        body: StandaloneCompareRequest,
        authorization: str | None = Header(default=None),
    ) -> JobAcceptedResponse:
        user = _require_user(authorization)
        if body.project_id is not None and user is not None and workspace_store is not None:
            role = workspace_store.get_user_project_role(project_id=body.project_id, user_id=user.user_id)
            if role not in {"owner", "editor"}:
                raise HTTPException(status_code=403, detail="Only project owners or editors can submit runs.")

        seq_items: list[dict[str, Any]]
        if body.multi_fasta and body.multi_fasta.strip():
            try:
                parsed_fasta = parse_multi_fasta_sequences(body.multi_fasta)
            except SequenceValidationError as error:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(error),
                ) from error
            seq_items = [
                {
                    "label": entry.header[:60] if entry.header else f"Sequence {idx}",
                    "sequence": entry.original_input,
                    "sequence_format": "fasta",
                }
                for idx, entry in enumerate(parsed_fasta, start=1)
            ]
        elif body.sequences:
            seq_items = list(body.sequences)
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Provide either 'sequences' (2 or more items) or 'multi_fasta'.",
            )

        payload = {
            "input_type": "compare",
            "sequences": seq_items,
            "research_question": body.research_question,
        }
        try:
            parsed = CompareRequest.model_validate(payload)
        except ValidationError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=error.errors(include_url=False),
            ) from error
        if job_store is None:
            raise HTTPException(status_code=503, detail="Database job store is not configured.")
        input_type, question, organism, assembly = _extract_request_fields(parsed)
        created = job_store.create_research_job(
            input_type=input_type,
            research_question=question,
            request_payload=payload,
            organism=organism,
            genome_assembly=assembly,
            user_id=user.user_id if user else None,
            project_id=body.project_id,
        )
        published = _publish_job_or_fail(
            {
                "job_id": created.job_id,
                "research_id": created.research_id,
                "job_type": "research",
                "input_type": input_type,
            },
            job_id=created.job_id,
            research_session_id=getattr(created, "research_session_id", None),
        )
        return JobAcceptedResponse(
            research_id=created.research_id,
            job_id=created.job_id,
            status=created.status,
            queue_published=published,
            project_id=body.project_id,
        )

    @app.get("/api/v1/sequences/{analysis_id}")
    def get_sequence_analysis(
        analysis_id: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if job_store is None:
            raise HTTPException(status_code=503, detail="Database job store is not configured.")
        _check_research_access(analysis_id, user)
        info = job_store.get_research_status(analysis_id)
        if info is None:
            raise HTTPException(status_code=404, detail=f"Sequence analysis '{analysis_id}' not found.")
        report = job_store.get_research_report(analysis_id)
        return {"status": info, "report": report}

    @app.post(
        "/api/v1/variants/annotate",
        response_model=JobAcceptedResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def annotate_variant(
        body: StandaloneVariantRequest,
        authorization: str | None = Header(default=None),
    ) -> JobAcceptedResponse:
        user = _require_user(authorization)
        if body.project_id is not None and user is not None and workspace_store is not None:
            role = workspace_store.get_user_project_role(project_id=body.project_id, user_id=user.user_id)
            if role not in {"owner", "editor"}:
                raise HTTPException(status_code=403, detail="Only project owners or editors can submit runs.")
        payload = {
            "input_type": "variant",
            "variant": body.variant,
            "research_question": body.research_question,
        }
        try:
            parsed = VariantRequest.model_validate(payload)
        except ValidationError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=error.errors(include_url=False),
            ) from error
        if job_store is None:
            raise HTTPException(status_code=503, detail="Database job store is not configured.")
        input_type, question, organism, assembly = _extract_request_fields(parsed)
        created = job_store.create_research_job(
            input_type=input_type,
            research_question=question,
            request_payload=payload,
            organism=organism,
            genome_assembly=assembly,
            user_id=user.user_id if user else None,
            project_id=body.project_id,
        )
        published = _publish_job_or_fail(
            {"job_id": created.job_id, "research_id": created.research_id, "job_type": "research", "input_type": input_type},
            job_id=created.job_id,
            research_session_id=getattr(created, "research_session_id", None),
        )
        return JobAcceptedResponse(
            research_id=created.research_id,
            job_id=created.job_id,
            status=created.status,
            queue_published=published,
            project_id=body.project_id,
        )

    @app.get("/api/v1/variants/{identifier}")
    def get_variant_annotation(
        identifier: str,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None or job_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        session = workspace_store.find_latest_variant_session(identifier=identifier, user_id=user.user_id)
        if session is None:
            raise HTTPException(
                status_code=404,
                detail=f"No saved variant annotation found for '{identifier}'. Submit via POST /api/v1/variants/annotate.",
            )
        report = job_store.get_research_report(session["research_id"])
        return {"identifier": identifier, "session": session, "report": report}

    @app.get("/api/v1/files/{file_id}")
    def get_file_metadata(
        file_id: int,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = _require_user(authorization)
        if user is None or workspace_store is None:
            raise HTTPException(status_code=503, detail="Workspace store is not configured.")
        meta = workspace_store.get_accessible_file_metadata(file_id=file_id, user_id=user.user_id)
        if meta is None:
            raise HTTPException(status_code=404, detail=f"File '{file_id}' not found or access denied.")
        download_url = None
        if r2_storage is not None:
            download_url = r2_storage.create_presigned_download_url(
                meta["object_key"], expires_in_seconds=300
            )
        return {**meta, "download_url": download_url, "expires_in_seconds": 300 if download_url else None}

    @app.post("/api/v1/files/upload-url")
    def create_upload_url(payload: UploadUrlRequest) -> dict[str, Any]:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Use POST /api/v1/literature/ingest to upload PDF/XML/TXT/MD files directly.",
        )

    return app


def _build_default_app() -> FastAPI:
    """Create default FastAPI app; connect to Supabase only when BIOMIND_EAGER_DB=1."""
    load_dotenv()
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url or os.environ.get("BIOMIND_EAGER_DB", "0") != "1":
        return create_app()
    return build_live_app(database_url)


def build_live_app(database_url: str | None = None) -> FastAPI:
    """Build live FastAPI app wired to Supabase Auth/Postgres, R2, and Cloudflare Queues."""
    load_dotenv()
    url = (database_url or os.environ.get("DATABASE_URL", "")).strip()
    if not url:
        raise ValueError("DATABASE_URL is required for build_live_app().")

    from biomind.persistence import R2Config, R2Storage, build_r2_client
    from biomind.persistence.db import ThreadLocalConnection
    from biomind.persistence.jobs import PostgresJobStore
    from biomind.persistence.workspace import PostgresWorkspaceStore
    from biomind.rag.embeddings import BgeTextEmbedder
    from biomind.rag.reranking import BgeReranker
    from biomind.rag.retrieval import PostgresRAGStore

    conn = ThreadLocalConnection(url, connect_timeout=20, autocommit=False)

    publisher: Callable[[dict[str, Any]], None] | None = None
    try:
        from apps.worker.app.queue_consumer import CloudflareQueueConfig, CloudflareQueuePullClient

        publisher = CloudflareQueuePullClient(CloudflareQueueConfig.from_env()).push
    except ValueError:
        publisher = None

    r2_storage = None
    try:
        r2_cfg = R2Config.from_env()
        r2_storage = R2Storage(build_r2_client(r2_cfg), r2_cfg.bucket_name)
    except ValueError:
        r2_storage = None

    verifier = SupabaseTokenVerifier()
    auth_verifier = verifier if (verifier.supabase_url and verifier.publishable_key) else None

    return create_app(
        job_store=PostgresJobStore(conn),
        workspace_store=PostgresWorkspaceStore(conn),
        auth_verifier=auth_verifier,
        queue_publisher=publisher,
        r2_storage=r2_storage,
        rag_store=PostgresRAGStore(conn),
        embedder=BgeTextEmbedder(),
        reranker=BgeReranker(),
        email_mailer=GmailInviteMailer(),
    )


app = _build_default_app()
