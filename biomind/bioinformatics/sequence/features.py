"""Deterministic molecular-biology feature extraction for DNA sequences.

Pure Python, zero external dependencies, zero hallucinated annotations:
- Exact nucleotide counts, GC/AT content, skews, purine/pyrimidine ratio.
- Rough melting temperature (Tm) estimate (Wallace for <=14 bp; Marmur-Doty >14 bp).
- Shannon entropy, 3-mer / 6-mer diversity, CpG observed/expected ratio, homopolymer runs.
- Binned sliding-window GC% & CpG profile for sparkline visualization.
- Canonical IUPAC regulatory motif scan (sequence matches only, NOT confirmed binding sites).
- 6-frame open reading frame (ORF) scan with standard genetic code translation preview.
"""

from __future__ import annotations

import math
import re
from typing import Any

# Standard NCBI genetic code (Table 1)
_CODON_TABLE: dict[str, str] = {
    "TTT": "F", "TTC": "F", "TTA": "L", "TTG": "L",
    "TCT": "S", "TCC": "S", "TCA": "S", "TCG": "S",
    "TAT": "Y", "TAC": "Y", "TAA": "*", "TAG": "*",
    "TGT": "C", "TGC": "C", "TGA": "*", "TGG": "W",
    "CTT": "L", "CTC": "L", "CTA": "L", "CTG": "L",
    "CCT": "P", "CCC": "P", "CCA": "P", "CCG": "P",
    "CAT": "H", "CAC": "H", "CAA": "Q", "CAG": "Q",
    "CGT": "R", "CGC": "R", "CGA": "R", "CGG": "R",
    "ATT": "I", "ATC": "I", "ATA": "I", "ATG": "M",
    "ACT": "T", "ACC": "T", "ACA": "T", "ACG": "T",
    "AAT": "N", "AAC": "N", "AAA": "K", "AAG": "K",
    "AGT": "S", "AGC": "S", "AGA": "R", "AGG": "R",
    "GTT": "V", "GTC": "V", "GTA": "V", "GTG": "V",
    "GCT": "A", "GCC": "A", "GCA": "A", "GCG": "A",
    "GAT": "D", "GAC": "D", "GAA": "E", "GAG": "E",
    "GGT": "G", "GGC": "G", "GGA": "G", "GGG": "G",
}

_STOP_CODONS = frozenset({"TAA", "TAG", "TGA"})
_COMPLEMENT = str.maketrans("ACGTN", "TGCAN")

# Canonical regulatory / structural motifs (IUPAC expanded to regex)
_MOTIF_SPECS: tuple[tuple[str, str, str, str, bool], ...] = (
    # (name, regex, category, description, scan_both_strands)
    ("TATA box", r"TATA[AT]A[AT]", "core_promoter", "Core RNA Pol II promoter motif", True),
    ("CAAT box", r"GG[CT]CAATCT", "core_promoter", "Upstream promoter enhancer element", True),
    ("GC box (Sp1)", r"GGGCGG", "core_promoter", "Sp1-like GC-rich promoter binding site", True),
    ("Initiator (Inr)", r"[CT]{2}A[ACGT][AT][CT]{2}", "core_promoter", "Transcription start-site motif", False),
    ("Kozak consensus", r"[AG]CCATGG", "translation", "Eukaryotic translation initiation context", False),
    ("E-box", r"CA[ACGT]{2}TG", "enhancer_tf", "bHLH transcription factor binding motif", False),
    ("Poly-A signal", r"A[AT]TAAA", "polyadenylation", "mRNA cleavage/polyadenylation signal", False),
    ("Start codon (ATG)", r"ATG", "codon", "Translation start codon (in any frame)", False),
    ("Stop codon", r"T(?:AA|AG|GA)", "codon", "Translation stop codon (in any frame)", False),
)


def reverse_complement(seq: str) -> str:
    """Return the reverse complement of an uppercase A/C/G/T/N sequence."""
    return seq.translate(_COMPLEMENT)[::-1]


def _translate_dna(seq: str, max_aa: int = 40) -> str:
    aa: list[str] = []
    limit = min(len(seq) - (len(seq) % 3), max_aa * 3)
    for i in range(0, limit, 3):
        codon = seq[i : i + 3]
        aa.append(_CODON_TABLE.get(codon, "X"))
    return "".join(aa)


def _shannon_entropy(counts: dict[str, int]) -> float:
    total = sum(counts[b] for b in ("A", "C", "G", "T"))
    if total == 0:
        return 0.0
    ent = 0.0
    for b in ("A", "C", "G", "T"):
        if counts[b] > 0:
            p = counts[b] / total
            ent -= p * math.log2(p)
    return round(ent, 4)


def _kmer_diversity(seq: str, k: int) -> float | None:
    if len(seq) < k:
        return None
    kmers = [seq[i : i + k] for i in range(len(seq) - k + 1)]
    valid = [km for km in kmers if "N" not in km]
    if not valid:
        return None
    return round(len(set(valid)) / len(valid), 4)


def _estimate_tm_c(counts: dict[str, int], length: int) -> tuple[float | None, str]:
    acgt = counts["A"] + counts["C"] + counts["G"] + counts["T"]
    if acgt == 0:
        return None, "unavailable"
    gc = counts["G"] + counts["C"]
    at = counts["A"] + counts["T"]
    if acgt <= 14:
        return round(float(2 * at + 4 * gc), 1), "Wallace rule (short oligo ≤14 bp)"
    tm = 64.9 + 41.0 * (gc - 16.4) / acgt
    return round(max(0.0, tm), 1), "Salt-adjusted Marmur-Doty estimate (fragment)"


def _find_homopolymers(seq: str, min_len: int = 5, limit: int = 8) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for match in re.finditer(r"(A|C|G|T)\1{" + str(min_len - 1) + r",}", seq):
        runs.append(
            {
                "base": match.group(1),
                "start_pos": match.start() + 1,
                "end_pos": match.end(),
                "length": match.end() - match.start(),
            }
        )
    runs.sort(key=lambda r: (-r["length"], r["start_pos"]))
    return runs[:limit]


def _build_gc_profile(seq: str, max_bins: int = 24) -> list[dict[str, Any]]:
    n = len(seq)
    if n == 0:
        return []
    num_bins = min(max_bins, max(1, n // 10 if n >= 20 else n))
    bin_size = n / num_bins
    bins: list[dict[str, Any]] = []
    for i in range(num_bins):
        s = int(round(i * bin_size))
        e = n if i == num_bins - 1 else int(round((i + 1) * bin_size))
        if e <= s:
            continue
        sub = seq[s:e]
        gc = sub.count("G") + sub.count("C")
        known = len(sub) - sub.count("N")
        gc_pct = round(100.0 * gc / known, 1) if known > 0 else 0.0
        bins.append(
            {
                "bin_index": len(bins),
                "start_pos": s + 1,
                "end_pos": e,
                "length_bp": len(sub),
                "gc_pct": gc_pct,
                "cpg_count": sub.count("CG"),
            }
        )
    return bins


def _scan_motifs(seq: str, *, max_examples_per_motif: int = 6) -> dict[str, Any]:
    summary: list[dict[str, Any]] = []
    matches: list[dict[str, Any]] = []
    rc_seq = reverse_complement(seq)
    n = len(seq)

    for name, pattern, category, description, both_strands in _MOTIF_SPECS:
        rx = re.compile(pattern)
        found: list[dict[str, Any]] = []
        for m in rx.finditer(seq):
            found.append(
                {
                    "motif": name,
                    "category": category,
                    "strand": "+",
                    "start_pos": m.start() + 1,
                    "end_pos": m.end(),
                    "matched_seq": m.group(0),
                }
            )
        if both_strands:
            for m in rx.finditer(rc_seq):
                orig_start = n - m.end() + 1
                orig_end = n - m.start()
                found.append(
                    {
                        "motif": name,
                        "category": category,
                        "strand": "-",
                        "start_pos": orig_start,
                        "end_pos": orig_end,
                        "matched_seq": m.group(0),
                    }
                )
        if found:
            found.sort(key=lambda x: (x["start_pos"], x["strand"]))
            summary.append(
                {
                    "motif": name,
                    "category": category,
                    "description": description,
                    "count": len(found),
                    "first_pos": found[0]["start_pos"],
                }
            )
            # Keep detailed coordinate list compact for non-trivial regulatory motifs
            if category != "codon":
                matches.extend(found[:max_examples_per_motif])

    matches.sort(key=lambda x: (x["start_pos"], x["motif"]))
    return {
        "summary": summary,
        "hits": matches[:30],
        "regulatory_hit_count": sum(s["count"] for s in summary if s["category"] != "codon"),
        "note": (
            "Canonical IUPAC motif matches only — sequence presence does not confirm "
            "protein binding, promoter activity, or gene expression."
        ),
    }


def _find_orfs(seq: str, *, min_bp: int = 30, limit: int = 5) -> list[dict[str, Any]]:
    n = len(seq)
    effective_min = min_bp if n >= 60 else 9
    orfs: list[dict[str, Any]] = []
    strands = (("+", seq), ("-", reverse_complement(seq)))

    for strand, s in strands:
        for frame_offset in (0, 1, 2):
            frame_label = f"{strand}{frame_offset + 1}"
            i = frame_offset
            while i + 3 <= len(s):
                if s[i : i + 3] == "ATG":
                    j = i + 3
                    found_stop = False
                    while j + 3 <= len(s):
                        codon = s[j : j + 3]
                        if codon in _STOP_CODONS:
                            end_idx = j + 3
                            orf_len = end_idx - i
                            if orf_len >= effective_min:
                                if strand == "+":
                                    g_start, g_end = i + 1, end_idx
                                else:
                                    g_start, g_end = n - end_idx + 1, n - i
                                orf_seq = s[i:end_idx]
                                aa_len = (orf_len // 3) - 1
                                orfs.append(
                                    {
                                        "strand": strand,
                                        "frame": frame_label,
                                        "start_pos": g_start,
                                        "end_pos": g_end,
                                        "length_bp": orf_len,
                                        "length_aa": aa_len,
                                        "protein_preview": _translate_dna(orf_seq, max_aa=40),
                                        "has_stop_codon": True,
                                    }
                                )
                            i = end_idx
                            found_stop = True
                            break
                        j += 3
                    if not found_stop:
                        break
                else:
                    i += 3

    orfs.sort(key=lambda o: (-o["length_bp"], o["start_pos"]))
    return orfs[:limit]


def analyze_dna_sequence(sequence: str) -> dict[str, Any]:
    """Compute comprehensive deterministic sequence features for report enrichment."""
    seq = re.sub(r"\s+", "", str(sequence or "")).upper()
    n = len(seq)
    if n == 0:
        return {}

    counts = {b: seq.count(b) for b in ("A", "C", "G", "T", "N")}
    known = n - counts["N"]
    pct = {
        b: round(100.0 * counts[b] / n, 2)
        for b in ("A", "C", "G", "T", "N")
    }
    gc_count = counts["G"] + counts["C"]
    at_count = counts["A"] + counts["T"]
    gc_pct = round(100.0 * gc_count / known, 2) if known > 0 else 0.0
    at_pct = round(100.0 * at_count / known, 2) if known > 0 else 0.0
    gc_skew = round((counts["G"] - counts["C"]) / gc_count, 4) if gc_count > 0 else 0.0
    at_skew = round((counts["A"] - counts["T"]) / at_count, 4) if at_count > 0 else 0.0
    purine_pct = round(100.0 * (counts["A"] + counts["G"]) / known, 2) if known > 0 else 0.0
    pyrimidine_pct = round(100.0 * (counts["C"] + counts["T"]) / known, 2) if known > 0 else 0.0

    entropy = _shannon_entropy(counts)
    if entropy < 1.35:
        complexity_tier = "Low / Repetitive"
    elif entropy < 1.85:
        complexity_tier = "Moderate"
    else:
        complexity_tier = "High / Balanced"

    cpg_count = seq.count("CG")
    cpg_expected = (counts["C"] * counts["G"]) / known if known > 0 else 0.0
    cpg_oe = round(cpg_count / cpg_expected, 3) if cpg_expected > 0 else 0.0
    cpg_island_like = bool(n >= 200 and gc_pct >= 50.0 and cpg_oe >= 0.6)
    cpg_enriched_short = bool(n < 200 and gc_pct >= 50.0 and cpg_oe >= 0.6 and cpg_count >= 3)

    tm_c, tm_method = _estimate_tm_c(counts, n)
    motifs = _scan_motifs(seq)
    orfs = _find_orfs(seq)
    homopolymers = _find_homopolymers(seq)
    gc_profile = _build_gc_profile(seq)
    k3_div = _kmer_diversity(seq, 3)
    k6_div = _kmer_diversity(seq, 6)

    # Plain-language interpretation of deterministic sequence properties
    parts = [
        f"{n:,} bp sequence with {gc_pct:.1f}% GC content ({at_pct:.1f}% AT)"
        + (f" and {counts['N']} ambiguous 'N' base(s)." if counts["N"] else "."),
        f"Shannon entropy is {entropy:.2f}/2.00 bits ({complexity_tier.lower()} composition).",
    ]
    if cpg_island_like:
        parts.append(
            f"Meets CpG-island-like heuristic criteria (GC ≥ 50%, CpG O/E = {cpg_oe:.2f} ≥ 0.60, length ≥ 200 bp)."
        )
    elif cpg_enriched_short:
        parts.append(
            f"CpG-enriched short fragment (CpG O/E = {cpg_oe:.2f}, GC {gc_pct:.1f}%, {cpg_count} CpG sites; shorter than 200 bp standard CpG-island threshold)."
        )
    else:
        parts.append(f"CpG observed/expected ratio is {cpg_oe:.2f} ({cpg_count} CpG dinucleotides).")

    if motifs["regulatory_hit_count"] > 0:
        reg_names = [
            f"{m['motif']} (×{m['count']})"
            for m in motifs["summary"]
            if m["category"] != "codon"
        ][:4]
        parts.append(f"Sequence motifs detected: {', '.join(reg_names)}.")
    if orfs:
        top = orfs[0]
        parts.append(
            f"Longest complete ATG→Stop ORF: {top['length_bp']} bp ({top['length_aa']} aa) on frame {top['frame']} ({top['start_pos']}–{top['end_pos']})."
        )

    return {
        "length_bp": n,
        "base_counts": counts,
        "base_pct": pct,
        "gc_content_pct": gc_pct,
        "at_content_pct": at_pct,
        "gc_skew": gc_skew,
        "at_skew": at_skew,
        "purine_pct": purine_pct,
        "pyrimidine_pct": pyrimidine_pct,
        "estimated_tm_c": tm_c,
        "tm_method": tm_method,
        "shannon_entropy_bits": entropy,
        "complexity_tier": complexity_tier,
        "kmer_diversity_3mer": k3_div,
        "kmer_diversity_6mer": k6_div,
        "cpg_count": cpg_count,
        "cpg_expected": round(cpg_expected, 2),
        "cpg_obs_exp_ratio": cpg_oe,
        "cpg_island_like": cpg_island_like,
        "cpg_enriched_short": cpg_enriched_short,
        "homopolymer_runs": homopolymers,
        "gc_profile": gc_profile,
        "regulatory_motifs": motifs,
        "orfs": orfs,
        "plain_language_summary": " ".join(parts),
        "note": (
            "All composition, motif, and ORF calculations are deterministic sequence "
            "measurements only; they do not establish gene function or clinical significance."
        ),
    }
