"""Europe PMC / PubMed open-access paper search and XML/abstract fetcher.

Free, official, zero-key REST API: https://www.ebi.ac.uk/europepmc/webservices/rest/
Rules:
- Preserves exact PMID, PMCID, DOI, title, authors, journal, pubYear, license, and source URL.
- Separates external failures (timeouts, 429/5xx) from invalid user input.
- Prefers full-text JATS XML for open-access PMCIDs; falls back cleanly to structured
  abstract XML when full text is unavailable (never invents missing text).
"""

from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from biomind.bioinformatics.errors import (
    ExternalServiceError,
    ExternalServiceTimeoutError,
)

EUROPEPMC_REST_BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"
_PMID_RE = re.compile(r"^\d{1,12}$")
_PMCID_RE = re.compile(r"^PMC\d{1,12}$", re.IGNORECASE)
_DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.IGNORECASE)


@dataclass(frozen=True)
class PaperSearchHit:
    """Compact Europe PMC search hit for UI selection."""

    pmid: str | None
    pmcid: str | None
    doi: str | None
    title: str
    authors: str | None
    journal: str | None
    pub_year: str | None
    is_open_access: bool
    has_pdf: bool
    source_url: str


@dataclass(frozen=True)
class FetchedPaper:
    """Downloaded open-access XML or structured abstract XML ready for R2 + RAG ingestion."""

    filename: str
    content_bytes: bytes
    content_type: str
    content_mode: str  # "fulltext_xml" | "abstract_xml"
    metadata: dict[str, Any] = field(default_factory=dict)


def normalize_paper_query(identifier: str) -> tuple[str, str]:
    """Classify a pasted PMID, PMCID, or DOI into a Europe PMC search query."""
    cleaned = identifier.strip()
    if cleaned.lower().startswith("pmid:"):
        cleaned = cleaned[5:].strip()
    if cleaned.lower().startswith("doi:"):
        cleaned = cleaned[4:].strip()
    if not cleaned:
        raise ValueError("Please enter a PMID, PMCID, or DOI.")
    if _PMID_RE.match(cleaned):
        return "pmid", f"EXT_ID:{cleaned} AND SRC:MED"
    if _PMCID_RE.match(cleaned):
        return "pmcid", f"PMCID:{cleaned.upper()}"
    if _DOI_RE.match(cleaned):
        return "doi", f'DOI:"{cleaned}"'
    raise ValueError("Unrecognized identifier. Enter a numeric PMID, PMCID (e.g. PMC123456), or DOI (10.xxxx/...).")


def _source_url(pmid: str | None, pmcid: str | None, doi: str | None) -> str:
    if pmcid:
        return f"https://europepmc.org/article/PMC/{pmcid}"
    if pmid:
        return f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    if doi:
        return f"https://doi.org/{doi}"
    return "https://europepmc.org/"


def _build_abstract_xml(entry: dict[str, Any], *, retrieved_at: str) -> bytes:
    """Serialize Europe PMC record metadata + abstract as clean JATS-like XML for our XML parser."""
    root = ET.Element("article")
    front = ET.SubElement(root, "front")
    meta = ET.SubElement(front, "article-meta")

    for id_type, key in (("pmid", "pmid"), ("pmcid", "pmcid"), ("doi", "doi")):
        val = entry.get(key)
        if val:
            el = ET.SubElement(meta, "article-id", {"pub-id-type": id_type})
            el.text = str(val)

    title_group = ET.SubElement(meta, "title-group")
    title_el = ET.SubElement(title_group, "article-title")
    title_el.text = str(entry.get("title") or "Untitled publication")

    if entry.get("authorString"):
        contrib = ET.SubElement(meta, "contrib-group")
        name_el = ET.SubElement(contrib, "name")
        surname = ET.SubElement(name_el, "surname")
        surname.text = str(entry["authorString"])

    if entry.get("pubYear"):
        pub_date = ET.SubElement(meta, "pub-date")
        year_el = ET.SubElement(pub_date, "year")
        year_el.text = str(entry["pubYear"])

    journal_meta = ET.SubElement(front, "journal-meta")
    jtitle = ET.SubElement(journal_meta, "journal-title")
    jtitle.text = str(entry.get("journalTitle") or "")

    abstract_text = str(entry.get("abstractText") or "").strip()
    if abstract_text:
        abs_el = ET.SubElement(meta, "abstract")
        p_el = ET.SubElement(abs_el, "p")
        p_el.text = abstract_text

    body = ET.SubElement(root, "body")
    sec = ET.SubElement(body, "sec")
    sec_title = ET.SubElement(sec, "title")
    sec_title.text = "Abstract & Provenance"
    p_body = ET.SubElement(sec, "p")
    p_body.text = abstract_text or "No abstract text was provided by Europe PMC."
    p_prov = ET.SubElement(sec, "p")
    p_prov.text = (
        f"Source: Europe PMC ({_source_url(entry.get('pmid'), entry.get('pmcid'), entry.get('doi'))}). "
        f"Retrieved: {retrieved_at}. Note: abstract-only record (full text not available as open-access XML)."
    )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


class EuropePmcAdapter:
    """HTTP client for Europe PMC search and open-access full-text XML retrieval."""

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

    def _get(self, url: str, *, params: dict[str, Any] | None = None, expect_json: bool = True) -> Any:
        import requests

        get_fn = self._http_get or requests.get
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = get_fn(url, params=params, timeout=self.timeout_seconds)
                status = getattr(response, "status_code", 200)
                if status == 404 and not expect_json:
                    return None
                if status == 429 or status >= 500:
                    raise ExternalServiceError(
                        "EuropePMC",
                        f"Temporary server status {status}.",
                        retryable=True,
                        status_code=status,
                    )
                if status >= 400:
                    raise ExternalServiceError(
                        "EuropePMC",
                        f"Request rejected with status {status}.",
                        retryable=False,
                        status_code=status,
                    )
                if expect_json:
                    try:
                        return response.json()
                    except ValueError as error:
                        raise ExternalServiceError(
                            "EuropePMC", f"Invalid JSON response: {error}", retryable=False
                        ) from error
                return response.content
            except ExternalServiceError as error:
                last_error = error
                if not error.retryable or attempt >= self.max_retries:
                    raise
            except (requests.Timeout, TimeoutError) as error:
                last_error = ExternalServiceTimeoutError("EuropePMC", str(error))
                if attempt >= self.max_retries:
                    raise last_error from error
            except requests.RequestException as error:
                last_error = ExternalServiceError("EuropePMC", str(error), retryable=True)
                if attempt >= self.max_retries:
                    raise last_error from error
            self._sleep(min(2**attempt, 8))
        raise ExternalServiceError("EuropePMC", f"Failed after retries: {last_error}")

    def search(self, query: str, *, limit: int = 8, open_access_only: bool = True) -> list[PaperSearchHit]:
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Search query cannot be empty.")
        page_size = max(1, min(limit, 20))
        effective_query = f"({cleaned}) AND OPEN_ACCESS:y" if open_access_only else cleaned
        data = self._get(
            f"{EUROPEPMC_REST_BASE}/search",
            params={
                "query": effective_query,
                "format": "json",
                "pageSize": page_size,
                "resultType": "core",
            },
            expect_json=True,
        )
        results = ((data or {}).get("resultList") or {}).get("result") or []
        hits: list[PaperSearchHit] = []
        for entry in results:
            if not isinstance(entry, dict):
                continue
            pmid = str(entry["pmid"]) if entry.get("pmid") else None
            pmcid = str(entry["pmcid"]) if entry.get("pmcid") else None
            doi = str(entry["doi"]) if entry.get("doi") else None
            hits.append(
                PaperSearchHit(
                    pmid=pmid,
                    pmcid=pmcid,
                    doi=doi,
                    title=str(entry.get("title") or "Untitled publication"),
                    authors=str(entry["authorString"]) if entry.get("authorString") else None,
                    journal=str(entry["journalTitle"]) if entry.get("journalTitle") else None,
                    pub_year=str(entry["pubYear"]) if entry.get("pubYear") else None,
                    is_open_access=str(entry.get("isOpenAccess", "")).upper() == "Y",
                    has_pdf=str(entry.get("hasPDF", "")).upper() == "Y",
                    source_url=_source_url(pmid, pmcid, doi),
                )
            )
        return hits

    def fetch_paper(self, identifier: str) -> FetchedPaper:
        """Fetch full-text open-access XML when available, else structured abstract XML."""
        kind, query = normalize_paper_query(identifier)
        data = self._get(
            f"{EUROPEPMC_REST_BASE}/search",
            params={"query": query, "format": "json", "pageSize": 1, "resultType": "core"},
            expect_json=True,
        )
        results = ((data or {}).get("resultList") or {}).get("result") or []
        if not results or not isinstance(results[0], dict):
            raise LookupError(f"No Europe PMC publication found for '{identifier.strip()}'.")

        entry = results[0]
        pmid = str(entry["pmid"]) if entry.get("pmid") else None
        pmcid = str(entry["pmcid"]) if entry.get("pmcid") else None
        doi = str(entry["doi"]) if entry.get("doi") else None
        is_oa = str(entry.get("isOpenAccess", "")).upper() == "Y"
        retrieved_at = datetime.now(timezone.utc).isoformat()

        xml_bytes: bytes | None = None
        content_mode = "abstract_xml"
        if pmcid and is_oa:
            raw = self._get(
                f"{EUROPEPMC_REST_BASE}/{pmcid}/fullTextXML",
                expect_json=False,
            )
            if isinstance(raw, (bytes, bytearray)) and len(raw) > 200 and b"<article" in raw[:2000]:
                xml_bytes = bytes(raw)
                content_mode = "fulltext_xml"

        if xml_bytes is None:
            xml_bytes = _build_abstract_xml(entry, retrieved_at=retrieved_at)
            content_mode = "abstract_xml"

        label = pmcid or (f"PMID_{pmid}" if pmid else re.sub(r"[^A-Za-z0-9._-]+", "_", identifier.strip()))
        filename = f"{label}.xml"
        return FetchedPaper(
            filename=filename,
            content_bytes=xml_bytes,
            content_type="application/xml",
            content_mode=content_mode,
            metadata={
                "source": "Europe PMC",
                "identifier_kind": kind,
                "pmid": pmid,
                "pmcid": pmcid,
                "doi": doi,
                "title": entry.get("title"),
                "journal": entry.get("journalTitle"),
                "pub_year": entry.get("pubYear"),
                "is_open_access": is_oa,
                "content_mode": content_mode,
                "source_url": _source_url(pmid, pmcid, doi),
                "retrieved_at": retrieved_at,
            },
        )
