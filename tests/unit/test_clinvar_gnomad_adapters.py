"""Offline unit tests for ClinVar and gnomAD adapters and workflow integration."""

from __future__ import annotations

from typing import Any

import pytest

from biomind.agents import build_biomind_graph
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.errors import (
    ExternalServiceError,
    ExternalServiceTimeoutError,
)
from biomind.bioinformatics.variants import (
    ClinVarAdapter,
    GnomadAdapter,
    VariantValidationError,
    review_status_to_stars,
)


class _FakeResponse:
    def __init__(self, status_code: int, payload: Any) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def test_clinvar_review_stars_mapping() -> None:
    assert review_status_to_stars("practice guideline") == 4
    assert review_status_to_stars("reviewed by expert panel") == 3
    assert review_status_to_stars("criteria provided, multiple submitters, no conflicts") == 2
    assert review_status_to_stars("criteria provided, conflicting classifications") == 1
    assert review_status_to_stars("criteria provided, single submitter") == 1
    assert review_status_to_stars("no assertion criteria provided") == 0
    assert review_status_to_stars(None) == 0


def test_clinvar_lookup_rsid_and_conflict_detection() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_get(url: str, *, params: dict[str, Any], headers: dict[str, str], timeout: float):
        calls.append((url, params))
        if url.endswith("esearch.fcgi"):
            return _FakeResponse(200, {"esearchresult": {"idlist": ["12345", "67890"]}})
        return _FakeResponse(
            200,
            {
                "result": {
                    "uids": ["12345", "67890"],
                    "12345": {
                        "uid": "12345",
                        "accession": "VCV000012345",
                        "title": "NM_000546.6(TP53):c.743G>A",
                        "genes": [{"symbol": "TP53"}],
                        "germline_classification": {
                            "description": "Pathogenic",
                            "review_status": "reviewed by expert panel",
                            "last_evaluated": "2024-06-15",
                            "trait_set": [{"trait_name": "Li-Fraumeni syndrome"}],
                        },
                    },
                    "67890": {
                        "uid": "67890",
                        "accession": "VCV000067890",
                        "title": "Example conflicting entry",
                        "genes": [{"symbol": "TP53"}],
                        "germline_classification": {
                            "description": "Conflicting classifications of pathogenicity",
                            "review_status": "criteria provided, conflicting classifications",
                            "last_evaluated": "2025-01-10",
                            "trait_set": [],
                        },
                    },
                }
            },
        )

    adapter = ClinVarAdapter(http_get=fake_get, sleep_fn=lambda _: None)
    res = adapter.lookup_rsid("RS121912651", genome_assembly="GRCh38")

    assert res.status == "annotated"
    assert res.input_identifier == "rs121912651"
    assert res.genome_assembly == "GRCh38"
    assert res.has_conflicting_clinical_records is True
    assert len(res.records) == 2
    assert res.records[0].accession == "VCV000012345"
    assert res.records[0].review_stars == 3
    assert res.records[0].genes == ("TP53",)
    assert res.records[0].traits == ("Li-Fraumeni syndrome",)
    assert res.records[1].review_stars == 1
    assert res.records[1].has_conflict is True
    assert calls[0][1]["term"] == "rs121912651[rs]"


def test_clinvar_coordinate_assembly_and_not_found() -> None:
    seen_terms: list[str] = []

    def fake_get(url: str, *, params: dict[str, Any], headers: dict[str, str], timeout: float):
        seen_terms.append(params["term"])
        return _FakeResponse(200, {"esearchresult": {"idlist": []}})

    adapter = ClinVarAdapter(http_get=fake_get, sleep_fn=lambda _: None)
    r38 = adapter.lookup_genomic_coordinate(
        chromosome="chr17", position=7674220, genome_assembly="GRCh38"
    )
    r37 = adapter.lookup_genomic_coordinate(
        chromosome="17", position=7577538, genome_assembly="GRCh37"
    )

    assert r38.status == "not_found"
    assert r37.status == "not_found"
    assert seen_terms == ["17[chr] AND 7674220[chrpos38]", "17[chr] AND 7577538[chrpos37]"]

    with pytest.raises(VariantValidationError):
        adapter.lookup_genomic_coordinate(
            chromosome="17", position=100, genome_assembly="hg99"
        )


def test_clinvar_retries_429_and_separates_timeout() -> None:
    attempts = 0

    def flaky_get(url: str, *, params: dict[str, Any], headers: dict[str, str], timeout: float):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return _FakeResponse(429, {})
        return _FakeResponse(200, {"esearchresult": {"idlist": []}})

    adapter = ClinVarAdapter(http_get=flaky_get, max_retries=2, sleep_fn=lambda _: None)
    res = adapter.lookup_rsid("rs12345")
    assert res.status == "not_found"
    assert attempts == 2

    def timeout_get(*args, **kwargs):
        raise TimeoutError("timed out")

    t_adapter = ClinVarAdapter(http_get=timeout_get, max_retries=1, sleep_fn=lambda _: None)
    with pytest.raises(ExternalServiceTimeoutError):
        t_adapter.lookup_rsid("rs12345")

    bad_adapter = ClinVarAdapter(
        http_get=lambda *a, **kw: _FakeResponse(400, {}),
        max_retries=2,
        sleep_fn=lambda _: None,
    )
    with pytest.raises(ExternalServiceError) as exc:
        bad_adapter.lookup_rsid("rs12345")
    assert exc.value.retryable is False


def test_gnomad_combines_exome_and_genome_and_filters_sex_subpops() -> None:
    captured: list[dict[str, Any]] = []

    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        captured.append(json["variables"])
        return _FakeResponse(
            200,
            {
                "data": {
                    "variant": {
                        "variant_id": "17-7674220-C-T",
                        "rsids": ["rs121912651"],
                        "exome": {
                            "ac": 10,
                            "an": 100000,
                            "af": 0.0001,
                            "homozygote_count": 0,
                            "populations": [
                                {"id": "nfe", "ac": 6, "an": 60000},
                                {"id": "nfe_XX", "ac": 3, "an": 30000},
                                {"id": "sas", "ac": 4, "an": 40000},
                            ],
                        },
                        "genome": {
                            "ac": 5,
                            "an": 50000,
                            "af": 0.0001,
                            "homozygote_count": 1,
                            "populations": [
                                {"id": "nfe", "ac": 3, "an": 30000},
                                {"id": "afr", "ac": 2, "an": 20000},
                            ],
                        },
                    }
                }
            },
        )

    adapter = GnomadAdapter(http_post=fake_post, sleep_fn=lambda _: None)
    res = adapter.lookup_variant_id(
        chromosome="chr17",
        position=7674220,
        reference_allele="c",
        alternate_allele="t",
        genome_assembly="GRCh38",
    )

    assert captured[0] == {"variantId": "17-7674220-C-T", "dataset": "gnomad_r4"}
    assert res.status == "annotated"
    assert res.allele_count == 15
    assert res.allele_number == 150000
    assert res.allele_frequency == pytest.approx(0.0001)
    assert res.homozygote_count == 1
    pop_ids = [p.population_id for p in res.populations]
    assert pop_ids == ["nfe", "sas", "afr"]
    assert "not prove pathogenicity" in res.note


def test_gnomad_rsid_not_found_and_grch37_dataset() -> None:
    datasets: list[str] = []

    def fake_post(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        datasets.append(json["variables"]["dataset"])
        return _FakeResponse(
            200,
            {"data": {"variant": None}, "errors": [{"message": "Variant not found"}]},
        )

    adapter = GnomadAdapter(http_post=fake_post, sleep_fn=lambda _: None)
    res = adapter.lookup_rsid("rs999999", genome_assembly="GRCh37")
    assert res.status == "not_found"
    assert datasets == ["gnomad_r2_1"]

    err_adapter = GnomadAdapter(
        http_post=lambda *a, **kw: _FakeResponse(
            200, {"data": {"variant": None}, "errors": [{"message": "Internal query failure"}]}
        ),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(ExternalServiceError, match="GraphQL error"):
        err_adapter.lookup_rsid("rs123", genome_assembly="GRCh38")

    with pytest.raises(VariantValidationError):
        adapter.lookup_rsid("rs123", genome_assembly="unknown")


def test_workflow_integrates_clinvar_and_gnomad_with_graceful_timeout() -> None:
    class _FakeEnsembl:
        def annotate_rsid(self, rsid: str, *, genome_assembly: str = "GRCh38"):
            from biomind.bioinformatics.variants.ensembl import (
                TranscriptConsequence,
                VariantAnnotationResult,
            )

            return VariantAnnotationResult(
                status="annotated",
                input_identifier=rsid,
                source_name="Ensembl VEP",
                source_url="https://rest.ensembl.org/test",
                genome_assembly=genome_assembly,
                chromosome="17",
                start_position=7674220,
                end_position=7674220,
                allele_string="C/T",
                most_severe_consequence="missense_variant",
                transcript_consequences=[
                    TranscriptConsequence(
                        gene_symbol="TP53",
                        gene_id="ENSG00000141510",
                        transcript_id="ENST00000269305",
                        consequence_terms=("missense_variant",),
                        impact="MODERATE",
                        biotype="protein_coding",
                        hgvsc="c.743G>A",
                        hgvsp="p.Arg248Gln",
                        amino_acids="R/Q",
                    )
                ],
            )

    class _FakeClinVar:
        def lookup_rsid(self, rsid: str, *, genome_assembly: str | None = None):
            from biomind.bioinformatics.variants.clinvar import (
                ClinVarLookupResult,
                ClinVarRecord,
            )

            return ClinVarLookupResult(
                status="annotated",
                input_identifier=rsid,
                source_name="ClinVar",
                source_url="https://www.ncbi.nlm.nih.gov/clinvar/variation/12345/",
                genome_assembly=genome_assembly,
                has_conflicting_clinical_records=True,
                records=[
                    ClinVarRecord(
                        variation_id="12345",
                        accession="VCV000012345",
                        title="TP53 test",
                        genes=("TP53",),
                        clinical_significance="Conflicting classifications",
                        review_status="criteria provided, conflicting classifications",
                        review_stars=1,
                        has_conflict=True,
                        last_evaluated="2025-01-01",
                        traits=("Li-Fraumeni syndrome",),
                        source_url="https://www.ncbi.nlm.nih.gov/clinvar/variation/12345/",
                    )
                ],
            )

    class _TimeoutGnomad:
        def lookup_rsid(self, rsid: str, *, genome_assembly: str):
            raise ExternalServiceTimeoutError("gnomAD", "upstream timeout")

    graph = build_biomind_graph(
        WorkflowDependencies(
            variant_adapter=_FakeEnsembl(),
            clinvar_adapter=_FakeClinVar(),
            gnomad_adapter=_TimeoutGnomad(),
        )
    )
    out = graph.invoke(
        {
            "research_id": "BIO-CV-GN-1",
            "raw_request": {
                "input_type": "variant",
                "variant": {
                    "representation": "rsid",
                    "rsid": "rs121912651",
                    "genome_assembly": "GRCh38",
                },
                "research_question": "What do ClinVar and gnomAD say about rs121912651?",
            },
        }
    )

    facts = out["database_annotated_facts"]
    assert any("Ensembl VEP" in f for f in facts)
    assert any("ClinVar VCV000012345" in f and "1/4 review stars" in f for f in facts)
    assert any("gnomAD lookup unavailable" in w for w in out["warnings"])
    assert any("clinical_conflict_check" == c["check_name"] for c in out["verification_results"])
