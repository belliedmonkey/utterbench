"""Ready-for-Vendor-PR adapter stubs for Deepgram, Soniox, and AssemblyAI.

Each stub exposes the exact streaming WebSocket URL, authentication header,
hotword/keyterm parameter name, End-of-Turn (EoT) event field, and a concise
reference skeleton so provider engineers or community contributors can ship a
working adapter PR in ~5 minutes per CONTRIBUTING.md.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    TranscriptEvent,
)


class _VendorPRStub:
    id: str
    vendor_name: str
    env_key: str
    ws_url: str
    auth_header: str
    hotword_param: str
    eot_field: str
    capabilities: AdapterCapabilities

    async def warmup(self, cfg: RunConfig) -> None:
        raise NotImplementedError(
            f"{self.vendor_name} adapter is marked `Ready for Vendor PR`. "
            f"Implement WebSocket streaming against `{self.ws_url}` using "
            f"`{self.env_key}` (`{self.auth_header}`), hotword field `{self.hotword_param}`, "
            f"and EoT field `{self.eot_field}`, then submit a PR per CONTRIBUTING.md."
        )

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        await self.warmup(cfg)
        if False:  # pragma: no cover - keeps method an async generator
            yield TranscriptEvent("final", "", 0, 0)

    async def close(self) -> None:
        return None


class DeepgramVendorStub(_VendorPRStub):
    """Ready-for-Vendor-PR stub for Deepgram Nova-3 (`/v1/listen`) and Flux (`/v2/listen`).

    Protocol Summary:
    - WebSocket URL (Nova-3): `wss://api.deepgram.com/v1/listen`
      WebSocket URL (Flux):   `wss://api.deepgram.com/v2/listen`
    - Auth Header:            `Authorization: Token <DEEPGRAM_API_KEY>`
    - Hotword Parameter:      Repeated query parameter `keyterm=<term>` (Nova-3 / Flux)
    - End-of-Turn (EoT):      Nova-3 -> `speech_final: true` or `type == "UtteranceEnd"`;
                              Flux   -> `type == "TurnInfo"` with `event == "EndOfTurn"`

    Reference Implementation Skeleton (~65 lines):
    ```python
    import asyncio, json, os, time
    from urllib.parse import urlencode
    import websockets

    class DeepgramAdapter:
        id = "deepgram-nova3"
        capabilities = DeepgramVendorStub.capabilities  # set vendor_pr_ready=False

        async def warmup(self, cfg: RunConfig) -> None:
            self._api_key = os.environ.get("DEEPGRAM_API_KEY")
            if not self._api_key:
                raise RuntimeError("DEEPGRAM_API_KEY is required.")

        async def stream(self, chunks, cfg: RunConfig):
            model = cfg.model or "nova-3"
            is_flux = model.startswith("flux")
            base = "wss://api.deepgram.com/v2/listen" if is_flux else "wss://api.deepgram.com/v1/listen"
            params: list[tuple[str, str]] = [
                ("model", model),
                ("encoding", "linear16"),
                ("sample_rate", "16000"),
                ("channels", "1"),
            ]
            if not is_flux:
                params += [
                    ("language", cfg.language),
                    ("interim_results", "true"),
                    ("endpointing", "300"),
                    ("utterance_end_ms", "1000"),
                ]
            for term in cfg.hotwords:
                params.append(("keyterm", term))

            url = f"{base}?{urlencode(params)}"
            headers = {"Authorization": f"Token {self._api_key}"}

            async with websockets.connect(url, additional_headers=headers) as ws:
                async def _sender():
                    async for chunk in chunks:
                        await ws.send(chunk.pcm16le)
                    close_evt = "ForceEndTurn" if is_flux else "CloseStream"
                    await ws.send(json.dumps({"type": close_evt}))

                sender_task = asyncio.create_task(_sender())
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        msg_type = msg.get("type")
                        if msg_type == "TurnInfo":  # Flux /v2/listen
                            text = str(msg.get("transcript") or "")
                            cursor = int(float(msg.get("audio_window_end") or 0.0) * 1000)
                            is_eot = msg.get("event") == "EndOfTurn"
                            if text:
                                yield TranscriptEvent("final" if is_eot else "partial", text, time.perf_counter_ns(), cursor)
                            if is_eot:
                                yield TranscriptEvent("eot", "", time.perf_counter_ns(), cursor)
                        elif msg_type == "Results":  # Nova-3 /v1/listen
                            alt = ((msg.get("channel") or {}).get("alternatives") or [{}])[0]
                            text = str(alt.get("transcript") or "")
                            cursor = int((float(msg.get("start") or 0.0) + float(msg.get("duration") or 0.0)) * 1000)
                            is_final = bool(msg.get("is_final"))
                            if text:
                                yield TranscriptEvent("final" if is_final else "partial", text, time.perf_counter_ns(), cursor)
                            if msg.get("speech_final"):
                                yield TranscriptEvent("eot", "", time.perf_counter_ns(), cursor)
                        elif msg_type == "UtteranceEnd":
                            cursor = int(float(msg.get("last_word_end") or 0.0) * 1000)
                            yield TranscriptEvent("eot", "", time.perf_counter_ns(), cursor)
                finally:
                    sender_task.cancel()
    ```
    """

    id = "vendor-deepgram"
    vendor_name = "Deepgram (Nova-3 / Flux)"
    env_key = "DEEPGRAM_API_KEY"
    ws_url = "wss://api.deepgram.com/v1/listen"
    auth_header = "Authorization: Token <DEEPGRAM_API_KEY>"
    hotword_param = "keyterm"
    eot_field = "speech_final / UtteranceEnd (Nova-3) | TurnInfo.event==EndOfTurn (Flux)"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        license_tag="proprietary",
        shipping_status="proprietary-api",
        vendor_pr_ready=True,
    )


class SonioxVendorStub(_VendorPRStub):
    """Ready-for-Vendor-PR stub for Soniox Real-Time WebSocket (`stt-rt-v6`).

    Protocol Summary:
    - WebSocket URL:      `wss://stt-rt.soniox.com/transcribe-websocket`
    - Auth Header:        `Authorization: Bearer <SONIOX_API_KEY>` (or legacy `api_key` JSON field)
    - Hotword Parameter:  Initial JSON config `context.terms` (`{"context": {"terms": [...]}}`)
    - End-of-Turn (EoT):  Semantic endpoint token `token.text == "<end>"` (with
                          `enable_endpoint_detection: true`) or manual `{"type": "finalize"}`
                          emitting `token.text == "<fin>"`

    Reference Implementation Skeleton (~70 lines):
    ```python
    import asyncio, json, os, time
    import websockets

    class SonioxAdapter:
        id = "soniox-stt-rt-v6"
        capabilities = SonioxVendorStub.capabilities  # set vendor_pr_ready=False

        async def warmup(self, cfg: RunConfig) -> None:
            self._api_key = os.environ.get("SONIOX_API_KEY")
            if not self._api_key:
                raise RuntimeError("SONIOX_API_KEY is required.")

        async def stream(self, chunks, cfg: RunConfig):
            url = "wss://stt-rt.soniox.com/transcribe-websocket"
            headers = {"Authorization": f"Bearer {self._api_key}"}
            config_frame: dict[str, object] = {
                "model": cfg.model or "stt-rt-v6",
                "audio_format": "pcm_s16le",
                "sample_rate": 16000,
                "num_channels": 1,
                "language_hints": [cfg.language.split("-")[0]],
                "enable_endpoint_detection": True,
            }
            if cfg.hotwords:
                config_frame["context"] = {"terms": list(cfg.hotwords)}
            if cfg.target_language:
                config_frame["translation"] = {
                    "type": "one_way",
                    "target_language": cfg.target_language,
                }

            async with websockets.connect(url, additional_headers=headers) as ws:
                await ws.send(json.dumps(config_frame))

                async def _sender():
                    async for chunk in chunks:
                        await ws.send(chunk.pcm16le)
                    await ws.send(json.dumps({"type": "finalize"}))
                    await ws.send(b"")  # empty binary frame closes audio stream

                sender_task = asyncio.create_task(_sender())
                final_buf: list[str] = []
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        tokens = msg.get("tokens") or []
                        provisional: list[str] = []
                        cursor = int(msg.get("final_audio_proc_ms") or 0)
                        saw_eot = False
                        for tok in tokens:
                            txt = str(tok.get("text") or "")
                            if txt in {"<end>", "<fin>"}:
                                saw_eot = True
                                continue
                            if tok.get("translation_status") == "translation" and txt:
                                yield TranscriptEvent("translation", txt, time.perf_counter_ns(), cursor)
                            elif tok.get("is_final"):
                                final_buf.append(txt)
                            else:
                                provisional.append(txt)
                        if provisional:
                            yield TranscriptEvent("partial", "".join(final_buf + provisional).strip(), time.perf_counter_ns(), cursor)
                        if saw_eot:
                            committed = "".join(final_buf).strip()
                            if committed:
                                yield TranscriptEvent("final", committed, time.perf_counter_ns(), cursor)
                                final_buf.clear()
                            yield TranscriptEvent("eot", "", time.perf_counter_ns(), cursor)
                        if msg.get("finished"):
                            break
                finally:
                    sender_task.cancel()
    ```
    """

    id = "vendor-soniox"
    vendor_name = "Soniox (stt-rt-v6)"
    env_key = "SONIOX_API_KEY"
    ws_url = "wss://stt-rt.soniox.com/transcribe-websocket"
    auth_header = "Authorization: Bearer <SONIOX_API_KEY>"
    hotword_param = "context.terms"
    eot_field = "tokens[].text in {'<end>', '<fin>'} (enable_endpoint_detection=true)"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        supports_translation=True,
        license_tag="proprietary",
        shipping_status="proprietary-api",
        vendor_pr_ready=True,
    )


class AssemblyAIVendorStub(_VendorPRStub):
    """Ready-for-Vendor-PR stub for AssemblyAI Streaming Realtime v3.

    Protocol Summary:
    - WebSocket URL:      `wss://streaming.assemblyai.com/v3/ws`
                          (regional: `streaming.us.assemblyai.com`, `streaming.eu.assemblyai.com`)
    - Auth Header:        `Authorization: <ASSEMBLYAI_API_KEY>` (raw API key, NO `Bearer` prefix)
    - Hotword Parameter:  `keyterms_prompt` (query parameter / session config list of domain terms)
    - End-of-Turn (EoT):  `type == "Turn"` with `end_of_turn: true` (and `end_of_turn_confidence`)

    Reference Implementation Skeleton (~65 lines):
    ```python
    import asyncio, json, os, time
    from urllib.parse import urlencode
    import websockets

    class AssemblyAIAdapter:
        id = "assemblyai-streaming-v3"
        capabilities = AssemblyAIVendorStub.capabilities  # set vendor_pr_ready=False

        async def warmup(self, cfg: RunConfig) -> None:
            self._api_key = os.environ.get("ASSEMBLYAI_API_KEY")
            if not self._api_key:
                raise RuntimeError("ASSEMBLYAI_API_KEY is required.")

        async def stream(self, chunks, cfg: RunConfig):
            params: dict[str, object] = {
                "speech_model": cfg.model or "assemblyai-stt-3-7-realtime-agent",
                "sample_rate": 16000,
                "encoding": "pcm_s16le",
                "format_turns": "true",
            }
            if cfg.hotwords:
                params["keyterms_prompt"] = json.dumps(list(cfg.hotwords))

            url = f"wss://streaming.assemblyai.com/v3/ws?{urlencode(params)}"
            headers = {"Authorization": self._api_key}  # Raw API key (no Bearer prefix)

            async with websockets.connect(url, additional_headers=headers) as ws:
                _ = await ws.recv()  # Begin session handshake message

                async def _sender():
                    async for chunk in chunks:
                        await ws.send(chunk.pcm16le)
                    await ws.send(json.dumps({"type": "Terminate"}))

                sender_task = asyncio.create_task(_sender())
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        ev_type = msg.get("type")
                        if ev_type == "Turn":
                            transcript = str(msg.get("transcript") or "")
                            words = msg.get("words") or []
                            cursor = int(words[-1].get("end") or 0) if words else 0
                            is_eot = bool(msg.get("end_of_turn"))
                            if transcript:
                                yield TranscriptEvent(
                                    kind="final" if is_eot else "partial",
                                    text=transcript,
                                    recv_monotonic_ns=time.perf_counter_ns(),
                                    audio_cursor_ms=cursor,
                                    confidence=msg.get("end_of_turn_confidence"),
                                )
                            if is_eot:
                                yield TranscriptEvent(
                                    kind="eot",
                                    text="",
                                    recv_monotonic_ns=time.perf_counter_ns(),
                                    audio_cursor_ms=cursor,
                                )
                        elif ev_type == "Termination":
                            break
                finally:
                    sender_task.cancel()
    ```
    """

    id = "vendor-assemblyai"
    vendor_name = "AssemblyAI (Streaming Realtime)"
    env_key = "ASSEMBLYAI_API_KEY"
    ws_url = "wss://streaming.assemblyai.com/v3/ws"
    auth_header = "Authorization: <ASSEMBLYAI_API_KEY>"
    hotword_param = "keyterms_prompt"
    eot_field = "type=='Turn' & end_of_turn==true"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        license_tag="proprietary",
        shipping_status="proprietary-api",
        vendor_pr_ready=True,
    )
