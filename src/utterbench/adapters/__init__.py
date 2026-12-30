"""Streaming adapter package."""

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    StreamingAdapter,
    TranscriptEvent,
)
from utterbench.adapters.post_corrector import (
    CorrectionResult,
    PhoneticBiasWrapperAdapter,
    PhoneticHotwordCorrector,
)
from utterbench.adapters.registry import create_adapter, discover_adapters

__all__ = [
    "AdapterCapabilities",
    "AudioChunk",
    "CorrectionResult",
    "PhoneticBiasWrapperAdapter",
    "PhoneticHotwordCorrector",
    "RunConfig",
    "StreamingAdapter",
    "TranscriptEvent",
    "create_adapter",
    "discover_adapters",
]
