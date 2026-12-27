"""Camada de IA: sumarizacao hierarquica."""

from .summarization import NoopSummarizer, OllamaSummarizer, Summarizer

__all__ = [
    "NoopSummarizer",
    "OllamaSummarizer",
    "Summarizer",
]
