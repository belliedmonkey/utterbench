"""QwenCloud / Alibaba DashScope Realtime WebSocket adapter (`qwen3-asr-flash-realtime`)."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import time
import uuid
from collections.abc import AsyncIterator

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    TranscriptEvent,
)


class QwenRealtimeAdapter:
    """Full-duplex WebSocket streaming adapter for DashScope `qwen3-asr-flash-realtime`."""

    id = "qwen-realtime"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        supports_translation=False,
        license_tag="proprietary",
        shipping_status="proprietary-api",
    )

    def __init__(self, model: str = "qwen3-asr-flash-realtime") -> None:
        self._default_model = model
        self._api_key: str | None = None
        self._ws_url = os.environ.get(
            "DASHSCOPE_WS_URL", "wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime"
        )

    async def warmup(self, cfg: RunConfig) -> None:
        self._api_key = os.environ.get("DASHSCOPE_API_KEY")
        if not self._api_key:
            raise RuntimeError("DASHSCOPE_API_KEY environment variable is required for qwen-realtime.")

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
        base_url = self._ws_url.rstrip("/")
        url = f"{base_url}?model={model}" if "model=" not in base_url else base_url
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "OpenAI-Beta": "realtime=v1",
        }

        transcription_cfg: dict[str, object] = {}
        if cfg.hotwords:
            transcription_cfg["corpus"] = {"text": ", ".join(cfg.hotwords)}

        use_server_vad = bool(cfg.extra.get("server_vad", True))
        turn_detection: dict[str, object] | None = (
            {"type": "server_vad", "threshold": 0.2, "silence_duration_ms": 800}
            if use_server_vad
            else None
        )

        session_update = {
            "event_id": f"evt_{uuid.uuid4().hex[:12]}",
            "type": "session.update",
            "session": {
                "modalities": ["text"],
                "input_audio_format": "pcm",
                "sample_rate": 16000,
                "input_audio_transcription": transcription_cfg,
                "turn_detection": turn_detection,
            },
        }

        async with websockets.connect(url, additional_headers=headers) as ws:
            await ws.send(json.dumps(session_update))

            async def _sender() -> None:
                async for chunk in chunks:
                    await ws.send(
                        json.dumps(
                            {
                                "type": "input_audio_buffer.append",
                                "audio": base64.b64encode(chunk.pcm16le).decode("ascii"),
                            }
                        )
                    )
                if use_server_vad:
                    # Append 1s trailing silence so server_vad flushes the final turn cleanly.
                    silence_b64 = base64.b64encode(b"\x00" * 6400).decode("ascii")
                    for _ in range(5):
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "input_audio_buffer.append",
                                    "audio": silence_b64,
                                }
                            )
                        )
                else:
                    await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))
                await ws.send(json.dumps({"type": "session.finish"}))

            sender_task = asyncio.create_task(_sender())
            cursor_ms = 0
            try:
                async for raw in ws:
                    msg = json.loads(raw)
                    ev_type = str(msg.get("type") or "")
                    if ev_type == "conversation.item.input_audio_transcription.text":
                        live_text = f"{msg.get('text') or ''}{msg.get('stash') or ''}".strip()
                        if live_text:
                            yield TranscriptEvent(
                                kind="partial",
                                text=live_text,
                                recv_monotonic_ns=time.perf_counter_ns(),
                                audio_cursor_ms=cursor_ms,
                            )
                    elif ev_type == "conversation.item.input_audio_transcription.completed":
                        final_text = str(msg.get("transcript") or "").strip()
                        if final_text:
                            yield TranscriptEvent(
                                kind="final",
                                text=final_text,
                                recv_monotonic_ns=time.perf_counter_ns(),
                                audio_cursor_ms=cursor_ms,
                            )
                            yield TranscriptEvent(
                                kind="eot",
                                text="",
                                recv_monotonic_ns=time.perf_counter_ns(),
                                audio_cursor_ms=cursor_ms,
                            )
                    elif ev_type in {"session.finished", "error"}:
                        break
            finally:
                sender_task.cancel()

    async def close(self) -> None:
        return None
