"""Unit tests for DNABERT-2 token-aware windowing and wrapper safeguards."""

import pytest

from biomind.models.dna import build_token_aware_windows
from biomind.models.dna.dnabert2 import _vector_metrics


class _OffsetTokenizer:
    """Fake tokenizer that splits DNA into 4-letter tokens with offset mappings."""

    def __call__(self, text: str, add_special_tokens: bool = False, return_offsets_mapping: bool = False):
        tokens = [text[i : i + 4] for i in range(0, len(text), 4)]
        data = {"input_ids": list(range(len(tokens)))}
        if return_offsets_mapping:
            data["offset_mapping"] = [(i, min(i + 4, len(text))) for i in range(0, len(text), 4)]
        return data


class _NoOffsetTokenizer:
    """Fake tokenizer without offset mapping to exercise the safe fallback path."""

    def __call__(self, text: str, add_special_tokens: bool = False, return_offsets_mapping: bool = False):
        tokens = [text[i : i + 4] for i in range(0, len(text), 4)]
        return {"input_ids": list(range(len(tokens)))}


def test_short_sequence_stays_single_window() -> None:
    tok = _OffsetTokenizer()
    windows = build_token_aware_windows("atgc" * 5, tok, max_tokens=10, overlap_tokens=2)
    assert len(windows) == 1
    assert windows[0].start_pos == 1
    assert windows[0].end_pos == 20
    assert windows[0].sequence == "ATGC" * 5
    assert windows[0].token_count == 5


def test_long_sequence_offset_windows_preserve_positions_and_overlap() -> None:
    tok = _OffsetTokenizer()
    seq = "ACGT" * 20  # 80 chars = 20 tokens
    windows = build_token_aware_windows(seq, tok, max_tokens=8, overlap_tokens=2)

    assert len(windows) == 3
    assert windows[0].start_pos == 1 and windows[0].end_pos == 32
    assert windows[1].start_pos == 25 and windows[1].end_pos == 56
    assert windows[2].start_pos == 49 and windows[2].end_pos == 80
    assert all(w.token_count <= 8 for w in windows)
    # Every slice matches the original string at its exact 1-based positions
    for w in windows:
        assert seq[w.start_pos - 1 : w.end_pos] == w.sequence


def test_fallback_windows_never_exceed_token_limit() -> None:
    tok = _NoOffsetTokenizer()
    seq = "ACGT" * 20  # 80 chars = 20 tokens
    windows = build_token_aware_windows(seq, tok, max_tokens=6, overlap_tokens=1)
    assert len(windows) > 1
    assert all(w.token_count <= 6 for w in windows)
    assert windows[0].start_pos == 1
    assert windows[-1].end_pos == len(seq)


def test_invalid_window_settings_rejected() -> None:
    tok = _OffsetTokenizer()
    with pytest.raises(ValueError, match="overlap_tokens"):
        build_token_aware_windows("ACGT" * 5, tok, max_tokens=8, overlap_tokens=8)
    with pytest.raises(ValueError, match="strand"):
        build_token_aware_windows("ACGT" * 5, tok, strand="x")


def test_vector_metrics_identical_vectors() -> None:
    cos, l2 = _vector_metrics([1.0, 0.0, 0.0], [1.0, 0.0, 0.0])
    assert cos == pytest.approx(1.0)
    assert l2 == pytest.approx(0.0)
