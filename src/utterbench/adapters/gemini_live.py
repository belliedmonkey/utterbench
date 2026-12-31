"""Google Gemini Live / Transcribe-Live WebSocket streaming adapter (`GEMINI_API_KEY`)."""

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
    """Streams 16 kHz PCM16LE to Google Gemini Live v1beta BidiGenerateContent API.

    Defaults to `models/gemini-3.5-transcribe-live` (verified live on v1beta),
    emitting real-time `partial` events from `interimInputTranscription`, `final`
    events from `inputTranscription`, and `eot` on turn completion.

    Also supports native-audio S2S models (`models/gemini-3.8-live`,
    `models/gemini-3.5-live-translate-preview`) by switching to
    `responseModalities: ["AUDIO"]` + `outputAudioTranscription: {}` when required,
    passing optional `inputAudioTranscription.languageCodes` hints to prevent
    short-utterance language drift, and emitting `meta` events on `goAway` /
    `sessionResumptionUpdate` frames.
    """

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

    def __init__(self, model: str = "models/gemini-3.5-transcribe-live") -> None:
        self._default_model = model
        self._api_key: str | None = None

    @staticmethod
    def _requires_audio_modality(model: str, cfg: RunConfig) -> bool:
        explicit = str(cfg.extra.get("response_modality") or "").upper()
        if explicit == "AUDIO":
            return True
        if explicit == "TEXT":
            return False
        lower = model.lower()
        return any(tag in lower for tag in ("3.8-live", "native-audio", "live-translate"))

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
            "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
            f"?key={self._api_key}"
        )

        audio_only = self._requires_audio_modality(model, cfg)
        in_tx_cfg: dict[str, object] = {}
        raw_hints = cfg.extra.get("language_hints")
        if isinstance(raw_hints, (list, tuple)):
            clean_hints = [str(code).strip() for code in raw_hints if str(code).strip()][:32]
            if clean_hints:
                in_tx_cfg["languageCodes"] = clean_hints

        setup_body: dict[str, object] = {
            "model": model,
            "generationConfig": {"responseModalities": ["AUDIO" if audio_only else "TEXT"]},
            "inputAudioTranscription": in_tx_cfg,
        }
        if audio_only:
            setup_body["outputAudioTranscription"] = {}
        if cfg.extra.get("enable_session_resumption"):
            resumption_cfg: dict[str, object] = {}
            if cfg.extra.get("resumption_handle"):
                resumption_cfg["handle"] = str(cfg.extra["resumption_handle"])
            setup_body["sessionResumption"] = resumption_cfg
        if cfg.hotwords or cfg.target_language:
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
            setup_body["systemInstruction"] = {"parts": [{"text": instruction}]}

        setup_msg = {"setup": setup_body}

        async with websockets.connect(ws_url, max_size=None) as ws:
            await ws.send(json.dumps(setup_msg))
            _ = await ws.recv()  # setupComplete ack

            async def _sender() -> None:
                async for chunk in chunks:
                    payload = {
                        "realtimeInput": {
                            "audio": {
                                "mimeType": f"audio/pcm;rate={chunk.sample_rate_hz}",
                                "data": base64.b64encode(chunk.pcm16le).decode("ascii"),
                            }
                        }
                    }
                    await ws.send(json.dumps(payload))
                await ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))

            sender_task = asyncio.create_task(_sender())
            cursor_ms = 0
            saw_interim = False
            try:
                async for raw in ws:
                    msg = json.loads(raw)
                    go_away = msg.get("goAway")
                    if isinstance(go_away, dict):
                        yield TranscriptEvent(
                            kind="meta",
                            text=f"goAway:timeLeft={go_away.get('timeLeft', 'unknown')}",
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    resumption = msg.get("sessionResumptionUpdate")
                    if isinstance(resumption, dict) and resumption.get("newHandle"):
                        yield TranscriptEvent(
                            kind="meta",
                            text=f"sessionResumption:resumable={bool(resumption.get('resumable', True))}",
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    server_content = msg.get("serverContent") or {}
                    interim_tx = server_content.get("interimInputTranscription") or {}
                    if interim_tx.get("text"):
                        saw_interim = True
                        yield TranscriptEvent(
                            kind="partial",
                            text=interim_tx["text"],
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    in_tx = server_content.get("inputTranscription") or {}
                    if in_tx.get("text"):
                        yield TranscriptEvent(
                            kind="final" if saw_interim else "partial",
                            text=in_tx["text"],
                            recv_monotonic_ns=time.perf_counter_ns(),
                            audio_cursor_ms=cursor_ms,
                        )
                    out_tx = server_content.get("outputTranscription") or {}
                    if out_tx.get("text"):
                        out_kind = "translation" if cfg.target_language else "final"
                        yield TranscriptEvent(
                            kind=out_kind,
                            text=out_tx["text"],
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
                    if server_content.get("turnComplete") or (saw_interim and in_tx.get("text")):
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
