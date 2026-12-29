"""Unit tests for BLASTn + NCBI Taxonomy LCA + DNABERT-2 / NT-v2-500M species detection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from biomind.agents import build_biomind_graph, make_initial_state
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.alignment import (
    BlastHit,
    BlastSearchResult,
    LineageNode,
    TaxonRecord,
    compute_lca,
    extract_species_hint_from_title,
    identify_species,
    parse_taxonomy_xml,
)
from biomind.bioinformatics.errors import ExternalServiceError

_HUMAN_LIN = [
    LineageNode(2759, "superkingdom", "Eukaryota"),
    LineageNode(40674, "class", "Mammalia"),
    LineageNode(9604, "family", "Hominidae"),
    LineageNode(9605, "genus", "Homo"),
    LineageNode(9606, "species", "Homo sapiens"),
]
_CHIMP_LIN = [
    LineageNode(2759, "superkingdom", "Eukaryota"),
    LineageNode(40674, "class", "Mammalia"),
    LineageNode(9604, "family", "Hominidae"),
    LineageNode(9596, "genus", "Pan"),
    LineageNode(9598, "species", "Pan troglodytes"),
]
_MOUSE_LIN = [
    LineageNode(2759, "superkingdom", "Eukaryota"),
    LineageNode(40674, "class", "Mammalia"),
    LineageNode(10088, "genus", "Mus"),
    LineageNode(10090, "species", "Mus musculus"),
]


class _FakeTaxonomy:
    def __init__(
        self,
        taxa: dict[str, TaxonRecord],
        segments: dict[str, str] | None = None,
        fail: bool = False,
    ) -> None:
        self.taxa = taxa
        self.segments = segments or {}
        self.fail = fail
        self.resolve_calls: list[list[str]] = []

    def resolve_accessions(self, accessions: list[str]) -> dict[str, TaxonRecord]:
        self.resolve_calls.append(accessions)
        if self.fail:
            raise ExternalServiceError("NCBI Taxonomy", "timeout", retryable=True)
        return {a: self.taxa[a] for a in accessions if a in self.taxa}

    def fetch_reference_segment(
        self, accession: str, *, hit_from: int | None, hit_to: int | None, strand: str = "+"
    ) -> str | None:
        return self.segments.get(accession)


@dataclass
class _FakeEmb:
    model_id: str
    model_revision: str
    embedding_dim: int
    windows: list[Any]
    pooled_embedding: list[float]
    token_count: int = 10
    truncated: bool = False
    note: str = "Signal only."


class _FakeEncoder:
    def __init__(self, model_id: str, dim: int, vec_map: dict[str, list[float]]) -> None:
        self.model_id = model_id
        self.dim = dim
        self.vec_map = vec_map

    def encode_sequence(self, seq: str, strand: str = "+") -> _FakeEmb:
        vec = self.vec_map.get(seq, [0.1] * self.dim)
        return _FakeEmb(self.model_id, "rev", self.dim, [object()], vec)


def test_parse_taxonomy_xml_and_lca() -> None:
    xml = b"""
    <TaxaSet>
      <Taxon>
        <TaxId>9606</TaxId>
        <ScientificName>Homo sapiens</ScientificName>
        <Rank>species</Rank>
        <OtherNames><GenbankCommonName>human</GenbankCommonName></OtherNames>
        <LineageEx>
          <Taxon><TaxId>2759</TaxId><ScientificName>Eukaryota</ScientificName><Rank>superkingdom</Rank></Taxon>
          <Taxon><TaxId>9604</TaxId><ScientificName>Hominidae</ScientificName><Rank>family</Rank></Taxon>
          <Taxon><TaxId>9605</TaxId><ScientificName>Homo</ScientificName><Rank>genus</Rank></Taxon>
        </LineageEx>
      </Taxon>
    </TaxaSet>
    """
    parsed = parse_taxonomy_xml(xml)
    assert 9606 in parsed
    assert parsed[9606].scientific_name == "Homo sapiens"
    assert parsed[9606].common_name == "human"
    assert parsed[9606].lineage[-1].taxid == 9606

    human = TaxonRecord(9606, "Homo sapiens", "human", "species", _HUMAN_LIN)
    chimp = TaxonRecord(9598, "Pan troglodytes", "chimpanzee", "species", _CHIMP_LIN)
    synth = TaxonRecord(
        32630,
        "synthetic construct",
        None,
        "no rank",
        [
            LineageNode(28384, "no rank", "other sequences"),
            LineageNode(32630, "no rank", "synthetic construct"),
        ],
    )
    lca, shared = compute_lca([human, chimp, synth])
    assert lca is not None
    assert lca.name == "Hominidae"
    assert lca.rank == "family"
    assert len(shared) == 3

    assert extract_species_hint_from_title("PREDICTED: Pan troglodytes TP53 mRNA") == "Pan troglodytes"


def test_confirmed_species_with_3_method_concordance() -> None:
    blast = BlastSearchResult(
        status="matched",
        database="nt",
        database_version="2.16",
        query_length=40,
        hits=[
            BlastHit("NM_000546.6", "Homo sapiens TP53", 99.5, 100.0, 1e-25, 120.0, "+", 1, 40),
            BlastHit("NM_011640.3", "Mus musculus Trp53", 95.2, 100.0, 1e-18, 95.0, "+", 1, 40),
        ],
    )
    tax = _FakeTaxonomy(
        {
            "NM_000546.6": TaxonRecord(9606, "Homo sapiens", "human", "species", _HUMAN_LIN),
            "NM_011640.3": TaxonRecord(10090, "Mus musculus", "house mouse", "species", _MOUSE_LIN),
        },
        segments={"NM_000546.6": "REF_HUMAN", "NM_011640.3": "REF_MOUSE"},
    )
    d_enc = _FakeEncoder(
        "DNABERT-2",
        3,
        {"QUERY": [1.0, 0.0, 0.0], "REF_HUMAN": [0.99, 0.1, 0.0], "REF_MOUSE": [0.4, 0.9, 0.0]},
    )
    n_enc = _FakeEncoder(
        "NT-500M",
        4,
        {"QUERY": [1.0, 0.0, 0.0, 0.0], "REF_HUMAN": [0.98, 0.2, 0.0, 0.0], "REF_MOUSE": [0.3, 0.9, 0.0, 0.0]},
    )

    out = identify_species(
        query_sequence="QUERY",
        blast_result=blast,
        user_organism="Homo sapiens",
        taxonomy_adapter=tax,
        dna_encoder=d_enc,
        nt_encoder=n_enc,
    )
    assert out["status"] == "confirmed_species"
    assert out["confidence_level"] == "high"
    assert out["detected_name"] == "Homo sapiens"
    assert out["detected_taxid"] == 9606
    assert out["concordance"]["agreement_count"] == 3
    assert out["concordance"]["method_count"] == 3
    assert out["concordance"]["status"] == "concordant"
    assert out["user_organism_check"]["status"] == "match"


def test_conserved_tie_reports_lca_and_mismatch_warning() -> None:
    blast = BlastSearchResult(
        status="matched",
        database="nt",
        database_version="2.16",
        query_length=40,
        hits=[
            BlastHit("ACC_H", "Homo sapiens region", 100.0, 100.0, 1e-25, 100.0, "+", 1, 40),
            BlastHit("ACC_P", "Pan troglodytes region", 99.5, 100.0, 1e-24, 99.0, "+", 1, 40),
        ],
    )
    tax = _FakeTaxonomy(
        {
            "ACC_H": TaxonRecord(9606, "Homo sapiens", "human", "species", _HUMAN_LIN),
            "ACC_P": TaxonRecord(9598, "Pan troglodytes", "chimpanzee", "species", _CHIMP_LIN),
        }
    )
    out = identify_species(
        query_sequence="ATGGCC",
        blast_result=blast,
        user_organism="Mus musculus",
        taxonomy_adapter=tax,
    )
    assert out["status"] == "ambiguous_tie"
    assert out["detected_name"] == "Hominidae"
    assert out["detected_rank"] == "family"
    assert len(out["tied_species"]) == 2
    assert out["user_organism_check"]["status"] == "mismatch"


def test_embedding_discordance_downgrades_confidence() -> None:
    blast = BlastSearchResult(
        status="matched",
        database="nt",
        database_version="2.16",
        query_length=40,
        hits=[
            BlastHit("ACC_H", "Homo sapiens", 99.0, 100.0, 1e-25, 120.0, "+", 1, 40),
            BlastHit("ACC_M", "Mus musculus", 95.5, 100.0, 1e-18, 95.0, "+", 1, 40),
        ],
    )
    tax = _FakeTaxonomy(
        {
            "ACC_H": TaxonRecord(9606, "Homo sapiens", "human", "species", _HUMAN_LIN),
            "ACC_M": TaxonRecord(10090, "Mus musculus", "mouse", "species", _MOUSE_LIN),
        },
        segments={"ACC_H": "REF_H", "ACC_M": "REF_M"},
    )
    d_enc = _FakeEncoder("DNABERT-2", 2, {"Q": [1.0, 0.0], "REF_H": [0.2, 0.9], "REF_M": [1.0, 0.0]})
    n_enc = _FakeEncoder("NT-500M", 2, {"Q": [1.0, 0.0], "REF_H": [0.1, 0.9], "REF_M": [0.99, 0.1]})

    out = identify_species(
        query_sequence="Q",
        blast_result=blast,
        taxonomy_adapter=tax,
        dna_encoder=d_enc,
        nt_encoder=n_enc,
    )
    assert out["status"] == "confirmed_species"
    assert out["concordance"]["status"] == "discordant"
    assert out["confidence_level"] == "moderate"


def test_close_relative_and_taxonomy_fallback_and_unidentified() -> None:
    rel_blast = BlastSearchResult(
        status="no_confident_match",
        database="nt",
        database_version="2.16",
        query_length=40,
        hits=[BlastHit("ACC_X", "Mus sp. fragment", 90.0, 85.0, 1e-12, 70.0, "+", 1, 40)],
    )
    tax_fail = _FakeTaxonomy({}, fail=True)
    rel_out = identify_species(query_sequence="ATGG", blast_result=rel_blast, taxonomy_adapter=tax_fail)
    assert rel_out["status"] == "genus_or_close_relative"
    assert rel_out["taxonomy_source"] == "blast_title_fallback"
    assert rel_out["confidence_level"] == "low"

    empty_blast = BlastSearchResult(
        status="no_hits", database="nt", database_version="2.16", query_length=40, hits=[]
    )
    unid = identify_species(query_sequence="ATGG", blast_result=empty_blast)
    assert unid["status"] == "unidentified"


def test_workflow_populates_species_card_and_mismatch_warning() -> None:
    class _StubBlast:
        def search_sequence(self, seq: str) -> BlastSearchResult:
            hit = BlastHit("ACC_H", "Homo sapiens TP53", 99.8, 100.0, 1e-25, 130.0, "+", 1, len(seq))
            return BlastSearchResult(
                status="matched",
                database="nt",
                database_version="2.16",
                query_length=len(seq),
                hits=[hit],
                top_confident_hit=hit,
            )

    tax = _FakeTaxonomy(
        {"ACC_H": TaxonRecord(9606, "Homo sapiens", "human", "species", _HUMAN_LIN)}
    )
    deps = WorkflowDependencies(blast_adapter=_StubBlast(), taxonomy_adapter=tax)
    graph = build_biomind_graph(deps)
    out = graph.invoke(
        make_initial_state(
            "res-sp-1",
            {
                "input_type": "sequence",
                "sequence": "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAG",
                "organism": "Mus musculus",
                "research_question": "What species is this DNA from?",
            },
        )
    )
    report = out["final_report"]
    assert report["species_identification"] is not None
    assert report["species_identification"]["detected_name"] == "Homo sapiens"
    assert report["species_identification"]["user_organism_check"]["status"] == "mismatch"
    assert any(c["check_name"] == "species_mismatch_check" for c in report["verification_checks"])
