"""Apple SpeechAnalyzer / SpeechTranscriber stdio probe bridge (macOS 26+)."""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from collections.abc import AsyncIterator
from pathlib import Path

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    TranscriptEvent,
)


class AppleSpeechAnalyzerAdapter:
    """Bridges Python UtterBench to the Apache-2.0 Swift SpeechAnalyzer probe.

    Supports both bare streaming and native Apple `AnalysisContext.contextualStrings`
    hotword biasing on Apple Silicon Macs running macOS 26+.
    """

    id = "apple-speechanalyzer"
    capabilities = AdapterCapabilities(
        mode="local",
        transport="local-stdio",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        supports_translation=False,
        license_tag="Apple-OS-Framework",
        shipping_status="commercial-eligible",
    )

    def __init__(self, probe_bin: str | None = None) -> None:
        self._probe_bin = probe_bin or str(
            Path(__file__).resolve().parents[3]
            / "probes"
            / "apple-speech-probe"
            / ".build"
            / "release"
            / "apple-speech-probe"
        )
        self.last_phys_footprint_mb: float | None = None

    async def warmup(self, cfg: RunConfig) -> None:
        if not Path(self._probe_bin).exists() and not shutil.which(self._probe_bin):
            raise RuntimeError(
                f"Apple Speech probe binary not built at `{self._probe_bin}`. "
                "Build it with `cd probes/apple-speech-probe && swift build -c release`."
            )

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        await self.warmup(cfg)
        cmd = [
            self._probe_bin,
            "--stdin-pcm",
            "--locale",
            cfg.language,
        ]
        if cfg.hotwords:
            cmd.extend(["--hotwords", "|".join(cfg.hotwords)])

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert proc.stdin is not None and proc.stdout is not None

        async def _writer() -> None:
            async for chunk in chunks:
                proc.stdin.write(chunk.pcm16le)
                await proc.stdin.drain()
            proc.stdin.close()

        writer_task = asyncio.create_task(_writer())
        try:
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                ev = json.loads(line.decode("utf-8"))
                if ev.get("phys_footprint_mb") is not None:
                    fp = float(ev["phys_footprint_mb"])
                    if self.last_phys_footprint_mb is None or fp > self.last_phys_footprint_mb:
                        self.last_phys_footprint_mb = fp
                yield TranscriptEvent(
                    kind=ev.get("kind", "partial"),
                    text=ev.get("text", ""),
                    recv_monotonic_ns=time.perf_counter_ns(),
                    audio_cursor_ms=int(ev.get("audio_cursor_ms", 0)),
                )
        finally:
            writer_task.cancel()
            await proc.wait()

    async def close(self) -> None:
        return None
