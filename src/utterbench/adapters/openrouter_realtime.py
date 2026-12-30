"""OpenRouter Realtime WebSocket adapter (transparently tagged `openrouter-proxy`)."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from collections.abc import AsyncIterator

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    TranscriptEvent,
)


class OpenRouterRealtimeAdapter:
    """Streams PCM16LE via `wss://openrouter.ai/api/alpha/realtime`.

    Supports single-key evaluation of ElevenLabs `scribe-v2-realtime` (native
    `input_audio_chunk` / `partial_transcript` / `committed_transcript` framing)
    as well as OpenAI-style realtime audio models hosted on OpenRouter.
    Scorecards transparently mark `transport: "openrouter-proxy"` so proxy hop
    overhead is disclosed.
    """

    id = "openrouter-realtime"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="openrouter-proxy",
        supports_partials=True,
        supports_hotwords=False,
        supports_eot=True,
        supports_translation=False,
        license_tag="proprietary",
        shipping_status="proprietary-api",
    )

    def __init__(self, model: str = "elevenlabs/scribe-v2-realtime") -> None:
        self._default_model = model
        self._api_key: str | None = None

    async def warmup(self, cfg: RunConfig) -> None:
        self._api_key = os.environ.get("OPENROUTER_API_KEY")
        if not self._api_key:
            raise RuntimeError(
                "OPENROUTER_API_KEY environment variable is required for openrouter-realtime."
            )

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        try:
            import websockets  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("Install optional cloud deps: `uv sync --extra cloud`.") from exc

        if not self._api_key:
            await self.warmup(cfg)

        model = cfg.model or self._default_model
        url = f"wss://openrouter.ai/api/alpha/realtime?model={model}"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        is_elevenlabs_scribe = "elevenlabs/" in model or "scribe" in model

        async with websockets.connect(url, additional_headers=headers) as ws:
            if is_elevenlabs_scribe:
                async def _sender_scribe() -> None:
                    buf: list[AudioChunk] = []
                    async for chunk in chunks:
                        buf.append(chunk)
                    for idx, chunk in enumerate(buf):
                        is_last = idx == len(buf) - 1
                        await ws.send(
                            json.dumps(
                                {
                                    "message_type": "input_audio_chunk",
                                    "audio_base_64": base64.b64encode(chunk.pcm16le).decode("ascii"),
                                    "commit": is_last,
                                    "sample_rate": 16000,
                                }
                            )
                        )

                sender_task = asyncio.create_task(_sender_scribe())
                cursor_ms = 0
                try:
                    async for raw in ws:
                        ev = json.loads(raw)
                        mt = str(ev.get("message_type") or "")
                        text = str(ev.get("text") or "").strip()
                        if mt == "partial_transcript" and text:
                            yield TranscriptEvent(
                                kind="partial",
                                text=text,
                                recv_monotonic_ns=time.perf_counter_ns(),
                                audio_cursor_ms=cursor_ms,
                            )
                        elif mt in {"committed_transcript", "committed_transcript_with_timestamps"}:
                            if text:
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
                            break
                        elif "error" in mt:
                            break
                finally:
                    sender_task.cancel()
                return

            session_cfg: dict[str, object] = {"modalities": ["text"]}
            if cfg.hotwords:
                session_cfg["instructions"] = (
                    "Transcribe verbatim and preserve these domain terms: "
                    + ", ".join(cfg.hotwords)
                )
            await ws.send(json.dumps({"type": "session.update", "session": session_cfg}))

            async def _sender_openai() -> None:
                async for chunk in chunks:
                    await ws.send(
                        json.dumps(
                            {
                                "type": "input_audio_buffer.append",
                                "audio": base64.b64encode(chunk.pcm16le).decode("ascii"),
                            }
                        )
                    )
                await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))

            sender_task = asyncio.create_task(_sender_openai())
            cursor_ms = 0
            try:
                async for raw in ws:
                    ev = json.loads(raw)
                    ev_type = str(ev.get("type") or "")
                    delta = str(ev.get("delta") or ev.get("transcript") or "")
                    if "delta" in ev_type and delta:
                        yield TranscriptEvent(
                            kind="partial",
                            text=delta,
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    elif "completed" in ev_type and delta:
                        yield TranscriptEvent(
                            kind="final",
                            text=delta,
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                        yield TranscriptEvent(
                            kind="eot",
                            text="",
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                        break
            finally:
                sender_task.cancel()

    async def close(self) -> None:
        return None
