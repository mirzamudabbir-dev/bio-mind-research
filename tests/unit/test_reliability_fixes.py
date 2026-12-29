"""Regression tests for reliability fixes and pipeline optimizations."""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from apps.api.app.main import create_app
from apps.worker.app.job_runner import process_queue_message
from biomind.agents import build_biomind_graph, make_initial_state
from biomind.agents.nodes import WorkflowDependencies
from biomind.agents.nodes.workflow import _budget_list
from biomind.bioinformatics.errors import ExternalServiceError
from biomind.bioinformatics.sequence.protein_lookup import EbiHmmerProteinAdapter
from biomind.bioinformatics.variants.clinvar import ClinVarLookupResult
from biomind.bioinformatics.variants.ensembl import VariantAnnotationResult
from biomind.bioinformatics.variants.gnomad import GnomadFrequencyResult
from biomind.models.config import TEXT_EMBEDDING_DIM, get_model_registry, resolve_device
from biomind.models.llm.qwen import GenerationResult
from biomind.persistence.db import ThreadLocalConnection
from biomind.persistence.jobs import ClaimedJob, CreatedResearchJob, PostgresJobStore
from biomind.rag.chunking import chunk_document
from biomind.rag.parsing import parse_document_bytes
from biomind.rag.retrieval.postgres_store import PostgresRAGStore


def test_resolve_device_without_torch_falls_back_to_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)
    assert resolve_device("auto") == "cpu"
    reg = get_model_registry({})
    assert reg.device == "cpu"


def test_rag_scoping_includes_personal_docs_when_user_has_projects() -> None:
    captured_sql: list[tuple[str, tuple[Any, ...]]] = []

    class _Cur:
        def __enter__(self) -> "_Cur":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
            captured_sql.append((" ".join(sql.lower().split()), params))

        def fetchall(self) -> list[tuple[Any, ...]]:
            return []

        def fetchone(self) -> tuple[Any, ...]:
            return (1,)

    class _Conn:
        def cursor(self) -> _Cur:
            return _Cur()

        def commit(self) -> None:
            return None

        def rollback(self) -> None:
            return None

    class _Emb:
        model_id = "BAAI/bge-small-en-v1.5"
        revision = "rev"
        dimension = TEXT_EMBEDDING_DIM

        def embed_query(self, q: str) -> list[float]:
            return [0.01] * TEXT_EMBEDDING_DIM

    store = PostgresRAGStore(_Conn())
    store.hybrid_search(
        "BRCA1",
        _Emb(),
        owner_user_id="user-1",
        allowed_project_ids=[7],
        include_shared_samples=True,
    )
    dense_sql, dense_params = captured_sql[0]
    assert "d.is_shared_sample = true" in dense_sql
    assert "d.project_id = any(%s)" in dense_sql
    assert "(d.user_id = %s and d.project_id is null and d.access_scope = 'personal')" in dense_sql
    assert [7] in dense_params
    assert "user-1" in dense_params

    # Explicit project-only scope (owner_user_id=None) excludes personal docs.
    captured_sql.clear()
    store.hybrid_search(
        "BRCA1",
        _Emb(),
        owner_user_id=None,
        allowed_project_ids=[7],
        include_shared_samples=True,
    )
    proj_sql, _ = captured_sql[0]
    assert "d.project_id = any(%s)" in proj_sql
    assert "d.user_id =" not in proj_sql


def test_rag_ingest_batches_chunks_with_executemany() -> None:
    calls = {"executemany": 0}

    class _Cur:
        def __init__(self) -> None:
            self._rows: list[tuple[Any, ...]] = []

        def __enter__(self) -> "_Cur":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
            low = sql.lower()
            if "select id, ingestion_status" in low:
                self._rows = []
            elif "insert into public.documents" in low:
                self._rows = [(42,)]

        def executemany(self, sql: str, rows: list[tuple[Any, ...]]) -> None:
            if "insert into public.document_chunks" in sql.lower():
                calls["executemany"] += len(rows)

        def fetchone(self) -> tuple[Any, ...] | None:
            return self._rows[0] if self._rows else None

    class _Conn:
        def cursor(self) -> _Cur:
            return _Cur()

        def commit(self) -> None:
            return None

        def rollback(self) -> None:
            return None

    class _Emb:
        model_id = "BAAI/bge-small-en-v1.5"
        revision = "rev"
        dimension = TEXT_EMBEDDING_DIM

        def embed_texts(self, texts: list[str]) -> list[list[float]]:
            return [[0.01] * TEXT_EMBEDDING_DIM for _ in texts]

    parsed = parse_document_bytes(b"Genomic evidence passage " * 120, filename="notes.txt", source_key="notes.txt")
    chunks = chunk_document(parsed)
    store = PostgresRAGStore(_Conn())
    res = store.ingest_document(parsed, chunks, _Emb())
    assert res.chunk_count == len(chunks)
    assert calls["executemany"] == len(chunks)


def test_job_store_guards_cancelled_and_max_attempts() -> None:
    executed: list[str] = []

    class _Cur:
        rowcount = 0

        def __enter__(self) -> "_Cur":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
            executed.append(" ".join(sql.lower().split()))

        def fetchone(self) -> None:
            return None

    class _Conn:
        def cursor(self) -> _Cur:
            return _Cur()

        def commit(self) -> None:
            return None

    store = PostgresJobStore(_Conn())
    assert store.claim_job("JOB-X", worker_id="w1") is None
    assert "attempt_count < max_attempts" in executed[-1]
    assert "rs.status = 'cancelled'" in executed[-1]

    executed.clear()
    assert store.complete_research_job(job_id="JOB-X", research_session_id=1, report={}) is False
    assert "where job_id = %s and status = 'running'" in executed[0]

    executed.clear()
    assert store.complete_simple_job(job_id="JOB-X") is False
    assert "where job_id = %s and status = 'running'" in executed[0]

    executed.clear()
    status = store.record_failure(
        job_id="JOB-X",
        error_message="boom",
        error_category="unexpected_error",
        retryable=True,
        attempt_count=1,
        max_attempts=3,
    )
    assert status == "cancelled"
    assert "and status in ('queued', 'running')" in executed[0]


def test_worker_returns_cancelled_skipped_when_job_cancelled_mid_flight() -> None:
    class _CancelledStore:
        def claim_job(self, job_id: str, *, worker_id: str, lease_seconds: int = 600):
            return ClaimedJob(
                job_id=job_id,
                research_session_id=10,
                research_id="BIO-CANCEL",
                job_type="research",
                attempt_count=1,
                max_attempts=3,
                payload_ref={"job_id": job_id, "research_id": "BIO-CANCEL"},
                request_payload={"input_type": "sequence", "sequence": "ATGCATGC", "research_question": "Test"},
            )

        def complete_research_job(self, **kwargs: Any) -> bool:
            return False

    class _Graph:
        def invoke(self, state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
            return {"final_report": {"interpretation": "ok"}, "verification_results": []}

    result = process_queue_message(
        lease_id="lease-1",
        body={"job_id": "JOB-CANCEL"},
        job_store=_CancelledStore(),  # type: ignore[arg-type]
        graph_app=_Graph(),
    )
    assert result.outcome == "cancelled_skipped"


def test_api_marks_job_failed_when_queue_publish_errors() -> None:
    failures: list[tuple[str, str]] = []

    class _Store:
        def create_research_job(self, **kwargs: Any) -> CreatedResearchJob:
            return CreatedResearchJob("BIO-FAIL", 1, "JOB-FAIL", "queued")

        def record_failure(self, *, job_id: str, error_category: str, **kwargs: Any) -> str:
            failures.append((job_id, error_category))
            return "failed"

    def _boom(msg: dict[str, Any]) -> None:
        raise RuntimeError("Queue down")

    app = create_app(job_store=_Store(), queue_publisher=_boom)
    client = TestClient(app)
    resp = client.post(
        "/api/v1/research",
        json={"input_type": "sequence", "sequence": "ATGCATGCAT", "research_question": "Check"},
    )
    assert resp.status_code == 503
    assert failures == [("JOB-FAIL", "queue_publish_error")]


def test_workflow_error_handler_preserves_input_type() -> None:
    graph = build_biomind_graph(WorkflowDependencies())
    res_cmp = graph.invoke(
        make_initial_state(
            "BIO-BAD-CMP",
            {"input_type": "compare", "sequences": [{"label": "A", "sequence": "ATGC"}], "research_question": "Cmp"},
        )
    )
    assert res_cmp["final_report"]["input_type"] == "compare"

    res_var = graph.invoke(
        make_initial_state(
            "BIO-BAD-VAR",
            {"input_type": "variant", "variant": {"representation": "rsid", "rsid": "BAD"}, "research_question": "Var"},
        )
    )
    assert res_var["final_report"]["input_type"] == "variant"


def test_workflow_post_gen_citation_check_and_bge_active_and_rerank() -> None:
    rerank_queries: list[str] = []

    class _Doc:
        def __init__(self, cid: int, text: str, score: float) -> None:
            self.page_content = text
            self.metadata = {"chunk_id": cid, "source_key": "paper1.pdf", "rerank_score": score}

    class _Retriever:
        def invoke(self, query: str):
            return [_Doc(1, "TP53 exon evidence", 0.5), _Doc(2, "General sequencing", 0.2)]

    class _Reranker:
        def score(self, query: str, passages: list[str]) -> list[float]:
            rerank_queries.append(query)
            return [0.9 if "TP53" in p else 0.1 for p in passages]

    class _BadCiteLlm:
        model_id = "fake"
        revision = "rev"

        def generate(self, prompt: str, *, max_new_tokens: int = 512, system_prompt=None):
            return GenerationResult(
                text="According to [1] and fabricated [9], TP53 is involved.",
                model_id="fake",
                model_revision="rev",
                device="cpu",
                dtype_name="float32",
                generated_tokens=12,
                max_new_tokens=max_new_tokens,
                is_truncated=False,
            )

    class _Ens:
        def annotate_rsid(self, rsid: str, *, genome_assembly: str):
            return VariantAnnotationResult(
                status="annotated",
                input_identifier=rsid,
                source_name="Ensembl VEP",
                source_url="https://ensembl.org",
                genome_assembly=genome_assembly,
                chromosome="17",
                start_position=7674220,
                end_position=7674220,
                allele_string="C/T",
                most_severe_consequence="missense_variant",
                has_conflicting_clinical_records=False,
            )

    graph = build_biomind_graph(
        WorkflowDependencies(
            variant_adapter=_Ens(),
            retriever=_Retriever(),
            reranker=_Reranker(),
            llm=_BadCiteLlm(),
        )
    )
    res = graph.invoke(
        make_initial_state(
            "BIO-CITE-CHECK",
            {
                "input_type": "variant",
                "variant": {"representation": "rsid", "rsid": "rs121912651", "genome_assembly": "GRCh38"},
                "research_question": "What does evidence say?",
            },
        )
    )
    report = res["final_report"]
    # Multiple subquestions triggered unified reranking against main research_question
    assert rerank_queries == ["What does evidence say?"]
    assert "BGE-RAG" in report["executive_metrics"]["active_models"]
    check_names = {c["check_name"] for c in report["verification_checks"]}
    assert "post_generation_citation_check" in check_names
    assert report["executive_metrics"]["checks_total"] == len(report["verification_checks"])


def test_variant_annotation_runs_adapters_in_parallel() -> None:
    barrier = threading.Barrier(3, timeout=2.0)

    class _Ens:
        def annotate_rsid(self, rsid: str, *, genome_assembly: str):
            barrier.wait()
            return VariantAnnotationResult(
                status="annotated",
                input_identifier=rsid,
                source_name="Ensembl VEP",
                source_url="https://ensembl.org",
                genome_assembly=genome_assembly,
                chromosome="17",
                start_position=7674220,
                end_position=7674220,
                allele_string="C/T",
                most_severe_consequence="missense_variant",
                has_conflicting_clinical_records=False,
            )

    class _Cv:
        def lookup_rsid(self, rsid: str, *, genome_assembly: str):
            barrier.wait()
            return ClinVarLookupResult(
                status="not_found",
                input_identifier=rsid,
                source_name="ClinVar",
                source_url="https://ncbi.nlm.nih.gov",
                genome_assembly=genome_assembly,
            )

    class _Gn:
        def lookup_rsid(self, rsid: str, *, genome_assembly: str):
            barrier.wait()
            return GnomadFrequencyResult(
                status="not_found",
                input_identifier=rsid,
                variant_id=None,
                dataset="gnomad_r4",
                genome_assembly=genome_assembly,
                source_name="gnomAD",
                source_url="https://gnomad.broadinstitute.org",
            )

    graph = build_biomind_graph(
        WorkflowDependencies(variant_adapter=_Ens(), clinvar_adapter=_Cv(), gnomad_adapter=_Gn())
    )
    t0 = time.perf_counter()
    res = graph.invoke(
        make_initial_state(
            "BIO-PAR-VAR",
            {
                "input_type": "variant",
                "variant": {"representation": "rsid", "rsid": "rs121912651", "genome_assembly": "GRCh38"},
                "research_question": "Parallel check",
            },
        )
    )
    assert time.perf_counter() - t0 < 2.0
    names = [a["source_name"] for a in res["final_report"]["variant_details"]]
    assert names == ["Ensembl VEP", "ClinVar", "gnomAD"]


def test_hmmer_marks_429_retryable() -> None:
    @dataclass
    class _Resp:
        status_code: int

    adapter = EbiHmmerProteinAdapter(http_post=lambda *a, **k: _Resp(429))
    with pytest.raises(ExternalServiceError) as exc:
        adapter._search_peptide("M" * 25)
    assert exc.value.retryable is True


def test_budget_list_truncates_large_prompt_sections() -> None:
    items = [f"item-{i}-" + ("x" * 300) for i in range(30)]
    out = _budget_list(items, max_items=5, max_chars=900)
    assert len(out) <= 4
    assert "omitted from synthesis prompt" in out[-1]


def test_thread_local_connection_rejects_empty_url() -> None:
    with pytest.raises(ValueError):
        ThreadLocalConnection("   ")


def test_rag_scoping_includes_shared_all_and_project_shares() -> None:
    captured: list[tuple[str, tuple[Any, ...]]] = []

    class _Cur:
        def __enter__(self) -> "_Cur":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
            captured.append((" ".join(sql.lower().split()), params))

        def fetchall(self) -> list[tuple[Any, ...]]:
            return []

        def fetchone(self) -> tuple[Any, ...]:
            return (1,)

    class _Conn:
        def cursor(self) -> _Cur:
            return _Cur()

        def commit(self) -> None:
            return None

        def rollback(self) -> None:
            return None

    class _Emb:
        model_id = "BAAI/bge-small-en-v1.5"
        revision = "rev"
        dimension = TEXT_EMBEDDING_DIM

        def embed_query(self, q: str) -> list[float]:
            return [0.01] * TEXT_EMBEDDING_DIM

    store = PostgresRAGStore(_Conn())
    store.hybrid_search(
        "ABO",
        _Emb(),
        owner_user_id="user-1",
        allowed_project_ids=[7],
        include_shared_samples=True,
    )
    sql = captured[0][0]
    assert "d.access_scope = 'shared_all'" in sql
    assert "public.document_project_shares" in sql
    assert "d.access_scope = 'personal'" in sql


def test_api_patch_document_access_validation_and_permissions() -> None:
    from biomind.auth import AuthenticatedUser

    class _Auth:
        def verify_bearer_header(self, header: str | None) -> AuthenticatedUser:
            return AuthenticatedUser(user_id="u1", email="u1@example.com", display_name="User 1")

    class _Ws:
        def get_or_upsert_profile(self, **kwargs: Any) -> dict[str, Any]:
            return {"id": "u1"}

        def update_document_access(
            self, *, document_id: int, user_id: str, access_scope: str, project_ids: list[int] | None = None
        ) -> dict[str, Any]:
            if document_id == 1:
                raise PermissionError("Starter sample papers are always shared.")
            if access_scope == "projects" and not project_ids:
                raise ValueError("Select at least one project.")
            return {
                "document_id": document_id,
                "source_key": "notes.pdf",
                "access_scope": access_scope,
                "project_id": project_ids[0] if project_ids else None,
                "shared_project_ids": project_ids or [],
            }

    app = create_app(workspace_store=_Ws(), auth_verifier=_Auth())  # type: ignore[arg-type]
    client = TestClient(app)

    r_ok = client.patch(
        "/api/v1/literature/documents/4/access",
        json={"access_scope": "projects", "project_ids": [1, 2]},
        headers={"Authorization": "Bearer ok"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["shared_project_ids"] == [1, 2]

    r_shared = client.patch(
        "/api/v1/literature/documents/1/access",
        json={"access_scope": "personal"},
        headers={"Authorization": "Bearer ok"},
    )
    assert r_shared.status_code == 403

    r_bad = client.patch(
        "/api/v1/literature/documents/4/access",
        json={"access_scope": "projects", "project_ids": []},
        headers={"Authorization": "Bearer ok"},
    )
    assert r_bad.status_code == 422


def test_workspace_owner_only_guards_and_shared_file_metadata() -> None:
    from biomind.persistence.workspace import PostgresWorkspaceStore

    class _Cur:
        def __init__(self, responses: list[Any]) -> None:
            self._responses = responses
            self._last: Any = None

        def __enter__(self) -> "_Cur":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
            self._last = self._responses.pop(0) if self._responses else None

        def fetchone(self) -> Any:
            return self._last

    class _Conn:
        def __init__(self, responses: list[Any]) -> None:
            self._responses = responses

        def cursor(self) -> _Cur:
            return _Cur(self._responses)

        def commit(self) -> None:
            return None

    # 1. Project editor cannot change access of another user's doc shared into the project.
    ws_access = PostgresWorkspaceStore(
        _Conn([(4, "personal.pdf", "owner-1", 10, False, "projects")])
    )
    with pytest.raises(PermissionError, match="Only the document owner"):
        ws_access.update_document_access(
            document_id=4, user_id="editor-2", access_scope="personal", project_ids=[]
        )

    # 2. Project editor cannot delete another user's doc shared into the project.
    ws_del = PostgresWorkspaceStore(
        _Conn([(4, "personal.pdf", "owner-1", 10, False, 7, "users/owner-1/personal.pdf")])
    )
    with pytest.raises(PermissionError, match="Only the document owner"):
        ws_del.delete_document(document_id=4, user_id="editor-2")

    # 3. Teammate can read file metadata via linked shared_all / document_project_shares row.
    ws_file = PostgresWorkspaceStore(
        _Conn(
            [
                (7, "biomind-docs", "users/owner-1/personal.pdf", "personal.pdf", "application/pdf", 1234, "abc", "owner-1", None, "2026-12-29"),
                (1,),
            ]
        )
    )
    meta = ws_file.get_accessible_file_metadata(file_id=7, user_id="teammate-2")
    assert meta is not None and meta["original_filename"] == "personal.pdf"
