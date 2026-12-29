"""6-frame DNA translation -> EMBL-EBI HMMER (Swiss-Prot) -> UniProt enrichment.

Zero extra GPU/VRAM required:
- Translates all 6 reading frames (picks longest stop-free peptide segments >= 20 aa
  so mid-exon coding fragments like 180 bp BRCA1/TP53 still match curated proteins!).
- Queries EMBL-EBI HMMER REST API v1 `phmmer` against curated UniProtKB/Swiss-Prot.
- Enriches the top confident hit via `rest.uniprot.org/uniprotkb/{acc}.json` for:
  gene symbol, protein name, organism + taxid + lineage, function summary,
  subcellular locations, GO terms (BP/MF/CC), and Pfam/InterPro domains.
- Never invents protein annotations or disease associations when hits are weak/missing.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from biomind.bioinformatics.errors import ExternalServiceError, ExternalServiceTimeoutError
from biomind.bioinformatics.sequence.features import _CODON_TABLE, reverse_complement

HMMER_SEARCH_URL = "https://www.ebi.ac.uk/Tools/hmmer/api/v1/search/phmmer"
HMMER_RESULT_URL = "https://www.ebi.ac.uk/Tools/hmmer/api/v1/result"
UNIPROT_ENTRY_URL = "https://rest.uniprot.org/uniprotkb"


@dataclass(frozen=True)
class CodingPeptide:
    frame: str
    strand: str
    dna_start: int
    dna_end: int
    peptide: str
    has_start_methionine: bool


def extract_best_coding_peptides(
    dna_seq: str,
    *,
    min_aa: int = 20,
    max_peptides: int = 2,
) -> list[CodingPeptide]:
    """Extract the longest uninterrupted (stop-free) peptide stretches across all 6 frames."""
    seq = dna_seq.upper().strip()
    if len(seq) < min_aa * 3:
        return []

    candidates: list[CodingPeptide] = []
    strands = [("+", seq), ("-", reverse_complement(seq))]

    for strand, strand_seq in strands:
        n = len(strand_seq)
        for frame_offset in (0, 1, 2):
            frame_label = f"{strand}{frame_offset + 1}"
            run: list[str] = []
            run_start = frame_offset

            def _flush(end_idx: int) -> None:
                if len(run) < min_aa:
                    return
                pep = "".join(run)
                # Convert coordinates to 1-based forward-strand DNA coordinates
                if strand == "+":
                    s_pos = run_start + 1
                    e_pos = end_idx
                else:
                    s_pos = n - end_idx + 1
                    e_pos = n - run_start
                candidates.append(
                    CodingPeptide(
                        frame=frame_label,
                        strand=strand,
                        dna_start=s_pos,
                        dna_end=e_pos,
                        peptide=pep,
                        has_start_methionine=("M" in pep),
                    )
                )

            pos = frame_offset
            while pos + 3 <= n:
                codon = strand_seq[pos : pos + 3]
                aa = _CODON_TABLE.get(codon, "X")
                if aa == "*":
                    _flush(pos)
                    run = []
                    run_start = pos + 3
                else:
                    if not run:
                        run_start = pos
                    run.append(aa)
                pos += 3
            _flush(pos)

    # Prefer longer peptides; break ties favoring peptides containing Methionine (M) and '+' strand
    candidates.sort(
        key=lambda c: (-len(c.peptide), not c.has_start_methionine, c.strand != "+")
    )
    return candidates[:max_peptides]


def parse_uniprot_entry(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract clean, source-attributed annotation fields from UniProtKB JSON."""
    accession = str(payload.get("primaryAccession") or "").strip()
    entry_name = str(payload.get("uniProtkbId") or "").strip() or None

    protein_desc = payload.get("proteinDescription") or {}
    rec_name = ((protein_desc.get("recommendedName") or {}).get("fullName") or {}).get("value")
    if not rec_name:
        subs = protein_desc.get("submissionNames") or []
        if subs:
            rec_name = ((subs[0].get("fullName") or {})).get("value")

    genes: list[str] = []
    for g in payload.get("genes") or []:
        gname = (g.get("geneName") or {}).get("value")
        if gname:
            genes.append(str(gname))

    org = payload.get("organism") or {}
    org_name = org.get("scientificName")
    org_common = org.get("commonName")
    taxid = org.get("taxonId")
    lineage = [str(x) for x in (org.get("lineage") or []) if x]

    function_summary: str | None = None
    subcellular: list[str] = []
    for comment in payload.get("comments") or []:
        ctype = comment.get("commentType")
        if ctype == "FUNCTION" and not function_summary:
            texts = comment.get("texts") or []
            if texts and texts[0].get("value"):
                val = str(texts[0]["value"]).strip()
                function_summary = val if len(val) <= 420 else val[:417] + "..."
        elif ctype == "SUBCELLULAR LOCATION":
            for loc in comment.get("subcellularLocations") or []:
                lval = (loc.get("location") or {}).get("value")
                if lval and str(lval) not in subcellular:
                    subcellular.append(str(lval))

    go_terms: list[dict[str, str]] = []
    domains: list[dict[str, str]] = []
    seen_dom: set[str] = set()
    for xref in payload.get("uniProtKBCrossReferences") or []:
        db = str(xref.get("database") or "")
        xid = str(xref.get("id") or "")
        props = {str(p.get("key") or ""): str(p.get("value") or "") for p in xref.get("properties") or []}
        if db == "GO" and len(go_terms) < 10:
            term = props.get("GoTerm", "")
            if ":" in term:
                aspect_code, label = term.split(":", 1)
                aspect_map = {"P": "Biological Process", "F": "Molecular Function", "C": "Cellular Component"}
                go_terms.append(
                    {"id": xid, "aspect": aspect_map.get(aspect_code, aspect_code), "term": label}
                )
        elif db in {"Pfam", "InterPro"} and len(domains) < 10:
            if xid not in seen_dom:
                seen_dom.add(xid)
                domains.append(
                    {"database": db, "id": xid, "name": props.get("EntryName", xid)}
                )

    return {
        "uniprot_accession": accession,
        "entry_name": entry_name,
        "protein_name": rec_name,
        "gene_symbols": genes,
        "organism_name": org_name,
        "organism_common_name": org_common,
        "taxid": int(taxid) if str(taxid).isdigit() else None,
        "lineage": lineage,
        "function_summary": function_summary,
        "subcellular_locations": subcellular[:6],
        "go_terms": go_terms,
        "domains": domains,
        "uniprot_url": f"https://www.uniprot.org/uniprotkb/{accession}/entry" if accession else None,
    }


def _extract_hmmer_hits(payload: dict[str, Any], *, max_evalue: float = 1e-3, limit: int = 5) -> list[dict[str, Any]]:
    results = payload.get("results") or payload
    raw_hits = results.get("hits") or []
    hits: list[dict[str, Any]] = []
    for h in raw_hits:
        try:
            evalue = float(h.get("evalue", 1.0))
        except (TypeError, ValueError):
            evalue = 1.0
        if evalue > max_evalue:
            continue
        acc = str(h.get("accession") or h.get("acc") or h.get("name") or "").strip()
        if not acc:
            continue
        # Strip version suffix for UniProt REST lookups (e.g. P38398.2 -> P38398)
        clean_acc = acc.split(".")[0]
        try:
            score = float(h.get("score", 0.0))
        except (TypeError, ValueError):
            score = 0.0
        hits.append(
            {
                "accession": clean_acc,
                "name": str(h.get("name") or clean_acc),
                "description": str(h.get("desc") or h.get("description") or ""),
                "score": round(score, 2),
                "evalue": evalue,
            }
        )
    hits.sort(key=lambda x: (x["evalue"], -x["score"]))
    return hits[:limit]


class EbiHmmerProteinAdapter:
    """Queries EMBL-EBI HMMER `phmmer` (Swiss-Prot) + UniProt REST for ORF annotation."""

    def __init__(
        self,
        *,
        database: str = "swissprot",
        timeout_seconds: float = 20.0,
        poll_interval_seconds: float = 2.0,
        max_polls: int = 10,
        max_evalue: float = 1e-3,
        http_post: Callable[..., Any] | None = None,
        http_get: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.database = database
        self.timeout_seconds = timeout_seconds
        self.poll_interval_seconds = poll_interval_seconds
        self.max_polls = max_polls
        self.max_evalue = max_evalue
        self._http_post = http_post
        self._http_get = http_get
        self._sleep = sleep_fn

    def _search_peptide(self, peptide: str) -> list[dict[str, Any]]:
        import requests

        post_fn = self._http_post or requests.post
        get_fn = self._http_get or requests.get
        headers = {"Content-Type": "application/json", "Accept": "application/json"}

        try:
            sub = post_fn(
                HMMER_SEARCH_URL,
                json={"database": self.database, "input": f">query\n{peptide}"},
                headers=headers,
                timeout=self.timeout_seconds,
            )
            status_code = getattr(sub, "status_code", 200)
            if status_code == 429 or status_code >= 500:
                raise ExternalServiceError(
                    "EBI HMMER",
                    f"Submit temporarily rejected with HTTP {status_code}.",
                    retryable=True,
                    status_code=status_code,
                )
            if status_code >= 400:
                raise ExternalServiceError(
                    "EBI HMMER",
                    f"Submit rejected with HTTP {status_code}.",
                    retryable=False,
                    status_code=status_code,
                )
            sub_data = sub.json()
            uuid = (
                (sub_data.get("results") or {}).get("uuid")
                or sub_data.get("uuid")
                or sub_data.get("id")
            )
            if not uuid:
                # Some responses return hits synchronously
                hits = _extract_hmmer_hits(sub_data, max_evalue=self.max_evalue)
                if hits:
                    return hits
                raise ExternalServiceError("EBI HMMER", "Missing job uuid in submit response.", retryable=True)

            for _ in range(self.max_polls):
                res = get_fn(
                    f"{HMMER_RESULT_URL}/{uuid}",
                    headers={"Accept": "application/json"},
                    timeout=self.timeout_seconds,
                )
                r_code = getattr(res, "status_code", 200)
                if r_code == 202:
                    self._sleep(self.poll_interval_seconds)
                    continue
                if r_code == 429:
                    self._sleep(min(self.poll_interval_seconds * 2.0, 8.0))
                    continue
                if r_code >= 400:
                    raise ExternalServiceError(
                        "EBI HMMER",
                        f"Result poll HTTP {r_code}.",
                        retryable=r_code >= 500,
                        status_code=r_code,
                    )
                data = res.json()
                st = str(data.get("status") or "").upper()
                if st in {"PENDING", "RUNNING", "QUEUED"}:
                    self._sleep(self.poll_interval_seconds)
                    continue
                if st in {"FAILURE", "FAILED", "ERROR"}:
                    raise ExternalServiceError("EBI HMMER", f"HMMER job {uuid} failed.", retryable=False)
                return _extract_hmmer_hits(data, max_evalue=self.max_evalue)
            raise ExternalServiceTimeoutError("EBI HMMER", f"HMMER job {uuid} timed out.")
        except ExternalServiceError:
            raise
        except requests.Timeout as error:
            raise ExternalServiceTimeoutError("EBI HMMER", str(error)) from error
        except requests.RequestException as error:
            raise ExternalServiceError("EBI HMMER", str(error), retryable=True) from error

    def _fetch_uniprot(self, accession: str) -> dict[str, Any] | None:
        import requests

        get_fn = self._http_get or requests.get
        try:
            resp = get_fn(
                f"{UNIPROT_ENTRY_URL}/{accession}.json",
                headers={"Accept": "application/json"},
                timeout=self.timeout_seconds,
            )
            if getattr(resp, "status_code", 200) != 200:
                return None
            return parse_uniprot_entry(resp.json())
        except Exception:
            return None

    def analyze_dna_sequence(self, dna_sequence: str) -> dict[str, Any]:
        """Translate best coding frame(s) and return Swiss-Prot + UniProt annotations."""
        retrieved_at = datetime.now(timezone.utc).isoformat()
        peptides = extract_best_coding_peptides(dna_sequence, min_aa=20, max_peptides=2)
        if not peptides:
            return {
                "status": "no_coding_frame",
                "database": self.database,
                "retrieved_at": retrieved_at,
                "note": "No stop-free translated peptide >= 20 amino acids found across the 6 reading frames.",
                "best_match": None,
                "hits": [],
                "candidate_peptides": [],
            }

        best_hit: dict[str, Any] | None = None
        best_peptide: CodingPeptide | None = None
        all_hits: list[dict[str, Any]] = []

        for pep in peptides:
            hits = self._search_peptide(pep.peptide)
            if not hits:
                continue
            for h in hits:
                all_hits.append(
                    {
                        **h,
                        "frame": pep.frame,
                        "strand": pep.strand,
                        "dna_start": pep.dna_start,
                        "dna_end": pep.dna_end,
                        "peptide_len": len(pep.peptide),
                    }
                )
            if best_hit is None or hits[0]["evalue"] < best_hit["evalue"]:
                best_hit = hits[0]
                best_peptide = pep

        all_hits.sort(key=lambda x: (x["evalue"], -x["score"]))
        if best_hit is None or best_peptide is None:
            return {
                "status": "no_hits",
                "database": self.database,
                "retrieved_at": retrieved_at,
                "note": f"Translated peptide(s) had no curated Swiss-Prot hits with e-value <= {self.max_evalue}.",
                "best_match": None,
                "hits": [],
                "candidate_peptides": [
                    {
                        "frame": p.frame,
                        "strand": p.strand,
                        "dna_start": p.dna_start,
                        "dna_end": p.dna_end,
                        "length_aa": len(p.peptide),
                    }
                    for p in peptides
                ],
            }

        enriched = self._fetch_uniprot(best_hit["accession"]) or {
            "uniprot_accession": best_hit["accession"],
            "entry_name": best_hit["name"],
            "protein_name": best_hit["description"],
            "gene_symbols": [],
            "organism_name": None,
            "organism_common_name": None,
            "taxid": None,
            "lineage": [],
            "function_summary": None,
            "subcellular_locations": [],
            "go_terms": [],
            "domains": [],
            "uniprot_url": f"https://www.uniprot.org/uniprotkb/{best_hit['accession']}/entry",
        }

        return {
            "status": "matched",
            "database": f"UniProtKB/{self.database}",
            "retrieved_at": retrieved_at,
            "note": (
                f"Matched curated protein {enriched['uniprot_accession']} "
                f"({enriched.get('protein_name') or 'unnamed'}) via frame {best_peptide.frame} "
                f"(e-value {best_hit['evalue']:.2e})."
            ),
            "best_match": {
                **enriched,
                "evalue": best_hit["evalue"],
                "score": best_hit["score"],
                "frame": best_peptide.frame,
                "strand": best_peptide.strand,
                "dna_start": best_peptide.dna_start,
                "dna_end": best_peptide.dna_end,
                "peptide_len": len(best_peptide.peptide),
                "peptide_preview": best_peptide.peptide[:60],
            },
            "hits": all_hits[:5],
            "candidate_peptides": [
                {
                    "frame": p.frame,
                    "strand": p.strand,
                    "dna_start": p.dna_start,
                    "dna_end": p.dna_end,
                    "length_aa": len(p.peptide),
                }
                for p in peptides
            ],
        }
