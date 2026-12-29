"""NCBI BLASTn adapter for checking what reference DNA a sequence matches.

Design rules:
- Treats all external responses as untrusted data (safe XML parsing).
- Separates external failures (timeouts, network errors) from bad user input.
- Never invents a gene or match when results are weak or missing.
- Keeps database name, version, percent match, coverage, strand, and timestamp.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from lxml import etree

from biomind.bioinformatics.errors import (
    ExternalServiceError,
    ExternalServiceTimeoutError,
)
from biomind.bioinformatics.sequence import parse_dna_sequence

BLAST_URL = "https://blast.ncbi.nlm.nih.gov/Blast.cgi"
_RID_RE = re.compile(r"RID\s*=\s*([A-Z0-9-]+)")
_RTOE_RE = re.compile(r"RTOE\s*=\s*(\d+)")
_STATUS_RE = re.compile(r"Status\s*=\s*([A-Z]+)")

BlastStatus = Literal["matched", "no_confident_match", "no_hits"]


@dataclass(frozen=True)
class BlastHit:
    """One DNA alignment match returned by BLASTn."""

    accession: str
    title: str
    identity_pct: float
    coverage_pct: float
    evalue: float
    bit_score: float
    strand: Literal["+", "-", "unknown"]
    hit_from: int | None
    hit_to: int | None


@dataclass(frozen=True)
class BlastSearchResult:
    """Full provenance-tracked BLASTn lookup result."""

    status: BlastStatus
    database: str
    database_version: str | None
    query_length: int
    hits: list[BlastHit] = field(default_factory=list)
    top_confident_hit: BlastHit | None = None
    request_id: str | None = None
    retrieved_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    note: str = ""


def _safe_float(text: str | None, default: float = 0.0) -> float:
    try:
        return float(text) if text is not None else default
    except ValueError:
        return default


def _safe_int(text: str | None) -> int | None:
    try:
        return int(text) if text is not None else None
    except ValueError:
        return None


def _text(parent: etree._Element, tag: str) -> str | None:
    node = parent.find(tag)
    if node is None or node.text is None:
        return None
    cleaned = node.text.strip()
    return cleaned if cleaned else None


def parse_blast_xml(
    xml_bytes: bytes,
    *,
    database: str,
    query_length: int,
    request_id: str | None = None,
    min_identity_pct: float = 95.0,
    min_coverage_pct: float = 80.0,
    max_evalue: float = 1e-5,
) -> BlastSearchResult:
    """Safely parse BLAST XML2/XML1 output and apply strict confidence thresholds."""
    if query_length < 1:
        raise ValueError("query_length must be at least 1.")

    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    try:
        root = etree.fromstring(xml_bytes, parser=parser)
    except etree.XMLSyntaxError as error:
        raise ExternalServiceError(
            "NCBI BLASTn", f"Malformed XML response: {error}", retryable=False
        ) from error

    db_version = _text(root, ".//BlastOutput_version")
    hits: list[BlastHit] = []

    for hit_node in root.findall(".//Hit"):
        accession = _text(hit_node, "Hit_accession") or _text(hit_node, "Hit_id") or "unknown"
        title = _text(hit_node, "Hit_def") or ""
        hsp = hit_node.find(".//Hsp")
        if hsp is None:
            continue

        identity = _safe_float(_text(hsp, "Hsp_identity"))
        align_len = _safe_float(_text(hsp, "Hsp_align-len"))
        q_from = _safe_int(_text(hsp, "Hsp_query-from"))
        q_to = _safe_int(_text(hsp, "Hsp_query-to"))
        hit_from = _safe_int(_text(hsp, "Hsp_hit-from"))
        hit_to = _safe_int(_text(hsp, "Hsp_hit-to"))
        evalue = _safe_float(_text(hsp, "Hsp_evalue"), default=1.0)
        bit_score = _safe_float(_text(hsp, "Hsp_bit-score"))

        identity_pct = round((identity / align_len) * 100.0, 2) if align_len > 0 else 0.0
        if q_from is not None and q_to is not None:
            covered = abs(q_to - q_from) + 1
        else:
            covered = int(align_len)
        coverage_pct = round(min(100.0, (covered / query_length) * 100.0), 2)

        hit_frame = _safe_int(_text(hsp, "Hsp_hit-frame"))
        if hit_frame is not None and hit_frame > 0:
            strand: Literal["+", "-", "unknown"] = "+"
        elif hit_frame is not None and hit_frame < 0:
            strand = "-"
        elif hit_from is not None and hit_to is not None:
            strand = "+" if hit_to >= hit_from else "-"
        else:
            strand = "unknown"

        hits.append(
            BlastHit(
                accession=accession,
                title=title,
                identity_pct=identity_pct,
                coverage_pct=coverage_pct,
                evalue=evalue,
                bit_score=bit_score,
                strand=strand,
                hit_from=hit_from,
                hit_to=hit_to,
            )
        )

    hits.sort(key=lambda h: (-h.bit_score, h.evalue))

    if not hits:
        return BlastSearchResult(
            status="no_hits",
            database=database,
            database_version=db_version,
            query_length=query_length,
            hits=[],
            top_confident_hit=None,
            request_id=request_id,
            note="No matching reference DNA records were found. Do not assume a gene identity.",
        )

    confident = [
        h
        for h in hits
        if h.identity_pct >= min_identity_pct
        and h.coverage_pct >= min_coverage_pct
        and h.evalue <= max_evalue
    ]
    if confident:
        top = confident[0]
        return BlastSearchResult(
            status="matched",
            database=database,
            database_version=db_version,
            query_length=query_length,
            hits=hits,
            top_confident_hit=top,
            request_id=request_id,
            note=(
                f"Matched {top.accession} with {top.identity_pct}% identity and "
                f"{top.coverage_pct}% coverage on database '{database}'."
            ),
        )

    return BlastSearchResult(
        status="no_confident_match",
        database=database,
        database_version=db_version,
        query_length=query_length,
        hits=hits,
        top_confident_hit=None,
        request_id=request_id,
        note=(
            "Hits were found, but none met the minimum match thresholds "
            f"(>= {min_identity_pct}% identity, >= {min_coverage_pct}% coverage, "
            f"e-value <= {max_evalue}). Treating as uncertain."
        ),
    )


class NcbiBlastAdapter:
    """HTTP client for NCBI BLASTn with explicit database, timeouts, and retries."""

    def __init__(
        self,
        *,
        database: str = "nt",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        poll_interval_seconds: float = 5.0,
        max_polls: int = 6,
        hitlist_size: int = 25,
        megablast: bool = False,
        min_identity_pct: float = 95.0,
        min_coverage_pct: float = 80.0,
        max_evalue: float = 1e-5,
        http_get: Callable[..., Any] | None = None,
        http_post: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if not database.strip():
            raise ValueError("BLAST database name must be explicitly provided.")
        self.database = database.strip()
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.poll_interval_seconds = poll_interval_seconds
        self.max_polls = max_polls
        self.hitlist_size = hitlist_size
        self.megablast = megablast
        self.min_identity_pct = min_identity_pct
        self.min_coverage_pct = min_coverage_pct
        self.max_evalue = max_evalue
        self._http_get = http_get
        self._http_post = http_post
        self._sleep = sleep_fn

    def _call_with_retry(self, fn: Callable[..., Any], **kwargs: Any) -> Any:
        import requests

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = fn(BLAST_URL, timeout=self.timeout_seconds, **kwargs)
                status_code = getattr(response, "status_code", 200)
                if status_code >= 500 or status_code == 429:
                    raise ExternalServiceError(
                        "NCBI BLASTn",
                        f"Temporary server status {status_code}.",
                        retryable=True,
                        status_code=status_code,
                    )
                if status_code >= 400:
                    raise ExternalServiceError(
                        "NCBI BLASTn",
                        f"Request rejected with status {status_code}.",
                        retryable=False,
                        status_code=status_code,
                    )
                return response
            except ExternalServiceError as error:
                last_error = error
                if not error.retryable or attempt >= self.max_retries:
                    raise
            except requests.Timeout as error:
                last_error = ExternalServiceTimeoutError("NCBI BLASTn", str(error))
                if attempt >= self.max_retries:
                    raise last_error from error
            except TimeoutError as error:
                last_error = ExternalServiceTimeoutError("NCBI BLASTn", str(error))
                if attempt >= self.max_retries:
                    raise last_error from error
            except requests.RequestException as error:
                last_error = ExternalServiceError("NCBI BLASTn", str(error), retryable=True)
                if attempt >= self.max_retries:
                    raise last_error from error
            self._sleep(min(2**attempt, 8))
        raise ExternalServiceError("NCBI BLASTn", f"Failed after retries: {last_error}")

    def search_sequence(self, sequence: str) -> BlastSearchResult:
        """Submit a DNA sequence to NCBI BLASTn, poll until ready, and parse hits."""
        import requests

        parsed = parse_dna_sequence(sequence, sequence_format="raw", allow_unknown_n=True)
        post_fn = self._http_post or requests.post
        get_fn = self._http_get or requests.get

        submit_data = {
            "CMD": "Put",
            "PROGRAM": "blastn",
            "DATABASE": self.database,
            "QUERY": parsed.normalized_sequence,
            "HITLIST_SIZE": str(self.hitlist_size),
            "TOOL": "biomind-research",
        }
        if self.megablast:
            submit_data["MEGABLAST"] = "on"

        submit_resp = self._call_with_retry(post_fn, data=submit_data)
        rid_match = _RID_RE.search(submit_resp.text)
        if not rid_match:
            raise ExternalServiceError(
                "NCBI BLASTn",
                "Did not receive a job RID from BLAST submit response.",
                retryable=True,
            )
        rid = rid_match.group(1)

        # Honor NCBI's estimated execution time (RTOE) before first poll to reduce throttling.
        rtoe_match = _RTOE_RE.search(submit_resp.text)
        if rtoe_match:
            try:
                initial_wait = min(max(int(rtoe_match.group(1)), 5), 25)
                self._sleep(initial_wait)
            except ValueError:
                pass

        for _ in range(self.max_polls):
            status_resp = self._call_with_retry(
                get_fn,
                params={
                    "CMD": "Get",
                    "FORMAT_OBJECT": "SearchInfo",
                    "RID": rid,
                    "TOOL": "biomind-research",
                },
            )
            status_match = _STATUS_RE.search(status_resp.text)
            status_val = status_match.group(1) if status_match else "UNKNOWN"
            if status_val == "READY":
                xml_resp = self._call_with_retry(
                    get_fn,
                    params={"CMD": "Get", "FORMAT_TYPE": "XML", "RID": rid},
                )
                return parse_blast_xml(
                    xml_resp.content,
                    database=self.database,
                    query_length=parsed.length,
                    request_id=rid,
                    min_identity_pct=self.min_identity_pct,
                    min_coverage_pct=self.min_coverage_pct,
                    max_evalue=self.max_evalue,
                )
            if status_val in {"FAILED", "UNKNOWN"}:
                raise ExternalServiceError(
                    "NCBI BLASTn", f"BLAST job {rid} ended with status '{status_val}'."
                )
            self._sleep(self.poll_interval_seconds)

        raise ExternalServiceTimeoutError(
            "NCBI BLASTn", f"BLAST job {rid} did not finish within {self.max_polls} checks."
        )
