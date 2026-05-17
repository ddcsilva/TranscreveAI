"""Camada de IA: sumarizacao e busca semantica (stubs para evolucao)."""
from .semantic_search import NoopSemanticIndex, SearchHit, SemanticIndex
from .summarization import NoopSummarizer, Summarizer

__all__ = ["NoopSemanticIndex", "SearchHit", "SemanticIndex", "NoopSummarizer", "Summarizer"]
