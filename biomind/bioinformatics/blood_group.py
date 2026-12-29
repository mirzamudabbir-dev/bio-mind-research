"""Deterministic ABO / RhD and ISBT blood group marker detection.

Scientific integrity rules:
- Pure Python, zero external network dependencies, zero LLM guessing.
- Uses Ensembl-verified GRCh38 and GRCh37 coordinates, strand-aware allele mappings,
  and exact flanking DNA contexts around canonical ABO (chr9q34.2, '-' strand) and
  RHD (chr1p36.11) loci.
- Never invents a blood group call from unrelated DNA (e.g., TP53, BRCA1, bacterial loci).
- Never silently assumes GRCh37 or GRCh38 for coordinate-based variant lookups.
- Explicitly distinguishes single-haplotype/single-variant allele signals from full
  diploid serologic phenotypes (cannot distinguish A/O from A/A without phasing/zygosity,
  and cannot confirm RhD-negative deletion from a proxy SNP alone).
- Research-support only, not clinical blood typing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from biomind.bioinformatics.sequence.features import reverse_complement


# ---------------------------------------------------------------------------
# Curated ISBT Blood Group Gene Registry (for VEP / ClinVar / BLAST / UniProt)
# ---------------------------------------------------------------------------
ISBT_BLOOD_GROUP_GENES: dict[str, tuple[str, str]] = {
    "ABO": ("ABO (001)", "ABO glycosyltransferase — A, B, and O antigens"),
    "RHD": ("Rh (004)", "RhD antigen protein (RhD-positive/negative whole-gene deletion)"),
    "RHCE": ("Rh (004)", "Rh C/c and E/e antigens"),
    "FUT1": ("H (018)", "Alpha-(1,2)-fucosyltransferase — H antigen / Bombay phenotype"),
    "FUT2": ("Secretor (SE)", "Secretor status controlling soluble ABH antigens"),
    "KEL": ("Kell (006)", "Kell blood group glycoprotein"),
    "ACKR1": ("Duffy (008)", "Duffy antigen/chemokine receptor (FY*A/FY*B)"),
    "FY": ("Duffy (008)", "Duffy antigen/chemokine receptor (FY*A/FY*B)"),
    "SLC14A1": ("Kidd (009)", "Kidd urea transporter (JK*A/JK*B)"),
    "GYPA": ("MNS (002)", "Glycophorin A (M/N antigens)"),
    "GYPB": ("MNS (002)", "Glycophorin B (S/s antigens)"),
    "BCAM": ("Lutheran (005)", "Lutheran blood group glycoprotein"),
    "SLC4A1": ("Diego (010)", "Band 3 anion exchanger (Diego / Wright antigens)"),
    "AQP1": ("Colton (015)", "Aquaporin-1 water channel"),
    "ART4": ("Dombrock (014)", "Dombrock ADP-ribosyltransferase"),
    "CD44": ("Indian (023)", "CD44 hyaluronan receptor"),
    "ERMAP": ("Scianna (013)", "Scianna erythroid membrane-associated protein"),
    "XG": ("Xg (012)", "Xg blood group glycoprotein"),
    "XK": ("Kx (019)", "Kx blood group protein"),
}


# ---------------------------------------------------------------------------
# Ensembl-Verified Canonical Blood Group Marker Panel
#
# Flanking sequences verified directly against:
#   https://rest.ensembl.org/variation/human/<rsid>
#   https://grch37.rest.ensembl.org/variation/human/<rsid>
# on the genomic forward ('+') strand.
#
# Note: Human ABO is transcribed on the reverse ('-') strand of chr9.
# GRCh38 and GRCh37 linear reference genomes carry the O1 deletion (c.261delG)
# at rs8176719, so the '+' strand insertion allele ('C') restores the intact
# non-O coding 'G' base on the ABO transcript strand.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BloodGroupMarkerSpec:
    rsid: str
    gene: str
    system: str  # "ABO" | "Rh"
    exon: str
    cdna_label: str
    protein_effect: str
    chromosome: str
    grch38_positions: tuple[int, ...]
    grch37_positions: tuple[int, ...]
    gene_strand: str  # "-" for ABO, "-" for RHD
    # Plus-strand flanking context (verified from GRCh38 Ensembl REST)
    left_flank_plus: str
    right_flank_plus: str
    # Canonical allele strings on '+' strand -> (short_tag, blood_group_meaning)
    plus_allele_map: dict[str, tuple[str, str]]
    # Substring patterns for HGVS matching (case-insensitive)
    hgvs_tokens: tuple[str, ...]
    # Optional regex overrides for flanks overlapping neighboring polymorphic sites
    left_flank_regex: str | None = None
    right_flank_regex: str | None = None
    is_proxy_only: bool = False
    max_middle_len: int = 4
    source_url: str = ""


MARKER_PANEL: tuple[BloodGroupMarkerSpec, ...] = (
    BloodGroupMarkerSpec(
        rsid="rs8176719",
        gene="ABO",
        system="ABO",
        exon="Exon 6",
        cdna_label="c.261delG",
        protein_effect="p.Thr88Profs*31 (O1 frameshift)",
        chromosome="9",
        grch38_positions=(133257521, 133257522),
        grch37_positions=(136132908, 136132909),
        gene_strand="-",
        left_flank_plus="AGCCAGCCAAGGGGT",
        right_flank_plus="ACCACGAGGACATCC",
        plus_allele_map={
            "": ("O1_delG", "Deletion present (c.261delG) — ABO*O.01 loss-of-function allele"),
            "-": ("O1_delG", "Deletion present (c.261delG) — ABO*O.01 loss-of-function allele"),
            "T": ("O1_delG", "GRCh38/37 ref anchor (c.261delG) — ABO*O.01 loss-of-function allele"),
            "C": ("non_O_G", "Intact base (c.261G, '+' strand C) — non-O allele (A or B compatible)"),
            "TC": ("non_O_G", "Insertion (c.261G, '+' strand TC) — non-O allele (A or B compatible)"),
            "G": ("non_O_G", "Intact coding base (c.261G, transcript strand) — non-O allele (A or B compatible)"),
        },
        hgvs_tokens=("c.261del", "c.261dup", "g.133257521", "g.133257522", "g.136132908", "g.136132909"),
        source_url="https://www.ensembl.org/Homo_sapiens/Variation/Explore?v=rs8176719",
    ),
    BloodGroupMarkerSpec(
        rsid="rs8176746",
        gene="ABO",
        system="ABO",
        exon="Exon 7",
        cdna_label="c.796C>A",
        protein_effect="p.Leu266Met (A vs B specificity)",
        chromosome="9",
        grch38_positions=(133255935,),
        grch37_positions=(136131322,),
        gene_strand="-",
        left_flank_plus="CGAAGAACCCCCCCA",
        right_flank_plus="GTAGTAGAAATCGCC",
        left_flank_regex="AAC[ACG]CCCCCA",  # chr9:133255928 (rs8176747) sits inside left flank
        max_middle_len=1,
        plus_allele_map={
            "G": ("A_or_O_like", "Plus-strand G (transcript c.796C, Leu266) — A or O1 lineage"),
            "T": ("B_like", "Plus-strand T (transcript c.796A, Met266) — ABO*B-associated allele"),
        },
        hgvs_tokens=("c.796c>a", "c.793c>a", "g.133255935", "g.136131322", "p.leu266met"),
        source_url="https://www.ensembl.org/Homo_sapiens/Variation/Explore?v=rs8176746",
    ),
    BloodGroupMarkerSpec(
        rsid="rs8176747",
        gene="ABO",
        system="ABO",
        exon="Exon 7",
        cdna_label="c.803G>C",
        protein_effect="p.Gly268Ala (A vs B specificity)",
        chromosome="9",
        grch38_positions=(133255928,),
        grch37_positions=(136131315,),
        gene_strand="-",
        left_flank_plus="GACCCCCCGAAGAAC",
        right_flank_plus="CCCCCAGGTAGTAGA",
        right_flank_regex="CCCCCA[AGT]GTA",  # chr9:133255935 (rs8176746) sits inside right flank
        max_middle_len=1,
        plus_allele_map={
            "C": ("A_or_O_like", "Plus-strand C (transcript c.803G, Gly268) — A or O1 lineage"),
            "G": ("B_like", "Plus-strand G (transcript c.803C, Ala268) — ABO*B-associated allele"),
        },
        hgvs_tokens=("c.803g>c", "c.800g>c", "g.133255928", "g.136131315", "p.gly268ala"),
        source_url="https://www.ensembl.org/Homo_sapiens/Variation/Explore?v=rs8176747",
    ),
    BloodGroupMarkerSpec(
        rsid="rs8176743",
        gene="ABO",
        system="ABO",
        exon="Exon 7",
        cdna_label="c.703G>A",
        protein_effect="p.Gly235Ser (A vs B specificity)",
        chromosome="9",
        grch38_positions=(133256028,),
        grch37_positions=(136131415,),
        gene_strand="-",
        left_flank_plus="TGCTTCCGTAGAAGC",
        right_flank_plus="GGGGTGCAGGGTGCC",
        max_middle_len=1,
        plus_allele_map={
            "C": ("A_or_O_like", "Plus-strand C (transcript c.703G, Gly235) — A or O1 lineage"),
            "T": ("B_like", "Plus-strand T (transcript c.703A, Ser235) — ABO*B-associated allele"),
        },
        hgvs_tokens=("c.703g>a", "g.133256028", "g.136131415", "p.gly235ser"),
        source_url="https://www.ensembl.org/Homo_sapiens/Variation/Explore?v=rs8176743",
    ),
    BloodGroupMarkerSpec(
        rsid="rs7853989",
        gene="ABO",
        system="ABO",
        exon="Exon 7",
        cdna_label="c.526C>G",
        protein_effect="p.Arg176Gly (A vs B specificity)",
        chromosome="9",
        grch38_positions=(133256205,),
        grch37_positions=(136131592,),
        gene_strand="-",
        left_flank_plus="AGCGCTTGTAGGCGC",
        right_flank_plus="CACCTCCAGCACTGA",
        max_middle_len=1,
        plus_allele_map={
            "G": ("A_or_O_like", "Plus-strand G (transcript c.526C, Arg176) — A or O1 lineage"),
            "C": ("B_like", "Plus-strand C (transcript c.526G, Gly176) — ABO*B-associated allele"),
        },
        hgvs_tokens=("c.526c>g", "g.133256205", "g.136131592", "p.arg176gly"),
        source_url="https://www.ensembl.org/Homo_sapiens/Variation/Explore?v=rs7853989",
    ),
    BloodGroupMarkerSpec(
        rsid="rs8176750",
        gene="ABO",
        system="ABO",
        exon="Exon 7",
        cdna_label="c.1061delC",
        protein_effect="p.Pro354Argfs (A2 subtype)",
        chromosome="9",
        grch38_positions=(133255670, 133255671, 133255672),
        grch37_positions=(136131057, 136131058, 136131059),
        gene_strand="-",
        left_flank_plus="CTGGCAGCCGCTCAC",
        right_flank_plus="TTCCGGACCGCCTGG",
        plus_allele_map={
            "GGG": ("A1_ref", "Reference CCC on transcript (non-deleted A1/B/O1 backbone)"),
            "GG": ("A2_delC", "Single-base deletion (c.1061delC) — ABO*A2.01 subtype signature"),
            "G": ("indel_other", "2-bp deletion at c.1061 — atypical indel; verify experimentally"),
        },
        hgvs_tokens=("c.1061del", "g.133255670", "g.136131057"),
        max_middle_len=5,
        source_url="https://www.ensembl.org/Homo_sapiens/Variation/Explore?v=rs8176750",
    ),
    BloodGroupMarkerSpec(
        rsid="rs590787",
        gene="RHD",
        system="Rh",
        exon="Intronic proxy",
        cdna_label="RHD proxy SNP",
        protein_effect="Proxy tag only (does not assay whole-gene RHD deletion)",
        chromosome="1",
        grch38_positions=(25303452,),
        grch37_positions=(25629943,),
        gene_strand="-",
        left_flank_plus="TCGGGGGAGCCAAGT",
        right_flank_plus="CCTGCCGGTAAGAAA",
        max_middle_len=1,
        plus_allele_map={
            "A": ("RHD_proxy_A", "Proxy allele A — does NOT confirm RhD-positive or RhD-negative"),
            "G": ("RHD_proxy_G", "Proxy allele G — does NOT confirm RhD-positive or RhD-negative"),
            "C": ("RHD_proxy_C", "Proxy allele C — does NOT confirm RhD-positive or RhD-negative"),
        },
        hgvs_tokens=("g.25303452", "g.25629943"),
        is_proxy_only=True,
        source_url="https://www.ensembl.org/Homo_sapiens/Variation/Explore?v=rs590787",
    ),
)

_MARKER_BY_RSID: dict[str, BloodGroupMarkerSpec] = {m.rsid.lower(): m for m in MARKER_PANEL}
_FLANK_LEN = 10  # 10 bp left + 10 bp right = 20-bp exact anchor (~1 in 10^12 random hit)
_BLOOD_GENE_RE = re.compile(
    r"\b(" + "|".join(re.escape(g) for g in sorted(ISBT_BLOOD_GROUP_GENES, key=len, reverse=True)) + r")\b"
)


def _normalize_chr(chrom: str | None) -> str:
    if not chrom:
        return ""
    c = str(chrom).strip()
    if c.lower().startswith("chr"):
        c = c[3:]
    return c.upper()


def _base_complement_str(seq: str) -> str:
    return reverse_complement(seq) if seq else ""


def _scan_sequence_for_markers(seq: str) -> list[dict[str, Any]]:
    """Scan a normalized uppercase DNA sequence on both '+' and '-' strands."""
    if not seq or len(seq) < 20:
        return []

    clean = re.sub(r"[^ACGTN]", "", seq.upper())
    rev_comp = reverse_complement(clean)
    findings: list[dict[str, Any]] = []

    for marker in MARKER_PANEL:
        left_pat = marker.left_flank_regex or re.escape(marker.left_flank_plus[-_FLANK_LEN:])
        right_pat = marker.right_flank_regex or re.escape(marker.right_flank_plus[:_FLANK_LEN])
        pattern = re.compile(
            left_pat + r"([ACGT]{0," + str(marker.max_middle_len) + r"})" + right_pat
        )

        matched_entry: dict[str, Any] | None = None
        for strand_label, haystack in (("+", clean), ("-", rev_comp)):
            m = pattern.search(haystack)
            if not m:
                continue
            observed_plus = m.group(1)
            observed_transcript = (
                reverse_complement(observed_plus)
                if marker.gene_strand == "-"
                else observed_plus
            )
            tag_info = marker.plus_allele_map.get(observed_plus)
            if tag_info is not None:
                allele_tag, allele_note = tag_info
            else:
                allele_tag = "unexpected_allele"
                allele_note = (
                    f"Observed '{observed_plus or '-'}' on '+' strand inside verified {marker.rsid} flanks "
                    "(not a canonical panel allele; verify experimentally)."
                )
            start_pos = m.start() + 1 if strand_label == "+" else len(clean) - m.end() + 1
            end_pos = m.end() if strand_label == "+" else len(clean) - m.start()
            matched_entry = {
                "rsid": marker.rsid,
                "gene": marker.gene,
                "system": marker.system,
                "exon": marker.exon,
                "cdna_label": marker.cdna_label,
                "protein_effect": marker.protein_effect,
                "source_mode": "dna_sequence",
                "matched_via": f"flanking_anchor ({strand_label} strand)",
                "strand_matched": strand_label,
                "position_in_sequence": f"{start_pos}..{end_pos}",
                "observed_plus_allele": observed_plus if observed_plus else "-",
                "observed_transcript_allele": observed_transcript if observed_transcript else "-",
                "allele_tag": allele_tag,
                "interpretation": allele_note,
                "is_proxy_only": marker.is_proxy_only,
                "source_url": marker.source_url,
            }
            break

        if matched_entry is not None:
            findings.append(matched_entry)

    return findings


def _evaluate_variant_input(
    variant_input: dict[str, Any] | None,
    genome_assembly: str | None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Match an rsID, HGVS, or genomic coordinate variant against the canonical panel."""
    if not variant_input:
        return [], []

    rep = str(variant_input.get("representation") or "").lower()
    assembly = str(variant_input.get("genome_assembly") or genome_assembly or "").strip()
    markers: list[dict[str, Any]] = []
    notes: list[str] = []

    if rep == "rsid":
        rsid = str(variant_input.get("rsid") or "").strip().lower()
        spec = _MARKER_BY_RSID.get(rsid)
        if spec is not None:
            markers.append(
                {
                    "rsid": spec.rsid,
                    "gene": spec.gene,
                    "system": spec.system,
                    "exon": spec.exon,
                    "cdna_label": spec.cdna_label,
                    "protein_effect": spec.protein_effect,
                    "source_mode": "variant_input",
                    "matched_via": f"rsID match ({spec.rsid})",
                    "strand_matched": None,
                    "position_in_sequence": None,
                    "observed_plus_allele": None,
                    "observed_transcript_allele": None,
                    "allele_tag": "locus_matched_no_genotype",
                    "interpretation": (
                        f"Matched canonical {spec.system} marker {spec.rsid} ({spec.gene} {spec.exon}, "
                        f"{spec.cdna_label} — {spec.protein_effect}). An rsID alone identifies the locus; "
                        "submit REF/ALT alleles or DNA sequence to evaluate a specific allele."
                    ),
                    "is_proxy_only": spec.is_proxy_only,
                    "source_url": spec.source_url,
                }
            )
    elif rep == "hgvs":
        hgvs_raw = str(variant_input.get("hgvs") or "").strip()
        hgvs_low = hgvs_raw.lower()
        for spec in MARKER_PANEL:
            if any(tok in hgvs_low for tok in spec.hgvs_tokens):
                markers.append(
                    {
                        "rsid": spec.rsid,
                        "gene": spec.gene,
                        "system": spec.system,
                        "exon": spec.exon,
                        "cdna_label": spec.cdna_label,
                        "protein_effect": spec.protein_effect,
                        "source_mode": "variant_input",
                        "matched_via": f"HGVS token match ({hgvs_raw})",
                        "strand_matched": None,
                        "position_in_sequence": None,
                        "observed_plus_allele": None,
                        "observed_transcript_allele": None,
                        "allele_tag": "hgvs_matched",
                        "interpretation": (
                            f"HGVS expression references canonical {spec.system} marker {spec.rsid} "
                            f"({spec.gene} {spec.exon}, {spec.cdna_label} — {spec.protein_effect})."
                        ),
                        "is_proxy_only": spec.is_proxy_only,
                        "source_url": spec.source_url,
                    }
                )
    elif rep == "genomic":
        if not assembly:
            notes.append(
                "Coordinate-based blood group marker lookup skipped because no explicit genome "
                "assembly (GRCh37 or GRCh38) was provided."
            )
            return [], notes
        chrom = _normalize_chr(variant_input.get("chromosome"))
        try:
            pos = int(variant_input.get("position"))
        except (TypeError, ValueError):
            return [], notes
        ref = str(variant_input.get("reference_allele") or "").strip().upper()
        alt = str(variant_input.get("alternate_allele") or "").strip().upper()

        for spec in MARKER_PANEL:
            if chrom != spec.chromosome:
                continue
            valid_positions = (
                spec.grch38_positions
                if assembly == "GRCh38"
                else spec.grch37_positions
                if assembly == "GRCh37"
                else ()
            )
            if pos not in valid_positions:
                continue

            alt_info = spec.plus_allele_map.get(alt)
            ref_info = spec.plus_allele_map.get(ref)
            if alt_info is not None:
                allele_tag, allele_note = alt_info
            else:
                allele_tag = "unexpected_allele"
                allele_note = (
                    f"ALT allele '{alt}' at {assembly} chr{chrom}:{pos} is outside the canonical "
                    f"allele map for {spec.rsid}."
                )
            ref_summary = ref_info[0] if ref_info else ref
            markers.append(
                {
                    "rsid": spec.rsid,
                    "gene": spec.gene,
                    "system": spec.system,
                    "exon": spec.exon,
                    "cdna_label": spec.cdna_label,
                    "protein_effect": spec.protein_effect,
                    "source_mode": "variant_input",
                    "matched_via": f"{assembly} chr{chrom}:{pos} {ref}>{alt}",
                    "strand_matched": "+",
                    "position_in_sequence": None,
                    "observed_plus_allele": alt,
                    "observed_transcript_allele": _base_complement_str(alt) if spec.gene_strand == "-" else alt,
                    "allele_tag": allele_tag,
                    "interpretation": (
                        f"REF '{ref}' ({ref_summary}) → ALT '{alt}': {allele_note}"
                    ),
                    "is_proxy_only": spec.is_proxy_only,
                    "source_url": spec.source_url,
                }
            )

    return markers, notes


def _detect_isbt_genes(
    *,
    variant_annotations: list[dict[str, Any]] | None = None,
    blast_result: dict[str, Any] | None = None,
    protein_analysis: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Identify any ISBT blood group genes present in verified DB annotations."""
    found: dict[str, dict[str, str]] = {}

    def _add(symbol: str, source: str) -> None:
        sym = symbol.upper()
        if sym in ISBT_BLOOD_GROUP_GENES and sym not in found:
            system, desc = ISBT_BLOOD_GROUP_GENES[sym]
            found[sym] = {
                "gene": sym,
                "system": system,
                "description": desc,
                "source": source,
            }

    for ann in variant_annotations or []:
        if ann.get("status") != "annotated":
            continue
        src = str(ann.get("source_name") or "Variant DB")
        for tc in ann.get("transcript_consequences") or []:
            if tc.get("gene_symbol"):
                _add(str(tc["gene_symbol"]), src)
        for rec in ann.get("clinvar_records") or []:
            for g in rec.get("genes") or []:
                _add(str(g), "ClinVar")
        for sc in ann.get("scores") or []:
            if sc.get("gene_name"):
                _add(str(sc["gene_name"]), src)

    if blast_result and blast_result.get("status") == "matched":
        top = blast_result.get("top_confident_hit") or {}
        title = str(top.get("title") or "")
        for m in _BLOOD_GENE_RE.findall(title.upper()):
            _add(m, "NCBI BLASTn")

    if protein_analysis and protein_analysis.get("status") == "matched":
        best = protein_analysis.get("best_match") or {}
        for g in best.get("gene_symbols") or []:
            _add(str(g), "UniProtKB/Swiss-Prot")

    return list(found.values())


def _infer_abo_and_rhd(
    markers: list[dict[str, Any]],
    isbt_genes: list[dict[str, str]],
) -> tuple[str, str, str, str]:
    """Synthesize conservative, honest (status, confidence, abo_call, rhd_call)."""
    abo_markers = [m for m in markers if m["system"] == "ABO"]
    rhd_markers = [m for m in markers if m["system"] == "Rh"]
    abo_tags = {m["allele_tag"] for m in abo_markers}
    has_abo_gene = any(g["gene"] == "ABO" for g in isbt_genes)
    has_rhd_gene = any(g["gene"] in {"RHD", "RHCE"} for g in isbt_genes)

    # ABO conservative inference (single allele/haplotype — never claim diploid certainty)
    if not abo_markers:
        if has_abo_gene:
            abo_call = "ABO gene locus detected (diagnostic allele unresolved)"
        else:
            abo_call = "Not determinable"
    else:
        has_o1 = "O1_delG" in abo_tags
        has_non_o = "non_O_G" in abo_tags
        has_b = "B_like" in abo_tags
        has_a_or_o = "A_or_O_like" in abo_tags
        has_a2 = "A2_delC" in abo_tags

        if has_o1:
            abo_call = "O1 allele signal (c.261delG — zygosity needed to confirm Group O)"
        elif has_non_o and has_b:
            abo_call = "B allele signal (non-O + B-defining Exon 7 variant)"
        elif has_non_o and has_a_or_o and has_a2:
            abo_call = "A2 allele signal (non-O + A-lineage + c.1061delC)"
        elif has_non_o and has_a_or_o:
            abo_call = "A-lineage allele signal (non-O + A-compatible Exon 7 variant)"
        elif has_non_o:
            abo_call = "Non-O allele signal (c.261G intact — Exon 7 needed for A vs B)"
        elif has_b:
            abo_call = "B-associated Exon 7 allele (c.261 needed to rule out O background)"
        elif has_a2:
            abo_call = "A2 subtype marker (c.1061delC — check c.261 for active allele)"
        elif has_a_or_o:
            abo_call = "A/O1-compatible Exon 7 allele (c.261 needed to distinguish A vs O)"
        else:
            abo_call = "ABO diagnostic locus matched (submit alleles to resolve)"

    # RhD conservative inference (never confirm RhD-negative from a proxy SNP alone)
    if rhd_markers:
        rhd_call = "Proxy marker detected only (cannot confirm RhD+/− without deletion/CNV assay)"
    elif has_rhd_gene:
        rhd_call = "Rh gene locus detected (RhD+/− requires whole-gene deletion/CNV assay)"
    else:
        rhd_call = "Not determinable"

    # Overall status & confidence
    has_direct_abo_allele = any(
        m["system"] == "ABO"
        and m["allele_tag"] not in {"locus_matched_no_genotype", "hgvs_matched", "unexpected_allele"}
        for m in abo_markers
    )
    if has_direct_abo_allele and (
        ("O1_delG" in abo_tags)
        or ("non_O_G" in abo_tags and ("B_like" in abo_tags or "A_or_O_like" in abo_tags))
    ):
        status = "marker_detected"
        confidence = "moderate"
    elif markers:
        status = "locus_matched"
        confidence = "low"
    elif isbt_genes:
        status = "gene_context_only"
        confidence = "low"
    else:
        status = "not_detected"
        confidence = "insufficient_evidence"

    return status, confidence, abo_call, rhd_call


def detect_blood_group(
    *,
    input_type: str,
    sequence: str | None = None,
    variant_input: dict[str, Any] | None = None,
    genome_assembly: str | None = None,
    variant_annotations: list[dict[str, Any]] | None = None,
    blast_result: dict[str, Any] | None = None,
    protein_analysis: dict[str, Any] | None = None,
    alt_sequence: str | None = None,
) -> dict[str, Any]:
    """Run deterministic ABO/RhD & ISBT blood group detection for sequence/variant/combined runs.

    Always returns a normalized dict suitable for StructuredReport.blood_group_detection.
    """
    markers: list[dict[str, Any]] = []
    limitations: list[str] = []

    if sequence:
        markers.extend(_scan_sequence_for_markers(sequence))

    var_markers, var_notes = _evaluate_variant_input(variant_input, genome_assembly)
    markers.extend(var_markers)
    limitations.extend(var_notes)

    isbt_genes = _detect_isbt_genes(
        variant_annotations=variant_annotations,
        blast_result=blast_result,
        protein_analysis=protein_analysis,
    )

    # Combined mode REF -> ALT sequence comparison (when a genomic variant maps onto the snippet)
    ref_vs_alt: dict[str, Any] | None = None
    if sequence and alt_sequence and alt_sequence != sequence:
        alt_markers = _scan_sequence_for_markers(alt_sequence)
        ref_tags = {m["rsid"]: m["allele_tag"] for m in markers if m["source_mode"] == "dna_sequence"}
        alt_tags = {m["rsid"]: m["allele_tag"] for m in alt_markers}
        changed = [
            {
                "rsid": rsid,
                "ref_tag": ref_tags.get(rsid),
                "alt_tag": alt_tags.get(rsid),
            }
            for rsid in sorted(set(ref_tags) | set(alt_tags))
            if ref_tags.get(rsid) != alt_tags.get(rsid)
        ]
        if changed or ref_tags or alt_tags:
            ref_status, _, ref_abo, _ = _infer_abo_and_rhd(
                [m for m in markers if m["source_mode"] == "dna_sequence"], []
            )
            alt_status, _, alt_abo, _ = _infer_abo_and_rhd(alt_markers, [])
            ref_vs_alt = {
                "ref_abo_signal": ref_abo,
                "alt_abo_signal": alt_abo,
                "ref_status": ref_status,
                "alt_status": alt_status,
                "changed_markers": changed,
                "changes_blood_group_signal": bool(changed),
            }

    status, confidence, abo_call, rhd_call = _infer_abo_and_rhd(markers, isbt_genes)

    # Always include clear, honest scientific caveats
    if status == "not_detected":
        summary = (
            "No canonical ABO (chr9q34.2) or RHD (chr1p36.11) diagnostic markers or ISBT blood "
            "group genes were detected in this input. Blood group cannot be determined from "
            "unrelated DNA sequences or variants."
        )
    elif status == "gene_context_only":
        gene_list = ", ".join(g["gene"] for g in isbt_genes)
        summary = (
            f"Input maps to ISBT blood group gene(s) ({gene_list}), but no canonical ABO/RHD "
            "typing allele from the curated panel was resolved. Check the primary database "
            "evidence and published allele tables (ISBT) for rare variants."
        )
    elif status == "locus_matched":
        marker_ids = ", ".join(sorted({m["rsid"] for m in markers}))
        summary = (
            f"Matched canonical blood group locus marker(s): {marker_ids}. "
            "Additional allele/genotype or exon context is required to narrow the ABO or RhD signal."
        )
    else:
        marker_ids = ", ".join(sorted({m["rsid"] for m in markers}))
        summary = (
            f"Detected canonical blood group allele signal ({abo_call}) from marker(s): "
            f"{marker_ids}. Single-locus or unphased input cannot confirm full diploid blood type."
        )

    limitations.append(
        "DNA-based ABO calls require diploid genotype data across both Exon 6 (rs8176719) and "
        "Exon 7 (rs8176746/rs8176747) to distinguish homozygous vs heterozygous states (e.g., A/O vs A/A or O/O)."
    )
    limitations.append(
        "RhD-negative blood type is most commonly caused by a whole-gene RHD deletion; "
        "single SNPs (such as rs590787) are proxy tags only and cannot replace CNV testing or serology."
    )
    limitations.append(
        "Research-support signal only — never use computational blood group inference for "
        "transfusion, transplantation, or clinical decisions."
    )

    return {
        "input_type": input_type,
        "status": status,
        "confidence_level": confidence,
        "abo_call": abo_call,
        "rhd_call": rhd_call,
        "summary": summary,
        "markers_checked_count": len(MARKER_PANEL),
        "markers_checked": [m.rsid for m in MARKER_PANEL],
        "matched_markers": markers,
        "isbt_genes_detected": isbt_genes,
        "ref_vs_alt_comparison": ref_vs_alt,
        "sequence_results": [],
        "comparison_summary": None,
        "limitations": limitations,
        "method": "Deterministic Ensembl-verified ABO/RHD marker panel + ISBT gene registry",
    }


def detect_blood_group_for_comparison(
    comparison_sequences: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run blood group detection independently on every sequence in Compare mode.

    Returns (combined_blood_group_report, per_sequence_results).
    """
    per_seq: list[dict[str, Any]] = []
    all_markers: list[dict[str, Any]] = []
    all_isbt: dict[str, dict[str, str]] = {}

    for seq_entry in comparison_sequences:
        label = str(seq_entry.get("label") or f"Sequence {seq_entry.get('index', '?')}")
        raw_seq = str(seq_entry.get("normalized_sequence") or seq_entry.get("sequence") or "")
        sp_res = detect_blood_group(
            input_type="compare",
            sequence=raw_seq,
            blast_result=seq_entry.get("blast_result"),
            protein_analysis=seq_entry.get("protein_analysis"),
        )
        per_seq.append(
            {
                "index": seq_entry.get("index"),
                "label": label,
                "status": sp_res["status"],
                "confidence_level": sp_res["confidence_level"],
                "abo_call": sp_res["abo_call"],
                "rhd_call": sp_res["rhd_call"],
                "matched_rsids": sorted({m["rsid"] for m in sp_res["matched_markers"]}),
                "isbt_genes": [g["gene"] for g in sp_res["isbt_genes_detected"]],
                "summary": sp_res["summary"],
            }
        )
        for m in sp_res["matched_markers"]:
            all_markers.append({**m, "sequence_label": label})
        for g in sp_res["isbt_genes_detected"]:
            all_isbt.setdefault(g["gene"], g)

    distinct_abo_calls = sorted({item["abo_call"] for item in per_seq})
    any_detected = any(item["status"] != "not_detected" for item in per_seq)

    if not any_detected:
        status = "not_detected"
        confidence = "insufficient_evidence"
        abo_call = "Not determinable"
        rhd_call = "Not determinable"
        comparison_summary = (
            f"Checked all {len(per_seq)} compared sequences against {len(MARKER_PANEL)} canonical "
            "ABO/RHD markers; none contained diagnostic blood group loci."
        )
        summary = comparison_summary
    elif len(distinct_abo_calls) == 1:
        status = max(
            (item["status"] for item in per_seq),
            key=lambda s: {"marker_detected": 3, "locus_matched": 2, "gene_context_only": 1, "not_detected": 0}.get(s, 0),
        )
        confidence = "moderate" if status == "marker_detected" else "low"
        abo_call = distinct_abo_calls[0]
        rhd_vals = sorted({item["rhd_call"] for item in per_seq})
        rhd_call = rhd_vals[0] if len(rhd_vals) == 1 else "Differs across sequences"
        comparison_summary = (
            f"All {len(per_seq)} compared sequences share the same blood group signal: {abo_call}."
        )
        summary = comparison_summary
    else:
        status = "marker_detected" if any(i["status"] == "marker_detected" for i in per_seq) else "locus_matched"
        confidence = "moderate" if status == "marker_detected" else "low"
        abo_call = "Differs across compared sequences"
        rhd_vals = sorted({item["rhd_call"] for item in per_seq})
        rhd_call = rhd_vals[0] if len(rhd_vals) == 1 else "Differs across sequences"
        comparison_summary = (
            f"Compared {len(per_seq)} sequences produced {len(distinct_abo_calls)} distinct blood "
            "group signals (see per-sequence breakdown below)."
        )
        summary = comparison_summary

    combined = {
        "input_type": "compare",
        "status": status,
        "confidence_level": confidence,
        "abo_call": abo_call,
        "rhd_call": rhd_call,
        "summary": summary,
        "markers_checked_count": len(MARKER_PANEL),
        "markers_checked": [m.rsid for m in MARKER_PANEL],
        "matched_markers": all_markers,
        "isbt_genes_detected": list(all_isbt.values()),
        "ref_vs_alt_comparison": None,
        "sequence_results": per_seq,
        "comparison_summary": comparison_summary,
        "limitations": [
            "DNA-based ABO calls require diploid genotype data across both Exon 6 (rs8176719) and "
            "Exon 7 (rs8176746/rs8176747) to distinguish homozygous vs heterozygous states (e.g., A/O vs A/A or O/O).",
            "RhD-negative blood type is most commonly caused by a whole-gene RHD deletion; "
            "single SNPs (such as rs590787) are proxy tags only and cannot replace CNV testing or serology.",
            "Research-support signal only — never use computational blood group inference for "
            "transfusion, transplantation, or clinical decisions.",
        ],
        "method": "Deterministic Ensembl-verified ABO/RHD marker panel + ISBT gene registry",
    }
    return combined, per_seq
