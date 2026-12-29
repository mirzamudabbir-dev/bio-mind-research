"""Compact curated species reference panel for fast DNABERT-S nearest-neighbor hints.

Why this exists:
- Provides an instant (<1 s) local species/clade similarity signal using DNABERT-S
  (768-dim species-aware embeddings) even when external NCBI BLASTn is slow or down.
- Enforces strict honesty:
  - Reports panel scope explicitly (only covers curated species in `panel.json`).
  - Applies a similarity floor (`min_similarity`) to reject out-of-panel / novel DNA.
  - Flags near-ties (`tie_margin`) instead of forcing a single species label.
  - Never replaces authoritative full-database BLASTn or clinical validation.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from biomind.models.dna.dnabert_s import DNABERT_S_EMBEDDING_DIM, DNABERT_S_MODEL_ID


@dataclass(frozen=True)
class ReferencePanelSpec:
    """Verified NCBI RefSeq seed loci fetched once during Modal volume setup."""

    species: str
    common_name: str
    taxid: int
    kingdom: str
    gene: str
    accession: str
    seq_start: int
    seq_stop: int
    strand: str = "1"


# Diverse multi-kingdom panel spanning mammals, bird, fish, insect, worm, plant, fungus, and bacteria.
CURATED_SPECIES_PANEL: tuple[ReferencePanelSpec, ...] = (
    ReferencePanelSpec("Homo sapiens", "human", 9606, "Eukaryota (Animalia)", "BRCA1", "NM_007294.4", 1000, 1450),
    ReferencePanelSpec("Homo sapiens", "human", 9606, "Eukaryota (Animalia)", "TP53", "NM_000546.6", 350, 800),
    ReferencePanelSpec("Pan troglodytes", "chimpanzee", 9598, "Eukaryota (Animalia)", "TP53", "NM_001009019.2", 350, 800),
    ReferencePanelSpec("Mus musculus", "house mouse", 10090, "Eukaryota (Animalia)", "Trp53", "NM_011640.3", 450, 900),
    ReferencePanelSpec("Rattus norvegicus", "Norway rat", 10116, "Eukaryota (Animalia)", "Tp53", "NM_030989.3", 350, 800),
    ReferencePanelSpec("Bos taurus", "cattle", 9913, "Eukaryota (Animalia)", "TP53", "NM_174201.2", 250, 700),
    ReferencePanelSpec("Canis lupus familiaris", "dog", 9615, "Eukaryota (Animalia)", "TP53", "NM_001003210.1", 250, 700),
    ReferencePanelSpec("Gallus gallus", "chicken", 9031, "Eukaryota (Animalia)", "TP53", "NM_205264.1", 250, 700),
    ReferencePanelSpec("Danio rerio", "zebrafish", 7955, "Eukaryota (Animalia)", "tp53", "NM_131327.2", 250, 700),
    ReferencePanelSpec("Drosophila melanogaster", "fruit fly", 7227, "Eukaryota (Animalia)", "p53", "NM_079725.4", 300, 750),
    ReferencePanelSpec("Caenorhabditis elegans", "roundworm", 6239, "Eukaryota (Animalia)", "cep-1", "NM_061215.4", 300, 750),
    ReferencePanelSpec("Arabidopsis thaliana", "thale cress", 3702, "Eukaryota (Plantae)", "ACT2", "NM_112764.4", 300, 750),
    ReferencePanelSpec("Saccharomyces cerevisiae", "baker's yeast", 559292, "Eukaryota (Fungi)", "ACT1", "NM_001179927.1", 250, 700),
    ReferencePanelSpec("Escherichia coli", "E. coli", 562, "Bacteria", "16S rRNA", "NR_024570.1", 80, 530),
    ReferencePanelSpec("Salmonella enterica", "Salmonella", 28901, "Bacteria", "16S rRNA", "NR_041696.1", 80, 530),
    ReferencePanelSpec("Pseudomonas aeruginosa", "P. aeruginosa", 287, "Bacteria", "16S rRNA", "NR_026078.1", 80, 530),
    ReferencePanelSpec("Bacillus subtilis", "B. subtilis", 1423, "Bacteria", "16S rRNA", "NR_112116.2", 80, 530),
    ReferencePanelSpec("Staphylococcus aureus", "S. aureus", 1280, "Bacteria", "16S rRNA", "NR_118997.2", 80, 530),
)


def _cosine(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return float(dot / (na * nb))


class SpeciesReferencePanel:
    """In-memory DNABERT-S reference embedding panel with novelty/tie guards."""

    def __init__(
        self,
        entries: list[dict[str, Any]],
        *,
        model_id: str = DNABERT_S_MODEL_ID,
        embedding_dim: int = DNABERT_S_EMBEDDING_DIM,
        built_at: str | None = None,
    ) -> None:
        self.model_id = model_id
        self.embedding_dim = embedding_dim
        self.built_at = built_at
        self.entries = [
            e
            for e in entries
            if isinstance(e.get("embedding"), list) and len(e["embedding"]) == embedding_dim
        ]
        self.unique_species_count = len({e.get("taxid") or e.get("species") for e in self.entries})

    @classmethod
    def from_json_file(cls, path: str | Path | None = None) -> SpeciesReferencePanel | None:
        """Load panel.json if present; returns None cleanly when not yet built."""
        target = Path(path or os.environ.get("BIOMIND_SPECIES_PANEL_PATH", "/models/species_panel/panel.json"))
        if not target.is_file():
            return None
        payload = json.loads(target.read_text(encoding="utf-8"))
        return cls(
            entries=list(payload.get("entries") or []),
            model_id=str(payload.get("model_id") or DNABERT_S_MODEL_ID),
            embedding_dim=int(payload.get("embedding_dim") or DNABERT_S_EMBEDDING_DIM),
            built_at=payload.get("built_at"),
        )

    def classify(
        self,
        query_embedding: list[float],
        *,
        min_similarity: float = 0.70,
        tie_margin: float = 0.025,
        top_k: int = 5,
    ) -> dict[str, Any]:
        """Rank unique panel species by cosine similarity in DNABERT-S space."""
        scope_note = (
            f"DNABERT-S ({self.embedding_dim}-dim) similarity match across BioMind's curated "
            f"{self.unique_species_count}-species reference panel ({len(self.entries)} loci). "
            "Not a full-database match across all known species; verify with NCBI BLASTn or "
            "UniProt protein homology when available."
        )

        if not self.entries or len(query_embedding) != self.embedding_dim:
            return {
                "status": "panel_unavailable",
                "top_species": None,
                "top_common_name": None,
                "top_taxid": None,
                "top_kingdom": None,
                "top_similarity": None,
                "margin_over_runner_up": None,
                "model_id": self.model_id,
                "panel_species_count": self.unique_species_count,
                "panel_loci_count": len(self.entries),
                "matches": [],
                "scope_note": scope_note,
            }

        # Best locus hit per unique species/taxid
        best_by_species: dict[str, dict[str, Any]] = {}
        for entry in self.entries:
            sim = round(_cosine(query_embedding, entry["embedding"]), 4)
            key = str(entry.get("taxid") or entry.get("species") or "").lower()
            prev = best_by_species.get(key)
            if prev is None or sim > prev["similarity"]:
                best_by_species[key] = {
                    "species": entry.get("species"),
                    "common_name": entry.get("common_name"),
                    "taxid": entry.get("taxid"),
                    "kingdom": entry.get("kingdom"),
                    "gene": entry.get("gene"),
                    "accession": entry.get("accession"),
                    "similarity": sim,
                }

        ranked = sorted(best_by_species.values(), key=lambda x: -x["similarity"])
        top_matches = ranked[:top_k]
        top = top_matches[0]
        runner_up = top_matches[1] if len(top_matches) > 1 else None
        margin = round(top["similarity"] - runner_up["similarity"], 4) if runner_up else None

        if top["similarity"] < min_similarity:
            status = "out_of_panel"
        elif margin is not None and margin < tie_margin:
            status = "ambiguous_panel_match"
        else:
            status = "panel_match"

        return {
            "status": status,
            "top_species": top["species"] if status != "out_of_panel" else None,
            "top_common_name": top["common_name"] if status != "out_of_panel" else None,
            "top_taxid": top["taxid"] if status != "out_of_panel" else None,
            "top_kingdom": top["kingdom"] if status != "out_of_panel" else None,
            "top_similarity": top["similarity"],
            "margin_over_runner_up": margin,
            "model_id": self.model_id,
            "panel_species_count": self.unique_species_count,
            "panel_loci_count": len(self.entries),
            "min_similarity_threshold": min_similarity,
            "matches": top_matches,
            "scope_note": scope_note,
        }
