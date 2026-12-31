"""Local streaming TinyASR via the upstream single-threaded WebAssembly build."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

from utterbench.adapters.base import AdapterCapabilities, AudioChunk, RunConfig, TranscriptEvent

_MODELS = {
    "en": ("en-ru-uk.tzf", "en"),
    "zh": ("zh.tzf", "zh-Hans"),
    "zh-hans": ("zh.tzf", "zh-Hans"),
    "zh-hant": ("zh.tzf", "zh-Hant"),
}


def _render(words: list[dict]) -> str:
    return "".join(("" if w.get("join") else " ") + w["text"] for w in words).strip()


class _Transcript:
    """Keep the live trace separate from the paragraph formatter's final snapshot."""

    def __init__(self) -> None:
        self.committed: list[dict] = []
        self.draft = ""

    def update(self, events: list[dict], cursor: int) -> Iterator[TranscriptEvent]:
        for ev in events:
            now = time.perf_counter_ns()
            kind = ev["type"]
            if kind == "partial":
                words = self.committed + ev.get("open", []) + ev.get("tail", [])
                text = _render(words)
                if text and text != self.draft:
                    self.draft = text
                    yield TranscriptEvent("partial", text, now, cursor)
            elif kind == "commit":
                self.committed.extend(ev["words"])
                self.draft = _render(self.committed)
                text = _render(ev["words"])
                if text:
                    yield TranscriptEvent("final", text, now, cursor)
            elif kind == "replace":
                # This replaces ALL previous words. Appending it as a new final
                # would duplicate the entire command in run_single_stream.
                self.committed = list(ev["words"])
                self.draft = _render(self.committed)
                yield TranscriptEvent("meta", self.draft, now, cursor)
            elif kind == "eou":
                # A pause probability, even a high one, is not a committed turn.
                yield TranscriptEvent("meta", self.draft, now, cursor, confidence=ev["p"])


class TinyASRAdapter:
    id = "local-tinyasr"
    capabilities = AdapterCapabilities(
        mode="local",
        transport="local-stdio",
        supports_partials=True,
        supports_hotwords=False,
        supports_eot=False,
        license_tag="Apache-2.0",
        shipping_status="benchmark-reference-only",
    )

    def __init__(self, assets_dir: Path | None = None) -> None:
        self._assets = assets_dir
        self._proc: asyncio.subprocess.Process | None = None
        self._model: tuple[str, str] | None = None
        self._active = False
        self.formatted_text = ""

    async def warmup(self, cfg: RunConfig) -> None:
        if self._active:
            raise RuntimeError("Use a separate TinyASR adapter per concurrent stream")
        model = _MODELS.get(cfg.language.lower())
        if not model:
            raise ValueError(f"Unsupported TinyASR language: {cfg.language}")
        if self._proc and self._proc.returncode is None and self._model == model:
            return
        await self.close()
        assets = self._assets or os.getenv("TINYASR_DIR")
        if not assets:
            raise ValueError("Set TINYASR_DIR to your TinyASR WASM and compressed model directory")
        root = Path(assets).expanduser()
        for name in ("tinyasr.wasm", model[0] + ".gz", "silero_vad.onnx.gz", "tinypar.tpar.gz"):
            if not (root / name).is_file():
                raise FileNotFoundError(f"Missing TinyASR asset: {name}")
        self._proc = await asyncio.create_subprocess_exec(
            "node",
            str(Path(__file__).with_name("tinyasr_worker.cjs")),
            str(root),
            *model,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            limit=4 << 20,
        )
        try:
            if await self._read() != b"ready":
                raise RuntimeError("Unexpected TinyASR startup response")
            self._model = model
        except BaseException:
            await self.close()
            raise

    async def _read(self) -> bytes:
        assert self._proc and self._proc.stdout
        line = await asyncio.wait_for(self._proc.stdout.readline(), timeout=60)
        if not line:
            raise RuntimeError("TinyASR worker closed unexpectedly")
        return line.strip()

    async def _send(self, line: bytes) -> list[dict]:
        assert self._proc and self._proc.stdin
        self._proc.stdin.write(line + b"\n")
        await self._proc.stdin.drain()
        return json.loads(await self._read())

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        if self._active:
            raise RuntimeError("TinyASR is already streaming")
        if self._proc is None or self._model != _MODELS.get(cfg.language.lower()):
            raise RuntimeError("Call warmup with the stream language first")
        self._active = True
        self.formatted_text = ""
        state = _Transcript()
        cursor = 0
        try:
            await self._send(b"start")
            async for chunk in chunks:
                if chunk.sample_rate_hz != 16000 or chunk.channels != 1 or len(chunk.pcm16le) % 2:
                    raise ValueError("TinyASR requires 16 kHz mono PCM16LE")
                cursor = chunk.audio_cursor_ms
                if chunk.pcm16le:
                    events = await self._send(base64.b64encode(chunk.pcm16le))
                    for event in state.update(events, cursor):
                        yield event
            for event in state.update(await self._send(b"finish"), cursor):
                yield event
            self.formatted_text = _render(state.committed)
        except BaseException:
            await self.close()
            raise
        finally:
            self._active = False

    async def close(self) -> None:
        proc, self._proc = self._proc, None
        self._model = None
        if proc is None:
            return
        if proc.stdin:
            proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), timeout=3)
        except TimeoutError:
            if proc.returncode is None:
                proc.kill()
            await proc.wait()
