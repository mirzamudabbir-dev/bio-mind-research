"""Optional Google DeepMind AlphaGenome API adapter (non-commercial research use only).

Terms & safety requirements (https://alphagenome.google/terms):
- Free API is strictly for NON-COMMERCIAL research use only.
- Outputs must NOT be used to train other machine learning models.
- Strictly molecular/functional framing — NOT clinical diagnosis or medical advice.
- Requires explicit GRCh38 human coordinates and ALPHAGENOME_API_KEY.
- Never silently guesses GRCh37 or makes unauthenticated RPCs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from biomind.bioinformatics.errors import ExternalServiceError
from biomind.bioinformatics.variants.validator import (
    normalize_chromosome,
    validate_allele,
)

ALPHAGENOME_TERMS_URL = "https://alphagenome.google/terms"
ALPHAGENOME_API_PORTAL = "https://alphagenome.google/api"

AlphaGenomeStatus = Literal["annotated", "unconfigured", "unsupported_assembly", "error"]


@dataclass(frozen=True)
class AlphaGenomeResult:
    """Provenance-tracked AlphaGenome regulatory variant signal."""

    status: AlphaGenomeStatus
    input_identifier: str
    genome_assembly: str
    source_name: str = "AlphaGenome API (v2)"
    source_url: str = ALPHAGENOME_TERMS_URL
    scores: list[dict[str, Any]] = field(default_factory=list)
    retrieved_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    note: str = (
        "Non-commercial research use only (https://alphagenome.google/terms). "
        "Molecular/functional regulatory prediction — NOT a clinical diagnosis "
        "and NOT permitted for training other ML models."
    )


class AlphaGenomeAdapter:
    """Optional client wrapper around the official `alphagenome` Python SDK (v2)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 30.0,
        client_factory: Any = None,
    ) -> None:
        self._api_key = (
            api_key if api_key is not None else os.environ.get("ALPHAGENOME_API_KEY", "").strip()
        )
        self.timeout_seconds = timeout_seconds
        self._client_factory = client_factory

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def score_grch38_variant(
        self,
        *,
        chromosome: str,
        position: int,
        reference_allele: str,
        alternate_allele: str,
        genome_assembly: str,
        condition: str = "UBERON:0000178_CL:0001054",
    ) -> AlphaGenomeResult:
        """Score a human GRCh38 variant using AlphaGenome v2 RNA_SEQ variant scorer."""
        clean_chr = normalize_chromosome(chromosome)
        clean_ref = validate_allele(reference_allele, label="reference allele")
        clean_alt = validate_allele(alternate_allele, label="alternate allele")
        label = f"chr{clean_chr}:{position}:{clean_ref}>{clean_alt}"

        if genome_assembly.strip().upper() != "GRCH38":
            return AlphaGenomeResult(
                status="unsupported_assembly",
                input_identifier=label,
                genome_assembly=genome_assembly,
                note=(
                    f"AlphaGenome v2 live scoring requires GRCh38 human coordinates; "
                    f"skipped '{genome_assembly}' without guessing."
                ),
            )

        if not self.is_configured:
            return AlphaGenomeResult(
                status="unconfigured",
                input_identifier=label,
                genome_assembly="GRCh38",
                note=(
                    "ALPHAGENOME_API_KEY is not set. Register for a free non-commercial key "
                    f"at {ALPHAGENOME_API_PORTAL} and add it to Modal secret 'biomind-env' "
                    "(non-commercial research only; not for ML training or clinical use)."
                ),
            )

        try:
            if self._client_factory is not None:
                raw_scores = self._client_factory(
                    variant_str=label,
                    condition=condition,
                    api_key=self._api_key,
                    timeout=self.timeout_seconds,
                )
            else:
                from alphagenome.data import genome
                from alphagenome.models.v2 import dna_client, variant_scorers

                client = dna_client.create(self._api_key, timeout=self.timeout_seconds)
                variant = genome.Variant.from_str(label)
                interval = variant.reference_interval.resize(dna_client.SEQUENCE_LENGTH_1MB)
                scores = client.score_variant(
                    interval=interval,
                    variant=variant,
                    condition=condition,
                    variant_scorers=[variant_scorers.RECOMMENDED_VARIANT_SCORERS["RNA_SEQ"]],
                )
                df = variant_scorers.tidy_scores(scores, stringify_objects=True)
                raw_scores = df.head(10).to_dict(orient="records")
        except ImportError as error:
            raise ExternalServiceError(
                "AlphaGenome",
                f"Optional package 'alphagenome>=2.1.0' is not installed: {error}",
                retryable=False,
            ) from error
        except Exception as error:
            raise ExternalServiceError(
                "AlphaGenome", f"AlphaGenome API call failed: {error}", retryable=True
            ) from error

        return AlphaGenomeResult(
            status="annotated",
            input_identifier=label,
            genome_assembly="GRCh38",
            scores=list(raw_scores or []),
        )
