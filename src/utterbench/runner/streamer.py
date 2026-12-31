"""Real-time wall-clock PCM chunk feeder and adapter protocol runner."""

from __future__ import annotations

import asyncio
import time
import wave
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

from utterbench.adapters.base import AudioChunk, RunConfig, StreamingAdapter, TranscriptEvent
from utterbench.metrics.flicker import FlickerMetrics, compute_flicker_metrics
from utterbench.metrics.hardware import capture_process_memory_mb, compute_rtf


@dataclass(frozen=True)
class StreamRunTrace:
    ttft_ms: float | None
    ttfs_ms: float | None
    eot_ms: float | None
    wall_sec: float
    audio_duration_sec: float
    rtf: float
    rtfx: float
    peak_rss_mb: float
    partials: tuple[str, ...]
    final_text: str
    flicker: FlickerMetrics
    hotword_matches: tuple[str, ...]
    eager_eot_count: int = 0
    turn_resumed_count: int = 0
    turn_events: tuple[dict[str, object], ...] = ()


async def stream_pcm_bytes(
    pcm16le: bytes,
    sample_rate_hz: int = 16000,
    chunk_ms: int = 100,
    realtime: bool = False,
) -> AsyncIterator[AudioChunk]:
    """Yield Stage-2 compatible `AudioChunk` frames at real-time or burst pace."""
    bytes_per_ms = (sample_rate_hz * 2) // 1000
    chunk_bytes = max(bytes_per_ms * chunk_ms, 2)
    total = len(pcm16le)
    seq = 0
    cursor_ms = 0
    t_origin = time.perf_counter_ns()

    for offset in range(0, total, chunk_bytes):
        piece = pcm16le[offset : offset + chunk_bytes]
        is_final = (offset + chunk_bytes) >= total
        if realtime and seq > 0:
            target_ns = t_origin + (cursor_ms * 1_000_000)
            remain_sec = (target_ns - time.perf_counter_ns()) / 1e9
            if remain_sec > 0:
                await asyncio.sleep(remain_sec)
        now_ns = time.perf_counter_ns()
        actual_ms = max(len(piece) // bytes_per_ms, 1)
        yield AudioChunk(
            seq=seq,
            pcm16le=piece,
            sample_rate_hz=sample_rate_hz,
            channels=1,
            capture_monotonic_ns=now_ns,
            sent_monotonic_ns=now_ns,
            audio_cursor_ms=cursor_ms + actual_ms,
            duration_ms=actual_ms,
            transport_type="file-replay",
            is_final=is_final,
        )
        seq += 1
        cursor_ms += actual_ms


def load_wav_pcm16le(path: Path) -> tuple[bytes, int, float]:
    """Load mono 16-bit PCM WAV using Python stdlib `wave`."""
    with wave.open(str(path), "rb") as wf:
        if wf.getsampwidth() != 2 or wf.getnchannels() != 1:
            raise ValueError(f"{path}: expected mono 16-bit PCM WAV.")
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
        duration_sec = wf.getnframes() / float(sr)
        return raw, sr, duration_sec


async def run_single_stream(
    adapter: StreamingAdapter,
    pcm16le: bytes,
    cfg: RunConfig,
    sample_rate_hz: int = 16000,
    chunk_ms: int = 100,
    realtime: bool = False,
) -> StreamRunTrace:
    """Execute one full streaming pass and capture Track 1/4/5 physical telemetry."""
    audio_duration_sec = len(pcm16le) / float(sample_rate_hz * 2) if pcm16le else 0.0
    t_start_ns = time.perf_counter_ns()
    ttft_ms: float | None = None
    ttfs_ms: float | None = None
    eot_ms: float | None = None
    partials: list[str] = []
    final_parts: list[str] = []
    hw_matches: list[str] = []
    eager_eot_count = 0
    turn_resumed_count = 0
    turn_events: list[dict[str, object]] = []
    latest_text_snapshot = ""

    chunk_iter = stream_pcm_bytes(
        pcm16le, sample_rate_hz=sample_rate_hz, chunk_ms=chunk_ms, realtime=realtime
    )

    events: list[TranscriptEvent] = []
    async for ev in adapter.stream(chunk_iter, cfg):
        events.append(ev)
        elapsed_ms = round((ev.recv_monotonic_ns - t_start_ns) / 1e6, 2)
        cleaned = ev.text.strip()
        if cleaned:
            latest_text_snapshot = cleaned
        if ev.kind == "partial":
            if ttft_ms is None and cleaned:
                ttft_ms = elapsed_ms
            if cleaned:
                partials.append(cleaned)
        elif ev.kind == "final":
            if ttft_ms is None and cleaned:
                ttft_ms = elapsed_ms
            ttfs_ms = elapsed_ms
            if cleaned:
                final_parts.append(cleaned)
                turn_events.append(
                    {
                        "kind": "final",
                        "wall_ms": elapsed_ms,
                        "audio_cursor_ms": ev.audio_cursor_ms,
                        "text": cleaned,
                        "utterance_id": ev.utterance_id,
                    }
                )
        elif ev.kind == "eager_eot":
            eager_eot_count += 1
            turn_events.append(
                {
                    "kind": "eager_eot",
                    "wall_ms": elapsed_ms,
                    "audio_cursor_ms": ev.audio_cursor_ms,
                    "text": cleaned or latest_text_snapshot,
                    "utterance_id": ev.utterance_id,
                    "confidence": ev.confidence,
                }
            )
        elif ev.kind == "turn_resumed":
            turn_resumed_count += 1
            turn_events.append(
                {
                    "kind": "turn_resumed",
                    "wall_ms": elapsed_ms,
                    "audio_cursor_ms": ev.audio_cursor_ms,
                    "text": cleaned or latest_text_snapshot,
                    "utterance_id": ev.utterance_id,
                }
            )
        elif ev.kind == "eot":
            eot_ms = elapsed_ms
            snap = cleaned or (final_parts[-1] if final_parts else latest_text_snapshot)
            turn_events.append(
                {
                    "kind": "eot",
                    "wall_ms": elapsed_ms,
                    "audio_cursor_ms": ev.audio_cursor_ms,
                    "text": snap,
                    "utterance_id": ev.utterance_id,
                    "confidence": ev.confidence,
                }
            )
        for m in ev.hotword_matches:
            if m not in hw_matches:
                hw_matches.append(m)

    wall_sec = (time.perf_counter_ns() - t_start_ns) / 1e9
    final_text = " ".join(final_parts).strip() or (partials[-1] if partials else "")
    rtf, rtfx = compute_rtf(wall_sec, audio_duration_sec)
    flicker = compute_flicker_metrics(partials, final_text)

    return StreamRunTrace(
        ttft_ms=ttft_ms,
        ttfs_ms=ttfs_ms,
        eot_ms=eot_ms,
        wall_sec=round(wall_sec, 4),
        audio_duration_sec=round(audio_duration_sec, 4),
        rtf=rtf,
        rtfx=rtfx,
        peak_rss_mb=capture_process_memory_mb(),
        partials=tuple(partials),
        final_text=final_text,
        flicker=flicker,
        hotword_matches=tuple(hw_matches),
        eager_eot_count=eager_eot_count,
        turn_resumed_count=turn_resumed_count,
        turn_events=tuple(turn_events),
    )
