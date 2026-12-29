"""Deterministic pairwise and multi-sequence DNA comparison utilities.

Pure-Python, zero extra dependencies:
- Computes per-sequence composition stats (length, GC%, AT%, base counts, SHA-256).
- Detects exact identity and exact reverse-complement identity.
- Runs global Needleman-Wunsch alignment within a bounded DP cell budget
  (falling back cleanly to positional/k-mer comparison for very long sequences).
- Summarizes similarities, differences, conserved runs, identical groups, and
  an N x N identity matrix across 2 or more sequences.

Safety rule:
- These are deterministic sequence-level measurements only. They do not imply
  clinical significance, pathogenicity, or taxonomic certainty on their own.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from biomind.bioinformatics.sequence import parse_dna_sequence

AlignmentMethod = Literal[
    "exact_match",
    "global_needleman_wunsch",
    "positional_and_kmer",
    "kmer_jaccard",
]

_COMPLEMENT_TABLE = str.maketrans("ACGTNacgtn", "TGCANtgcan")
DEFAULT_MAX_DP_CELLS = 400_000
DEFAULT_PREVIEW_LIMIT = 600
DEFAULT_MAX_DIFFS = 100


def reverse_complement(sequence: str) -> str:
    """Return the reverse complement of a DNA string supporting A, C, G, T, N."""
    return sequence.translate(_COMPLEMENT_TABLE)[::-1]


def _kmer_set(sequence: str, k: int) -> set[str]:
    if len(sequence) < k or k <= 0:
        return set()
    return {sequence[i : i + k] for i in range(len(sequence) - k + 1)}


def compute_kmer_jaccard(seq_a: str, seq_b: str, k: int = 9) -> float:
    """Return Jaccard overlap (%) between unique k-mers of two sequences."""
    eff_k = min(k, len(seq_a), len(seq_b))
    if eff_k < 1:
        return 0.0
    set_a = _kmer_set(seq_a, eff_k)
    set_b = _kmer_set(seq_b, eff_k)
    union = len(set_a | set_b)
    if union == 0:
        return 0.0
    return round((len(set_a & set_b) / union) * 100.0, 2)


@dataclass(frozen=True)
class SequenceDetail:
    """Per-DNA metadata and nucleotide composition statistics."""

    index: int
    label: str
    organism: str | None
    genome_assembly: str | None
    sequence_format: str
    fasta_header: str | None
    length: int
    checksum_sha256: str
    base_counts: dict[str, int]
    gc_content_pct: float
    at_content_pct: float
    contains_unknown_bases: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SequenceDifference:
    """One substitution, insertion, or deletion between sequence A and sequence B."""

    diff_type: Literal["substitution", "insertion", "deletion"]
    pos_a: int | None
    pos_b: int | None
    base_a: str
    base_b: str
    alignment_pos: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ConservedRun:
    """Longest contiguous identical stretch between two sequences."""

    length: int
    start_a: int | None
    start_b: int | None
    sequence_preview: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PairwiseComparison:
    """Structured comparison metrics and diff preview for one pair of DNA sequences."""

    index_a: int
    index_b: int
    label_a: str
    label_b: str
    alignment_method: AlignmentMethod
    is_identical: bool
    is_reverse_complement_identical: bool
    identity_pct: float
    gap_excluded_identity_pct: float | None
    kmer_jaccard_pct: float
    aligned_length: int
    matches: int
    mismatches: int
    gaps: int
    insertions_in_b: int
    deletions_in_b: int
    length_diff: int
    gc_diff_pct: float
    longest_common_run: ConservedRun | None
    total_differences: int
    differences: list[SequenceDifference] = field(default_factory=list)
    differences_truncated: bool = False
    aligned_a_preview: str | None = None
    match_line_preview: str | None = None
    aligned_b_preview: str | None = None
    alignment_truncated: bool = False
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "longest_common_run": (
                self.longest_common_run.to_dict() if self.longest_common_run else None
            ),
            "differences": [d.to_dict() for d in self.differences],
        }


@dataclass(frozen=True)
class MultiSequenceComparisonResult:
    """Complete deterministic comparison result across 2 or more DNA sequences."""

    sequence_count: int
    all_identical: bool
    any_identical_pair: bool
    any_reverse_complement_match: bool
    distinct_sequence_count: int
    identical_groups: list[list[str]]
    sequences: list[SequenceDetail]
    pairwise: list[PairwiseComparison]
    similarity_matrix: list[list[float]]
    most_similar_pair: dict[str, Any] | None
    most_divergent_pair: dict[str, Any] | None
    equal_length: bool
    length_min: int
    length_max: int
    gc_min_pct: float
    gc_max_pct: float
    conserved_columns_count: int | None
    variable_columns_count: int | None
    conserved_positions_pct: float | None
    variable_positions: list[dict[str, Any]] = field(default_factory=list)
    variable_positions_truncated: bool = False
    shared_kmer_jaccard_pct: float | None = None
    summary_verdict: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "sequence_count": self.sequence_count,
            "all_identical": self.all_identical,
            "any_identical_pair": self.any_identical_pair,
            "any_reverse_complement_match": self.any_reverse_complement_match,
            "distinct_sequence_count": self.distinct_sequence_count,
            "identical_groups": self.identical_groups,
            "sequences": [s.to_dict() for s in self.sequences],
            "pairwise": [p.to_dict() for p in self.pairwise],
            "similarity_matrix": self.similarity_matrix,
            "most_similar_pair": self.most_similar_pair,
            "most_divergent_pair": self.most_divergent_pair,
            "equal_length": self.equal_length,
            "length_min": self.length_min,
            "length_max": self.length_max,
            "gc_min_pct": self.gc_min_pct,
            "gc_max_pct": self.gc_max_pct,
            "conserved_columns_count": self.conserved_columns_count,
            "variable_columns_count": self.variable_columns_count,
            "conserved_positions_pct": self.conserved_positions_pct,
            "variable_positions": self.variable_positions,
            "variable_positions_truncated": self.variable_positions_truncated,
            "shared_kmer_jaccard_pct": self.shared_kmer_jaccard_pct,
            "summary_verdict": self.summary_verdict,
        }


def compute_sequence_detail(
    index: int,
    *,
    label: str,
    normalized_sequence: str,
    checksum_sha256: str,
    sequence_format: str = "raw",
    fasta_header: str | None = None,
    organism: str | None = None,
    genome_assembly: str | None = None,
) -> SequenceDetail:
    """Compute base composition and GC/AT percentages for one normalized DNA string."""
    counts = {
        "A": normalized_sequence.count("A"),
        "C": normalized_sequence.count("C"),
        "G": normalized_sequence.count("G"),
        "T": normalized_sequence.count("T"),
        "N": normalized_sequence.count("N"),
    }
    known = counts["A"] + counts["C"] + counts["G"] + counts["T"]
    gc_pct = round(((counts["G"] + counts["C"]) / known) * 100.0, 2) if known > 0 else 0.0
    at_pct = round(((counts["A"] + counts["T"]) / known) * 100.0, 2) if known > 0 else 0.0
    return SequenceDetail(
        index=index,
        label=label,
        organism=organism,
        genome_assembly=genome_assembly,
        sequence_format=sequence_format,
        fasta_header=fasta_header,
        length=len(normalized_sequence),
        checksum_sha256=checksum_sha256,
        base_counts=counts,
        gc_content_pct=gc_pct,
        at_content_pct=at_pct,
        contains_unknown_bases=counts["N"] > 0,
    )


def _needleman_wunsch_align(
    seq_a: str,
    seq_b: str,
    *,
    match_score: int = 2,
    mismatch_penalty: int = -1,
    gap_penalty: int = -2,
) -> tuple[str, str]:
    """Perform exact deterministic global alignment using Needleman-Wunsch."""
    m = len(seq_a)
    n = len(seq_b)
    stride = n + 1

    # Direction codes: 0 = diagonal (match/mismatch), 1 = up (gap in B), 2 = left (gap in A)
    trace = bytearray((m + 1) * stride)
    prev = [j * gap_penalty for j in range(stride)]
    for j in range(1, stride):
        trace[j] = 2

    for i in range(1, m + 1):
        curr = [0] * stride
        curr[0] = i * gap_penalty
        row_offset = i * stride
        trace[row_offset] = 1
        ch_a = seq_a[i - 1]
        for j in range(1, stride):
            ch_b = seq_b[j - 1]
            diag = prev[j - 1] + (match_score if ch_a == ch_b else mismatch_penalty)
            up = prev[j] + gap_penalty
            left = curr[j - 1] + gap_penalty
            # Deterministic tie-break: diagonal >= up >= left
            if diag >= up and diag >= left:
                curr[j] = diag
                trace[row_offset + j] = 0
            elif up >= left:
                curr[j] = up
                trace[row_offset + j] = 1
            else:
                curr[j] = left
                trace[row_offset + j] = 2
        prev = curr

    aln_a: list[str] = []
    aln_b: list[str] = []
    i, j = m, n
    while i > 0 or j > 0:
        direction = trace[i * stride + j]
        if i > 0 and j > 0 and direction == 0:
            aln_a.append(seq_a[i - 1])
            aln_b.append(seq_b[j - 1])
            i -= 1
            j -= 1
        elif i > 0 and (j == 0 or direction == 1):
            aln_a.append(seq_a[i - 1])
            aln_b.append("-")
            i -= 1
        else:
            aln_a.append("-")
            aln_b.append(seq_b[j - 1])
            j -= 1

    aln_a.reverse()
    aln_b.reverse()
    return "".join(aln_a), "".join(aln_b)


def _summarize_alignment(
    aligned_a: str,
    aligned_b: str,
    *,
    max_diffs: int = DEFAULT_MAX_DIFFS,
    preview_limit: int = DEFAULT_PREVIEW_LIMIT,
) -> tuple[int, int, int, int, int, list[SequenceDifference], int, bool, ConservedRun | None, str, str, str, bool]:
    """Compute counts, diffs, longest exact match, and preview strings from aligned sequences."""
    matches = 0
    mismatches = 0
    gaps = 0
    insertions_in_b = 0
    deletions_in_b = 0
    pos_a = 0
    pos_b = 0
    diffs: list[SequenceDifference] = []
    total_diffs = 0
    match_chars: list[str] = []

    run_len = 0
    run_start_a: int | None = None
    run_start_b: int | None = None
    run_chars: list[str] = []
    best_run_len = 0
    best_run_start_a: int | None = None
    best_run_start_b: int | None = None
    best_run_seq = ""

    for aln_idx, (ca, cb) in enumerate(zip(aligned_a, aligned_b), start=1):
        if ca != "-":
            pos_a += 1
        if cb != "-":
            pos_b += 1

        if ca == cb and ca != "-":
            matches += 1
            match_chars.append("|")
            if run_len == 0:
                run_start_a = pos_a
                run_start_b = pos_b
                run_chars = [ca]
            else:
                run_chars.append(ca)
            run_len += 1
            if run_len > best_run_len:
                best_run_len = run_len
                best_run_start_a = run_start_a
                best_run_start_b = run_start_b
                best_run_seq = "".join(run_chars)
        else:
            run_len = 0
            run_chars = []
            total_diffs += 1
            if ca == "-":
                gaps += 1
                insertions_in_b += 1
                match_chars.append(" ")
                if len(diffs) < max_diffs:
                    diffs.append(
                        SequenceDifference(
                            diff_type="insertion",
                            pos_a=pos_a if pos_a > 0 else 0,
                            pos_b=pos_b,
                            base_a="-",
                            base_b=cb,
                            alignment_pos=aln_idx,
                        )
                    )
            elif cb == "-":
                gaps += 1
                deletions_in_b += 1
                match_chars.append(" ")
                if len(diffs) < max_diffs:
                    diffs.append(
                        SequenceDifference(
                            diff_type="deletion",
                            pos_a=pos_a,
                            pos_b=pos_b if pos_b > 0 else 0,
                            base_a=ca,
                            base_b="-",
                            alignment_pos=aln_idx,
                        )
                    )
            else:
                mismatches += 1
                match_chars.append(".")
                if len(diffs) < max_diffs:
                    diffs.append(
                        SequenceDifference(
                            diff_type="substitution",
                            pos_a=pos_a,
                            pos_b=pos_b,
                            base_a=ca,
                            base_b=cb,
                            alignment_pos=aln_idx,
                        )
                    )

    longest = (
        ConservedRun(
            length=best_run_len,
            start_a=best_run_start_a,
            start_b=best_run_start_b,
            sequence_preview=(
                best_run_seq if len(best_run_seq) <= 80 else best_run_seq[:77] + "..."
            ),
        )
        if best_run_len > 0
        else None
    )
    match_line = "".join(match_chars)
    truncated = len(aligned_a) > preview_limit
    return (
        matches,
        mismatches,
        gaps,
        insertions_in_b,
        deletions_in_b,
        diffs,
        total_diffs,
        total_diffs > len(diffs),
        longest,
        aligned_a[:preview_limit],
        match_line[:preview_limit],
        aligned_b[:preview_limit],
        truncated,
    )


def compare_pair(
    detail_a: SequenceDetail,
    seq_a: str,
    detail_b: SequenceDetail,
    seq_b: str,
    *,
    max_dp_cells: int = DEFAULT_MAX_DP_CELLS,
    preview_limit: int = DEFAULT_PREVIEW_LIMIT,
    max_diffs: int = DEFAULT_MAX_DIFFS,
) -> PairwiseComparison:
    """Compare two normalized DNA sequences deterministically."""
    len_diff = detail_b.length - detail_a.length
    gc_diff = round(detail_b.gc_content_pct - detail_a.gc_content_pct, 2)
    is_exact = detail_a.checksum_sha256 == detail_b.checksum_sha256 and seq_a == seq_b
    is_rc = (not is_exact) and (reverse_complement(seq_a) == seq_b)
    kmer_pct = compute_kmer_jaccard(seq_a, seq_b)

    if is_exact:
        truncated = len(seq_a) > preview_limit
        preview_seq = seq_a[:preview_limit]
        longest = (
            ConservedRun(
                length=len(seq_a),
                start_a=1,
                start_b=1,
                sequence_preview=seq_a if len(seq_a) <= 80 else seq_a[:77] + "...",
            )
            if seq_a
            else None
        )
        return PairwiseComparison(
            index_a=detail_a.index,
            index_b=detail_b.index,
            label_a=detail_a.label,
            label_b=detail_b.label,
            alignment_method="exact_match",
            is_identical=True,
            is_reverse_complement_identical=False,
            identity_pct=100.0,
            gap_excluded_identity_pct=100.0,
            kmer_jaccard_pct=100.0,
            aligned_length=len(seq_a),
            matches=len(seq_a),
            mismatches=0,
            gaps=0,
            insertions_in_b=0,
            deletions_in_b=0,
            length_diff=0,
            gc_diff_pct=0.0,
            longest_common_run=longest,
            total_differences=0,
            differences=[],
            differences_truncated=False,
            aligned_a_preview=preview_seq,
            match_line_preview="|" * len(preview_seq),
            aligned_b_preview=preview_seq,
            alignment_truncated=truncated,
            note="Exact nucleotide match (100% identical, same SHA-256 fingerprint).",
        )

    dp_cells = len(seq_a) * len(seq_b)
    if dp_cells <= max_dp_cells:
        aln_a, aln_b = _needleman_wunsch_align(seq_a, seq_b)
        (
            matches,
            mismatches,
            gaps,
            ins_b,
            del_b,
            diffs,
            total_diffs,
            diffs_trunc,
            longest,
            p_a,
            p_m,
            p_b,
            aln_trunc,
        ) = _summarize_alignment(
            aln_a, aln_b, max_diffs=max_diffs, preview_limit=preview_limit
        )
        aln_len = len(aln_a)
        non_gap = matches + mismatches
        identity_pct = round((matches / aln_len) * 100.0, 2) if aln_len > 0 else 0.0
        gap_excl_pct = round((matches / non_gap) * 100.0, 2) if non_gap > 0 else None
        rc_note = (
            " Note: sequences are exact reverse complements of each other."
            if is_rc
            else ""
        )
        return PairwiseComparison(
            index_a=detail_a.index,
            index_b=detail_b.index,
            label_a=detail_a.label,
            label_b=detail_b.label,
            alignment_method="global_needleman_wunsch",
            is_identical=False,
            is_reverse_complement_identical=is_rc,
            identity_pct=identity_pct,
            gap_excluded_identity_pct=gap_excl_pct,
            kmer_jaccard_pct=kmer_pct,
            aligned_length=aln_len,
            matches=matches,
            mismatches=mismatches,
            gaps=gaps,
            insertions_in_b=ins_b,
            deletions_in_b=del_b,
            length_diff=len_diff,
            gc_diff_pct=gc_diff,
            longest_common_run=longest,
            total_differences=total_diffs,
            differences=diffs,
            differences_truncated=diffs_trunc,
            aligned_a_preview=p_a,
            match_line_preview=p_m,
            aligned_b_preview=p_b,
            alignment_truncated=aln_trunc,
            note=f"Global Needleman-Wunsch alignment ({identity_pct}% identity).{rc_note}",
        )

    # Large sequence fallback: avoid excessive CPU/RAM while still reporting honest metrics.
    if len(seq_a) == len(seq_b):
        (
            matches,
            mismatches,
            gaps,
            ins_b,
            del_b,
            diffs,
            total_diffs,
            diffs_trunc,
            longest,
            p_a,
            p_m,
            p_b,
            aln_trunc,
        ) = _summarize_alignment(
            seq_a, seq_b, max_diffs=max_diffs, preview_limit=preview_limit
        )
        aln_len = len(seq_a)
        identity_pct = round((matches / aln_len) * 100.0, 2) if aln_len > 0 else 0.0
        rc_note = (
            " Note: sequences are exact reverse complements of each other."
            if is_rc
            else ""
        )
        return PairwiseComparison(
            index_a=detail_a.index,
            index_b=detail_b.index,
            label_a=detail_a.label,
            label_b=detail_b.label,
            alignment_method="positional_and_kmer",
            is_identical=False,
            is_reverse_complement_identical=is_rc,
            identity_pct=identity_pct,
            gap_excluded_identity_pct=identity_pct,
            kmer_jaccard_pct=kmer_pct,
            aligned_length=aln_len,
            matches=matches,
            mismatches=mismatches,
            gaps=0,
            insertions_in_b=0,
            deletions_in_b=0,
            length_diff=0,
            gc_diff_pct=gc_diff,
            longest_common_run=longest,
            total_differences=total_diffs,
            differences=diffs,
            differences_truncated=diffs_trunc,
            aligned_a_preview=p_a,
            match_line_preview=p_m,
            aligned_b_preview=p_b,
            alignment_truncated=aln_trunc,
            note=(
                f"Sequences exceeded the global alignment DP budget ({dp_cells:,} > "
                f"{max_dp_cells:,} cells); used positional comparison and 9-mer overlap.{rc_note}"
            ),
        )

    rc_note = (
        " Note: sequences are exact reverse complements of each other."
        if is_rc
        else ""
    )
    return PairwiseComparison(
        index_a=detail_a.index,
        index_b=detail_b.index,
        label_a=detail_a.label,
        label_b=detail_b.label,
        alignment_method="kmer_jaccard",
        is_identical=False,
        is_reverse_complement_identical=is_rc,
        identity_pct=kmer_pct,
        gap_excluded_identity_pct=None,
        kmer_jaccard_pct=kmer_pct,
        aligned_length=max(len(seq_a), len(seq_b)),
        matches=0,
        mismatches=0,
        gaps=abs(len_diff),
        insertions_in_b=max(0, len_diff),
        deletions_in_b=max(0, -len_diff),
        length_diff=len_diff,
        gc_diff_pct=gc_diff,
        longest_common_run=None,
        total_differences=0,
        differences=[],
        differences_truncated=False,
        aligned_a_preview=None,
        match_line_preview=None,
        aligned_b_preview=None,
        alignment_truncated=False,
        note=(
            f"Sequences exceeded the global alignment DP budget ({dp_cells:,} > "
            f"{max_dp_cells:,} cells) and have unequal lengths; reported 9-mer Jaccard "
            f"overlap ({kmer_pct}%) as an approximate similarity signal instead of a full "
            f"base-by-base alignment.{rc_note}"
        ),
    )


def compare_dna_sequences(
    items: list[dict[str, Any]],
    *,
    max_dp_cells: int = DEFAULT_MAX_DP_CELLS,
    preview_limit: int = DEFAULT_PREVIEW_LIMIT,
    max_diffs: int = DEFAULT_MAX_DIFFS,
) -> MultiSequenceComparisonResult:
    """Compare two or more DNA sequences and summarize similarities and differences.

    Each item should contain `sequence` (or pre-normalized `normalized_sequence`),
    and optionally `label`, `sequence_format`, `fasta_header`, `organism`,
    `genome_assembly`, and `checksum_sha256`.
    """
    if len(items) < 2:
        raise ValueError("At least 2 DNA sequences are required for comparison.")

    details: list[SequenceDetail] = []
    norm_seqs: list[str] = []

    for idx, item in enumerate(items, start=1):
        raw_seq = item.get("sequence") or item.get("normalized_sequence") or ""
        if item.get("normalized_sequence") and item.get("checksum_sha256"):
            norm_seq = str(item["normalized_sequence"])
            checksum = str(item["checksum_sha256"])
            fmt = str(item.get("resolved_format") or item.get("sequence_format") or "raw")
            header = item.get("fasta_header")
        else:
            fmt_hint = str(item.get("sequence_format") or "auto")
            parsed = parse_dna_sequence(
                str(raw_seq),
                sequence_format=fmt_hint,  # type: ignore[arg-type]
                allow_unknown_n=True,
            )
            norm_seq = parsed.normalized_sequence
            checksum = parsed.checksum_sha256
            fmt = parsed.sequence_format
            header = parsed.header

        raw_label = str(item.get("label") or "").strip()
        label = raw_label or (header[:40] if header else f"Sequence {idx}")
        detail = compute_sequence_detail(
            idx,
            label=label,
            normalized_sequence=norm_seq,
            checksum_sha256=checksum,
            sequence_format=fmt,
            fasta_header=header,
            organism=item.get("organism"),
            genome_assembly=item.get("genome_assembly"),
        )
        details.append(detail)
        norm_seqs.append(norm_seq)

    n = len(details)
    # Group exact identical sequences by SHA-256 fingerprint
    groups_map: dict[str, list[str]] = defaultdict(list)
    for d in details:
        groups_map[d.checksum_sha256].append(d.label)
    identical_groups = list(groups_map.values())
    distinct_count = len(identical_groups)
    all_identical = distinct_count == 1

    # Pairwise comparisons + N x N similarity matrix
    matrix: list[list[float]] = [[0.0] * n for _ in range(n)]
    for i in range(n):
        matrix[i][i] = 100.0

    pairwise: list[PairwiseComparison] = []
    for i in range(n):
        for j in range(i + 1, n):
            comp = compare_pair(
                details[i],
                norm_seqs[i],
                details[j],
                norm_seqs[j],
                max_dp_cells=max_dp_cells,
                preview_limit=preview_limit,
                max_diffs=max_diffs,
            )
            pairwise.append(comp)
            matrix[i][j] = comp.identity_pct
            matrix[j][i] = comp.identity_pct

    any_identical_pair = any(p.is_identical for p in pairwise)
    any_rc_match = any(p.is_reverse_complement_identical for p in pairwise)

    most_similar: dict[str, Any] | None = None
    most_divergent: dict[str, Any] | None = None
    if pairwise:
        best = max(pairwise, key=lambda p: (p.identity_pct, p.kmer_jaccard_pct))
        worst = min(pairwise, key=lambda p: (p.identity_pct, p.kmer_jaccard_pct))
        most_similar = {
            "label_a": best.label_a,
            "label_b": best.label_b,
            "identity_pct": best.identity_pct,
            "alignment_method": best.alignment_method,
        }
        most_divergent = {
            "label_a": worst.label_a,
            "label_b": worst.label_b,
            "identity_pct": worst.identity_pct,
            "alignment_method": worst.alignment_method,
        }

    lengths = [d.length for d in details]
    gcs = [d.gc_content_pct for d in details]
    equal_length = len(set(lengths)) == 1

    conserved_count: int | None = None
    variable_count: int | None = None
    conserved_pct: float | None = None
    var_positions: list[dict[str, Any]] = []
    var_truncated = False

    if equal_length and lengths[0] > 0:
        seq_len = lengths[0]
        conserved = 0
        variable = 0
        for col in range(seq_len):
            bases = [s[col] for s in norm_seqs]
            if len(set(bases)) == 1:
                conserved += 1
            else:
                variable += 1
                if len(var_positions) < 50:
                    var_positions.append(
                        {
                            "position": col + 1,
                            "bases": {details[k].label: bases[k] for k in range(n)},
                        }
                    )
                else:
                    var_truncated = True
        conserved_count = conserved
        variable_count = variable
        conserved_pct = round((conserved / seq_len) * 100.0, 2)

    # Multi-sequence shared k-mer Jaccard (intersection / union across all sequences)
    min_len = min(lengths)
    eff_k = min(9, min_len)
    shared_kmer_pct: float | None = None
    if eff_k >= 1:
        kmer_sets = [_kmer_set(s, eff_k) for s in norm_seqs]
        union_all = set().union(*kmer_sets)
        inter_all = set.intersection(*kmer_sets) if kmer_sets else set()
        if union_all:
            shared_kmer_pct = round((len(inter_all) / len(union_all)) * 100.0, 2)

    if all_identical:
        verdict = (
            f"All {n} DNA sequences are 100% identical (exact nucleotide and SHA-256 match)."
        )
    elif any_rc_match and n == 2:
        verdict = (
            f"The 2 DNA sequences are NOT identical on the forward strand, "
            f"but they are exact reverse complements of each other."
        )
    elif n == 2:
        p0 = pairwise[0]
        verdict = (
            f"The 2 DNA sequences are different ({p0.identity_pct}% identity via "
            f"{p0.alignment_method.replace('_', ' ')}, "
            f"{p0.mismatches} mismatches, {p0.gaps} gaps)."
        )
    else:
        verdict = (
            f"Compared {n} DNA sequences: {distinct_count} unique sequence(s) found. "
            f"Identity ranges from {most_divergent['identity_pct']}% to "
            f"{most_similar['identity_pct']}%."
            if most_similar and most_divergent
            else f"Compared {n} DNA sequences: {distinct_count} unique sequence(s) found."
        )

    return MultiSequenceComparisonResult(
        sequence_count=n,
        all_identical=all_identical,
        any_identical_pair=any_identical_pair,
        any_reverse_complement_match=any_rc_match,
        distinct_sequence_count=distinct_count,
        identical_groups=identical_groups,
        sequences=details,
        pairwise=pairwise,
        similarity_matrix=matrix,
        most_similar_pair=most_similar,
        most_divergent_pair=most_divergent,
        equal_length=equal_length,
        length_min=min(lengths),
        length_max=max(lengths),
        gc_min_pct=min(gcs),
        gc_max_pct=max(gcs),
        conserved_columns_count=conserved_count,
        variable_columns_count=variable_count,
        conserved_positions_pct=conserved_pct,
        variable_positions=var_positions,
        variable_positions_truncated=var_truncated,
        shared_kmer_jaccard_pct=shared_kmer_pct,
        summary_verdict=verdict,
    )
