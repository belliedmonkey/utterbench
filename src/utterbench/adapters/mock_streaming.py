"""Deterministic mock streaming adapter for CI validation and protocol testing."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    TranscriptEvent,
)
from utterbench.adapters.post_corrector import PhoneticHotwordCorrector


class MockStreamingAdapter:
    """Offline mock adapter emitting realistic partials, flicker, final, and EoT events."""

    id = "mock-streaming"
    capabilities = AdapterCapabilities(
        mode="local",
        transport="mock",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        supports_translation=False,
        license_tag="Apache-2.0",
        shipping_status="commercial-eligible",
    )

    def __init__(self, simulated_text: str | None = None) -> None:
        self._simulated_text = (
            simulated_text
            or "Before finalizing the Phase-2 sema glue tide cohort in emia, check fire hl 7 in snow flake."
        )

    async def warmup(self, cfg: RunConfig) -> None:
        await asyncio.sleep(0)

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        last_cursor_ms = 0
        chunk_count = 0
        total_bytes = 0
        emit_seq = bool(cfg.extra.get("emit_sequence_numbers", False))
        seq_cursor = 0
        async for chunk in chunks:
            chunk_count += 1
            last_cursor_ms = chunk.audio_cursor_ms
            total_bytes += len(chunk.pcm16le)
            if chunk_count == 2 and total_bytes > 0 and any(chunk.pcm16le):
                yield TranscriptEvent(
                    kind="partial",
                    text="Before finalizing the phase two",
                    recv_monotonic_ns=time.perf_counter_ns(),
                    audio_cursor_ms=last_cursor_ms,
                    sequence_number=seq_cursor if emit_seq else None,
                )
                seq_cursor += 1
            elif chunk_count == 4 and total_bytes > 0 and any(chunk.pcm16le):
                yield TranscriptEvent(
                    kind="partial",
                    text="Before finalizing the Phase-2 sema glue tide",
                    recv_monotonic_ns=time.perf_counter_ns(),
                    audio_cursor_ms=last_cursor_ms,
                    sequence_number=seq_cursor if emit_seq else None,
                )
                seq_cursor += 1

        # Respect non-speech silence probes (all-zero PCM -> empty transcript, HTR == 0.0%).
        if total_bytes == 0:
            return

        # Check whether the caller passed a non-speech zero buffer via extra hint.
        if cfg.extra.get("is_non_speech"):
            return

        final_text = str(cfg.extra.get("mock_transcript", self._simulated_text))
        if cfg.extra.get("session_phase") == "post_resume" and cfg.extra.get("prior_context"):
            prior = str(cfg.extra["prior_context"]).strip()
            final_text = f"Resumed after drop with prior context: {prior}"
        matched: tuple[str, ...] = ()
        if cfg.hotwords:
            res = PhoneticHotwordCorrector(cfg.hotwords).correct(final_text)
            final_text = res.corrected_text
            matched = res.matched_terms

        now_ns = time.perf_counter_ns()
        yield TranscriptEvent(
            kind="final",
            text=final_text,
            recv_monotonic_ns=now_ns,
            audio_cursor_ms=last_cursor_ms,
            hotword_matches=matched,
            sequence_number=seq_cursor if emit_seq else None,
        )
        yield TranscriptEvent(
            kind="eot",
            text="",
            recv_monotonic_ns=time.perf_counter_ns(),
            audio_cursor_ms=last_cursor_ms,
            sequence_number=(seq_cursor + 1) if emit_seq else None,
        )
        if emit_seq:
            yield TranscriptEvent(
                kind="session_ended",
                text="reason=hangup",
                recv_monotonic_ns=time.perf_counter_ns(),
                audio_cursor_ms=last_cursor_ms,
                utterance_id="session",
                sequence_number=seq_cursor + 2,
            )

    async def close(self) -> None:
        await asyncio.sleep(0)
