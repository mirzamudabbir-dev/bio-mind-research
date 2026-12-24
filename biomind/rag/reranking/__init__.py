"""Cross-encoder reranking wrapper for BioMind RAG (BAAI/bge-reranker-base)."""

from biomind.rag.reranking.bge_reranker import BgeReranker, RerankerProtocol

__all__ = ["BgeReranker", "RerankerProtocol"]
