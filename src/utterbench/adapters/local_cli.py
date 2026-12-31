"""Local subprocess adapters for Apple Silicon MLX / Parakeet / whisper.cpp engines."""

from __future__ import annotations

import asyncio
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


class _LocalSubprocessStreamingAdapter:
    """Base bridge for any local engine speaking UtterBench's NDJSON stdio protocol.

    Configure the local engine command via an environment variable so benchmark
    runs stay reproducible without hardcoding personal machine paths.
    """

    id: str = "local-cli"
    env_var: str = "UTTERBENCH_LOCAL_CMD"
    capabilities: AdapterCapabilities

    async def warmup(self, cfg: RunConfig) -> None:
        if not os.environ.get(self.env_var):
            raise RuntimeError(
                f"Set `{self.env_var}` to the local streaming worker command "
                f"(reading 16kHz PCM16LE on stdin, emitting NDJSON TranscriptEvents on stdout)."
            )

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        await self.warmup(cfg)
        cmd = os.environ[self.env_var].split()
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


class Qwen3MLXAdapter(_LocalSubprocessStreamingAdapter):
    id = "local-mlx-qwen3"
    env_var = "UTTERBENCH_QWEN3_MLX_CMD"
    capabilities = AdapterCapabilities(
        mode="local",
        transport="local-stdio",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=False,
        supports_translation=False,
        license_tag="Apache-2.0",
        shipping_status="commercial-eligible",
    )


class ParakeetLocalAdapter(_LocalSubprocessStreamingAdapter):
    id = "local-parakeet-tdt"
    env_var = "UTTERBENCH_PARAKEET_CMD"
    capabilities = AdapterCapabilities(
        mode="local",
        transport="local-stdio",
        supports_partials=True,
        supports_hotwords=False,
        supports_eot=False,
        supports_translation=False,
        license_tag="CC-BY-4.0",
        shipping_status="commercial-eligible",
    )


class WhisperTurboLocalAdapter(_LocalSubprocessStreamingAdapter):
    id = "local-whisper-turbo"
    env_var = "UTTERBENCH_WHISPER_CMD"
    capabilities = AdapterCapabilities(
        mode="local",
        transport="local-stdio",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=False,
        supports_translation=True,
        license_tag="MIT",
        shipping_status="commercial-eligible",
    )


class QuickASRLocalAdapter(_LocalSubprocessStreamingAdapter):
    """MIT pure-C + GGML local runtime (nexustar/quickasr) for Cohere Transcribe 2 & Qwen3-ASR."""

    id = "local-quickasr"
    env_var = "UTTERBENCH_QUICKASR_CMD"
    capabilities = AdapterCapabilities(
        mode="local",
        transport="local-stdio",
        supports_partials=True,
        supports_hotwords=False,
        supports_eot=False,
        supports_translation=False,
        license_tag="Apache-2.0+MIT",
        shipping_status="commercial-eligible",
    )
