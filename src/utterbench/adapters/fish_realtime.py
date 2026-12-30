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
            start_frame = msgpack.packb(
                {"event": "start", "request": {"language": cfg.language, "sample_rate": 16000}}
            )
            await ws.send(start_frame)

            async def _sender() -> None:
                async for chunk in chunks:
                    await ws.send(msgpack.packb({"event": "audio", "audio": chunk.pcm16le}))
                await ws.send(msgpack.packb({"event": "stop"}))

            sender_task = asyncio.create_task(_sender())
            cursor_ms = 0
            try:
                async for raw in ws:
                    msg = msgpack.unpackb(raw, raw=False) if isinstance(raw, bytes) else {}
                    ev = msg.get("event")
                    text = str(msg.get("text") or "")
                    if ev == "draft" and text:
                        yield TranscriptEvent(
                            kind="partial",
                            text=text,
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    elif ev == "transcript" and text:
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
                    elif ev in {"finish", "error"}:
                        break
            finally:
                sender_task.cancel()

    async def close(self) -> None:
        return None
