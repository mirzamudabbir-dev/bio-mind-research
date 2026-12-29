"""DNA sequence lookup (BLASTn) and comparison utilities with provenance."""

from biomind.bioinformatics.alignment.blast import (
    BlastHit,
    BlastSearchResult,
    NcbiBlastAdapter,
    parse_blast_xml,
)
from biomind.bioinformatics.alignment.compare import (
    ConservedRun,
    MultiSequenceComparisonResult,
    PairwiseComparison,
    SequenceDetail,
    SequenceDifference,
    compare_dna_sequences,
    compare_pair,
    compute_kmer_jaccard,
    compute_sequence_detail,
    reverse_complement,
)

from biomind.bioinformatics.alignment.species_panel import (
    CURATED_SPECIES_PANEL,
    ReferencePanelSpec,
    SpeciesReferencePanel,
)
from biomind.bioinformatics.alignment.taxonomy import (
    LineageNode,
    NcbiTaxonomyAdapter,
    TaxonRecord,
    compute_lca,
    extract_species_hint_from_title,
    identify_species,
    parse_taxonomy_xml,
)

__all__ = [
    "BlastHit",
    "BlastSearchResult",
    "CURATED_SPECIES_PANEL",
    "ConservedRun",
    "LineageNode",
    "MultiSequenceComparisonResult",
    "NcbiBlastAdapter",
    "NcbiTaxonomyAdapter",
    "PairwiseComparison",
    "ReferencePanelSpec",
    "SequenceDetail",
    "SequenceDifference",
    "SpeciesReferencePanel",
    "TaxonRecord",
    "compare_dna_sequences",
    "compare_pair",
    "compute_kmer_jaccard",
    "compute_lca",
    "compute_sequence_detail",
    "extract_species_hint_from_title",
    "identify_species",
    "parse_blast_xml",
    "parse_taxonomy_xml",
    "reverse_complement",
]
