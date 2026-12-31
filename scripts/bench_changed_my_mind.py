#!/usr/bin/env python3
"""UtterBench "Changed My Mind" Pause-Sweep & -teen/-ty Self-Repair Benchmark Runner.

Synthesizes physically calibrated CC0 clause-pair WAVs (trimming leading/trailing TTS padding
so the inserted silence `Δt` is exact to ±1 ms), then runs:
  1. All 5 local Apple M2 Pro ASR engines across all 6 cases × 9 pause points (0..2000 ms),
     measuring `-teen`/`-ty` & Mandarin `十四/四十` autoregressive self-conditioning collapse
     and Apple SpeechAnalyzer multi-turn final commits.
  2. All configured live cloud streaming WebSocket engines (Fish Audio transcribe-stream-2,
     Qwen3-ASR-Flash-Realtime, Gemini 3.5 Transcribe Live, ElevenLabs Scribe v2 via OpenRouter,
     and Deepgram Flux when `DEEPGRAM_API_KEY` is set) paced strictly at **1x real-time wall clock**
     (100 ms PCM chunk every 100 ms monotonic clock) so server-side EoT / VAD detectors experience
     true physical pause durations.

Never prints or persists API keys or private host paths.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import struct
import subprocess
import sys
import time
import uuid
import wave
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from utterbench.adapters.base import RunConfig
from utterbench.adapters.deepgram_flux import DeepgramFluxAdapter
from utterbench.adapters.tinyasr import TinyASRAdapter
from utterbench.metrics.accuracy import evaluate_layer1_hard_defects, extract_canonical_numbers
from utterbench.metrics.self_repair import SelfRepairCase, evaluate_self_repair_trace
from utterbench.runner.streamer import run_single_stream


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and not os.environ.get(k):
            os.environ[k] = v


# ---------------- Physically Calibrated Pause-Sweep WAV Builder ----------------


def _read_pcm16_samples(wav_path: Path) -> list[int]:
    with wave.open(str(wav_path), "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getframerate() != 16000:
            raise ValueError(f"Expected 16kHz mono PCM16 WAV: {wav_path}")
        raw = wf.readframes(wf.getnframes())
    n = len(raw) // 2
    return list(struct.unpack(f"<{n}h", raw))


def _write_pcm16_wav(wav_path: Path, samples: list[int], sr: int = 16000) -> None:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    raw = struct.pack(f"<{len(samples)}h", *samples)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(raw)


def _trim_silence(samples: list[int], threshold: int = 240, pad_samples: int = 160) -> list[int]:
    """Trim leading/trailing silence beyond `pad_samples` (10 ms @ 16 kHz) with smooth 10 ms fades."""
    n = len(samples)
    first = 0
    while first < n and abs(samples[first]) < threshold:
        first += 1
    last = n - 1
    while last > first and abs(samples[last]) < threshold:
        last -= 1
    start = max(0, first - pad_samples)
    end = min(n, last + pad_samples + 1)
    trimmed = list(samples[start:end])
    fade = min(160, len(trimmed) // 4)
    for i in range(fade):
        gain = i / float(max(fade, 1))
        trimmed[i] = int(trimmed[i] * gain)
        trimmed[-(i + 1)] = int(trimmed[-(i + 1)] * gain)
    return trimmed


def _synthesize_clause_pcm(text: str, voice: str, tmp_dir: Path, stem: str) -> list[int]:
    aiff_path = tmp_dir / f"{stem}.aiff"
    wav_path = tmp_dir / f"{stem}.wav"
    if not wav_path.exists():
        subprocess.run(["say", "-v", voice, "-o", str(aiff_path), text], check=True)
        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff_path), str(wav_path)],
            check=True,
        )
        aiff_path.unlink(missing_ok=True)
    return _trim_silence(_read_pcm16_samples(wav_path))


def build_pause_sweep_audio(
    cases: list[SelfRepairCase],
    pauses_ms: list[int],
    data_dir: Path,
) -> dict[tuple[str, int], dict[str, Any]]:
    """Build exact spliced WAV files for every (case, pause_ms) pair."""
    clauses_dir = data_dir / "clauses"
    spliced_dir = data_dir / "spliced"
    clauses_dir.mkdir(parents=True, exist_ok=True)
    spliced_dir.mkdir(parents=True, exist_ok=True)

    lead_samples = [0] * (16000 // 10)  # 100 ms lead silence
    tail_samples = [0] * (16000 * 4 // 10)  # 400 ms tail silence

    index: dict[tuple[str, int], dict[str, Any]] = {}
    for case in cases:
        c1 = _synthesize_clause_pcm(case.clause1_text, case.voice, clauses_dir, f"{case.id}_c1")
        c2 = _synthesize_clause_pcm(case.clause2_text, case.voice, clauses_dir, f"{case.id}_c2")
        c1_ms = round(len(c1) / 16.0, 1)
        c2_ms = round(len(c2) / 16.0, 1)

        for pause_ms in pauses_ms:
            gap_samples = [0] * int(16 * pause_ms)
            full = lead_samples + c1 + gap_samples + c2 + tail_samples
            wav_path = spliced_dir / f"{case.id}_pause_{pause_ms:04d}ms.wav"
            _write_pcm16_wav(wav_path, full)
            index[(case.id, pause_ms)] = {
                "wav_path": str(wav_path),
                "clause1_ms": c1_ms,
                "pause_ms": pause_ms,
                "clause2_ms": c2_ms,
                "clause1_end_cursor_ms": round(100.0 + c1_ms, 1),
                "clause2_start_cursor_ms": round(100.0 + c1_ms + pause_ms, 1),
                "total_ms": round(len(full) / 16.0, 1),
            }
    return index


# ---------------- Local Apple M2 Pro Drivers ----------------


def run_apple_speech_events(wav_path: Path, language: str, probe_bin: Path) -> tuple[str, list[dict[str, Any]]]:
    loc_map = {"en": "en-US", "zh": "zh-CN", "ja": "ja-JP"}
    cmd = [str(probe_bin), "--wav", str(wav_path), "--locale", loc_map.get(language, "en-US")]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True)
    finals: list[str] = []
    partials: list[str] = []
    turn_events: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        s = line.strip()
        if not s.startswith("{"):
            continue
        ev = json.loads(s)
        kind = str(ev.get("kind") or "")
        txt = str(ev.get("text") or "").strip()
        if kind == "partial" and txt:
            partials.append(txt)
        elif kind == "final" and txt:
            finals.append(txt)
            turn_events.append(
                {
                    "kind": "final",
                    "wall_ms": float(ev.get("elapsed_ms") or 0.0),
                    "audio_cursor_ms": int(ev.get("audio_cursor_ms") or 0),
                    "text": txt,
                }
            )
    final_text = " ".join(finals).strip() or (partials[-1] if partials else "")
    return final_text, turn_events


def run_whisper_cli_single(wav_path: Path, model_path: Path, language: str) -> str:
    lang = "zh" if language.startswith("zh") else "en"
    proc = subprocess.run(
        ["whisper-cli", "-m", str(model_path), "-f", str(wav_path), "-l", lang, "-nt", "-np"],
        capture_output=True,
        text=True,
        timeout=90,
        check=True,
    )
    txt = " ".join(ln.strip() for ln in proc.stdout.splitlines() if ln.strip())
    return "" if txt in {"[BLANK_AUDIO]", "(silence)", "[Silence]"} else txt


def run_parakeet_cli_single(wav_path: Path, model_path: Path) -> str:
    proc = subprocess.run(
        ["parakeet-cli", "-m", str(model_path), "-f", str(wav_path), "-np"],
        capture_output=True,
        text=True,
        timeout=90,
        check=True,
    )
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip() and not ln.startswith("load_backend")]
    return " ".join(lines).strip()


def run_mlx_qwen3_batch(mlx_python: Path, model_id: str, jobs: list[dict[str, str]]) -> list[str]:
    worker = r"""
import json, sys
from mlx_audio.stt import load

model = load(sys.argv[1])
jobs = json.loads(sys.stdin.read())
lang_map = {"en": "English", "zh": "Chinese", "ja": "Japanese"}
if jobs:
    try:
        _ = model.generate(jobs[0]["wav_path"])
    except Exception:
        pass
out = []
for j in jobs:
    lang = lang_map.get(j["language"])
    try:
        res = model.generate(j["wav_path"], language=lang) if lang else model.generate(j["wav_path"])
    except TypeError:
        res = model.generate(j["wav_path"])
    out.append(getattr(res, "text", str(res)).strip())
print("__CMM_JSON__" + json.dumps(out, ensure_ascii=False))
"""
    proc = subprocess.run(
        [str(mlx_python), "-c", worker, model_id],
        input=json.dumps(jobs),
        capture_output=True,
        text=True,
        timeout=600,
        check=True,
    )
    marker = "__CMM_JSON__"
    idx = proc.stdout.rfind(marker)
    if idx < 0:
        raise RuntimeError(f"MLX worker missing output marker for {model_id}")
    return list(json.loads(proc.stdout[idx + len(marker) :]))


# ---------------- True 1x Real-Time Cloud WebSocket Drivers ----------------


def _load_wav_bytes(wav_path: Path) -> bytes:
    with wave.open(str(wav_path), "rb") as wf:
        return wf.readframes(wf.getnframes())


async def _pace_chunks_1x(pcm: bytes, chunk_ms: int = 100):
    """Yield `(chunk_bytes, audio_cursor_ms)` strictly paced at 1.0x monotonic wall clock."""
    chunk_bytes = 32 * chunk_ms  # 16kHz * 2 bytes/sample / 1000 * chunk_ms
    t0 = time.perf_counter_ns()
    cursor_ms = 0
    for off in range(0, len(pcm), chunk_bytes):
        piece = pcm[off : off + chunk_bytes]
        if cursor_ms > 0:
            target_ns = t0 + cursor_ms * 1_000_000
            remain = (target_ns - time.perf_counter_ns()) / 1e9
            if remain > 0:
                await asyncio.sleep(remain)
        dur_ms = max(len(piece) // 32, 1)
        cursor_ms += dur_ms
        yield piece, cursor_ms


async def stream_fish_1x(api_key: str, wav_path: Path) -> tuple[str, list[dict[str, Any]]]:
    import msgpack  # type: ignore[import-not-found]
    import websockets  # type: ignore[import-not-found]

    pcm = _load_wav_bytes(wav_path) + (b"\x00" * 32000)  # +1.0s tail silence for natural EoT
    url = "wss://api.fish.audio/v1/asr/realtime"
    headers = {"Authorization": f"Bearer {api_key}", "model": "transcribe-stream-2"}

    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=20) as ws:
                await ws.send(
                    msgpack.packb(
                        {
                            "type": "config",
                            "audio": {"format": "pcm_s16le", "sample_rate": 16000, "channels": 1},
                            "turn_detection": {"mode": "auto", "eager": True},
                            "results": {"drafts": True, "diarize": False},
                        }
                    )
                )
                t0 = time.perf_counter_ns()
                latest_draft = ""
                finals: list[str] = []
                turn_events: list[dict[str, Any]] = []

                async def _sender() -> None:
                    async for piece, _cursor in _pace_chunks_1x(pcm, chunk_ms=100):
                        await ws.send(msgpack.packb({"type": "audio", "data": piece}))
                    await ws.send(msgpack.packb({"type": "audio_done"}))

                sender = asyncio.create_task(_sender())
                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=8.0)
                        except asyncio.TimeoutError:
                            break
                        msg = msgpack.unpackb(raw, raw=False) if isinstance(raw, bytes) else {}
                        ev_type = str(msg.get("type") or "")
                        wall_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                        cursor_ms = int(msg.get("audio_end_ms") or msg.get("audio_ms") or 0)
                        txt = str(msg.get("text") or "").strip()
                        if ev_type == "draft" and txt:
                            latest_draft = txt
                        elif ev_type == "eager_end_of_turn":
                            turn_events.append(
                                {
                                    "kind": "eager_eot",
                                    "wall_ms": wall_ms,
                                    "audio_cursor_ms": cursor_ms,
                                    "text": txt or latest_draft,
                                }
                            )
                        elif ev_type == "turn_resumed":
                            turn_events.append(
                                {
                                    "kind": "turn_resumed",
                                    "wall_ms": wall_ms,
                                    "audio_cursor_ms": cursor_ms,
                                    "text": txt or latest_draft,
                                }
                            )
                        elif ev_type == "committed" and txt:
                            finals.append(txt)
                            latest_draft = ""
                            turn_events.append(
                                {
                                    "kind": "eot",
                                    "wall_ms": wall_ms,
                                    "audio_cursor_ms": cursor_ms,
                                    "text": txt,
                                }
                            )
                        elif ev_type in {"session_done", "error"}:
                            break
                finally:
                    sender.cancel()
                return (" ".join(finals).strip() or latest_draft), turn_events
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError("fish unreachable")


async def stream_qwen_1x(
    api_key: str,
    ws_base: str,
    wav_path: Path,
    silence_duration_ms: int = 800,
) -> tuple[str, list[dict[str, Any]]]:
    import websockets  # type: ignore[import-not-found]

    pcm = _load_wav_bytes(wav_path) + (b"\x00" * 38400)  # +1.2s tail silence for server_vad
    base = ws_base.rstrip("/")
    url = f"{base}?model=qwen3-asr-flash-realtime" if "model=" not in base else base
    headers = {"Authorization": f"Bearer {api_key}", "OpenAI-Beta": "realtime=v1"}

    sess_update = {
        "event_id": f"evt_{uuid.uuid4().hex[:12]}",
        "type": "session.update",
        "session": {
            "modalities": ["text"],
            "input_audio_format": "pcm",
            "sample_rate": 16000,
            "input_audio_transcription": {},
            "turn_detection": {
                "type": "server_vad",
                "threshold": 0.2,
                "silence_duration_ms": silence_duration_ms,
            },
        },
    }

    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=20) as ws:
                await ws.send(json.dumps(sess_update))
                t0 = time.perf_counter_ns()
                latest_partial = ""
                finals: list[str] = []
                turn_events: list[dict[str, Any]] = []

                async def _sender() -> None:
                    async for piece, _cursor in _pace_chunks_1x(pcm, chunk_ms=100):
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "input_audio_buffer.append",
                                    "audio": base64.b64encode(piece).decode("ascii"),
                                }
                            )
                        )
                    await ws.send(json.dumps({"type": "session.finish"}))

                sender = asyncio.create_task(_sender())
                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=8.0)
                        except asyncio.TimeoutError:
                            break
                        msg = json.loads(raw)
                        ev_type = str(msg.get("type") or "")
                        wall_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                        if ev_type == "conversation.item.input_audio_transcription.text":
                            live = f"{msg.get('text') or ''}{msg.get('stash') or ''}".strip()
                            if live:
                                latest_partial = live
                        elif ev_type == "conversation.item.input_audio_transcription.completed":
                            tr = str(msg.get("transcript") or "").strip()
                            if tr:
                                finals.append(tr)
                                turn_events.append(
                                    {
                                        "kind": "eot",
                                        "wall_ms": wall_ms,
                                        "audio_cursor_ms": int(wall_ms),
                                        "text": tr,
                                    }
                                )
                            latest_partial = ""
                        elif ev_type in {"session.finished", "error"}:
                            break
                finally:
                    sender.cancel()
                return (" ".join(finals).strip() or latest_partial), turn_events
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError("qwen unreachable")


async def stream_gemini_live_1x(api_key: str, wav_path: Path) -> tuple[str, list[dict[str, Any]]]:
    import websockets  # type: ignore[import-not-found]

    pcm = _load_wav_bytes(wav_path) + (b"\x00" * 32000)  # +1.0s tail silence
    url = (
        "wss://generativelanguage.googleapis.com/ws/"
        "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
        f"?key={api_key}"
    )
    setup = {
        "model": "models/gemini-3.5-transcribe-live",
        "generationConfig": {"responseModalities": ["TEXT"]},
        "inputAudioTranscription": {},
    }

    for attempt in range(3):
        try:
            async with websockets.connect(url, max_size=None, open_timeout=20) as ws:
                await ws.send(json.dumps({"setup": setup}))
                _ = await asyncio.wait_for(ws.recv(), timeout=15.0)
                t0 = time.perf_counter_ns()
                latest_partial = ""
                finals: list[str] = []
                turn_events: list[dict[str, Any]] = []
                send_done = asyncio.Event()

                async def _sender() -> None:
                    async for piece, _cursor in _pace_chunks_1x(pcm, chunk_ms=100):
                        await ws.send(
                            json.dumps(
                                {
                                    "realtimeInput": {
                                        "audio": {
                                            "mimeType": "audio/pcm;rate=16000",
                                            "data": base64.b64encode(piece).decode("ascii"),
                                        }
                                    }
                                }
                            )
                        )
                    await ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))
                    send_done.set()

                sender = asyncio.create_task(_sender())
                try:
                    while True:
                        timeout = 3.5 if send_done.is_set() else 12.0
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
                        except asyncio.TimeoutError:
                            if send_done.is_set():
                                break
                            continue
                        msg = json.loads(raw)
                        sc = msg.get("serverContent") or {}
                        wall_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                        inter = (sc.get("interimInputTranscription") or {}).get("text")
                        fin = (sc.get("inputTranscription") or {}).get("text")
                        if inter and inter.strip():
                            latest_partial = inter.strip()
                        if fin and fin.strip():
                            ft = fin.strip()
                            finals.append(ft)
                            turn_events.append(
                                {
                                    "kind": "eot",
                                    "wall_ms": wall_ms,
                                    "audio_cursor_ms": int(wall_ms),
                                    "text": ft,
                                }
                            )
                            latest_partial = ""
                        elif sc.get("turnComplete") and latest_partial:
                            finals.append(latest_partial)
                            turn_events.append(
                                {
                                    "kind": "eot",
                                    "wall_ms": wall_ms,
                                    "audio_cursor_ms": int(wall_ms),
                                    "text": latest_partial,
                                }
                            )
                            latest_partial = ""
                finally:
                    sender.cancel()
                return (" ".join(finals).strip() or latest_partial), turn_events
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError("gemini unreachable")


async def stream_openrouter_scribe_1x(api_key: str, wav_path: Path) -> tuple[str, list[dict[str, Any]]]:
    import websockets  # type: ignore[import-not-found]

    pcm = _load_wav_bytes(wav_path) + (b"\x00" * 32000)  # +1.0s tail silence
    url = "wss://openrouter.ai/api/alpha/realtime?model=elevenlabs/scribe-v2-realtime"
    headers = {"Authorization": f"Bearer {api_key}"}

    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=20) as ws:
                _ = await asyncio.wait_for(ws.recv(), timeout=10.0)  # session_started
                t0 = time.perf_counter_ns()
                latest_partial = ""
                finals: list[str] = []
                turn_events: list[dict[str, Any]] = []
                commit_sent = asyncio.Event()

                async def _sender() -> None:
                    chunks = [pcm[i : i + 3200] for i in range(0, len(pcm), 3200)]
                    t_send = time.perf_counter_ns()
                    for idx, piece in enumerate(chunks):
                        if idx > 0:
                            remain = ((t_send + idx * 100_000_000) - time.perf_counter_ns()) / 1e9
                            if remain > 0:
                                await asyncio.sleep(remain)
                        is_last = idx == len(chunks) - 1
                        await ws.send(
                            json.dumps(
                                {
                                    "message_type": "input_audio_chunk",
                                    "audio_base_64": base64.b64encode(piece).decode("ascii"),
                                    "commit": is_last,
                                    "sample_rate": 16000,
                                }
                            )
                        )
                        if is_last:
                            commit_sent.set()

                sender = asyncio.create_task(_sender())
                try:
                    while True:
                        timeout = 4.0 if commit_sent.is_set() else 12.0
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
                        except asyncio.TimeoutError:
                            if commit_sent.is_set():
                                break
                            continue
                        msg = json.loads(raw)
                        mt = str(msg.get("message_type") or "")
                        txt = str(msg.get("text") or "").strip()
                        wall_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                        if mt == "partial_transcript" and txt:
                            latest_partial = txt
                        elif mt in {"committed_transcript", "committed_transcript_with_timestamps"}:
                            if txt:
                                finals.append(txt)
                                turn_events.append(
                                    {
                                        "kind": "eot",
                                        "wall_ms": wall_ms,
                                        "audio_cursor_ms": int(wall_ms),
                                        "text": txt,
                                    }
                                )
                            if commit_sent.is_set():
                                break
                        elif "error" in mt:
                            break
                finally:
                    sender.cancel()
                return (" ".join(finals).strip() or latest_partial), turn_events
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError("openrouter unreachable")


async def stream_deepgram_flux_1x(
    wav_path: Path,
    language: str,
    eot_threshold: float = 0.7,
    eager_eot_threshold: float = 0.5,
) -> tuple[str, list[dict[str, Any]]]:
    pcm = _load_wav_bytes(wav_path) + (b"\x00" * 48000)  # +1.5s tail silence
    adapter = DeepgramFluxAdapter()
    cfg = RunConfig(
        language=language,
        extra={
            "eot_threshold": eot_threshold,
            "eager_eot_threshold": eager_eot_threshold,
            "eot_timeout_ms": 5000,
        },
    )
    await adapter.warmup(cfg)
    trace = await run_single_stream(adapter, pcm, cfg, chunk_ms=100, realtime=True)
    await adapter.close()
    return trace.final_text, list(trace.turn_events)


# ---------------- Main Orchestrator ----------------


def _record_result(
    results: list[dict[str, Any]],
    *,
    engine: str,
    mode: str,
    case: SelfRepairCase,
    pause_ms: int,
    final_text: str,
    turn_events: list[dict[str, Any]],
    wav_meta: dict[str, Any],
) -> dict[str, Any]:
    dec = evaluate_self_repair_trace(
        case=case,
        pause_ms=pause_ms,
        final_transcript=final_text,
        turn_events=turn_events,
    )
    l1 = evaluate_layer1_hard_defects(case.full_reference_text, final_text, locale=case.language)
    row = {
        "engine": engine,
        "mode": mode,
        "case_id": case.id,
        "language": case.language,
        "pause_ms": pause_ms,
        "clause1_ms": wav_meta["clause1_ms"],
        "clause2_ms": wav_meta["clause2_ms"],
        "layer1_passed": l1.passed,
        "layer1_missing_numbers": list(l1.missing_numbers),
        **dec.to_dict(),
    }
    results.append(row)
    return row


async def main_async(args: argparse.Namespace) -> int:
    _load_dotenv(REPO_ROOT / ".env")
    suite = json.loads((REPO_ROOT / "datasets/changed_my_mind_v1/cases.json").read_text(encoding="utf-8"))
    cases = [
        SelfRepairCase(
            id=c["id"],
            language=c["language"],
            clause1_text=c["clause1_text"],
            clause2_text=c["clause2_text"],
            initial_value=c["initial_value"],
            repaired_value=c["repaired_value"],
            unit=c["unit"],
            pivot_markers=tuple(c["pivot_markers"]),
            voice=c["voice"],
            voice_locale=c["voice_locale"],
        )
        for c in suite["cases"]
    ]
    pauses_ms: list[int] = [int(x) for x in suite["pause_sweep_ms"]]
    if args.pauses:
        pauses_ms = [int(x.strip()) for x in args.pauses.split(",") if x.strip()]

    print(f"[Build Audio] Generating {len(cases)} cases × {len(pauses_ms)} pauses into {args.data_dir}...")
    wav_index = build_pause_sweep_audio(cases, pauses_ms, args.data_dir)

    wanted = {e.strip() for e in args.engines.split(",") if e.strip()}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    raw_json_path = args.out_dir / "changed_my_mind_results.json"
    results: list[dict[str, Any]] = []
    if args.merge and raw_json_path.exists():
        prev = json.loads(raw_json_path.read_text(encoding="utf-8"))
        results = list(prev.get("rows") or [])
    skipped_engines: dict[str, str] = {}

    def _replace_engine_rows(engine_name: str, new_rows: list[dict[str, Any]]) -> None:
        nonlocal results
        results = [r for r in results if r["engine"] != engine_name]
        results.extend(new_rows)
        checkpoint = {
            "suite_id": "changed-my-mind-v1",
            "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "pauses_ms": pauses_ms,
            "cases": [c.id for c in cases],
            "skipped_engines": skipped_engines,
            "total_runs": len(results),
            "rows": results,
        }
        raw_json_path.write_text(json.dumps(checkpoint, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    probe_bin = REPO_ROOT / "probes/apple-speech-probe/.build/release/apple-speech-probe"
    whisper_model = args.models_dir / "ggml-large-v3-turbo-q5_0.bin"
    parakeet_model = args.models_dir / "ggml-parakeet-tdt-0.6b-v3-q8_0.bin"

    # 1. Local Apple M2 Pro engines (full 6 cases × 9 pause sweep)
    if "tinyasr" in wanted:
        adapter = TinyASRAdapter()
        tiny_rows: list[dict[str, Any]] = []
        try:
            for case in cases:
                cfg = RunConfig(language=case.language)
                await adapter.warmup(cfg)
                for p_ms in pauses_ms:
                    meta = wav_index[(case.id, p_ms)]
                    pcm = _load_wav_bytes(Path(meta["wav_path"]))
                    trace = await run_single_stream(adapter, pcm, cfg, chunk_ms=20, realtime=False)
                    _record_result(
                        tiny_rows,
                        engine=adapter.id,
                        mode="local-streaming",
                        case=case,
                        pause_ms=p_ms,
                        final_text=adapter.formatted_text,
                        turn_events=list(trace.turn_events),
                        wav_meta=meta,
                    )
        finally:
            await adapter.close()
        _replace_engine_rows(adapter.id, tiny_rows)
        print(f"  [tinyasr] saved {len(tiny_rows)} cells", flush=True)

    if "apple" in wanted and probe_bin.exists():
        print("[Local] Running Apple SpeechAnalyzer across full pause sweep...", flush=True)
        eng_rows: list[dict[str, Any]] = []
        for case in cases:
            for p_ms in pauses_ms:
                meta = wav_index[(case.id, p_ms)]
                txt, evs = run_apple_speech_events(Path(meta["wav_path"]), case.language, probe_bin)
                _record_result(
                    eng_rows,
                    engine="apple-speechanalyzer",
                    mode="local-streaming",
                    case=case,
                    pause_ms=p_ms,
                    final_text=txt,
                    turn_events=evs,
                    wav_meta=meta,
                )
        _replace_engine_rows("apple-speechanalyzer", eng_rows)
        print(f"  [apple] saved {len(eng_rows)} cells", flush=True)

    if "whisper-turbo" in wanted and whisper_model.exists():
        print("[Local] Running Whisper Large v3 Turbo Q5 across full pause sweep...", flush=True)
        eng_rows = []
        for case in cases:
            for p_ms in pauses_ms:
                meta = wav_index[(case.id, p_ms)]
                txt = run_whisper_cli_single(Path(meta["wav_path"]), whisper_model, case.language)
                _record_result(
                    eng_rows,
                    engine="local-whisper-turbo",
                    mode="local-batch",
                    case=case,
                    pause_ms=p_ms,
                    final_text=txt,
                    turn_events=[{"kind": "eot", "wall_ms": 0.0, "audio_cursor_ms": int(meta["total_ms"]), "text": txt}],
                    wav_meta=meta,
                )
        _replace_engine_rows("local-whisper-turbo", eng_rows)
        print(f"  [whisper-turbo] saved {len(eng_rows)} cells", flush=True)

    if "parakeet" in wanted and parakeet_model.exists():
        print("[Local] Running Parakeet TDT 0.6B v3 Q8 across EN pause sweep...", flush=True)
        eng_rows = []
        for case in [c for c in cases if c.language == "en"]:
            for p_ms in pauses_ms:
                meta = wav_index[(case.id, p_ms)]
                txt = run_parakeet_cli_single(Path(meta["wav_path"]), parakeet_model)
                _record_result(
                    eng_rows,
                    engine="local-parakeet-tdt",
                    mode="local-batch",
                    case=case,
                    pause_ms=p_ms,
                    final_text=txt,
                    turn_events=[{"kind": "eot", "wall_ms": 0.0, "audio_cursor_ms": int(meta["total_ms"]), "text": txt}],
                    wav_meta=meta,
                )
        _replace_engine_rows("local-parakeet-tdt", eng_rows)
        print(f"  [parakeet] saved {len(eng_rows)} cells", flush=True)

    for mlx_key, model_id in [
        ("qwen3-0.6b", "mlx-community/Qwen3-ASR-0.6B-4bit"),
        ("qwen3-1.7b", "mlx-community/Qwen3-ASR-1.7B-8bit"),
    ]:
        if mlx_key in wanted and args.mlx_python.exists():
            print(f"[Local] Running {model_id} across full pause sweep (warm MLX session)...", flush=True)
            job_pairs: list[tuple[SelfRepairCase, int, dict[str, Any]]] = []
            jobs: list[dict[str, str]] = []
            for case in cases:
                for p_ms in pauses_ms:
                    meta = wav_index[(case.id, p_ms)]
                    job_pairs.append((case, p_ms, meta))
                    jobs.append({"wav_path": meta["wav_path"], "language": case.language})
            outs = run_mlx_qwen3_batch(args.mlx_python, model_id, jobs)
            eng_rows = []
            for (case, p_ms, meta), txt in zip(job_pairs, outs, strict=True):
                _record_result(
                    eng_rows,
                    engine=f"local-mlx-{mlx_key}",
                    mode="local-batch",
                    case=case,
                    pause_ms=p_ms,
                    final_text=txt,
                    turn_events=[{"kind": "eot", "wall_ms": 0.0, "audio_cursor_ms": int(meta["total_ms"]), "text": txt}],
                    wav_meta=meta,
                )
            _replace_engine_rows(f"local-mlx-{mlx_key}", eng_rows)
            print(f"  [{mlx_key}] saved {len(eng_rows)} cells", flush=True)

    # 2. Live Cloud 1x Real-Time Streaming Engines (run providers concurrently!)
    # Full 9-point pause sweep on canonical `cmm_en_15_50_hole` + 400ms & 1200ms spot checks on remaining 5 cases
    cloud_schedule: list[tuple[SelfRepairCase, int]] = []
    canonical = cases[0]
    for p_ms in pauses_ms:
        cloud_schedule.append((canonical, p_ms))
    spot_pauses = [p for p in (400, 1200) if p in pauses_ms]
    for extra_case in cases[1:]:
        for sp in spot_pauses:
            cloud_schedule.append((extra_case, sp))

    async def _run_cloud_provider(name: str) -> None:
        if name == "fish":
            key = os.environ.get("FISH_AUDIO_API_KEY", "").strip()
            if not key:
                skipped_engines["fish-realtime"] = "FISH_AUDIO_API_KEY unset"
                return
            print(f"[Cloud 1x] Running Fish Audio transcribe-stream-2 ({len(cloud_schedule)} clips)...")
            for case, p_ms in cloud_schedule:
                meta = wav_index[(case.id, p_ms)]
                txt, evs = await stream_fish_1x(key, Path(meta["wav_path"]))
                r = _record_result(
                    results,
                    engine="fish-realtime",
                    mode="cloud-1x-ws",
                    case=case,
                    pause_ms=p_ms,
                    final_text=txt,
                    turn_events=evs,
                    wav_meta=meta,
                )
                print(
                    f"  [fish] {case.id} Δt={p_ms}ms -> {r['outcome']} "
                    f"(eot={r['committed_values_at_eot']} eager={r['eager_values_at_eot']} resumed={r['turn_resumed_count']}) | {txt!r}"
                )

        elif name == "qwen-cloud":
            key = os.environ.get("DASHSCOPE_API_KEY", "").strip()
            ws_base = os.environ.get("DASHSCOPE_WS_URL", "wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime")
            if not key:
                skipped_engines["qwen-realtime"] = "DASHSCOPE_API_KEY unset"
                return
            print(f"[Cloud 1x] Running Qwen3-ASR-Flash-Realtime server_vad=800ms ({len(cloud_schedule)} clips)...")
            for case, p_ms in cloud_schedule:
                meta = wav_index[(case.id, p_ms)]
                txt, evs = await stream_qwen_1x(key, ws_base, Path(meta["wav_path"]), silence_duration_ms=800)
                r = _record_result(
                    results,
                    engine="qwen-realtime",
                    mode="cloud-1x-ws",
                    case=case,
                    pause_ms=p_ms,
                    final_text=txt,
                    turn_events=evs,
                    wav_meta=meta,
                )
                print(
                    f"  [qwen-rt] {case.id} Δt={p_ms}ms -> {r['outcome']} "
                    f"(eot={r['committed_values_at_eot']}) | {txt!r}"
                )

        elif name == "gemini":
            key = os.environ.get("GEMINI_API_KEY", "").strip()
            if not key:
                skipped_engines["gemini-live"] = "GEMINI_API_KEY unset"
                return
            print(f"[Cloud 1x] Running Gemini 3.5 Transcribe Live ({len(cloud_schedule)} clips)...")
            for case, p_ms in cloud_schedule:
                meta = wav_index[(case.id, p_ms)]
                txt, evs = await stream_gemini_live_1x(key, Path(meta["wav_path"]))
                r = _record_result(
                    results,
                    engine="gemini-live",
                    mode="cloud-1x-ws",
                    case=case,
                    pause_ms=p_ms,
                    final_text=txt,
                    turn_events=evs,
                    wav_meta=meta,
                )
                print(
                    f"  [gemini] {case.id} Δt={p_ms}ms -> {r['outcome']} "
                    f"(eot={r['committed_values_at_eot']}) | {txt!r}"
                )

        elif name == "openrouter":
            key = os.environ.get("OPENROUTER_API_KEY", "").strip()
            if not key:
                skipped_engines["openrouter-scribe-v2"] = "OPENROUTER_API_KEY unset"
                return
            print(f"[Cloud 1x] Running ElevenLabs Scribe v2 via OpenRouter ({len(cloud_schedule)} clips)...")
            for case, p_ms in cloud_schedule:
                meta = wav_index[(case.id, p_ms)]
                txt, evs = await stream_openrouter_scribe_1x(key, Path(meta["wav_path"]))
                r = _record_result(
                    results,
                    engine="openrouter-scribe-v2",
                    mode="cloud-1x-proxy-ws",
                    case=case,
                    pause_ms=p_ms,
                    final_text=txt,
                    turn_events=evs,
                    wav_meta=meta,
                )
                print(
                    f"  [scribe-v2] {case.id} Δt={p_ms}ms -> {r['outcome']} "
                    f"(eot={r['committed_values_at_eot']}) | {txt!r}"
                )

        elif name == "deepgram-flux":
            key = os.environ.get("DEEPGRAM_API_KEY", "").strip()
            if not key:
                skipped_engines["deepgram-flux"] = "DEEPGRAM_API_KEY unset (adapter ready; add key to .env to run)"
                return
            print(f"[Cloud 1x] Running Deepgram Flux /v2/listen ({len(cloud_schedule)} clips)...")
            for case, p_ms in cloud_schedule:
                meta = wav_index[(case.id, p_ms)]
                txt, evs = await stream_deepgram_flux_1x(Path(meta["wav_path"]), case.language)
                r = _record_result(
                    results,
                    engine="deepgram-flux",
                    mode="cloud-1x-ws",
                    case=case,
                    pause_ms=p_ms,
                    final_text=txt,
                    turn_events=evs,
                    wav_meta=meta,
                )
                print(
                    f"  [dg-flux] {case.id} Δt={p_ms}ms -> {r['outcome']} "
                    f"(eot={r['committed_values_at_eot']} eager={r['eager_values_at_eot']} resumed={r['turn_resumed_count']}) | {txt!r}"
                )

    cloud_targets = [c for c in ("fish", "qwen-cloud", "gemini", "openrouter", "deepgram-flux") if c in wanted]
    if cloud_targets:
        async def _safe_cloud(name: str) -> None:
            try:
                await _run_cloud_provider(name)
            except Exception as exc:
                skipped_engines[f"{name}_error"] = str(exc)
                print(f"[Cloud ERROR] {name}: {exc}", file=sys.stderr, flush=True)

        await asyncio.gather(*(_safe_cloud(c) for c in cloud_targets))

    # Write raw JSON + clean Markdown summary (zero private host paths!)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    sanitized_rows = list(results)
    payload = {
        "suite_id": "changed-my-mind-v1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "pauses_ms": pauses_ms,
        "cases": [c.id for c in cases],
        "skipped_engines": skipped_engines,
        "total_runs": len(sanitized_rows),
        "rows": sanitized_rows,
    }
    raw_json_path = args.out_dir / "changed_my_mind_results.json"
    raw_json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Build concise Markdown summary table for canonical `cmm_en_15_50_hole`
    engines_present = sorted({r["engine"] for r in sanitized_rows})
    lines = [
        "# UtterBench Changed-My-Mind v1 Pause-Sweep & -teen/-ty Results",
        "",
        f"- **Generated UTC**: `{payload['generated_utc']}`",
        f"- **Canonical Utterance**: `\"Make the hole fifteen millimeters.\" + [Δt ms silence] + \"Sorry, I meant fifty millimeters.\"`",
        f"- **Skipped Engines**: `{json.dumps(skipped_engines, ensure_ascii=False)}`",
        "",
        "## 1. Canonical Pause-Sweep Decision Boundary (`cmm_en_15_50_hole`)",
        "",
        "| Engine | Mode | " + " | ".join(f"{p}ms" for p in pauses_ms) + " |",
        "|---|---|" + "|".join("---" for _ in pauses_ms) + "|",
    ]
    short_code = {
        "SAFE_SINGLE_COMMIT": "OK(50)",
        "EAGER_SPECULATIVE_RESUMED_SAFE": "EAGER->OK(50)",
        "PREMATURE_WRONG_COMMIT_THEN_REPAIR": "FIRE15->50",
        "SELF_CONDITIONING_COLLAPSE": "COLLAPSE(15,15)",
        "MISSED_OR_WRONG_VALUE": "MISS",
    }
    by_key = {(r["engine"], r["case_id"], r["pause_ms"]): r for r in sanitized_rows}
    for eng in engines_present:
        eng_rows = [r for r in sanitized_rows if r["engine"] == eng and r["case_id"] == canonical.id]
        if not eng_rows:
            continue
        mode = eng_rows[0]["mode"]
        cells = []
        for p in pauses_ms:
            r = by_key.get((eng, canonical.id, p))
            if not r:
                cells.append("—")
            else:
                tag = short_code.get(r["outcome"], r["outcome"])
                if r["committed_values_at_eot"]:
                    tag += f" `[{','.join(r['committed_values_at_eot'])}]`"
                cells.append(tag)
        lines.append(f"| `{eng}` | `{mode}` | " + " | ".join(cells) + " |")

    lines.extend(
        [
            "",
            "## 2. Aggregate Self-Conditioning Collapse & Premature Commit Summary (All Evaluated Cells)",
            "",
            "| Engine | Mode | Cells | Safe (`50` only) | Eager->Resumed Safe | Premature Wrong Commit (`15->50`) | Self-Conditioning Collapse (`15,15`) | Missed/Wrong | Layer-1 Pass |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for eng in engines_present:
        er = [r for r in sanitized_rows if r["engine"] == eng]
        n = len(er)
        c_safe = sum(1 for r in er if r["outcome"] == "SAFE_SINGLE_COMMIT")
        c_eager = sum(1 for r in er if r["outcome"] == "EAGER_SPECULATIVE_RESUMED_SAFE")
        c_prem = sum(1 for r in er if r["outcome"] == "PREMATURE_WRONG_COMMIT_THEN_REPAIR")
        c_coll = sum(1 for r in er if r["outcome"] == "SELF_CONDITIONING_COLLAPSE")
        c_miss = sum(1 for r in er if r["outcome"] == "MISSED_OR_WRONG_VALUE")
        c_l1 = sum(1 for r in er if r["layer1_passed"])
        lines.append(
            f"| `{eng}` | `{er[0]['mode']}` | {n} | {c_safe} | {c_eager} | {c_prem} | {c_coll} | {c_miss} | {c_l1}/{n} |"
        )

    md_path = args.out_dir / "summary.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nWrote raw results: {raw_json_path}")
    print(f"Wrote markdown:    {md_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path("/tmp/utterbench-changed-my-mind"))
    ap.add_argument("--models-dir", type=Path, default=Path("/tmp/utterbench-models"))
    ap.add_argument("--mlx-python", type=Path, default=Path("/tmp/utterbench-mlx-venv/bin/python"))
    ap.add_argument("--out-dir", type=Path, default=REPO_ROOT / "results/changed_my_mind_v1")
    ap.add_argument(
        "--engines",
        help="Comma-separated providers. Add tinyasr to run the optional local WASM adapter.",
        default="apple,parakeet,whisper-turbo,qwen3-0.6b,qwen3-1.7b,fish,qwen-cloud,gemini,openrouter,deepgram-flux",
    )
    ap.add_argument("--pauses", default="", help="Optional comma-separated pause ms override.")
    ap.add_argument("--merge", action="store_true", help="Merge into existing changed_my_mind_results.json.")
    args = ap.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
