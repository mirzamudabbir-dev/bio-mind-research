"""gnomAD public GraphQL API adapter for population allele frequencies.

Rules:
- Explicit genome assembly required: GRCh38 -> gnomad_r4, GRCh37 -> gnomad_r2_1.
- Never invents population frequencies; reports not_found cleanly when absent.
- Preserves dataset version, variant ID, UTC retrieval timestamp, and raw payload.
- Explicitly notes that rarity alone does not prove disease or pathogenicity.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from biomind.bioinformatics.errors import (
    ExternalServiceError,
    ExternalServiceTimeoutError,
)
from biomind.bioinformatics.variants.validator import (
    VariantValidationError,
    normalize_chromosome,
    normalize_rsid,
    validate_allele,
    validate_genome_assembly,
)

GNOMAD_GRAPHQL_URL = "https://gnomad.broadinstitute.org/api"
GNOMAD_WEB_BASE = "https://gnomad.broadinstitute.org/variant"

ASSEMBLY_DATASETS: dict[str, tuple[str, str]] = {
    "grch38": ("GRCh38", "gnomad_r4"),
    "grch37": ("GRCh37", "gnomad_r2_1"),
}

GnomadStatus = Literal["annotated", "not_found"]

_VARIANT_QUERY = """
query BioMindVariant($variantId: String, $rsid: String, $dataset: DatasetId!) {
  variant(variantId: $variantId, rsid: $rsid, dataset: $dataset) {
    variant_id
    rsids
    chrom
    pos
    ref
    alt
    exome {
      ac
      an
      af
      homozygote_count
      populations {
        id
        ac
        an
      }
    }
    genome {
      ac
      an
      af
      homozygote_count
      populations {
        id
        ac
        an
      }
    }
  }
}
"""


@dataclass(frozen=True)
class PopulationFrequency:
    """Population-level allele count / number / frequency."""

    population_id: str
    allele_count: int
    allele_number: int
    allele_frequency: float | None


@dataclass(frozen=True)
class GnomadFrequencyResult:
    """Provenance-tracked gnomAD population frequency summary."""

    status: GnomadStatus
    input_identifier: str
    variant_id: str | None
    dataset: str
    genome_assembly: str
    source_name: str
    source_url: str
    allele_count: int | None = None
    allele_number: int | None = None
    allele_frequency: float | None = None
    homozygote_count: int | None = None
    exome_af: float | None = None
    genome_af: float | None = None
    populations: list[PopulationFrequency] = field(default_factory=list)
    retrieved_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    raw_payload: dict[str, Any] | None = None
    note: str = ""


def _dataset_for_assembly(genome_assembly: str) -> tuple[str, str]:
    cleaned = validate_genome_assembly(genome_assembly)
    pair = ASSEMBLY_DATASETS.get(cleaned.lower())
    if pair is None:
        raise VariantValidationError(
            f"Unsupported genome map version '{cleaned}' for gnomAD. Supported: GRCh37, GRCh38."
        )
    return pair


def _parse_variant_payload(
    variant: dict[str, Any],
    *,
    input_identifier: str,
    assembly_label: str,
    dataset: str,
) -> GnomadFrequencyResult:
    exome = variant.get("exome") if isinstance(variant.get("exome"), dict) else None
    genome = variant.get("genome") if isinstance(variant.get("genome"), dict) else None

    total_ac = 0
    total_an = 0
    total_hom = 0
    pop_totals: dict[str, list[int]] = {}
    has_counts = False

    for block in (exome, genome):
        if not block:
            continue
        ac = block.get("ac")
        an = block.get("an")
        hom = block.get("homozygote_count")
        if isinstance(ac, int) and isinstance(an, int):
            has_counts = True
            total_ac += ac
            total_an += an
        if isinstance(hom, int):
            total_hom += hom
        for pop in block.get("populations") or []:
            if not isinstance(pop, dict):
                continue
            pid = str(pop.get("id") or "").strip()
            p_ac = pop.get("ac")
            p_an = pop.get("an")
            if pid and isinstance(p_ac, int) and isinstance(p_an, int):
                entry = pop_totals.setdefault(pid, [0, 0])
                entry[0] += p_ac
                entry[1] += p_an

    combined_af = (total_ac / total_an) if (has_counts and total_an > 0) else None
    exome_af = float(exome["af"]) if (exome and isinstance(exome.get("af"), (int, float))) else None
    genome_af = (
        float(genome["af"]) if (genome and isinstance(genome.get("af"), (int, float))) else None
    )

    # Keep broad top-level ancestry groups (skip overall XX/XY and *_XX / *_XY duplicates).
    populations = [
        PopulationFrequency(
            population_id=pid,
            allele_count=counts[0],
            allele_number=counts[1],
            allele_frequency=(counts[0] / counts[1]) if counts[1] > 0 else None,
        )
        for pid, counts in pop_totals.items()
        if pid not in {"XX", "XY"} and not pid.endswith(("_XX", "_XY")) and counts[1] > 0
    ]
    populations.sort(key=lambda p: p.allele_number, reverse=True)

    vid = str(variant.get("variant_id") or input_identifier)
    return GnomadFrequencyResult(
        status="annotated",
        input_identifier=input_identifier,
        variant_id=vid,
        dataset=dataset,
        genome_assembly=assembly_label,
        source_name="gnomAD",
        source_url=f"{GNOMAD_WEB_BASE}/{vid}?dataset={dataset}",
        allele_count=total_ac if has_counts else None,
        allele_number=total_an if has_counts else None,
        allele_frequency=combined_af,
        homozygote_count=total_hom if has_counts else None,
        exome_af=exome_af,
        genome_af=genome_af,
        populations=populations[:8],
        raw_payload=variant,
        note=(
            f"Retrieved from gnomAD ({dataset}, {assembly_label}). "
            "Population frequency helps filter common vs. rare variants, "
            "but rarity alone does not prove pathogenicity."
        ),
    )


class GnomadAdapter:
    """HTTP GraphQL adapter for the public gnomAD API."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 20.0,
        max_retries: int = 2,
        http_post: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._http_post = http_post
        self._sleep = sleep_fn

    def _post_graphql(self, variables: dict[str, Any]) -> dict[str, Any]:
        import requests

        post_fn = self._http_post or requests.post
        body = {"query": _VARIANT_QUERY, "variables": variables}
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                response = post_fn(
                    GNOMAD_GRAPHQL_URL,
                    json=body,
                    headers=headers,
                    timeout=self.timeout_seconds,
                )
                status = getattr(response, "status_code", 200)
                if status == 429 or status >= 500:
                    raise ExternalServiceError(
                        "gnomAD",
                        f"Temporary server status {status}.",
                        retryable=True,
                        status_code=status,
                    )
                if status >= 400:
                    raise ExternalServiceError(
                        "gnomAD",
                        f"Request rejected with status {status}.",
                        retryable=False,
                        status_code=status,
                    )
                try:
                    data = response.json()
                except ValueError as error:
                    raise ExternalServiceError(
                        "gnomAD", f"Invalid JSON response: {error}", retryable=False
                    ) from error
                if not isinstance(data, dict):
                    raise ExternalServiceError(
                        "gnomAD", "Unexpected non-object GraphQL payload.", retryable=False
                    )
                return data
            except ExternalServiceError as error:
                last_error = error
                if not error.retryable or attempt >= self.max_retries:
                    raise
            except (requests.Timeout, TimeoutError) as error:
                last_error = ExternalServiceTimeoutError("gnomAD", str(error))
                if attempt >= self.max_retries:
                    raise last_error from error
            except requests.RequestException as error:
                last_error = ExternalServiceError("gnomAD", str(error), retryable=True)
                if attempt >= self.max_retries:
                    raise last_error from error
            self._sleep(min(2**attempt, 8))
        raise ExternalServiceError("gnomAD", f"Failed after retries: {last_error}")

    def _handle_response(
        self,
        data: dict[str, Any],
        *,
        input_identifier: str,
        assembly_label: str,
        dataset: str,
    ) -> GnomadFrequencyResult:
        errors = data.get("errors") or []
        variant = (data.get("data") or {}).get("variant")
        if variant is None:
            # gnomAD returns GraphQL errors like "Variant not found" for absent sites.
            err_msg = " ".join(str(e.get("message", "")) for e in errors if isinstance(e, dict))
            if err_msg and "not found" not in err_msg.lower() and "no variant" not in err_msg.lower():
                raise ExternalServiceError(
                    "gnomAD", f"GraphQL error: {err_msg}", retryable=False
                )
            return GnomadFrequencyResult(
                status="not_found",
                input_identifier=input_identifier,
                variant_id=None,
                dataset=dataset,
                genome_assembly=assembly_label,
                source_name="gnomAD",
                source_url=GNOMAD_GRAPHQL_URL,
                raw_payload=data,
                note=(
                    f"No record found for '{input_identifier}' in gnomAD "
                    f"({dataset}, {assembly_label})."
                ),
            )
        return _parse_variant_payload(
            variant,
            input_identifier=input_identifier,
            assembly_label=assembly_label,
            dataset=dataset,
        )

    def lookup_variant_id(
        self,
        *,
        chromosome: str,
        position: int,
        reference_allele: str,
        alternate_allele: str,
        genome_assembly: str,
    ) -> GnomadFrequencyResult:
        """Look up population frequencies by normalized chr-pos-ref-alt coordinate."""
        if position < 1:
            raise VariantValidationError("position must be 1 or greater.")
        clean_chr = normalize_chromosome(chromosome)
        clean_ref = validate_allele(reference_allele, label="reference allele")
        clean_alt = validate_allele(alternate_allele, label="alternate allele")
        if clean_ref == clean_alt:
            raise VariantValidationError("Reference and alternate alleles must differ.")
        assembly_label, dataset = _dataset_for_assembly(genome_assembly)
        variant_id = f"{clean_chr}-{position}-{clean_ref}-{clean_alt}"
        data = self._post_graphql({"variantId": variant_id, "dataset": dataset})
        return self._handle_response(
            data,
            input_identifier=variant_id,
            assembly_label=assembly_label,
            dataset=dataset,
        )

    def lookup_rsid(
        self, rsid: str, *, genome_assembly: str
    ) -> GnomadFrequencyResult:
        """Look up population frequencies by rsID on an explicit genome assembly."""
        clean_id = normalize_rsid(rsid)
        assembly_label, dataset = _dataset_for_assembly(genome_assembly)
        data = self._post_graphql({"rsid": clean_id, "dataset": dataset})
        return self._handle_response(
            data,
            input_identifier=clean_id,
            assembly_label=assembly_label,
            dataset=dataset,
        )
