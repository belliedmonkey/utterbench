"""Deepgram Flux conversational streaming ASR adapter (`/v2/listen` WebSocket).

Implements Deepgram's model-integrated End-of-Turn lifecycle:
  `StartOfTurn` -> `Update` -> `EagerEndOfTurn` -> (`TurnResumed`)* -> `EndOfTurn`

Supports both `flux-general-en` and `flux-general-multi` with configurable
`eot_threshold`, `eager_eot_threshold`, `eot_timeout_ms`, and `keyterm` biasing.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncIterator
from urllib.parse import urlencode

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    TranscriptEvent,
)


class DeepgramFluxAdapter:
    """Streams PCM16LE to `wss://api.deepgram.com/v2/listen` (Deepgram Flux)."""

    id = "deepgram-flux"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        supports_translation=False,
        license_tag="proprietary",
        shipping_status="proprietary-api",
        vendor_pr_ready=False,
    )

    def __init__(self, model: str = "flux-general-en") -> None:
        self._default_model = model
        self._api_key: str | None = None

    async def warmup(self, cfg: RunConfig) -> None:
        self._api_key = os.environ.get("DEEPGRAM_API_KEY")
        if not self._api_key:
            raise RuntimeError(
                "DEEPGRAM_API_KEY environment variable is required for deepgram-flux."
            )

    def build_ws_url(self, cfg: RunConfig) -> str:
        """Build the `/v2/listen` WebSocket URL with Flux turn-detection and keyterm params."""
        lang_root = (cfg.language or "en").lower().split("-")[0]
        default_model = self._default_model if lang_root == "en" else "flux-general-multi"
        model = cfg.model or default_model
        base_url = str(cfg.extra.get("ws_base_url") or "wss://api.deepgram.com/v2/listen")

        params: list[tuple[str, str]] = [
            ("model", model),
            ("encoding", "linear16"),
            ("sample_rate", "16000"),
        ]
        if cfg.extra.get("eot_threshold") is not None:
            params.append(("eot_threshold", str(cfg.extra["eot_threshold"])))
        if cfg.extra.get("eager_eot_threshold") is not None:
            params.append(("eager_eot_threshold", str(cfg.extra["eager_eot_threshold"])))
        if cfg.extra.get("eot_timeout_ms") is not None:
            params.append(("eot_timeout_ms", str(int(cfg.extra["eot_timeout_ms"]))))
        for term in cfg.hotwords:
            clean = term.strip()
            if clean:
                params.append(("keyterm", clean))

        return f"{base_url}?{urlencode(params)}"

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        try:
            import websockets  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("Install optional cloud deps: `uv sync --extra cloud`.") from exc

        if not self._api_key:
            await self.warmup(cfg)

        url = self.build_ws_url(cfg)
        headers = {"Authorization": f"Token {self._api_key}"}
        send_close_stream = bool(cfg.extra.get("send_close_stream", True))

        async with websockets.connect(url, additional_headers=headers) as ws:
            async def _sender() -> None:
                async for chunk in chunks:
                    await ws.send(chunk.pcm16le)
                await ws.send(json.dumps({"type": "ForceEndTurn"}))
                if send_close_stream:
                    await ws.send(json.dumps({"type": "CloseStream"}))

            sender_task = asyncio.create_task(_sender())
            try:
                async for raw in ws:
                    if isinstance(raw, bytes):
                        continue
                    msg = json.loads(raw)
                    msg_type = str(msg.get("type") or "")
                    if msg_type != "TurnInfo":
                        if msg_type == "Error":
                            break
                        continue

                    event_name = str(msg.get("event") or "")
                    text = str(msg.get("transcript") or "").strip()
                    cursor_ms = int(float(msg.get("audio_window_end") or 0.0) * 1000.0)
                    turn_idx = msg.get("turn_index")
                    utt_id = f"turn-{turn_idx}" if turn_idx is not None else "utt-0"
                    raw_conf = msg.get("end_of_turn_confidence")
                    conf = float(raw_conf) if isinstance(raw_conf, (int, float)) else None
                    now_ns = time.perf_counter_ns()

                    if event_name in {"StartOfTurn", "Update"}:
                        if text:
                            yield TranscriptEvent(
                                kind="partial",
                                text=text,
                                recv_monotonic_ns=now_ns,
                                audio_cursor_ms=cursor_ms,
                                utterance_id=utt_id,
                                confidence=conf,
                            )
                    elif event_name == "EagerEndOfTurn":
                        yield TranscriptEvent(
                            kind="eager_eot",
                            text=text,
                            recv_monotonic_ns=now_ns,
                            audio_cursor_ms=cursor_ms,
                            utterance_id=utt_id,
                            confidence=conf,
                        )
                    elif event_name == "TurnResumed":
                        yield TranscriptEvent(
                            kind="turn_resumed",
                            text=text,
                            recv_monotonic_ns=now_ns,
                            audio_cursor_ms=cursor_ms,
                            utterance_id=utt_id,
                            confidence=conf,
                        )
                    elif event_name == "EndOfTurn":
                        if text:
                            yield TranscriptEvent(
                                kind="final",
                                text=text,
                                recv_monotonic_ns=now_ns,
                                audio_cursor_ms=cursor_ms,
                                utterance_id=utt_id,
                                confidence=conf,
                            )
                        yield TranscriptEvent(
                            kind="eot",
                            text=text,
                            recv_monotonic_ns=now_ns,
                            audio_cursor_ms=cursor_ms,
                            utterance_id=utt_id,
                            confidence=conf,
                        )
            finally:
                sender_task.cancel()

    async def close(self) -> None:
        return None
