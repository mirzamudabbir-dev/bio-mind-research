"""Offline unit tests for Tier 2: Europe PMC importer, live search hook, standalone APIs, and Modal cost."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from apps.api.app.main import create_app
from biomind.auth import AuthenticatedUser
from biomind.persistence.r2 import R2Storage
from biomind.rag.ingestion import EuropePmcAdapter, normalize_paper_query
from scripts.benchmark_modal_t4 import estimate_job_cost_usd


class _FakeResp:
    def __init__(self, status_code: int, json_data: Any = None, content: bytes = b"") -> None:
        self.status_code = status_code
        self._json = json_data
        self.content = content

    def json(self) -> Any:
        return self._json


class _FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def head_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            err = Exception("404")
            err.response = {"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}  # type: ignore[attr-defined]
            raise err
        return {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, **kwargs: Any) -> dict[str, Any]:
        self.objects[Key] = Body
        return {}

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        return {"Body": self.objects[Key]}

    def delete_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        self.objects.pop(Key, None)
        return {}

    def generate_presigned_url(self, client_method: str, *, Params: dict[str, Any], ExpiresIn: int) -> str:
        return f"https://r2.example.com/{Params['Key']}?exp={ExpiresIn}"


class _FakeVerifier:
    def verify_bearer_header(self, header: str | None) -> AuthenticatedUser:
        return AuthenticatedUser(user_id="u1", email="u1@example.com", display_name="User One")


class _FakeRagStore:
    def upsert_uploaded_file(self, **kwargs: Any) -> int:
        return 77


@dataclass
class _Created:
    job_id: str = "JOB-T2"
    research_id: str = "BIO-T2"
    status: str = "queued"


class _FakeJobStore:
    def __init__(self) -> None:
        self.created_jobs: list[dict[str, Any]] = []

    def create_ingest_job(self, **kwargs: Any) -> str:
        return "ING-T2"

    def create_research_job(self, **kwargs: Any) -> _Created:
        self.created_jobs.append(kwargs)
        return _Created()

    def get_research_status(self, research_id: str) -> dict[str, Any] | None:
        return {"research_id": research_id, "status": "completed"}

    def get_research_report(self, research_id: str) -> dict[str, Any] | None:
        return {"research_id": research_id, "report": {"verification_passed": True}}


class _FakeWorkspace:
    def get_or_upsert_profile(self, *, user_id: str, email: str, display_name: str | None = None):
        return {"id": user_id, "email": email, "display_name": display_name}

    def get_active_project_ids(self, user_id: str) -> list[int]:
        return [5]

    def get_user_project_role(self, *, project_id: int, user_id: str) -> str | None:
        return "owner" if project_id == 5 else None

    def can_view_research(self, *, research_id: str, user_id: str) -> bool:
        return True

    def get_accessible_file_metadata(self, *, file_id: int, user_id: str) -> dict[str, Any] | None:
        if file_id != 77:
            return None
        return {
            "id": 77,
            "bucket_name": "biomind-docs",
            "object_key": "users/u1/abc_PMC123.xml",
            "original_filename": "PMC123.xml",
            "content_type": "application/xml",
            "size_bytes": 512,
            "checksum_sha256": "abc",
            "project_id": None,
            "created_at": "2026-12-26T00:00:00Z",
        }

    def find_latest_variant_session(self, *, identifier: str, user_id: str) -> dict[str, Any] | None:
        if identifier.lower() == "rs121912651":
            return {"research_id": "BIO-T2", "input_type": "variant", "status": "completed"}
        return None


def test_europepmc_normalize_and_fetch_fulltext_or_abstract() -> None:
    assert normalize_paper_query("PMID:123456") == ("pmid", "EXT_ID:123456 AND SRC:MED")
    assert normalize_paper_query("pmc998877") == ("pmcid", "PMCID:PMC998877")
    assert normalize_paper_query("10.1038/s41586-025-10014-0")[0] == "doi"
    with pytest.raises(ValueError):
        normalize_paper_query("not a paper id")

    full_xml = b'<?xml version="1.0"?><article><body><p>' + (b"genomics " * 40) + b"</p></body></article>"

    def fake_get(url: str, *, params=None, timeout=20.0):
        if url.endswith("/fullTextXML"):
            return _FakeResp(200, content=full_xml)
        return _FakeResp(
            200,
            json_data={
                "resultList": {
                    "result": [
                        {
                            "pmid": "123456",
                            "pmcid": "PMC998877",
                            "doi": "10.1000/test",
                            "title": "TP53 Variant Study",
                            "authorString": "Doe J.",
                            "journalTitle": "Genomics Test",
                            "pubYear": "2025",
                            "isOpenAccess": "Y",
                            "hasPDF": "Y",
                            "abstractText": "Example abstract.",
                        }
                    ]
                }
            },
        )

    adapter = EuropePmcAdapter(http_get=fake_get, sleep_fn=lambda _: None)
    hits = adapter.search("TP53")
    assert len(hits) == 1
    assert hits[0].pmcid == "PMC998877"

    paper = adapter.fetch_paper("PMC998877")
    assert paper.content_mode == "fulltext_xml"
    assert paper.filename == "PMC998877.xml"

    # Fallback to structured abstract XML when fullTextXML returns 404.
    def no_fulltext(url: str, *, params=None, timeout=20.0):
        if url.endswith("/fullTextXML"):
            return _FakeResp(404)
        return fake_get(url, params=params, timeout=timeout)

    abs_paper = EuropePmcAdapter(http_get=no_fulltext, sleep_fn=lambda _: None).fetch_paper("123456")
    assert abs_paper.content_mode == "abstract_xml"
    assert b"Example abstract." in abs_paper.content_bytes


def test_tier2_api_import_search_standalone_and_files() -> None:
    s3 = _FakeS3()
    storage = R2Storage(s3, "biomind-docs")
    queued: list[dict[str, Any]] = []
    job_store = _FakeJobStore()

    class _FakeEpmc:
        def search(self, q: str, *, limit: int = 8, open_access_only: bool = True):
            from biomind.rag.ingestion.europepmc import PaperSearchHit

            return [
                PaperSearchHit(
                    pmid="111", pmcid="PMC111", doi=None, title="Sample OA Paper",
                    authors="A. Author", journal="J", pub_year="2025",
                    is_open_access=True, has_pdf=True, source_url="https://europepmc.org/article/PMC/PMC111",
                )
            ]

        def fetch_paper(self, identifier: str):
            from biomind.rag.ingestion.europepmc import FetchedPaper

            return FetchedPaper(
                filename="PMC111.xml",
                content_bytes=b"<article><body><p>Hello</p></body></article>",
                content_type="application/xml",
                content_mode="fulltext_xml",
                metadata={"pmcid": "PMC111"},
            )

    def _fake_search(*, query: str, top_k: int, owner_user_id: str | None, allowed_project_ids: list[int] | None):
        return {
            "retrieval_run_id": 1,
            "query": query,
            "duration_ms": 120.5,
            "passages": [{"chunk_id": 1, "document_id": 1, "source_key": "paper1.pdf", "text": "NGS", "rrf_score": 0.03, "rerank_score": 4.2}],
        }

    app = create_app(
        job_store=job_store,
        workspace_store=_FakeWorkspace(),
        auth_verifier=_FakeVerifier(),
        queue_publisher=queued.append,
        r2_storage=storage,
        rag_store=_FakeRagStore(),
        europepmc_adapter=_FakeEpmc(),
        search_handler=_fake_search,
    )
    client = TestClient(app)
    headers = {"Authorization": "Bearer ok"}

    # Europe PMC search + import
    assert client.get("/api/v1/literature/europepmc/search?q=TP53", headers=headers).status_code == 200
    imp = client.post("/api/v1/literature/import", json={"identifier": "PMC111"}, headers=headers)
    assert imp.status_code == 202
    assert imp.json()["queue_published"] is True

    # Live search via search_handler
    srch = client.get("/api/v1/literature/search?q=NGS", headers=headers)
    assert srch.status_code == 200
    assert srch.json()["passages"][0]["source_key"] == "paper1.pdf"

    # Standalone sequence analyze + fetch
    seq = client.post("/api/v1/sequences/analyze", json={"sequence": "ATGGAGGAGCCGCAGTCAG"}, headers=headers)
    assert seq.status_code == 202
    assert client.get("/api/v1/sequences/BIO-T2", headers=headers).status_code == 200

    # Standalone variant annotate (rejects missing assembly on coordinate input!)
    bad_var = client.post(
        "/api/v1/variants/annotate",
        json={"variant": {"representation": "genomic", "organism": "Homo sapiens", "chromosome": "17", "position": 7674220, "reference_allele": "C", "alternate_allele": "T"}},
        headers=headers,
    )
    assert bad_var.status_code == 422

    ok_var = client.post(
        "/api/v1/variants/annotate",
        json={"variant": {"representation": "rsid", "rsid": "rs121912651", "genome_assembly": "GRCh38"}},
        headers=headers,
    )
    assert ok_var.status_code == 202
    assert client.get("/api/v1/variants/rs121912651", headers=headers).status_code == 200
    assert client.get("/api/v1/variants/rs000000", headers=headers).status_code == 404

    # File metadata + signed R2 URL
    f_ok = client.get("/api/v1/files/77", headers=headers)
    assert f_ok.status_code == 200
    assert "download_url" in f_ok.json()
    assert client.get("/api/v1/files/999", headers=headers).status_code == 404


def test_modal_cost_estimator_is_positive_and_bounded() -> None:
    cost = estimate_job_cost_usd(25.0, scaledown_seconds=30.0)
    assert 0.005 < cost < 0.05
    assert estimate_job_cost_usd(0.0, scaledown_seconds=0.0) == 0.0
