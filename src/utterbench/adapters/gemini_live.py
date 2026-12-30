"""Google Gemini Live API streaming adapter (requires `GEMINI_API_KEY` + `[cloud]` extra)."""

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


class GeminiLiveAdapter:
    """Streams 16 kHz PCM16LE to Google Gemini Live WebSocket API with optional 30-term biasing."""

    id = "gemini-live"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        supports_translation=True,
        license_tag="proprietary",
        shipping_status="proprietary-api",
    )

    def __init__(self, model: str = "models/gemini-2.5-flash-native-audio-preview") -> None:
        self._default_model = model
        self._api_key: str | None = None

    async def warmup(self, cfg: RunConfig) -> None:
        self._api_key = os.environ.get("GEMINI_API_KEY")
        if not self._api_key:
            raise RuntimeError("GEMINI_API_KEY environment variable is required for gemini-live.")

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
        ws_url = (
            "wss://generativelanguage.googleapis.com/ws/"
            "google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContent"
            f"?key={self._api_key}"
        )

        instruction = "Transcribe the incoming audio verbatim with exact technical spelling."
        if cfg.hotwords:
            instruction += " Prefer these domain terms when phonetically plausible: " + ", ".join(
                cfg.hotwords
            )
        if cfg.target_language:
            instruction = (
                f"Simultaneously transcribe and translate into {cfg.target_language}. "
                + instruction
            )

        setup_msg = {
            "setup": {
                "model": model,
                "generationConfig": {"responseModalities": ["TEXT"]},
                "inputAudioTranscription": {},
                "systemInstruction": {"parts": [{"text": instruction}]},
            }
        }

        async with websockets.connect(ws_url, max_size=None) as ws:
            await ws.send(json.dumps(setup_msg))
            _ = await ws.recv()  # setupComplete ack

            async def _sender() -> None:
                async for chunk in chunks:
                    payload = {
                        "realtimeInput": {
                            "mediaChunks": [
                                {
                                    "mimeType": f"audio/pcm;rate={chunk.sample_rate_hz}",
                                    "data": base64.b64encode(chunk.pcm16le).decode("ascii"),
                                }
                            ]
                        }
                    }
                    await ws.send(json.dumps(payload))
                await ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))

            sender_task = asyncio.create_task(_sender())
            cursor_ms = 0
            try:
                async for raw in ws:
                    msg = json.loads(raw)
                    server_content = msg.get("serverContent") or {}
                    in_tx = server_content.get("inputTranscription") or {}
                    if in_tx.get("text"):
                        yield TranscriptEvent(
                            kind="partial",
                            text=in_tx["text"],
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    model_turn = server_content.get("modelTurn") or {}
                    for part in model_turn.get("parts") or []:
                        if part.get("text"):
                            kind = "translation" if cfg.target_language else "partial"
                            yield TranscriptEvent(
                                kind=kind,
                                text=part["text"],
                                recv_monotonic_ns=time.perf_counter_ns(),
                                audio_cursor_ms=cursor_ms,
                            )
                    if server_content.get("turnComplete"):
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
