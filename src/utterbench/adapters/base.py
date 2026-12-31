"""StreamingAdapter protocol and shared data structures (Stage-2 audio frame compatible)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable


@dataclass(frozen=True)
class AdapterCapabilities:
    mode: Literal["local", "cloud", "hybrid"]
    transport: Literal["in-process", "local-stdio", "direct-ws", "openrouter-proxy", "mock"]
    supports_partials: bool
    supports_hotwords: bool
    supports_eot: bool
    supports_translation: bool = False
    license_tag: str = "proprietary"
    shipping_status: Literal[
        "commercial-eligible", "benchmark-reference-only", "proprietary-api"
    ] = "proprietary-api"
    vendor_pr_ready: bool = False


@dataclass(frozen=True)
class AudioChunk:
    """Real-time audio chunk matching `schemas/audio_frame.schema.json`."""

    seq: int
    pcm16le: bytes
    sample_rate_hz: int = 16000
    channels: int = 1
    capture_monotonic_ns: int = 0
    sent_monotonic_ns: int = 0
    audio_cursor_ms: int = 0
    duration_ms: int = 100
    clock_drift_ppm: float = 0.0
    aec_applied: bool = False
    transport_type: Literal[
        "file-replay",
        "system-loopback",
        "microphone",
        "bluetooth-hfp",
        "bluetooth-a2dp",
        "virtual-device",
    ] = "file-replay"
    is_final: bool = False


@dataclass(frozen=True)
class TranscriptEvent:
    """Streaming transcript event matching `schemas/event_stream.schema.json`."""

    kind: Literal[
        "partial",
        "final",
        "eot",
        "eager_eot",
        "turn_resumed",
        "translation",
        "meta",
        "session_paused",
        "session_resumed",
        "session_ended",
    ]
    text: str
    recv_monotonic_ns: int
    audio_cursor_ms: int
    utterance_id: str = "utt-0"
    confidence: float | None = None
    language: str | None = None
    hotword_matches: tuple[str, ...] = ()
    sequence_number: int | None = None


@dataclass(frozen=True)
class RunConfig:
    language: str = "en"
    hotwords: tuple[str, ...] = ()
    target_language: str | None = None
    model: str | None = None
    extra: dict[str, object] = field(default_factory=dict)


@runtime_checkable
class StreamingAdapter(Protocol):
    """5-minute plug-in contract for any on-device or cloud streaming speech engine."""

    id: str
    capabilities: AdapterCapabilities

    async def warmup(self, cfg: RunConfig) -> None: ...

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]: ...

    async def close(self) -> None: ...
