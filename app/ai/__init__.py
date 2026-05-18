"""Camada de IA: sumarizacao hierarquica e busca semantica."""
from .semantic_search import NoopSemanticIndex, SearchHit, SemanticIndex
from .summarization import NoopSummarizer, OllamaSummarizer, Summarizer

__all__ = [
    "NoopSemanticIndex",
    "NoopSummarizer",
    "OllamaSummarizer",
    "SearchHit",
    "SemanticIndex",
    "Summarizer",
]
