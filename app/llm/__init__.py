"""Camada LLM: providers de linguagem (Ollama local, Gemini cloud)."""

from .base import LLMProvider
from .factory import create_llm_provider
from .gemini_client import GeminiClient, GeminiError
from .ollama_client import OllamaClient, OllamaError

__all__ = [
    "GeminiClient",
    "GeminiError",
    "LLMProvider",
    "OllamaClient",
    "OllamaError",
    "create_llm_provider",
]
