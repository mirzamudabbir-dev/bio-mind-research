"""Unit tests for DNABERT-S species reference panel and EBI HMMER + UniProt protein lookup."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from biomind.agents import build_biomind_graph, make_initial_state
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.alignment import CURATED_SPECIES_PANEL, SpeciesReferencePanel
from biomind.bioinformatics.sequence import (
    EbiHmmerProteinAdapter,
    extract_best_coding_peptides,
    parse_uniprot_entry,
)


def test_species_panel_match_ambiguous_and_out_of_panel() -> None:
    entries = [
        {
            "species": "Homo sapiens",
            "common_name": "human",
            "taxid": 9606,
            "kingdom": "Eukaryota (Animalia)",
            "gene": "BRCA1",
            "accession": "NM_007294.4",
            "embedding": [1.0, 0.0, 0.0],
        },
        {
            "species": "Mus musculus",
            "common_name": "house mouse",
            "taxid": 10090,
            "kingdom": "Eukaryota (Animalia)",
            "gene": "Trp53",
            "accession": "NM_011640.3",
            "embedding": [0.0, 1.0, 0.0],
        },
        {
            "species": "Escherichia coli",
            "common_name": "E. coli",
            "taxid": 562,
            "kingdom": "Bacteria",
            "gene": "16S rRNA",
            "accession": "NR_024570.1",
            "embedding": [0.0, 0.0, 1.0],
        },
    ]
    panel = SpeciesReferencePanel(entries, embedding_dim=3)
    assert panel.unique_species_count == 3
    assert len(CURATED_SPECIES_PANEL) >= 15

    # Clear match
    hit = panel.classify([0.99, 0.1, 0.0])
    assert hit["status"] == "panel_match"
    assert hit["top_species"] == "Homo sapiens"
    assert hit["top_taxid"] == 9606

    # Near-tie between human & mouse
    tie = panel.classify([0.707, 0.707, 0.0])
    assert tie["status"] == "ambiguous_panel_match"

    # Out of panel (low cosine similarity)
    ood = panel.classify([-1.0, -1.0, -1.0], min_similarity=0.7)
    assert ood["status"] == "out_of_panel"
    assert ood["top_species"] is None


def test_extract_coding_peptides_handles_mid_exon_and_short() -> None:
    # 90 bp continuous coding frame (30 aa, no stop codons)
    dna = "ATG" + ("GCT" * 29)
    peps = extract_best_coding_peptides(dna, min_aa=20, max_peptides=2)
    assert len(peps) >= 1
    assert len(peps[0].peptide) == 30
    assert peps[0].frame == "+1"

    # Too short -> returns empty
    assert extract_best_coding_peptides("ATG" * 10, min_aa=20) == []


def test_parse_uniprot_entry_extracts_core_fields() -> None:
    payload = {
        "primaryAccession": "P38398",
        "uniProtkbId": "BRCA1_HUMAN",
        "proteinDescription": {
            "recommendedName": {"fullName": {"value": "Breast cancer type 1 susceptibility protein"}}
        },
        "genes": [{"geneName": {"value": "BRCA1"}}],
        "organism": {
            "scientificName": "Homo sapiens",
            "commonName": "Human",
            "taxonId": 9606,
            "lineage": ["Eukaryota", "Chordata", "Mammalia", "Primates", "Homo"],
        },
        "comments": [
            {"commentType": "FUNCTION", "texts": [{"value": "E3 ubiquitin-protein ligase involved in DNA repair."}]},
            {"commentType": "SUBCELLULAR LOCATION", "subcellularLocations": [{"location": {"value": "Nucleus"}}]},
        ],
        "uniProtKBCrossReferences": [
            {"database": "GO", "id": "GO:0006281", "properties": [{"key": "GoTerm", "value": "P:DNA repair"}]},
            {"database": "Pfam", "id": "PF00533", "properties": [{"key": "EntryName", "value": "BRCT"}]},
            {"database": "InterPro", "id": "IPR001357", "properties": [{"key": "EntryName", "value": "BRCT_dom"}]},
        ],
    }
    parsed = parse_uniprot_entry(payload)
    assert parsed["uniprot_accession"] == "P38398"
    assert parsed["gene_symbols"] == ["BRCA1"]
    assert parsed["organism_name"] == "Homo sapiens"
    assert parsed["taxid"] == 9606
    assert parsed["subcellular_locations"] == ["Nucleus"]
    assert parsed["go_terms"][0]["id"] == "GO:0006281"
    assert len(parsed["domains"]) == 2


class _FakeResp:
    def __init__(self, data: dict[str, Any], status_code: int = 200) -> None:
        self._data = data
        self.status_code = status_code

    def json(self) -> dict[str, Any]:
        return self._data


def test_hmmer_adapter_polls_and_enriches_uniprot() -> None:
    poll_count = 0

    def fake_post(url: str, json: dict[str, Any], headers: dict[str, str], timeout: float):
        return _FakeResp({"results": {"uuid": "job-123", "status": "PENDING"}})

    def fake_get(url: str, headers: dict[str, str], timeout: float):
        nonlocal poll_count
        if "uniprot.org" in url:
            return _FakeResp(
                {
                    "primaryAccession": "P38398",
                    "proteinDescription": {"recommendedName": {"fullName": {"value": "BRCA1 protein"}}},
                    "genes": [{"geneName": {"value": "BRCA1"}}],
                    "organism": {"scientificName": "Homo sapiens", "taxonId": 9606, "lineage": ["Eukaryota"]},
                    "comments": [],
                    "uniProtKBCrossReferences": [],
                }
            )
        poll_count += 1
        if poll_count == 1:
            return _FakeResp({"status": "PENDING"}, status_code=202)
        return _FakeResp(
            {
                "status": "DONE",
                "results": {
                    "hits": [
                        {"accession": "P38398.2", "name": "BRCA1_HUMAN", "desc": "BRCA1", "score": 95.0, "evalue": 1e-22}
                    ]
                },
            }
        )

    adapter = EbiHmmerProteinAdapter(
        http_post=fake_post, http_get=fake_get, sleep_fn=lambda _: None
    )
    out = adapter.analyze_dna_sequence("ATG" + ("GCT" * 29))
    assert out["status"] == "matched"
    assert out["best_match"]["uniprot_accession"] == "P38398"
    assert out["best_match"]["organism_name"] == "Homo sapiens"
    assert poll_count >= 2


@dataclass
class _FakeDsEmb:
    pooled_embedding: list[float]


class _FakeDsEncoder:
    def encode_sequence(self, seq: str) -> _FakeDsEmb:
        return _FakeDsEmb([0.99, 0.1, 0.0])


class _FakeProteinAdapter:
    def analyze_dna_sequence(self, seq: str) -> dict[str, Any]:
        return {
            "status": "matched",
            "database": "UniProtKB/swissprot",
            "retrieved_at": "2026-12-29T00:00:00+00:00",
            "note": "Matched P38398.",
            "best_match": {
                "uniprot_accession": "P38398",
                "entry_name": "BRCA1_HUMAN",
                "protein_name": "Breast cancer type 1 susceptibility protein",
                "gene_symbols": ["BRCA1"],
                "organism_name": "Homo sapiens",
                "organism_common_name": "Human",
                "taxid": 9606,
                "lineage": ["Eukaryota", "Mammalia"],
                "function_summary": "DNA repair.",
                "subcellular_locations": ["Nucleus"],
                "go_terms": [{"id": "GO:0006281", "aspect": "Biological Process", "term": "DNA repair"}],
                "domains": [{"database": "Pfam", "id": "PF00533", "name": "BRCT"}],
                "uniprot_url": "https://www.uniprot.org/uniprotkb/P38398/entry",
                "evalue": 1e-22,
                "score": 95.0,
                "frame": "+1",
                "strand": "+",
                "dna_start": 1,
                "dna_end": 90,
                "peptide_len": 30,
            },
            "hits": [],
        }


def test_workflow_populates_species_panel_and_protein_analysis() -> None:
    panel = SpeciesReferencePanel(
        [
            {
                "species": "Homo sapiens",
                "common_name": "human",
                "taxid": 9606,
                "kingdom": "Eukaryota (Animalia)",
                "gene": "BRCA1",
                "accession": "NM_007294.4",
                "embedding": [1.0, 0.0, 0.0],
            }
        ],
        embedding_dim=3,
    )
    deps = WorkflowDependencies(
        dnabert_s_encoder=_FakeDsEncoder(),
        species_panel=panel,
        protein_adapter=_FakeProteinAdapter(),
    )
    graph = build_biomind_graph(deps)
    out = graph.invoke(
        make_initial_state(
            "res-spn-1",
            {
                "input_type": "sequence",
                "sequence": "ATG" + ("GCT" * 29),
                "research_question": "What species and protein is this DNA?",
            },
        )
    )
    report = out["final_report"]
    assert report["species_panel_result"]["top_species"] == "Homo sapiens"
    assert report["protein_analysis"]["best_match"]["uniprot_accession"] == "P38398"
    assert any("UniProtKB/Swiss-Prot P38398" in f for f in report["database_annotated_facts"])
    assert any("DNABERT-S curated panel" in c for c in report["computed_results"])
