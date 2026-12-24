"""Offline unit tests for the Ensembl VEP & Variant Recoder adapter."""

from dataclasses import dataclass
from typing import Any

import pytest

from biomind.bioinformatics.errors import (
    ExternalServiceError,
    ExternalServiceTimeoutError,
)
from biomind.bioinformatics.variants import EnsemblVariantAdapter, VariantValidationError


@dataclass
class _FakeJsonResponse:
    status_code: int = 200
    payload: Any = None

    def json(self) -> Any:
        return self.payload


_SAMPLE_VEP_PAYLOAD = [
    {
        "seq_region_name": "17",
        "start": 7674220,
        "end": 7674220,
        "allele_string": "C/T",
        "most_severe_consequence": "missense_variant",
        "transcript_consequences": [
            {
                "gene_symbol": "TP53",
                "gene_id": "ENSG00000141510",
                "transcript_id": "ENST00000269305",
                "consequence_terms": ["missense_variant"],
                "impact": "MODERATE",
                "biotype": "protein_coding",
                "hgvsc": "ENST00000269305.9:c.743G>A",
                "hgvsp": "ENSP00000269305.4:p.Arg248Gln",
                "amino_acids": "R/Q",
            }
        ],
        "colocated_variants": [
            {
                "id": "rs121912651",
                "clin_sig": ["pathogenic", "likely_benign"],
                "minor_allele_freq": 0.0001,
            }
        ],
    }
]


def test_ensembl_annotates_and_flags_conflicting_clinical_records() -> None:
    seen_urls: list[str] = []

    def fake_get(url, headers, timeout):
        seen_urls.append(url)
        return _FakeJsonResponse(payload=_SAMPLE_VEP_PAYLOAD)

    adapter = EnsemblVariantAdapter(http_get=fake_get, sleep_fn=lambda _: None)
    result = adapter.annotate_genomic_coordinate(
        chromosome="chr17",
        position=7674220,
        reference_allele="c",
        alternate_allele="t",
        genome_assembly="GRCh38",
    )

    assert seen_urls[0].startswith("https://rest.ensembl.org/vep/human/region/")
    assert result.status == "annotated"
    assert result.genome_assembly == "GRCh38"
    assert result.transcript_consequences[0].gene_symbol == "TP53"
    assert result.has_conflicting_clinical_records is True
    assert "conflicting" in result.note.lower()
    assert result.raw_payload is not None


def test_ensembl_uses_grch37_endpoint_and_rejects_unknown_assembly() -> None:
    seen_urls: list[str] = []

    def fake_get(url, headers, timeout):
        seen_urls.append(url)
        return _FakeJsonResponse(status_code=404)

    adapter = EnsemblVariantAdapter(http_get=fake_get, sleep_fn=lambda _: None)
    res = adapter.annotate_rsid("rs121912651", genome_assembly="GRCh37")
    assert seen_urls[0].startswith("https://grch37.rest.ensembl.org/")
    assert res.status == "not_found"

    with pytest.raises(VariantValidationError, match="Unsupported genome map version"):
        adapter.annotate_rsid("rs121912651", genome_assembly="hg99")


def test_ensembl_retries_on_429_and_separates_bad_input_from_timeout() -> None:
    calls = 0

    def flaky_get(url, headers, timeout):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _FakeJsonResponse(status_code=429)
        return _FakeJsonResponse(payload=_SAMPLE_VEP_PAYLOAD)

    adapter = EnsemblVariantAdapter(http_get=flaky_get, max_retries=2, sleep_fn=lambda _: None)
    res = adapter.annotate_hgvs("NC_000017.11:g.7674220C>T", genome_assembly="GRCh38")
    assert calls == 2
    assert res.status == "annotated"

    def timeout_get(url, headers, timeout):
        raise TimeoutError("timed out")

    timeout_adapter = EnsemblVariantAdapter(
        http_get=timeout_get, max_retries=1, sleep_fn=lambda _: None
    )
    with pytest.raises(VariantValidationError):
        timeout_adapter.annotate_rsid("not-an-rsid")
    with pytest.raises(ExternalServiceTimeoutError):
        timeout_adapter.annotate_rsid("rs121912651")


def test_ensembl_bad_status_not_retried() -> None:
    calls = 0

    def bad_get(url, headers, timeout):
        nonlocal calls
        calls += 1
        return _FakeJsonResponse(status_code=400)

    adapter = EnsemblVariantAdapter(http_get=bad_get, max_retries=2, sleep_fn=lambda _: None)
    with pytest.raises(ExternalServiceError, match="status 400"):
        adapter.annotate_rsid("rs121912651")
    assert calls == 1
