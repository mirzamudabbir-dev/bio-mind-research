"""Ensembl REST API adapters (Variant Recoder & VEP) with strict assembly provenance.

Rules:
- Never guesses or silently switches between GRCh37 and GRCh38.
- Separates external failures (timeouts, 429/5xx) from invalid user input.
- Preserves raw source payload, endpoint URL, assembly, and UTC retrieval timestamp.
- Never invents clinical classifications; preserves conflicting submissions as reported.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Literal
from urllib.parse import quote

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
    validate_hgvs_syntax,
)

ASSEMBLY_BASE_URLS = {
    "GRCh38": "https://rest.ensembl.org",
    "GRCh37": "https://grch37.rest.ensembl.org",
}

AnnotationStatus = Literal["annotated", "not_found"]


@dataclass(frozen=True)
class TranscriptConsequence:
    """One transcript-level effect reported by Ensembl VEP."""

    gene_symbol: str | None
    gene_id: str | None
    transcript_id: str | None
    consequence_terms: tuple[str, ...]
    impact: str | None
    biotype: str | None
    hgvsc: str | None
    hgvsp: str | None
    amino_acids: str | None


@dataclass(frozen=True)
class ColocatedRecord:
    """Co-located database record returned by VEP (for example dbSNP / ClinVar tags)."""

    identifier: str
    clinical_significances: tuple[str, ...]
    allele_frequency: float | None
    frequencies_raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VariantAnnotationResult:
    """Provenance-tracked variant annotation result from Ensembl."""

    status: AnnotationStatus
    input_identifier: str
    source_name: str
    source_url: str
    genome_assembly: str
    chromosome: str | None
    start_position: int | None
    end_position: int | None
    allele_string: str | None
    most_severe_consequence: str | None
    transcript_consequences: list[TranscriptConsequence] = field(default_factory=list)
    colocated_records: list[ColocatedRecord] = field(default_factory=list)
    has_conflicting_clinical_records: bool = False
    retrieved_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    raw_payload: dict[str, Any] | list[Any] | None = None
    note: str = ""


def _base_url_for_assembly(genome_assembly: str) -> tuple[str, str]:
    cleaned = validate_genome_assembly(genome_assembly)
    normalized_key = {k.lower(): k for k in ASSEMBLY_BASE_URLS}.get(cleaned.lower())
    if normalized_key is None:
        supported = ", ".join(sorted(ASSEMBLY_BASE_URLS))
        raise VariantValidationError(
            f"Unsupported genome map version '{cleaned}' for Ensembl REST. "
            f"Supported: {supported}."
        )
    return normalized_key, ASSEMBLY_BASE_URLS[normalized_key]


def _extract_clin_conflict(records: list[ColocatedRecord]) -> bool:
    terms: set[str] = set()
    for rec in records:
        for sig in rec.clinical_significances:
            terms.add(sig.strip().lower())
    has_path = any("pathogenic" in t for t in terms)
    has_benign = any("benign" in t for t in terms)
    has_explicit = any("conflict" in t for t in terms)
    return has_explicit or (has_path and has_benign)


def _parse_vep_entry(
    entry: dict[str, Any],
    *,
    input_identifier: str,
    source_url: str,
    genome_assembly: str,
) -> VariantAnnotationResult:
    consequences: list[TranscriptConsequence] = []
    for tc in entry.get("transcript_consequences") or []:
        consequences.append(
            TranscriptConsequence(
                gene_symbol=tc.get("gene_symbol"),
                gene_id=tc.get("gene_id"),
                transcript_id=tc.get("transcript_id"),
                consequence_terms=tuple(tc.get("consequence_terms") or ()),
                impact=tc.get("impact"),
                biotype=tc.get("biotype"),
                hgvsc=tc.get("hgvsc"),
                hgvsp=tc.get("hgvsp"),
                amino_acids=tc.get("amino_acids"),
            )
        )

    colocated: list[ColocatedRecord] = []
    for cv in entry.get("colocated_variants") or []:
        freqs = cv.get("frequencies") or {}
        raw_af = cv.get("minor_allele_freq")
        af = float(raw_af) if isinstance(raw_af, (int, float)) else None
        colocated.append(
            ColocatedRecord(
                identifier=str(cv.get("id", "unknown")),
                clinical_significances=tuple(str(s) for s in (cv.get("clin_sig") or ())),
                allele_frequency=af,
                frequencies_raw=freqs if isinstance(freqs, dict) else {},
            )
        )

    conflict = _extract_clin_conflict(colocated)
    note = "Annotated from Ensembl VEP. Database submissions are not a clinical diagnosis."
    if conflict:
        note += " Note: conflicting clinical significance records were reported."

    return VariantAnnotationResult(
        status="annotated",
        input_identifier=input_identifier,
        source_name="Ensembl VEP",
        source_url=source_url,
        genome_assembly=genome_assembly,
        chromosome=str(entry["seq_region_name"]) if entry.get("seq_region_name") else None,
        start_position=int(entry["start"]) if isinstance(entry.get("start"), int) else None,
        end_position=int(entry["end"]) if isinstance(entry.get("end"), int) else None,
        allele_string=entry.get("allele_string"),
        most_severe_consequence=entry.get("most_severe_consequence"),
        transcript_consequences=consequences,
        colocated_records=colocated,
        has_conflicting_clinical_records=conflict,
        raw_payload=entry,
        note=note,
    )


class EnsemblVariantAdapter:
    """HTTP adapter for Ensembl Variant Recoder and VEP."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 20.0,
        max_retries: int = 2,
        http_get: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._http_get = http_get
        self._sleep = sleep_fn

    def _get_json(self, url: str, *, allow_not_found: bool = True) -> Any:
        import requests

        get_fn = self._http_get or requests.get
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                response = get_fn(url, headers=headers, timeout=self.timeout_seconds)
                status = getattr(response, "status_code", 200)
                if status == 404 and allow_not_found:
                    return None
                if status == 429 or status >= 500:
                    raise ExternalServiceError(
                        "Ensembl",
                        f"Temporary server status {status}.",
                        retryable=True,
                        status_code=status,
                    )
                if status >= 400:
                    raise ExternalServiceError(
                        "Ensembl",
                        f"Request rejected with status {status}.",
                        retryable=False,
                        status_code=status,
                    )
                try:
                    return response.json()
                except ValueError as error:
                    raise ExternalServiceError(
                        "Ensembl", f"Invalid JSON response: {error}", retryable=False
                    ) from error
            except ExternalServiceError as error:
                last_error = error
                if not error.retryable or attempt >= self.max_retries:
                    raise
            except (requests.Timeout, TimeoutError) as error:
                last_error = ExternalServiceTimeoutError("Ensembl", str(error))
                if attempt >= self.max_retries:
                    raise last_error from error
            except requests.RequestException as error:
                last_error = ExternalServiceError("Ensembl", str(error), retryable=True)
                if attempt >= self.max_retries:
                    raise last_error from error
            self._sleep(min(2**attempt, 8))
        raise ExternalServiceError("Ensembl", f"Failed after retries: {last_error}")

    def annotate_rsid(
        self, rsid: str, *, genome_assembly: str = "GRCh38", species: str = "human"
    ) -> VariantAnnotationResult:
        """Look up VEP consequences for an rsID on an explicit genome assembly."""
        clean_id = normalize_rsid(rsid)
        assembly_key, base_url = _base_url_for_assembly(genome_assembly)
        url = f"{base_url}/vep/{quote(species)}/id/{quote(clean_id)}"
        payload = self._get_json(url, allow_not_found=True)
        if not payload or not isinstance(payload, list):
            return VariantAnnotationResult(
                status="not_found",
                input_identifier=clean_id,
                source_name="Ensembl VEP",
                source_url=url,
                genome_assembly=assembly_key,
                chromosome=None,
                start_position=None,
                end_position=None,
                allele_string=None,
                most_severe_consequence=None,
                raw_payload=payload if isinstance(payload, (dict, list)) else None,
                note=f"No Ensembl VEP record found for '{clean_id}' on {assembly_key}.",
            )
        return _parse_vep_entry(
            payload[0],
            input_identifier=clean_id,
            source_url=url,
            genome_assembly=assembly_key,
        )

    def annotate_hgvs(
        self, hgvs: str, *, genome_assembly: str, species: str = "human"
    ) -> VariantAnnotationResult:
        """Look up VEP consequences for an HGVS expression on an explicit genome assembly."""
        clean_hgvs = validate_hgvs_syntax(hgvs)
        assembly_key, base_url = _base_url_for_assembly(genome_assembly)
        url = f"{base_url}/vep/{quote(species)}/hgvs/{quote(clean_hgvs, safe='')}"
        payload = self._get_json(url, allow_not_found=True)
        if not payload or not isinstance(payload, list):
            return VariantAnnotationResult(
                status="not_found",
                input_identifier=clean_hgvs,
                source_name="Ensembl VEP",
                source_url=url,
                genome_assembly=assembly_key,
                chromosome=None,
                start_position=None,
                end_position=None,
                allele_string=None,
                most_severe_consequence=None,
                raw_payload=payload if isinstance(payload, (dict, list)) else None,
                note=f"No Ensembl VEP record found for '{clean_hgvs}' on {assembly_key}.",
            )
        return _parse_vep_entry(
            payload[0],
            input_identifier=clean_hgvs,
            source_url=url,
            genome_assembly=assembly_key,
        )

    def annotate_genomic_coordinate(
        self,
        *,
        chromosome: str,
        position: int,
        reference_allele: str,
        alternate_allele: str,
        genome_assembly: str,
        species: str = "human",
    ) -> VariantAnnotationResult:
        """Look up VEP consequences for a coordinate variant (assembly required)."""
        if position < 1:
            raise VariantValidationError("position must be 1 or greater.")
        clean_chr = normalize_chromosome(chromosome)
        clean_ref = validate_allele(reference_allele, label="reference allele")
        clean_alt = validate_allele(alternate_allele, label="alternate allele")
        if clean_ref == clean_alt:
            raise VariantValidationError("Reference and alternate alleles must differ.")
        assembly_key, base_url = _base_url_for_assembly(genome_assembly)

        end_pos = position + len(clean_ref) - 1
        region = f"{clean_chr}:{position}-{end_pos}:1/{clean_alt}"
        input_label = f"{clean_chr}:{position}:{clean_ref}>{clean_alt}"
        url = f"{base_url}/vep/{quote(species)}/region/{quote(region, safe=':,-/')}"

        payload = self._get_json(url, allow_not_found=True)
        if not payload or not isinstance(payload, list):
            return VariantAnnotationResult(
                status="not_found",
                input_identifier=input_label,
                source_name="Ensembl VEP",
                source_url=url,
                genome_assembly=assembly_key,
                chromosome=clean_chr,
                start_position=position,
                end_position=end_pos,
                allele_string=f"{clean_ref}/{clean_alt}",
                most_severe_consequence=None,
                raw_payload=payload if isinstance(payload, (dict, list)) else None,
                note=f"No Ensembl VEP record found for '{input_label}' on {assembly_key}.",
            )
        return _parse_vep_entry(
            payload[0],
            input_identifier=input_label,
            source_url=url,
            genome_assembly=assembly_key,
        )

    def recode_variant(
        self, identifier: str, *, genome_assembly: str, species: str = "human"
    ) -> dict[str, Any] | None:
        """Normalize a variant ID via Ensembl Variant Recoder, keeping raw response."""
        cleaned = identifier.strip()
        if not cleaned:
            raise VariantValidationError("Variant identifier cannot be empty.")
        assembly_key, base_url = _base_url_for_assembly(genome_assembly)
        url = f"{base_url}/variant_recoder/{quote(species)}/{quote(cleaned, safe='')}"
        payload = self._get_json(url, allow_not_found=True)
        if payload is None:
            return None
        return {
            "source_name": "Ensembl Variant Recoder",
            "source_url": url,
            "genome_assembly": assembly_key,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "raw_payload": payload,
        }
