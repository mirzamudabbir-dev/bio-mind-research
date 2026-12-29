"""Unit & end-to-end LangGraph tests for deterministic ABO/RhD blood group detection
across all four BioMind input modes (sequence, variant, combined, compare)."""

from __future__ import annotations

from biomind.agents import build_biomind_graph, make_initial_state
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.blood_group import detect_blood_group, detect_blood_group_for_comparison
from biomind.bioinformatics.sequence.features import reverse_complement


# Ensembl-verified GRCh38 '+' strand flanking contexts:
# rs8176719 (ABO exon 6, c.261delG): AGCCAGCCAAGGGGT [] ACCACGAGGACATCC
EXON6_O1_PLUS = "AGCCAGCCAAGGGGT" + "ACCACGAGGACATCC"
EXON6_NON_O_PLUS = "AGCCAGCCAAGGGGT" + "C" + "ACCACGAGGACATCC"

# rs8176747 (chr9:133255928) + rs8176746 (chr9:133255935) sit 7 bp apart on GRCh38 '+' strand
# A/O1-lineage: GACCCCCCGAAGAAC [C] CCCCCA [G] GTAGTAGAAATCGCC
EXON7_A_PLUS = "GACCCCCCGAAGAAC" + "C" + "CCCCCA" + "G" + "GTAGTAGAAATCGCC"
# B-lineage: GACCCCCCGAAGAAC [G] CCCCCA [T] GTAGTAGAAATCGCC
EXON7_B_PLUS = "GACCCCCCGAAGAAC" + "G" + "CCCCCA" + "T" + "GTAGTAGAAATCGCC"


def test_unrelated_dna_reports_not_determinable() -> None:
    res = detect_blood_group(
        input_type="sequence",
        sequence="ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTCTGAGTCAGGAAACATTTTCA",
    )
    assert res["status"] == "not_detected"
    assert res["confidence_level"] == "insufficient_evidence"
    assert res["abo_call"] == "Not determinable"
    assert res["rhd_call"] == "Not determinable"
    assert res["matched_markers"] == []


def test_sequence_mode_detects_o1_b_and_reverse_complement() -> None:
    o1 = detect_blood_group(input_type="sequence", sequence=EXON6_O1_PLUS)
    assert o1["status"] == "marker_detected"
    assert "O1 allele signal" in o1["abo_call"]
    assert o1["matched_markers"][0]["rsid"] == "rs8176719"
    assert o1["matched_markers"][0]["allele_tag"] == "O1_delG"

    # Reverse-complement transcript strand of non-O + B exon 7 haplotype
    b_hap = EXON6_NON_O_PLUS + "AAAAAA" + EXON7_B_PLUS
    b_rc = reverse_complement(b_hap)
    res_b = detect_blood_group(input_type="sequence", sequence=b_rc)
    assert res_b["status"] == "marker_detected"
    assert "B allele signal" in res_b["abo_call"]
    matched_rsids = {m["rsid"] for m in res_b["matched_markers"]}
    assert {"rs8176719", "rs8176746", "rs8176747"}.issubset(matched_rsids)
    assert all(m["strand_matched"] == "-" for m in res_b["matched_markers"])


def test_variant_mode_rsid_hgvs_and_explicit_assembly_rule() -> None:
    # rsID match
    rs = detect_blood_group(
        input_type="variant",
        variant_input={"representation": "rsid", "rsid": "rs8176719"},
    )
    assert rs["status"] == "locus_matched"
    assert rs["matched_markers"][0]["rsid"] == "rs8176719"

    # Coordinate variant WITHOUT explicit assembly must NOT silently assume GRCh37/GRCh38
    no_asm = detect_blood_group(
        input_type="variant",
        variant_input={
            "representation": "genomic",
            "chromosome": "9",
            "position": 133257521,
            "reference_allele": "T",
            "alternate_allele": "TC",
        },
        genome_assembly=None,
    )
    assert no_asm["matched_markers"] == []
    assert any("explicit genome assembly" in lim for lim in no_asm["limitations"])

    # GRCh38 exact coordinate match
    g38 = detect_blood_group(
        input_type="variant",
        variant_input={
            "representation": "genomic",
            "chromosome": "9",
            "position": 133255935,
            "reference_allele": "G",
            "alternate_allele": "T",
            "genome_assembly": "GRCh38",
        },
        genome_assembly="GRCh38",
    )
    assert g38["matched_markers"][0]["rsid"] == "rs8176746"
    assert g38["matched_markers"][0]["allele_tag"] == "B_like"

    # GRCh37 exact coordinate match
    g37 = detect_blood_group(
        input_type="variant",
        variant_input={
            "representation": "genomic",
            "chromosome": "9",
            "position": 136131315,
            "reference_allele": "C",
            "alternate_allele": "G",
            "genome_assembly": "GRCh37",
        },
        genome_assembly="GRCh37",
    )
    assert g37["matched_markers"][0]["rsid"] == "rs8176747"
    assert g37["matched_markers"][0]["allele_tag"] == "B_like"

    # RHD proxy SNP never claims definitive RhD+ or RhD-
    rhd = detect_blood_group(
        input_type="variant",
        variant_input={"representation": "rsid", "rsid": "rs590787"},
    )
    assert rhd["matched_markers"][0]["is_proxy_only"] is True
    assert "cannot confirm" in rhd["rhd_call"].lower()


def test_isbt_gene_context_detected_from_vep_annotations() -> None:
    res = detect_blood_group(
        input_type="variant",
        variant_input={"representation": "rsid", "rsid": "rs999999999"},
        variant_annotations=[
            {
                "status": "annotated",
                "source_name": "Ensembl VEP",
                "transcript_consequences": [{"gene_symbol": "FUT1"}],
            }
        ],
    )
    assert res["status"] == "gene_context_only"
    assert res["isbt_genes_detected"][0]["gene"] == "FUT1"


def test_compare_blood_group_detects_differences() -> None:
    combined, per_seq = detect_blood_group_for_comparison(
        [
            {"index": 1, "label": "Sample O1", "normalized_sequence": EXON6_O1_PLUS},
            {"index": 2, "label": "Sample B", "normalized_sequence": EXON6_NON_O_PLUS + "AAAA" + EXON7_B_PLUS},
        ]
    )
    assert len(per_seq) == 2
    assert combined["abo_call"] == "Differs across compared sequences"
    assert "O1 allele signal" in per_seq[0]["abo_call"]
    assert "B allele signal" in per_seq[1]["abo_call"]


def test_langgraph_workflow_includes_blood_group_in_all_four_modes() -> None:
    app = build_biomind_graph(WorkflowDependencies())

    requests = [
        (
            "sequence",
            {
                "input_type": "sequence",
                "sequence": EXON6_O1_PLUS + EXON7_A_PLUS,
                "sequence_format": "raw",
                "research_question": "Inspect this ABO region snippet.",
            },
        ),
        (
            "variant",
            {
                "input_type": "variant",
                "variant": {
                    "representation": "rsid",
                    "rsid": "rs8176746",
                    "genome_assembly": "GRCh38",
                },
                "research_question": "What does rs8176746 indicate?",
            },
        ),
        (
            "combined",
            {
                "input_type": "combined",
                "sequence": {
                    "sequence": EXON6_NON_O_PLUS + EXON7_A_PLUS,
                    "sequence_format": "raw",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                    "chromosome": "9",
                    "start_position": 133255882,
                    "strand": "+",
                },
                "variant": {
                    "representation": "genomic",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                    "chromosome": "9",
                    "position": 133255928,
                    "reference_allele": "C",
                    "alternate_allele": "G",
                },
                "research_question": "Does this allele change the blood group marker?",
            },
        ),
        (
            "compare",
            {
                "input_type": "compare",
                "sequences": [
                    {"label": "A-like", "sequence": EXON6_NON_O_PLUS + "TTTT" + EXON7_A_PLUS},
                    {"label": "O1-like", "sequence": EXON6_O1_PLUS + "TTTT" + EXON7_A_PLUS},
                ],
                "research_question": "Compare ABO markers between two sequences.",
            },
        ),
    ]

    for mode, payload in requests:
        out = app.invoke(make_initial_state(f"res-bg-{mode}", payload))
        report = out["final_report"]
        assert report["blood_group_detection"] is not None, f"missing in {mode}"
        assert report["blood_group_detection"]["input_type"] == mode
        assert report["executive_metrics"]["blood_group_status"] == report["blood_group_detection"]["status"]
        assert any("Blood group detection" in line for line in report["computed_results"])

        if mode == "combined":
            rva = report["blood_group_detection"]["ref_vs_alt_comparison"]
            assert rva is not None
            assert rva["changes_blood_group_signal"] is True
            assert rva["changed_markers"][0]["rsid"] == "rs8176747"

        if mode == "compare":
            assert len(report["blood_group_detection"]["sequence_results"]) == 2
            assert all(
                s.get("blood_group_detection") is not None
                for s in report["comparison_data"]["sequences"]
            )
