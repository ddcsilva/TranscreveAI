"""Pipeline semântico: fila de jobs e orquestrador de sumarização."""

from .pipeline import ChunkSummaryResult, SummarizationPipeline, SummarizationResult
from .semantic_queue import SemanticJob, SemanticJobQueue

__all__ = [
    "ChunkSummaryResult",
    "SemanticJob",
    "SemanticJobQueue",
    "SummarizationPipeline",
    "SummarizationResult",
]
