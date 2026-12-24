"""Real-model smoke test for the reusable DnaBert2Encoder wrapper.

Run explicitly with:
    HF_HUB_OFFLINE=1 .venv/bin/python -m pytest tests/pipeline/test_dnabert2_live.py -m slow -v
"""

import math

import pytest

from biomind.models.config import DNA_EMBEDDING_DIM
from biomind.models.dna import DnaBert2Encoder


@pytest.mark.slow
def test_dnabert2_wrapper_encodes_and_compares_ref_alt() -> None:
    encoder = DnaBert2Encoder(max_tokens=16, overlap_tokens=4)

    ref_seq = "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTCTGAGTCAGGAAACATTTTCAGACCTATGGAAACTACTTCCTGAAAACAACGTTCTG"
    alt_seq = "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTCTGAGTCAGGAAACATTTTCAGACCTATGGAAACTACTTCCTGAAAACAACATTCTG"

    comparison = encoder.compare_ref_and_alt(ref_seq, alt_seq)

    assert comparison.reference.embedding_dim == DNA_EMBEDDING_DIM == 768
    assert comparison.alternate.embedding_dim == DNA_EMBEDDING_DIM == 768
    assert len(comparison.reference.pooled_embedding) == 768
    assert len(comparison.reference.windows) > 1
    assert comparison.reference.windows[0].start_pos == 1
    assert comparison.reference.windows[-1].end_pos == len(ref_seq)
    assert all(w.token_count <= 16 for w in comparison.reference.windows)
    assert math.isfinite(comparison.cosine_similarity)
    assert math.isfinite(comparison.l2_distance)
    assert "not proof of disease" in comparison.interpretation_warning.lower()
