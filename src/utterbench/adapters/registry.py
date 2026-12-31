"""Adapter discovery via built-ins and `utterbench.adapters` entry points."""

from __future__ import annotations

from importlib import metadata

from utterbench.adapters.apple_speechanalyzer import AppleSpeechAnalyzerAdapter
from utterbench.adapters.base import StreamingAdapter
from utterbench.adapters.deepgram_flux import DeepgramFluxAdapter
from utterbench.adapters.fish_realtime import FishRealtimeAdapter
from utterbench.adapters.gemini_live import GeminiLiveAdapter
from utterbench.adapters.local_cli import (
    ParakeetLocalAdapter,
    QuickASRLocalAdapter,
    Qwen3MLXAdapter,
    WhisperTurboLocalAdapter,
)
from utterbench.adapters.mock_streaming import MockStreamingAdapter
from utterbench.adapters.openrouter_realtime import OpenRouterRealtimeAdapter
from utterbench.adapters.qwen_realtime import QwenRealtimeAdapter
from utterbench.adapters.vendor_stubs import (
    AssemblyAIVendorStub,
    DeepgramVendorStub,
    GeminiTranslateLiveVendorStub,
    OpenAIRealtimeVendorStub,
    SonioxVendorStub,
)

BUILTIN_ADAPTERS: dict[str, type[StreamingAdapter]] = {
    "mock-streaming": MockStreamingAdapter,
    "deepgram-flux": DeepgramFluxAdapter,
    "gemini-live": GeminiLiveAdapter,
    "qwen-realtime": QwenRealtimeAdapter,
    "fish-realtime": FishRealtimeAdapter,
    "openrouter-realtime": OpenRouterRealtimeAdapter,
    "apple-speechanalyzer": AppleSpeechAnalyzerAdapter,
    "local-mlx-qwen3": Qwen3MLXAdapter,
    "local-parakeet-tdt": ParakeetLocalAdapter,
    "local-whisper-turbo": WhisperTurboLocalAdapter,
    "local-quickasr": QuickASRLocalAdapter,
    "vendor-deepgram": DeepgramVendorStub,
    "vendor-soniox": SonioxVendorStub,
    "vendor-assemblyai": AssemblyAIVendorStub,
    "vendor-gemini-translate-live": GeminiTranslateLiveVendorStub,
    "vendor-openai-realtime": OpenAIRealtimeVendorStub,
}


def discover_adapters() -> dict[str, type[StreamingAdapter]]:
    """Return built-in plus third-party `utterbench.adapters` plugin classes."""
    adapters: dict[str, type[StreamingAdapter]] = dict(BUILTIN_ADAPTERS)
    try:
        eps = metadata.entry_points(group="utterbench.adapters")
    except TypeError:  # pragma: no cover
        eps = ()
    for ep in eps:
        if ep.name not in adapters:
            loaded = ep.load()
            adapters[ep.name] = loaded
    return adapters


def create_adapter(adapter_id: str) -> StreamingAdapter:
    adapters = discover_adapters()
    if adapter_id not in adapters:
        known = ", ".join(sorted(adapters))
        raise KeyError(f"Unknown adapter `{adapter_id}`. Available: {known}")
    return adapters[adapter_id]()
