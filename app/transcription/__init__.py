"""Camada de transcricao: schemas, engine, pipeline, model manager, segmentacao."""

from .engine import TranscriptionEngine
from .model_manager import ModelManager, get_model_manager
from .pipeline import CancelledError, OfflinePipeline
from .schemas import MediaInfo, Segment, TranscriptionParams, TranscriptionResult, Word
from .segmentation import VadConfig, VadService

__all__ = [
    "TranscriptionEngine",
    "ModelManager",
    "get_model_manager",
    "OfflinePipeline",
    "CancelledError",
    "MediaInfo",
    "Segment",
    "TranscriptionParams",
    "TranscriptionResult",
    "Word",
    "VadConfig",
    "VadService",
]
