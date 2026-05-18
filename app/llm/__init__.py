"""Camada LLM: cliente Ollama e Protocol LLMProvider."""
from .base import LLMProvider
from .ollama_client import OllamaClient, OllamaError

__all__ = ["LLMProvider", "OllamaClient", "OllamaError"]
