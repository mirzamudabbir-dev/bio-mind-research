"""NCBI ClinVar adapter (E-utilities) with review-star mapping and conflict tracking.

Rules:
- Uses explicit genome assembly for coordinate searches (GRCh38 -> chrpos38, GRCh37 -> chrpos37).
- Never invents clinical classifications; preserves review status, stars (0-4), and conflicts.
- Separates external failures (timeouts, 429/5xx) from invalid user input.
- Preserves raw payload, ClinVar variation URL, and UTC retrieval timestamp.
"""

from __future__ import annotations

import os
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
    validate_genome_assembly,
    validate_hgvs_syntax,
)

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
CLINVAR_WEB_BASE = "https://www.ncbi.nlm.nih.gov/clinvar/variation"

ClinVarStatus = Literal["annotated", "not_found"]


def review_status_to_stars(review_status: str | None) -> int:
    """Map official NCBI ClinVar review status text to its 0-4 star rating."""
    text = (review_status or "").strip().lower()
    if not text:
        return 0
    if "practice guideline" in text:
        return 4
    if "reviewed by expert panel" in text:
        return 3
    if "multiple submitters" in text and "no conflict" in text:
        return 2
    if "conflicting" in text or "single submitter" in text:
        return 1
    return 0


def _is_conflicting(review_status: str | None, description: str | None) -> bool:
    combined = f"{review_status or ''} {description or ''}".lower()
    return "conflict" in combined


@dataclass(frozen=True)
class ClinVarRecord:
    """One normalized ClinVar variation summary."""

    variation_id: str
    accession: str | None
    title: str | None
    genes: tuple[str, ...]
    clinical_significance: str | None
    review_status: str | None
    review_stars: int
    has_conflict: bool
    last_evaluated: str | None
    traits: tuple[str, ...]
    source_url: str


@dataclass(frozen=True)
class ClinVarLookupResult:
    """Provenance-tracked ClinVar lookup result."""

    status: ClinVarStatus
    input_identifier: str
    source_name: str
    source_url: str
    genome_assembly: str | None
    records: list[ClinVarRecord] = field(default_factory=list)
    has_conflicting_clinical_records: bool = False
    retrieved_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    raw_payload: dict[str, Any] | None = None
    note: str = ""


def _parse_esummary_record(uid: str, item: dict[str, Any]) -> ClinVarRecord:
    germ = item.get("germline_classification")
    legacy = item.get("clinical_significance")
    cls_block = germ if isinstance(germ, dict) and germ else (legacy if isinstance(legacy, dict) else {})

    description = cls_block.get("description") or None
    review_status = cls_block.get("review_status") or None
    last_evaluated = cls_block.get("last_evaluated") or None
    stars = review_status_to_stars(review_status)
    conflict = _is_conflicting(review_status, description)

    genes: list[str] = []
    for g in item.get("genes") or []:
        if isinstance(g, dict) and g.get("symbol"):
            genes.append(str(g["symbol"]))

    traits: list[str] = []
    for t_entry in cls_block.get("trait_set") or []:
        if isinstance(t_entry, dict) and t_entry.get("trait_name"):
            name = str(t_entry["trait_name"]).strip()
            if name and name not in traits:
                traits.append(name)

    accession = item.get("accession")
    variation_id = str(item.get("uid") or uid)
    return ClinVarRecord(
        variation_id=variation_id,
        accession=str(accession) if accession else None,
        title=str(item["title"]) if item.get("title") else None,
        genes=tuple(genes),
        clinical_significance=str(description) if description else None,
        review_status=str(review_status) if review_status else None,
        review_stars=stars,
        has_conflict=conflict,
        last_evaluated=str(last_evaluated) if last_evaluated else None,
        traits=tuple(traits[:6]),
        source_url=f"{CLINVAR_WEB_BASE}/{variation_id}/",
    )


class ClinVarAdapter:
    """HTTP adapter for NCBI ClinVar via E-utilities (esearch + esummary)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 20.0,
        max_retries: int = 2,
        max_records: int = 5,
        http_get: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("NCBI_API_KEY", "").strip()
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.max_records = max_records
        self._http_get = http_get
        self._sleep = sleep_fn

    def _get_json(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        import requests

        get_fn = self._http_get or requests.get
        full_params = dict(params)
        if self.api_key:
            full_params["api_key"] = self.api_key
        headers = {"Accept": "application/json"}
        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                response = get_fn(
                    url, params=full_params, headers=headers, timeout=self.timeout_seconds
                )
                status = getattr(response, "status_code", 200)
                if status == 429 or status >= 500:
                    raise ExternalServiceError(
                        "ClinVar",
                        f"Temporary server status {status}.",
                        retryable=True,
                        status_code=status,
                    )
                if status >= 400:
                    raise ExternalServiceError(
                        "ClinVar",
                        f"Request rejected with status {status}.",
                        retryable=False,
                        status_code=status,
                    )
                try:
                    data = response.json()
                except ValueError as error:
                    raise ExternalServiceError(
                        "ClinVar", f"Invalid JSON response: {error}", retryable=False
                    ) from error
                if not isinstance(data, dict):
                    raise ExternalServiceError(
                        "ClinVar", "Unexpected non-object JSON payload.", retryable=False
                    )
                return data
            except ExternalServiceError as error:
                last_error = error
                if not error.retryable or attempt >= self.max_retries:
                    raise
            except (requests.Timeout, TimeoutError) as error:
                last_error = ExternalServiceTimeoutError("ClinVar", str(error))
                if attempt >= self.max_retries:
                    raise last_error from error
            except requests.RequestException as error:
                last_error = ExternalServiceError("ClinVar", str(error), retryable=True)
                if attempt >= self.max_retries:
                    raise last_error from error
            self._sleep(min(2**attempt, 8))
        raise ExternalServiceError("ClinVar", f"Failed after retries: {last_error}")

    def _lookup_term(
        self, *, term: str, input_identifier: str, genome_assembly: str | None
    ) -> ClinVarLookupResult:
        search_url = f"{EUTILS_BASE}/esearch.fcgi"
        search_data = self._get_json(
            search_url,
            {
                "db": "clinvar",
                "term": term,
                "retmax": self.max_records,
                "retmode": "json",
            },
        )
        id_list = [
            str(x)
            for x in ((search_data.get("esearchresult") or {}).get("idlist") or [])
            if str(x).isdigit()
        ][: self.max_records]

        if not id_list:
            return ClinVarLookupResult(
                status="not_found",
                input_identifier=input_identifier,
                source_name="ClinVar",
                source_url=search_url,
                genome_assembly=genome_assembly,
                raw_payload=search_data,
                note=f"No ClinVar submission found for '{input_identifier}'.",
            )

        summary_url = f"{EUTILS_BASE}/esummary.fcgi"
        summary_data = self._get_json(
            summary_url,
            {
                "db": "clinvar",
                "id": ",".join(id_list),
                "retmode": "json",
            },
        )
        result_map = summary_data.get("result") or {}
        records: list[ClinVarRecord] = []
        for uid in id_list:
            item = result_map.get(uid)
            if isinstance(item, dict):
                records.append(_parse_esummary_record(uid, item))

        if not records:
            return ClinVarLookupResult(
                status="not_found",
                input_identifier=input_identifier,
                source_name="ClinVar",
                source_url=summary_url,
                genome_assembly=genome_assembly,
                raw_payload=summary_data,
                note=f"ClinVar returned empty summary records for '{input_identifier}'.",
            )

        conflict = any(r.has_conflict for r in records)
        # Flag disagreement across distinct clinical labels across records.
        labels = {
            (r.clinical_significance or "").strip().lower()
            for r in records
            if r.clinical_significance
        }
        if any("pathogenic" in l for l in labels) and any("benign" in l for l in labels):
            conflict = True

        note = (
            "Retrieved from NCBI ClinVar. Submitted classifications and review stars "
            "are research references, not a clinical diagnosis."
        )
        if conflict:
            note += " Note: conflicting ClinVar interpretations were reported."

        return ClinVarLookupResult(
            status="annotated",
            input_identifier=input_identifier,
            source_name="ClinVar",
            source_url=records[0].source_url,
            genome_assembly=genome_assembly,
            records=records,
            has_conflicting_clinical_records=conflict,
            raw_payload=summary_data,
            note=note,
        )

    def lookup_rsid(
        self, rsid: str, *, genome_assembly: str | None = None
    ) -> ClinVarLookupResult:
        clean_id = normalize_rsid(rsid)
        asm = validate_genome_assembly(genome_assembly) if genome_assembly else None
        return self._lookup_term(
            term=f"{clean_id}[rs]", input_identifier=clean_id, genome_assembly=asm
        )

    def lookup_hgvs(
        self, hgvs: str, *, genome_assembly: str | None = None
    ) -> ClinVarLookupResult:
        clean_hgvs = validate_hgvs_syntax(hgvs)
        asm = validate_genome_assembly(genome_assembly) if genome_assembly else None
        return self._lookup_term(
            term=f'"{clean_hgvs}"', input_identifier=clean_hgvs, genome_assembly=asm
        )

    def lookup_genomic_coordinate(
        self,
        *,
        chromosome: str,
        position: int,
        genome_assembly: str,
    ) -> ClinVarLookupResult:
        if position < 1:
            raise VariantValidationError("position must be 1 or greater.")
        clean_chr = normalize_chromosome(chromosome)
        asm = validate_genome_assembly(genome_assembly)
        asm_lower = asm.lower()
        if asm_lower == "grch38":
            pos_field = "chrpos38"
            asm_label = "GRCh38"
        elif asm_lower == "grch37":
            pos_field = "chrpos37"
            asm_label = "GRCh37"
        else:
            raise VariantValidationError(
                f"Unsupported genome map version '{asm}' for ClinVar. Supported: GRCh37, GRCh38."
            )
        label = f"{clean_chr}:{position}"
        return self._lookup_term(
            term=f"{clean_chr}[chr] AND {position}[{pos_field}]",
            input_identifier=label,
            genome_assembly=asm_label,
        )
