"""QwenCloud / Alibaba DashScope Realtime WebSocket adapter (Qwen3-ASR / Paraformer / Gummy)."""

from __future__ import annotations

import asyncio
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
    """Full-duplex WebSocket streaming adapter for DashScope Model Studio ASR & translation."""

    id = "qwen-realtime"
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

    def __init__(self, model: str = "paraformer-realtime-v2") -> None:
        self._default_model = model
        self._api_key: str | None = None
        self._ws_url = os.environ.get(
            "DASHSCOPE_WS_URL", "wss://dashscope-intl.aliyuncs.com/api-ws/v1/inference"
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
        task_id = uuid.uuid4().hex
        headers = {"Authorization": f"Bearer {self._api_key}"}

        params: dict[str, object] = {
            "format": "pcm",
            "sample_rate": 16000,
            "disfluency_removal_enabled": False,
        }
        if cfg.extra.get("vocabulary_id"):
            params["vocabulary_id"] = cfg.extra["vocabulary_id"]
        if cfg.hotwords:
            params["corpus"] = {"text": ", ".join(cfg.hotwords)}
        if cfg.target_language:
            params["translation_enabled"] = True
            params["translation_target_languages"] = [cfg.target_language]

        run_task = {
            "header": {
                "action": "run-task",
                "task_id": task_id,
                "streaming": "duplex",
            },
            "payload": {
                "task_group": "audio",
                "task": "asr",
                "function": "recognition",
                "model": model,
                "parameters": params,
                "input": {},
            },
        }

        async with websockets.connect(self._ws_url, additional_headers=headers) as ws:
            await ws.send(json.dumps(run_task))

            async def _sender() -> None:
                async for chunk in chunks:
                    await ws.send(chunk.pcm16le)
                finish_task = {
                    "header": {
                        "action": "finish-task",
                        "task_id": task_id,
                        "streaming": "duplex",
                    },
                    "payload": {"input": {}},
                }
                await ws.send(json.dumps(finish_task))

            sender_task = asyncio.create_task(_sender())
            try:
                async for raw in ws:
                    msg = json.loads(raw)
                    ev_type = (msg.get("header") or {}).get("event")
                    if ev_type == "result-generated":
                        output = (msg.get("payload") or {}).get("output") or {}
                        sentence = output.get("sentence") or {}
                        text = sentence.get("text", "")
                        is_end = bool(sentence.get("sentence_end"))
                        cursor = int(sentence.get("end_time") or 0)
                        if text:
                            yield TranscriptEvent(
                                kind="final" if is_end else "partial",
                                text=text,
                                recv_monotonic_ns=time.perf_counter_ns(),
                                audio_cursor_ms=cursor,
                            )
                        if is_end:
                            yield TranscriptEvent(
                                kind="eot",
                                text="",
                                recv_monotonic_ns=time.perf_counter_ns(),
                                audio_cursor_ms=cursor,
                            )
                    elif ev_type in {"task-finished", "task-failed"}:
                        break
            finally:
                sender_task.cancel()

    async def close(self) -> None:
        return None
