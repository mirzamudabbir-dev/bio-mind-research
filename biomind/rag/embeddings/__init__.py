"""Text embedding wrapper for BioMind RAG (384-dim BGE-small-en-v1.5 only)."""

from biomind.rag.embeddings.bge import BgeTextEmbedder, EmbedderProtocol

__all__ = ["BgeTextEmbedder", "EmbedderProtocol"]
