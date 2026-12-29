"""Evidence-grounded species identification using NCBI BLASTn, Taxonomy LCA,
and reference-grounded DNABERT-2 / Nucleotide Transformer v2 500M concordance.

Scientific integrity guarantees:
- Neither DNABERT-2-117M nor NT-v2-500M ships with a trained species-classification
  head. This module NEVER fabricates standalone ML species probabilities.
- Primary taxonomic assignment comes from deterministic NCBI BLASTn hit tiers,
  official NCBI Taxonomy lineages (`taxid`), and Last Common Ancestor (LCA)
  consensus across near-tied hits.
- DNABERT-2 (768-dim) and NT-v2-500M (1024-dim) are evaluated STRICTLY in their
  own separate embedding spaces by comparing the query DNA embedding against
  fetched NCBI reference segments of the top BLASTn candidate species.
- Disagreements, conserved ties, missing taxids, and low-identity hits are
  reported explicitly as uncertainty rather than guessed.
"""

from __future__ import annotations

import math
import os
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from lxml import etree

from biomind.bioinformatics.alignment.blast import BlastHit, BlastSearchResult
from biomind.bioinformatics.errors import ExternalServiceError, ExternalServiceTimeoutError
from biomind.bioinformatics.sequence import parse_dna_sequence

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
_SPECIES_TITLE_RE = re.compile(
    r"^(?:PREDICTED:\s*)?([A-Z][a-z]+\s+(?:sp\.\s+\S+|[a-z]{2,}(?:\s+[a-z]{2,})?))"
)
_ACCESSION_RE = re.compile(r"^[A-Za-z0-9_.]+$")

SpeciesStatus = Literal[
    "confirmed_species",
    "ambiguous_tie",
    "genus_or_close_relative",
    "unidentified",
]
ConfidenceLevel = Literal["high", "moderate", "low", "uncertain"]
UserOrganismStatus = Literal[
    "match",
    "consistent_with_tie",
    "mismatch",
    "not_provided",
    "unresolved",
]


@dataclass(frozen=True)
class LineageNode:
    taxid: int | None
    rank: str
    name: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TaxonRecord:
    taxid: int
    scientific_name: str
    common_name: str | None = None
    rank: str = "no rank"
    lineage: list[LineageNode] = field(default_factory=list)


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float | None:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return None
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return None
    return round(dot / (norm_a * norm_b), 4)


def extract_species_hint_from_title(title: str) -> str | None:
    """Best-effort binomial species extraction from a BLASTn Hit_def fallback string."""
    if not title:
        return None
    cleaned = title.strip()
    m = _SPECIES_TITLE_RE.match(cleaned)
    if not m:
        return None
    candidate = m.group(1).strip()
    # Keep binomial (Genus species) when a third non-'sp.' lowercase token is a gene/region word.
    parts = candidate.split()
    if len(parts) >= 3 and parts[1] != "sp.":
        candidate = f"{parts[0]} {parts[1]}"
    return candidate


def _normalize_taxon_text(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text.strip().lower())


def parse_taxonomy_xml(xml_bytes: bytes) -> dict[int, TaxonRecord]:
    """Safely parse NCBI Taxonomy `efetch` XML into TaxonRecord entries."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    try:
        root = etree.fromstring(xml_bytes, parser=parser)
    except etree.XMLSyntaxError as error:
        raise ExternalServiceError(
            "NCBI Taxonomy", f"Malformed taxonomy XML: {error}", retryable=False
        ) from error

    records: dict[int, TaxonRecord] = {}
    for taxon in root.findall("./Taxon"):
        taxid_text = (taxon.findtext("TaxId") or "").strip()
        if not taxid_text.isdigit():
            continue
        taxid = int(taxid_text)
        sci_name = (taxon.findtext("ScientificName") or "").strip()
        rank = (taxon.findtext("Rank") or "no rank").strip()
        common_name = (taxon.findtext("OtherNames/GenbankCommonName") or "").strip() or None
        if not common_name:
            common_name = (taxon.findtext("OtherNames/CommonName") or "").strip() or None

        lineage: list[LineageNode] = []
        for node in taxon.findall("./LineageEx/Taxon"):
            n_name = (node.findtext("ScientificName") or "").strip()
            if not n_name:
                continue
            n_tid_text = (node.findtext("TaxId") or "").strip()
            n_tid = int(n_tid_text) if n_tid_text.isdigit() else None
            n_rank = (node.findtext("Rank") or "no rank").strip()
            lineage.append(LineageNode(taxid=n_tid, rank=n_rank, name=n_name))

        # Append the taxon itself as the terminal node so LCA works cleanly on identical species.
        if sci_name:
            lineage.append(LineageNode(taxid=taxid, rank=rank, name=sci_name))
            records[taxid] = TaxonRecord(
                taxid=taxid,
                scientific_name=sci_name,
                common_name=common_name,
                rank=rank,
                lineage=lineage,
            )
    return records


_SYNTHETIC_TAXIDS = frozenset({28384, 32630, 81077, 12908})  # other/synthetic/artificial/unclassified


def _is_synthetic_taxon(record: TaxonRecord) -> bool:
    if record.taxid in _SYNTHETIC_TAXIDS:
        return True
    sci_lower = record.scientific_name.lower()
    if any(tok in sci_lower for tok in ("synthetic construct", "artificial", "unclassified")):
        return True
    for node in record.lineage:
        if node.taxid in _SYNTHETIC_TAXIDS:
            return True
    return False


def compute_lca(records: list[TaxonRecord]) -> tuple[LineageNode | None, list[LineageNode]]:
    """Compute exact Last Common Ancestor (LCA) across one or more TaxonRecord lineages.

    Excludes synthetic/artificial/unclassified records when biological taxa are also present
    so a lab clone (e.g. taxid:32630) never collapses a real biological LCA to empty.
    """
    valid = [r for r in records if r.lineage]
    if not valid:
        return None, []
    biological = [r for r in valid if not _is_synthetic_taxon(r)]
    if biological:
        valid = biological
    if len(valid) == 1:
        lin = valid[0].lineage
        return lin[-1], lin

    min_len = min(len(r.lineage) for r in valid)
    shared: list[LineageNode] = []
    for idx in range(min_len):
        ref = valid[0].lineage[idx]
        matches = True
        for other in valid[1:]:
            node = other.lineage[idx]
            if ref.taxid is not None and node.taxid is not None:
                if ref.taxid != node.taxid:
                    matches = False
                    break
            elif ref.name.lower() != node.name.lower():
                matches = False
                break
        if matches:
            shared.append(ref)
        else:
            break

    if not shared:
        return None, []
    return shared[-1], shared


class NcbiTaxonomyAdapter:
    """HTTP client for NCBI Entrez E-utilities (nuccore -> taxid -> lineage + segment fetch)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        max_segment_bp: int = 2000,
        http_get: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("NCBI_API_KEY")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.max_segment_bp = max_segment_bp
        self._http_get = http_get
        self._sleep = sleep_fn

    def _get(self, endpoint: str, params: dict[str, Any]) -> Any:
        import requests

        get_fn = self._http_get or requests.get
        query = dict(params)
        query.setdefault("tool", "biomind-research")
        if self.api_key:
            query["api_key"] = self.api_key

        url = f"{EUTILS_BASE}/{endpoint}"
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = get_fn(url, params=query, timeout=self.timeout_seconds)
                status = getattr(resp, "status_code", 200)
                if status >= 500 or status == 429:
                    raise ExternalServiceError(
                        "NCBI Taxonomy",
                        f"Temporary status {status}.",
                        retryable=True,
                        status_code=status,
                    )
                if status >= 400:
                    raise ExternalServiceError(
                        "NCBI Taxonomy",
                        f"Request rejected with status {status}.",
                        retryable=False,
                        status_code=status,
                    )
                return resp
            except ExternalServiceError as error:
                last_error = error
                if not error.retryable or attempt >= self.max_retries:
                    raise
            except requests.Timeout as error:
                last_error = ExternalServiceTimeoutError("NCBI Taxonomy", str(error))
                if attempt >= self.max_retries:
                    raise last_error from error
            except TimeoutError as error:
                last_error = ExternalServiceTimeoutError("NCBI Taxonomy", str(error))
                if attempt >= self.max_retries:
                    raise last_error from error
            except requests.RequestException as error:
                last_error = ExternalServiceError("NCBI Taxonomy", str(error), retryable=True)
                if attempt >= self.max_retries:
                    raise last_error from error
            self._sleep(min(2**attempt, 6))
        raise ExternalServiceError("NCBI Taxonomy", f"Failed after retries: {last_error}")

    def resolve_accessions(self, accessions: list[str]) -> dict[str, TaxonRecord]:
        """Resolve GenBank/RefSeq nucleotide accessions into TaxonRecord lineages."""
        clean_accs = [a.strip() for a in accessions if a and _ACCESSION_RE.match(a.strip())]
        # Preserve order and deduplicate
        unique_accs = list(dict.fromkeys(clean_accs))
        if not unique_accs:
            return {}

        # Step 1: nuccore esummary -> accession -> taxid
        summary_resp = self._get(
            "esummary.fcgi",
            {"db": "nuccore", "id": ",".join(unique_accs), "retmode": "json"},
        )
        payload = summary_resp.json()
        result_map = payload.get("result") or {}
        uids = [u for u in result_map.get("uids") or [] if isinstance(u, str)]

        acc_to_taxid: dict[str, int] = {}
        for uid in uids:
            entry = result_map.get(uid) or {}
            taxid_raw = entry.get("taxid")
            if not taxid_raw:
                continue
            try:
                taxid = int(taxid_raw)
            except (TypeError, ValueError):
                continue
            caption = str(entry.get("caption") or "").strip()
            acc_ver = str(entry.get("accessionversion") or "").strip()
            if caption:
                acc_to_taxid[caption] = taxid
                acc_to_taxid[caption.split(".")[0]] = taxid
            if acc_ver:
                acc_to_taxid[acc_ver] = taxid
                acc_to_taxid[acc_ver.split(".")[0]] = taxid

        unique_taxids = sorted(set(acc_to_taxid.values()))
        if not unique_taxids:
            return {}

        # Step 2: taxonomy efetch XML -> lineage
        tax_resp = self._get(
            "efetch.fcgi",
            {"db": "taxonomy", "id": ",".join(str(t) for t in unique_taxids), "retmode": "xml"},
        )
        tax_records = parse_taxonomy_xml(tax_resp.content)

        out: dict[str, TaxonRecord] = {}
        for acc in unique_accs:
            tid = acc_to_taxid.get(acc) or acc_to_taxid.get(acc.split(".")[0])
            if tid and tid in tax_records:
                out[acc] = tax_records[tid]
        return out

    def fetch_reference_segment(
        self,
        accession: str,
        *,
        hit_from: int | None,
        hit_to: int | None,
        strand: str = "+",
    ) -> str | None:
        """Fetch the aligned reference DNA segment from NCBI nuccore (bounded length)."""
        if not accession or not _ACCESSION_RE.match(accession.strip()):
            return None
        if hit_from is None or hit_to is None:
            return None
        start = min(hit_from, hit_to)
        stop = max(hit_from, hit_to)
        if start < 1 or stop - start + 1 > self.max_segment_bp:
            return None

        ncbi_strand = "2" if strand == "-" else "1"
        resp = self._get(
            "efetch.fcgi",
            {
                "db": "nuccore",
                "id": accession.strip(),
                "seq_start": str(start),
                "seq_stop": str(stop),
                "strand": ncbi_strand,
                "rettype": "fasta",
                "retmode": "text",
            },
        )
        text = str(getattr(resp, "text", "") or "").strip()
        if not text:
            return None
        try:
            parsed = parse_dna_sequence(text, sequence_format="auto", allow_unknown_n=True)
            return parsed.normalized_sequence
        except ValueError:
            return None


def _check_user_organism(
    user_organism: str | None,
    *,
    status: SpeciesStatus,
    lca_name: str | None,
    tied_candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    raw = (user_organism or "").strip()
    if not raw:
        return {
            "provided": None,
            "status": "not_provided",
            "message": "No organism label was supplied by the user.",
        }
    if status == "unidentified" or not tied_candidates:
        return {
            "provided": raw,
            "status": "unresolved",
            "message": f"User supplied '{raw}', but database evidence was insufficient to verify it.",
        }

    norm_user = _normalize_taxon_text(raw)
    accepted_names: set[str] = set()
    for cand in tied_candidates:
        if cand.get("scientific_name"):
            accepted_names.add(_normalize_taxon_text(cand["scientific_name"]))
        if cand.get("common_name"):
            accepted_names.add(_normalize_taxon_text(cand["common_name"]))
    if lca_name:
        accepted_names.add(_normalize_taxon_text(lca_name))

    def _matches(a: str, b: str) -> bool:
        return bool(a and b and (a == b or a in b or b in a))

    if status == "confirmed_species":
        top_name = tied_candidates[0].get("scientific_name") or lca_name or "unknown"
        top_common = tied_candidates[0].get("common_name")
        if _matches(norm_user, _normalize_taxon_text(top_name)) or _matches(
            norm_user, _normalize_taxon_text(top_common)
        ):
            return {
                "provided": raw,
                "status": "match",
                "message": f"Matches detected species '{top_name}'.",
            }
        return {
            "provided": raw,
            "status": "mismatch",
            "message": (
                f"Species mismatch: user entered '{raw}', but evidence matched '{top_name}'."
            ),
        }

    if any(_matches(norm_user, name) for name in accepted_names):
        return {
            "provided": raw,
            "status": "consistent_with_tie",
            "message": (
                f"User label '{raw}' is consistent with the tied/relative candidate set "
                f"(LCA: {lca_name or 'unresolved'})."
            ),
        }
    return {
        "provided": raw,
        "status": "mismatch",
        "message": (
            f"Species mismatch: user entered '{raw}', which does not match any top candidate "
            f"(LCA: {lca_name or 'unresolved'})."
        ),
    }


def identify_species(
    *,
    query_sequence: str,
    blast_result: BlastSearchResult | None,
    user_organism: str | None = None,
    taxonomy_adapter: NcbiTaxonomyAdapter | None = None,
    dna_encoder: Any = None,
    query_dnabert2_vec: list[float] | None = None,
    nt_encoder: Any = None,
    query_nt_vec: list[float] | None = None,
    species_min_identity: float = 95.0,
    species_min_coverage: float = 80.0,
    relative_min_identity: float = 85.0,
    relative_min_coverage: float = 70.0,
    max_evalue: float = 1e-5,
    tie_bit_score_ratio: float = 0.98,
    max_candidates: int = 5,
    max_embed_candidates: int = 4,
) -> dict[str, Any]:
    """Identify the most precise defensible species/taxon using BLASTn + Taxonomy LCA
    plus reference-grounded DNABERT-2 & NT-v2-500M embedding concordance.
    """
    retrieved_at = datetime.now(timezone.utc).isoformat()
    warnings: list[str] = []

    base_methodology = (
        "Primary assignment uses NCBI BLASTn hit tiers, official NCBI Taxonomy lineages "
        "(`taxid`), and Last Common Ancestor (LCA) consensus across near-tied hits. "
        "DNABERT-2-117M (768-dim) and Nucleotide Transformer v2 500M (1024-dim) are "
        "foundation models without pretrained species-classification heads; here they act "
        "strictly as reference-grounded concordance scorers comparing the query DNA "
        "against fetched NCBI reference segments of the top BLASTn candidates in separate "
        "vector spaces."
    )

    if blast_result is None or not blast_result.hits:
        return {
            "status": "unidentified",
            "confidence_level": "uncertain",
            "detected_name": None,
            "detected_rank": None,
            "detected_taxid": None,
            "common_name": None,
            "taxonomy_source": "none",
            "lineage": [],
            "tied_species": [],
            "candidates": [],
            "concordance": {
                "active_methods": [],
                "top_candidate_accession": None,
                "agreement_count": 0,
                "method_count": 0,
                "status": "unavailable",
                "summary": "No BLASTn hits available to evaluate species or embedding concordance.",
            },
            "user_organism_check": _check_user_organism(
                user_organism, status="unidentified", lca_name=None, tied_candidates=[]
            ),
            "database": blast_result.database if blast_result else None,
            "retrieved_at": retrieved_at,
            "warnings": warnings,
            "methodology_note": base_methodology,
        }

    # Filter hits into species tier vs close-relative tier
    species_hits = [
        h
        for h in blast_result.hits
        if h.identity_pct >= species_min_identity
        and h.coverage_pct >= species_min_coverage
        and h.evalue <= max_evalue
    ]
    relative_hits = [
        h
        for h in blast_result.hits
        if h.identity_pct >= relative_min_identity
        and h.coverage_pct >= relative_min_coverage
        and h.evalue <= max_evalue
    ]

    if species_hits:
        tier_hits = species_hits
        tier_mode = "species"
    elif relative_hits:
        tier_hits = relative_hits
        tier_mode = "relative"
    else:
        return {
            "status": "unidentified",
            "confidence_level": "uncertain",
            "detected_name": None,
            "detected_rank": None,
            "detected_taxid": None,
            "common_name": None,
            "taxonomy_source": "blast_below_threshold",
            "lineage": [],
            "tied_species": [],
            "candidates": [
                {
                    "accession": h.accession,
                    "title": h.title,
                    "scientific_name": extract_species_hint_from_title(h.title) or "Unresolved",
                    "common_name": None,
                    "taxid": None,
                    "rank": "unknown",
                    "blast_identity_pct": h.identity_pct,
                    "blast_coverage_pct": h.coverage_pct,
                    "blast_evalue": h.evalue,
                    "blast_bit_score": h.bit_score,
                    "strand": h.strand,
                    "is_tied_top": False,
                    "blast_rank": idx,
                    "dnabert2_cosine": None,
                    "dnabert2_rank": None,
                    "nt500m_cosine": None,
                    "nt500m_rank": None,
                }
                for idx, h in enumerate(blast_result.hits[:max_candidates], start=1)
            ],
            "concordance": {
                "active_methods": ["BLASTn"],
                "top_candidate_accession": None,
                "agreement_count": 0,
                "method_count": 1,
                "status": "insufficient_evidence",
                "summary": (
                    f"Closest BLASTn hit did not reach the minimum close-relative threshold "
                    f"(>= {relative_min_identity}% identity, >= {relative_min_coverage}% coverage, "
                    f"e-value <= {max_evalue})."
                ),
            },
            "user_organism_check": _check_user_organism(
                user_organism, status="unidentified", lca_name=None, tied_candidates=[]
            ),
            "database": blast_result.database,
            "retrieved_at": retrieved_at,
            "warnings": warnings,
            "methodology_note": base_methodology,
        }

    # Resolve taxonomy for top hits (cap lookup batch to keep latency bounded)
    tax_map: dict[str, TaxonRecord] = {}
    taxonomy_source = "blast_title_fallback"
    lookup_accs = [h.accession for h in tier_hits[: max_candidates * 4]]
    if taxonomy_adapter is not None and lookup_accs:
        try:
            tax_map = taxonomy_adapter.resolve_accessions(lookup_accs)
            if tax_map:
                taxonomy_source = "ncbi_taxonomy"
        except ExternalServiceError as error:
            warnings.append(f"NCBI Taxonomy lookup unavailable ({error}); used BLAST title hints.")

    # Deduplicate by unique species/taxon (keeping highest bit-score hit per species)
    dedup_entries: list[tuple[BlastHit, TaxonRecord | None, str]] = []
    seen_taxa: set[str] = set()
    for hit in tier_hits:
        trec = tax_map.get(hit.accession)
        if trec is not None:
            key = f"taxid:{trec.taxid}"
            sci = trec.scientific_name
        else:
            hint = extract_species_hint_from_title(hit.title) or hit.accession
            key = f"name:{hint.lower()}"
            sci = hint
        if key in seen_taxa:
            continue
        seen_taxa.add(key)
        dedup_entries.append((hit, trec, sci))
        if len(dedup_entries) >= max_candidates:
            break

    best_bit = dedup_entries[0][0].bit_score
    tie_cutoff = best_bit * tie_bit_score_ratio if best_bit > 0 else best_bit

    candidates: list[dict[str, Any]] = []
    tied_records: list[TaxonRecord] = []
    tied_candidates: list[dict[str, Any]] = []

    for rank_idx, (hit, trec, sci) in enumerate(dedup_entries, start=1):
        is_tied = hit.bit_score >= tie_cutoff
        cand = {
            "accession": hit.accession,
            "title": hit.title,
            "scientific_name": sci,
            "common_name": trec.common_name if trec else None,
            "taxid": trec.taxid if trec else None,
            "rank": trec.rank if trec else "species_hint",
            "blast_identity_pct": hit.identity_pct,
            "blast_coverage_pct": hit.coverage_pct,
            "blast_evalue": hit.evalue,
            "blast_bit_score": hit.bit_score,
            "strand": hit.strand,
            "is_tied_top": is_tied,
            "blast_rank": rank_idx,
            "dnabert2_cosine": None,
            "dnabert2_rank": None,
            "nt500m_cosine": None,
            "nt500m_rank": None,
            "_hit": hit,
        }
        candidates.append(cand)
        if is_tied:
            tied_candidates.append(cand)
            if trec is not None:
                tied_records.append(trec)

    # Determine LCA & taxonomic status
    lca_node, shared_lineage = compute_lca(tied_records)
    if tier_mode == "species":
        if len(tied_candidates) == 1:
            status: SpeciesStatus = "confirmed_species"
            confidence: ConfidenceLevel = "high"
            top_c = tied_candidates[0]
            detected_name = lca_node.name if lca_node else top_c["scientific_name"]
            detected_rank = lca_node.rank if lca_node else top_c["rank"]
            detected_taxid = lca_node.taxid if lca_node else top_c["taxid"]
            common_name = top_c["common_name"]
        else:
            status = "ambiguous_tie"
            confidence = "moderate" if lca_node and lca_node.rank in {"genus", "subgenus", "species group"} else "low"
            detected_name = lca_node.name if lca_node else "Multiple tied species"
            detected_rank = lca_node.rank if lca_node else "unresolved"
            detected_taxid = lca_node.taxid if lca_node else None
            common_name = None
    else:
        status = "genus_or_close_relative"
        confidence = "low"
        detected_name = lca_node.name if lca_node else tied_candidates[0]["scientific_name"]
        detected_rank = lca_node.rank if lca_node else "close_relative"
        detected_taxid = lca_node.taxid if lca_node else None
        common_name = None

    # Reference-grounded embedding concordance (DNABERT-2 & NT-v2-500M)
    can_dnabert = dna_encoder is not None
    can_nt = nt_encoder is not None
    d_active = False
    n_active = False

    if taxonomy_adapter is not None and (can_dnabert or can_nt) and query_sequence:
        q_d_vec = query_dnabert2_vec
        q_n_vec = query_nt_vec
        if can_dnabert and q_d_vec is None:
            try:
                emb = dna_encoder.encode_sequence(query_sequence, strand="+")
                q_d_vec = list(emb.pooled_embedding)
            except Exception as error:
                warnings.append(f"DNABERT-2 query encoding failed for species concordance: {error}")
        if can_nt and q_n_vec is None:
            try:
                nt_emb = nt_encoder.encode_sequence(query_sequence)
                q_n_vec = list(nt_emb.pooled_embedding)
            except Exception as error:
                warnings.append(f"NT-500M query encoding failed for species concordance: {error}")

        for cand in candidates[:max_embed_candidates]:
            hit_obj: BlastHit = cand["_hit"]
            ref_seg: str | None = None
            try:
                ref_seg = taxonomy_adapter.fetch_reference_segment(
                    hit_obj.accession,
                    hit_from=hit_obj.hit_from,
                    hit_to=hit_obj.hit_to,
                    strand=hit_obj.strand,
                )
            except ExternalServiceError as error:
                warnings.append(
                    f"Could not fetch NCBI reference segment for {hit_obj.accession}: {error}"
                )
                continue
            if not ref_seg:
                continue

            if q_d_vec is not None:
                try:
                    ref_d = dna_encoder.encode_sequence(ref_seg, strand="+")
                    sim_d = _cosine_similarity(q_d_vec, list(ref_d.pooled_embedding))
                    if sim_d is not None:
                        cand["dnabert2_cosine"] = sim_d
                        d_active = True
                except Exception as error:
                    warnings.append(
                        f"DNABERT-2 concordance encoding failed for {hit_obj.accession}: {error}"
                    )

            if q_n_vec is not None:
                try:
                    ref_n = nt_encoder.encode_sequence(ref_seg)
                    sim_n = _cosine_similarity(q_n_vec, list(ref_n.pooled_embedding))
                    if sim_n is not None:
                        cand["nt500m_cosine"] = sim_n
                        n_active = True
                except Exception as error:
                    warnings.append(
                        f"NT-500M concordance encoding failed for {hit_obj.accession}: {error}"
                    )

    # Assign independent competition ranks per model space (exact ties share rank 1)
    if d_active:
        d_sorted = sorted(
            [c for c in candidates if c["dnabert2_cosine"] is not None],
            key=lambda c: -float(c["dnabert2_cosine"]),
        )
        prev_val: float | None = None
        curr_rank = 1
        for idx, c in enumerate(d_sorted, start=1):
            val = float(c["dnabert2_cosine"])
            if prev_val is None or abs(val - prev_val) > 1e-6:
                curr_rank = idx
                prev_val = val
            c["dnabert2_rank"] = curr_rank
    if n_active:
        n_sorted = sorted(
            [c for c in candidates if c["nt500m_cosine"] is not None],
            key=lambda c: -float(c["nt500m_cosine"]),
        )
        prev_val_n: float | None = None
        curr_rank_n = 1
        for idx, c in enumerate(n_sorted, start=1):
            val = float(c["nt500m_cosine"])
            if prev_val_n is None or abs(val - prev_val_n) > 1e-6:
                curr_rank_n = idx
                prev_val_n = val
            c["nt500m_rank"] = curr_rank_n

    # Update BLAST competition rank for exact bit-score ties
    prev_bit: float | None = None
    curr_b_rank = 1
    for idx, c in enumerate(candidates, start=1):
        bval = float(c["blast_bit_score"])
        if prev_bit is None or abs(bval - prev_bit) > 1e-6:
            curr_b_rank = idx
            prev_bit = bval
        c["blast_rank"] = curr_b_rank

    # Cross-method concordance against top BLASTn candidate(s)
    active_methods = ["BLASTn"]
    top_acc = candidates[0]["accession"]
    blast_top_count = sum(1 for c in candidates if c["blast_rank"] == 1)
    agreement = 1
    if d_active:
        active_methods.append("DNABERT-2")
        if candidates[0]["dnabert2_rank"] == 1:
            agreement += 1
    if n_active:
        active_methods.append("NT-v2-500M")
        if candidates[0]["nt500m_rank"] == 1:
            agreement += 1

    method_count = len(active_methods)
    if blast_top_count >= 2 and method_count >= 2 and agreement == method_count:
        conc_status = "tied_concordant"
        conc_summary = (
            f"Exact tie across {blast_top_count} candidate species: all {method_count}/{method_count} "
            f"active methods ({', '.join(active_methods)}) score them identically (conserved region)."
        )
    elif method_count >= 2 and agreement == method_count:
        conc_status = "concordant"
        conc_summary = (
            f"All {method_count}/{method_count} active methods ({', '.join(active_methods)}) "
            f"rank {candidates[0]['scientific_name']} ({top_acc}) #1."
        )
    elif method_count >= 2 and agreement >= 2:
        conc_status = "partial"
        conc_summary = (
            f"{agreement}/{method_count} active methods ({', '.join(active_methods)}) "
            f"rank {candidates[0]['scientific_name']} ({top_acc}) #1; review candidate scores below."
        )
    elif method_count >= 2:
        conc_status = "discordant"
        conc_summary = (
            f"BLASTn ranked {candidates[0]['scientific_name']} ({top_acc}) #1, but DNA embedding "
            f"models favored another candidate — treating species confidence conservatively."
        )
        if status == "confirmed_species":
            confidence = "moderate"
    else:
        conc_status = "blast_only"
        conc_summary = (
            "Embedding concordance was not available for this run; relying on BLASTn"
            + (" + NCBI Taxonomy LCA." if taxonomy_source == "ncbi_taxonomy" else " title hints.")
        )
        if status == "confirmed_species" and taxonomy_source != "ncbi_taxonomy":
            confidence = "moderate"

    # Strip internal _hit objects before returning JSON-safe dict
    for c in candidates:
        c.pop("_hit", None)

    user_check = _check_user_organism(
        user_organism,
        status=status,
        lca_name=detected_name,
        tied_candidates=tied_candidates,
    )
    if user_check["status"] == "mismatch":
        warnings.append(user_check["message"])

    return {
        "status": status,
        "confidence_level": confidence,
        "detected_name": detected_name,
        "detected_rank": detected_rank,
        "detected_taxid": detected_taxid,
        "common_name": common_name,
        "taxonomy_source": taxonomy_source,
        "lineage": [n.to_dict() for n in shared_lineage],
        "tied_species": [
            {
                "scientific_name": c["scientific_name"],
                "common_name": c["common_name"],
                "taxid": c["taxid"],
                "accession": c["accession"],
                "blast_identity_pct": c["blast_identity_pct"],
                "dnabert2_cosine": c["dnabert2_cosine"],
                "nt500m_cosine": c["nt500m_cosine"],
            }
            for c in tied_candidates
        ],
        "candidates": candidates,
        "concordance": {
            "active_methods": active_methods,
            "top_candidate_accession": top_acc,
            "agreement_count": agreement,
            "method_count": method_count,
            "status": conc_status,
            "summary": conc_summary,
        },
        "user_organism_check": user_check,
        "database": blast_result.database,
        "retrieved_at": retrieved_at,
        "warnings": warnings,
        "methodology_note": base_methodology,
    }
