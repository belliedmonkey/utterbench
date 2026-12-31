"""Fish Audio Realtime ASR WebSocket adapter (MessagePack binary frames + smart EoT)."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import AsyncIterator

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    TranscriptEvent,
)


class FishRealtimeAdapter:
    """Streams PCM16LE to `wss://api.fish.audio/v1/asr/realtime` (`transcribe-stream-2`)."""

    id = "fish-realtime"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=False,
        supports_eot=True,
        supports_translation=False,
        license_tag="proprietary",
        shipping_status="proprietary-api",
    )

    def __init__(self, model: str = "transcribe-stream-2") -> None:
        self._default_model = model
        self._api_key: str | None = None

    async def warmup(self, cfg: RunConfig) -> None:
        self._api_key = os.environ.get("FISH_AUDIO_API_KEY")
        if not self._api_key:
            raise RuntimeError(
                "FISH_AUDIO_API_KEY (with `stt:write` scope) is required for fish-realtime."
            )

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        try:
            import msgpack  # type: ignore[import-not-found]
            import websockets  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("Install optional cloud deps: `uv sync --extra cloud`.") from exc

        if not self._api_key:
            await self.warmup(cfg)

        model = cfg.model or self._default_model
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "model": model,
        }
        url = "wss://api.fish.audio/v1/asr/realtime"

        async with websockets.connect(url, additional_headers=headers) as ws:
            config_frame = msgpack.packb(
                {
                    "type": "config",
                    "audio": {
                        "format": "pcm_s16le",
                        "sample_rate": 16000,
                        "channels": 1,
                    },
                    "turn_detection": {"mode": "auto", "eager": True},
                    "results": {"drafts": True, "diarize": False},
                }
            )
            await ws.send(config_frame)

            async def _sender() -> None:
                async for chunk in chunks:
                    await ws.send(msgpack.packb({"type": "audio", "data": chunk.pcm16le}))
                await ws.send(msgpack.packb({"type": "audio_done"}))

            sender_task = asyncio.create_task(_sender())
            try:
                async for raw in ws:
                    msg = msgpack.unpackb(raw, raw=False) if isinstance(raw, bytes) else {}
                    ev_type = str(msg.get("type") or "")
                    text = str(msg.get("text") or "").strip()
                    cursor_ms = int(msg.get("audio_end_ms") or msg.get("audio_ms") or 0)
                    if ev_type == "draft" and text:
                        yield TranscriptEvent(
                            kind="partial",
                            text=text,
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    elif ev_type == "eager_end_of_turn":
                        yield TranscriptEvent(
                            kind="eager_eot",
                            text=text,
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    elif ev_type == "turn_resumed":
                        yield TranscriptEvent(
                            kind="turn_resumed",
                            text=text,
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    elif ev_type == "committed" and text:
                        yield TranscriptEvent(
                            kind="final",
                            text=text,
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                        yield TranscriptEvent(
                            kind="eot",
                            text="",
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    elif ev_type in {"session_done", "error"}:
                        break
            finally:
                sender_task.cancel()

    async def close(self) -> None:
        return None
