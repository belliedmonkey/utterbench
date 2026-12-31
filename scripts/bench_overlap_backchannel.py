#!/usr/bin/env python3
"""UtterBench Wave 1: Overlap, Cross-Talk & Backchannel Interruption SIR-Sweep Runner.

Builds physically calibrated RMS Signal-to-Interference Ratio (SIR) audio mixes across
`[clean, +12 dB, +6 dB, 0 dB, -3 dB]` for:
  - 4 CC0 conversational backchannel barge-in probes ("uh-huh, yeah", "对对对，明白", etc.)
  - 2 CC0 simultaneous dual-speaker cross-talk collisions (EN + ZH)
  - 2 real human `google/fleurs` (CC-BY-4.0) dual-speaker overlap anchors (EN + ZH)

Evaluates all 6 local Apple M2 Pro engines + 6 live cloud streaming WebSocket engines
(Deepgram Flux, Deepgram Nova-3, Fish Audio v2, Qwen3-ASR Realtime, Gemini Live,
ElevenLabs Scribe v2 via OpenRouter) with zero private paths or secrets persisted.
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
from urllib.parse import urlencode

import websockets

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from utterbench.metrics.overlap import (
    OverlapCase,
    evaluate_overlap_result,
    mix_at_sir_db,
    normalize_stem_rms,
)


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


# ---------------- Audio Preparation & Exact RMS SIR Mixing ----------------


def _read_pcm16(wav_path: Path) -> list[int]:
    with wave.open(str(wav_path), "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getframerate() != 16000:
            raise ValueError(f"Expected 16kHz mono PCM16 WAV: {wav_path}")
        raw = wf.readframes(wf.getnframes())
    n = len(raw) // 2
    return list(struct.unpack(f"<{n}h", raw))


def _write_pcm16(wav_path: Path, samples: list[int], sr: int = 16000) -> None:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    raw = struct.pack(f"<{len(samples)}h", *samples)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(raw)


def _trim_silence(samples: list[int], floor_ratio: float = 0.03, pad_samples: int = 160) -> list[int]:
    n = len(samples)
    if n == 0:
        return []
    peak = max(abs(s) for s in samples)
    if peak == 0:
        return list(samples)
    threshold = max(4, int(peak * floor_ratio))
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
        g = i / float(max(fade, 1))
        trimmed[i] = int(trimmed[i] * g)
        trimmed[-(i + 1)] = int(trimmed[-(i + 1)] * g)
    return trimmed


def _say_pcm(text: str, voice: str, tmp_dir: Path, stem: str) -> list[int]:
    aiff_path = tmp_dir / f"{stem}.aiff"
    wav_path = tmp_dir / f"{stem}.wav"
    if not wav_path.exists():
        subprocess.run(["say", "-v", voice, "-o", str(aiff_path), text], check=True)
        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff_path), str(wav_path)],
            check=True,
        )
        aiff_path.unlink(missing_ok=True)
    return _trim_silence(_read_pcm16(wav_path))


def _load_wav_bytes(wav_path: Path) -> bytes:
    with wave.open(str(wav_path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def build_overlap_audio(
    cases: list[OverlapCase],
    sirs_db: list[float | None],
    data_dir: Path,
    fleurs_dir: Path,
) -> tuple[list[OverlapCase], dict[tuple[str, float | None], dict[str, Any]]]:
    stems_dir = data_dir / "stems"
    mixed_dir = data_dir / "mixed"
    stems_dir.mkdir(parents=True, exist_ok=True)
    mixed_dir.mkdir(parents=True, exist_ok=True)

    all_cases = list(cases)
    pcm_pairs: dict[str, tuple[list[int], list[int]]] = {}

    for c in cases:
        p_pcm = normalize_stem_rms(_say_pcm(c.primary_text, c.primary_voice, stems_dir, f"{c.id}_primary"))
        i_pcm = normalize_stem_rms(_say_pcm(c.interferer_text, c.interferer_voice, stems_dir, f"{c.id}_interferer"))
        pcm_pairs[c.id] = (p_pcm, i_pcm)

    # Append 2 real human `google/fleurs` (CC-BY-4.0) dual-speaker overlap anchors if present locally
    fleurs_idx_path = fleurs_dir / "fleurs_slice.json"
    if fleurs_idx_path.exists():
        fleurs = {x["id"]: x for x in json.loads(fleurs_idx_path.read_text(encoding="utf-8"))}
        human_specs = [
            (
                "ov_human_en_fleurs",
                "en",
                "fleurs_en_us_1914",
                "fleurs_en_us_1949",
                ("2",),
                ("research", "genetic", "variation"),
                ("entomologists", "insects"),
            ),
            (
                "ov_human_zh_fleurs",
                "zh",
                "fleurs_cmn_hans_cn_1843",
                "fleurs_cmn_hans_cn_1779",
                (),
                ("邓迪大学", "ferguson"),
                ("特朗普", "土耳其"),
            ),
        ]
        for cid, lang, p_id, i_id, anc_n, anc_t, inf_m in human_specs:
            if p_id in fleurs and i_id in fleurs:
                pf, inf = fleurs[p_id], fleurs[i_id]
                p_pcm = normalize_stem_rms(_trim_silence(_read_pcm16(Path(pf["audio_path"]))))
                i_pcm = normalize_stem_rms(_trim_silence(_read_pcm16(Path(inf["audio_path"]))))
                # Match interferer duration to <= 70% of primary so primary remains dominant frame
                max_i = int(len(p_pcm) * 0.72)
                if len(i_pcm) > max_i:
                    i_pcm = normalize_stem_rms(_trim_silence(i_pcm[:max_i]))
                hc = OverlapCase(
                    id=cid,
                    category="human_crosstalk",
                    language=lang,
                    primary_text=pf["reference_text"],
                    interferer_text=inf["reference_text"],
                    anchor_numbers=anc_n,
                    anchor_terms=anc_t,
                    interferer_markers=inf_m,
                    offset_ratio=0.22,
                    primary_voice=f"FLEURS:{p_id}",
                    primary_locale=pf["locale"],
                    interferer_voice=f"FLEURS:{i_id}",
                    interferer_locale=inf["locale"],
                )
                all_cases.append(hc)
                pcm_pairs[cid] = (p_pcm, i_pcm)

    index: dict[tuple[str, float | None], dict[str, Any]] = {}
    for c in all_cases:
        p_pcm, i_pcm = pcm_pairs[c.id]
        offset = int(len(p_pcm) * c.offset_ratio)
        for sir in sirs_db:
            mixed, achieved = mix_at_sir_db(p_pcm, i_pcm, sir_db=sir, offset_samples=offset)
            tag = "clean" if sir is None else f"sir_{int(sir):+d}db".replace("+", "p").replace("-", "m")
            wav_path = mixed_dir / f"{c.id}_{tag}.wav"
            _write_pcm16(wav_path, mixed)
            index[(c.id, sir)] = {
                "wav_path": str(wav_path),
                "sir_db": sir,
                "achieved_sir_db": achieved,
                "primary_ms": round(len(p_pcm) / 16.0, 1),
                "interferer_ms": round(len(i_pcm) / 16.0, 1),
                "total_ms": round(len(mixed) / 16.0, 1),
            }
    return all_cases, index


# ---------------- Local Apple M2 Pro Drivers ----------------


def run_apple_speech(wav_path: Path, language: str, probe_bin: Path) -> tuple[str, list[dict[str, Any]]]:
    loc_map = {"en": "en-US", "zh": "zh-CN"}
    proc = subprocess.run(
        [str(probe_bin), "--wav", str(wav_path), "--locale", loc_map.get(language, "en-US")],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    finals: list[str] = []
    partials: list[str] = []
    evs: list[dict[str, Any]] = []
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
            evs.append({"kind": "final", "text": txt})
    return (" ".join(finals).strip() or (partials[-1] if partials else "")), evs


def run_whisper_cli(wav_path: Path, model_path: Path, language: str) -> str:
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


def run_parakeet_cli(wav_path: Path, model_path: Path) -> str:
    proc = subprocess.run(
        ["parakeet-cli", "-m", str(model_path), "-f", str(wav_path), "-np"],
        capture_output=True,
        text=True,
        timeout=90,
        check=True,
    )
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip() and not ln.startswith("load_backend")]
    return " ".join(lines).strip()


def run_quickasr_cohere(quickasr_bin: Path, wav_path: Path, language: str) -> str:
    lang = "Chinese" if language.startswith("zh") else "English"
    proc = subprocess.run(
        [str(quickasr_bin), "-m", "cohere", "--device", "gpu", "--silent", "--language", lang, str(wav_path)],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    return " ".join(ln.strip() for ln in proc.stdout.splitlines() if ln.strip()).strip()


def run_mlx_qwen3_batch(mlx_python: Path, model_id: str, jobs: list[dict[str, str]]) -> list[str]:
    worker = r"""
import json, sys
from mlx_audio.stt import load

model = load(sys.argv[1])
jobs = json.loads(sys.stdin.read())
lang_map = {"en": "English", "zh": "Chinese"}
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
print("__OV_JSON__" + json.dumps(out, ensure_ascii=False))
"""
    proc = subprocess.run(
        [str(mlx_python), "-c", worker, model_id],
        input=json.dumps(jobs),
        capture_output=True,
        text=True,
        timeout=600,
        check=True,
    )
    marker = "__OV_JSON__"
    idx = proc.stdout.rfind(marker)
    if idx < 0:
        raise RuntimeError(f"MLX worker missing output marker for {model_id}")
    return list(json.loads(proc.stdout[idx + len(marker) :]))


# ---------------- Live Cloud Streaming WebSocket Drivers ----------------


async def stream_deepgram_flux(api_key: str, wav_path: Path) -> tuple[str, list[dict[str, Any]]]:
    pcm = _load_wav_bytes(wav_path)
    params = [
        ("model", "flux-general-en"),
        ("encoding", "linear16"),
        ("sample_rate", "16000"),
        ("eot_threshold", "0.7"),
        ("eager_eot_threshold", "0.5"),
        ("eot_timeout_ms", "5000"),
    ]
    url = f"wss://api.deepgram.com/v2/listen?{urlencode(params)}"
    headers = {"Authorization": f"Token {api_key}"}
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=15) as ws:
                async def _send() -> None:
                    for off in range(0, len(pcm), 3200):
                        await ws.send(pcm[off : off + 3200])
                        await asyncio.sleep(0.025)
                    for _ in range(5):
                        await ws.send(b"\x00" * 3200)
                        await asyncio.sleep(0.025)
                    await ws.send(json.dumps({"type": "ForceEndTurn"}))
                    await ws.send(json.dumps({"type": "CloseStream"}))

                st = asyncio.create_task(_send())
                finals: list[str] = []
                evs: list[dict[str, Any]] = []
                last_partial = ""
                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=15.0)
                        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
                            break
                        if isinstance(raw, bytes):
                            continue
                        m = json.loads(raw)
                        if m.get("type") == "Error":
                            break
                        if m.get("type") != "TurnInfo":
                            continue
                        ev = str(m.get("event") or "")
                        tr = str(m.get("transcript") or "").strip()
                        if ev in {"StartOfTurn", "Update"} and tr:
                            last_partial = tr
                        elif ev == "EndOfTurn" and tr:
                            finals.append(tr)
                            evs.append({"kind": "eot", "text": tr})
                finally:
                    st.cancel()
                return (" ".join(finals).strip() or last_partial), evs
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return "", []


async def stream_deepgram_nova3(api_key: str, wav_path: Path, language: str) -> tuple[str, list[dict[str, Any]]]:
    pcm = _load_wav_bytes(wav_path)
    lang = "zh" if language.startswith("zh") else "en"
    params = [
        ("model", "nova-3"),
        ("language", lang),
        ("encoding", "linear16"),
        ("sample_rate", "16000"),
        ("interim_results", "true"),
        ("punctuate", "true"),
    ]
    url = f"wss://api.deepgram.com/v1/listen?{urlencode(params)}"
    headers = {"Authorization": f"Token {api_key}"}
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=15) as ws:
                async def _send() -> None:
                    for off in range(0, len(pcm), 6400):
                        await ws.send(pcm[off : off + 6400])
                        await asyncio.sleep(0.02)
                    await ws.send(json.dumps({"type": "Finalize"}))
                    await ws.send(json.dumps({"type": "CloseStream"}))

                st = asyncio.create_task(_send())
                finals: list[str] = []
                evs: list[dict[str, Any]] = []
                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=15.0)
                        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
                            break
                        if isinstance(raw, bytes):
                            continue
                        m = json.loads(raw)
                        mt = m.get("type")
                        if mt == "Results" and m.get("is_final"):
                            alts = m.get("channel", {}).get("alternatives") or []
                            tr = str(alts[0].get("transcript") or "").strip() if alts else ""
                            if tr:
                                finals.append(tr)
                                if m.get("speech_final"):
                                    evs.append({"kind": "eot", "text": tr})
                        elif mt in {"Metadata", "Error"}:
                            break
                finally:
                    st.cancel()
                return " ".join(finals).strip(), evs
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return "", []


async def stream_fish(api_key: str, wav_path: Path) -> tuple[str, list[dict[str, Any]]]:
    import msgpack  # type: ignore[import-not-found]

    pcm = _load_wav_bytes(wav_path)
    url = "wss://api.fish.audio/v1/asr/realtime"
    headers = {"Authorization": f"Bearer {api_key}", "model": "transcribe-stream-2"}
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=15) as ws:
                await ws.send(
                    msgpack.packb(
                        {
                            "type": "config",
                            "audio": {"format": "pcm_s16le", "sample_rate": 16000, "channels": 1},
                            "turn_detection": {"mode": "auto", "eager": True},
                            "results": {"drafts": True, "diarize": False},
                        },
                        use_bin_type=True,
                    )
                )

                async def _send() -> None:
                    for off in range(0, len(pcm), 6400):
                        await ws.send(
                            msgpack.packb({"type": "audio", "data": pcm[off : off + 6400]}, use_bin_type=True)
                        )
                        await asyncio.sleep(0.03)
                    await ws.send(msgpack.packb({"type": "audio_done"}, use_bin_type=True))

                st = asyncio.create_task(_send())
                finals: list[str] = []
                evs: list[dict[str, Any]] = []
                last_p = ""
                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=12.0)
                        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
                            break
                        msg = msgpack.unpackb(raw, raw=False) if isinstance(raw, bytes) else json.loads(raw)
                        ev = str(msg.get("type") or "")
                        txt = str(msg.get("text") or "").strip()
                        if ev == "draft" and txt:
                            last_p = txt
                        elif ev == "committed" and txt:
                            finals.append(txt)
                            evs.append({"kind": "eot", "text": txt})
                        elif ev in {"session_done", "error"}:
                            break
                finally:
                    st.cancel()
                return (" ".join(finals).strip() or last_p), evs
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return "", []


async def stream_qwen_rt(api_key: str, ws_base: str, wav_path: Path) -> tuple[str, list[dict[str, Any]]]:
    pcm = _load_wav_bytes(wav_path)
    base = ws_base.rstrip("/")
    url = f"{base}?model=qwen3-asr-flash-realtime" if "model=" not in base else base
    headers = {"Authorization": f"Bearer {api_key}", "OpenAI-Beta": "realtime=v1"}
    sess = {
        "event_id": f"evt_{uuid.uuid4().hex[:10]}",
        "type": "session.update",
        "session": {
            "modalities": ["text"],
            "input_audio_format": "pcm",
            "sample_rate": 16000,
            "input_audio_transcription": {},
            "turn_detection": {"type": "server_vad", "threshold": 0.2, "silence_duration_ms": 800},
        },
    }
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=15) as ws:
                await ws.send(json.dumps(sess))
                async def _send() -> None:
                    for off in range(0, len(pcm), 6400):
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "input_audio_buffer.append",
                                    "audio": base64.b64encode(pcm[off : off + 6400]).decode("ascii"),
                                }
                            )
                        )
                        await asyncio.sleep(0.03)
                    sil = base64.b64encode(b"\x00" * 6400).decode("ascii")
                    for _ in range(5):
                        await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": sil}))
                        await asyncio.sleep(0.03)
                    await ws.send(json.dumps({"type": "session.finish"}))

                st = asyncio.create_task(_send())
                finals: list[str] = []
                evs: list[dict[str, Any]] = []
                last_p = ""
                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=12.0)
                        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
                            break
                        m = json.loads(raw)
                        mt = str(m.get("type") or "")
                        if mt == "conversation.item.input_audio_transcription.text":
                            live = f"{m.get('text') or ''}{m.get('stash') or ''}".strip()
                            if live:
                                last_p = live
                        elif mt == "conversation.item.input_audio_transcription.completed":
                            tr = str(m.get("transcript") or "").strip()
                            if tr:
                                finals.append(tr)
                                evs.append({"kind": "eot", "text": tr})
                        elif mt in {"session.finished", "error"}:
                            break
                finally:
                    st.cancel()
                return (" ".join(finals).strip() or last_p), evs
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return "", []


async def stream_openrouter_scribe(api_key: str, wav_path: Path) -> tuple[str, list[dict[str, Any]]]:
    pcm = _load_wav_bytes(wav_path)
    url = "wss://openrouter.ai/api/alpha/realtime?model=elevenlabs/scribe-v2-realtime"
    headers = {"Authorization": f"Bearer {api_key}"}
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=15) as ws:
                _ = await asyncio.wait_for(ws.recv(), timeout=10.0)
                commit_sent = asyncio.Event()

                async def _send() -> None:
                    offsets = list(range(0, len(pcm), 6400))
                    for i, off in enumerate(offsets):
                        is_last = i == len(offsets) - 1
                        await ws.send(
                            json.dumps(
                                {
                                    "message_type": "input_audio_chunk",
                                    "audio_base_64": base64.b64encode(pcm[off : off + 6400]).decode("ascii"),
                                    "commit": is_last,
                                    "sample_rate": 16000,
                                }
                            )
                        )
                        if is_last:
                            commit_sent.set()
                        else:
                            await asyncio.sleep(0.03)

                st = asyncio.create_task(_send())
                finals: list[str] = []
                evs: list[dict[str, Any]] = []
                last_p = ""
                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=12.0)
                        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
                            break
                        m = json.loads(raw)
                        mt = str(m.get("message_type") or "")
                        txt = str(m.get("text") or "").strip()
                        if mt == "partial_transcript" and txt:
                            last_p = txt
                        elif mt in {"committed_transcript", "committed_transcript_with_timestamps"}:
                            if txt:
                                finals.append(txt)
                                evs.append({"kind": "eot", "text": txt})
                            if commit_sent.is_set():
                                break
                        elif "error" in mt:
                            break
                finally:
                    st.cancel()
                return (" ".join(finals).strip() or last_p), evs
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return "", []


async def stream_gemini_live(api_key: str, wav_path: Path) -> tuple[str, list[dict[str, Any]]]:
    pcm = _load_wav_bytes(wav_path)
    url = (
        "wss://generativelanguage.googleapis.com/ws/"
        "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
        f"?key={api_key}"
    )
    setup_msg = {
        "setup": {
            "model": "models/gemini-2.5-flash-native-audio-preview-12-2025",
            "generationConfig": {"responseModalities": ["AUDIO"]},
            "inputAudioTranscription": {},
            "systemInstruction": {
                "parts": [{"text": "Listen silently and transcribe only. Reply with a single space."}]
            },
        }
    }
    for attempt in range(3):
        try:
            async with websockets.connect(url, open_timeout=15) as ws:
                await ws.send(json.dumps(setup_msg))
                _ = await asyncio.wait_for(ws.recv(), timeout=10.0)

                async def _send() -> None:
                    for off in range(0, len(pcm), 6400):
                        await ws.send(
                            json.dumps(
                                {
                                    "realtimeInput": {
                                        "audio": {
                                            "data": base64.b64encode(pcm[off : off + 6400]).decode("ascii"),
                                            "mimeType": "audio/pcm;rate=16000",
                                        }
                                    }
                                }
                            )
                        )
                        await asyncio.sleep(0.03)
                    await ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))

                st = asyncio.create_task(_send())
                chunks_txt: list[str] = []
                evs: list[dict[str, Any]] = []
                cur_turn: list[str] = []
                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=8.0)
                        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
                            break
                        m = json.loads(raw)
                        sc = m.get("serverContent") or {}
                        inp = sc.get("inputTranscription") or {}
                        t = str(inp.get("text") or "")
                        if t:
                            chunks_txt.append(t)
                            cur_turn.append(t)
                        if sc.get("turnComplete") or sc.get("generationComplete"):
                            if cur_turn:
                                evs.append({"kind": "eot", "text": "".join(cur_turn).strip()})
                                cur_turn = []
                            break
                finally:
                    st.cancel()
                final = "".join(chunks_txt).strip()
                if not evs and final:
                    evs.append({"kind": "eot", "text": final})
                return final, evs
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))
    return "", []


# ---------------- Main Orchestrator ----------------


async def main_async(args: argparse.Namespace) -> int:
    _load_dotenv(REPO_ROOT / ".env")
    suite = json.loads((REPO_ROOT / "datasets/overlap_backchannel_v1/cases.json").read_text(encoding="utf-8"))
    base_cases = [
        OverlapCase(
            id=c["id"],
            category=c["category"],
            language=c["language"],
            primary_text=c["primary_text"],
            interferer_text=c["interferer_text"],
            anchor_numbers=tuple(c["anchor_numbers"]),
            anchor_terms=tuple(c["anchor_terms"]),
            interferer_markers=tuple(c["interferer_markers"]),
            offset_ratio=float(c.get("offset_ratio", 0.42)),
            primary_voice=c["primary_voice"],
            primary_locale=c["primary_locale"],
            interferer_voice=c["interferer_voice"],
            interferer_locale=c["interferer_locale"],
        )
        for c in suite["cases"]
    ]
    sirs_db: list[float | None] = [None if x is None else float(x) for x in suite["sir_sweep_db"]]

    print(f"[Build Audio] Generating RMS-calibrated SIR sweep into {args.data_dir}...", flush=True)
    all_cases, wav_index = build_overlap_audio(base_cases, sirs_db, args.data_dir, args.fleurs_dir)
    print(f"  Built {len(all_cases)} cases × {len(sirs_db)} SIR levels = {len(wav_index)} calibrated WAVs.", flush=True)

    results: list[dict[str, Any]] = []
    skipped: dict[str, str] = {}
    wanted = {x.strip() for x in args.only.split(",") if x.strip()} if args.only else None
    raw_path = args.out_dir / "overlap_backchannel_results.json"
    if args.merge and raw_path.exists():
        prev = json.loads(raw_path.read_text(encoding="utf-8"))
        prev_rows = list(prev.get("rows") or [])
        if wanted:
            results = [r for r in prev_rows if r["engine"] not in wanted]
        else:
            results = prev_rows

    def _want(name: str) -> bool:
        return wanted is None or name in wanted

    def record(engine: str, mode: str, case: OverlapCase, sir: float | None, text: str, evs: list[dict[str, Any]]) -> None:
        meta = wav_index[(case.id, sir)]
        dec = evaluate_overlap_result(case=case, sir_db=sir, final_transcript=text, turn_events=evs)
        results.append(
            {
                "engine": engine,
                "mode": mode,
                "achieved_sir_db": meta["achieved_sir_db"],
                **dec.to_dict(),
            }
        )

    probe_bin = REPO_ROOT / "probes/apple-speech-probe/.build/release/apple-speech-probe"
    whisper_model = args.models_dir / "ggml-large-v3-turbo-q5_0.bin"
    parakeet_model = args.models_dir / "ggml-parakeet-tdt-0.6b-v3-q8_0.bin"
    quickasr_bin = Path("/tmp/utterbench-quickasr/quickasr-0.8.0-darwin-arm64/quickasr")

    # 1. Local engines (sequential on Apple Silicon to avoid thermal/GPU contention)
    if _want("apple-speechanalyzer") and probe_bin.exists():
        print("[Local] Running apple-speechanalyzer...", flush=True)
        for c in all_cases:
            for sir in sirs_db:
                txt, evs = run_apple_speech(Path(wav_index[(c.id, sir)]["wav_path"]), c.language, probe_bin)
                record("apple-speechanalyzer", "local-streaming", c, sir, txt, evs)

    if _want("local-whisper-turbo") and whisper_model.exists():
        print("[Local] Running local-whisper-turbo...", flush=True)
        for c in all_cases:
            for sir in sirs_db:
                txt = run_whisper_cli(Path(wav_index[(c.id, sir)]["wav_path"]), whisper_model, c.language)
                record("local-whisper-turbo", "local-batch", c, sir, txt, [{"kind": "eot", "text": txt}])

    if _want("local-parakeet-tdt") and parakeet_model.exists():
        print("[Local] Running local-parakeet-tdt (EN)...", flush=True)
        for c in [x for x in all_cases if x.language == "en"]:
            for sir in sirs_db:
                txt = run_parakeet_cli(Path(wav_index[(c.id, sir)]["wav_path"]), parakeet_model)
                record("local-parakeet-tdt", "local-batch", c, sir, txt, [{"kind": "eot", "text": txt}])

    if _want("local-quickasr-cohere-2b") and quickasr_bin.exists():
        print("[Local] Running local-quickasr-cohere-2b...", flush=True)
        for c in all_cases:
            for sir in sirs_db:
                txt = run_quickasr_cohere(quickasr_bin, Path(wav_index[(c.id, sir)]["wav_path"]), c.language)
                record("local-quickasr-cohere-2b", "local-batch", c, sir, txt, [{"kind": "eot", "text": txt}])

    for mlx_key, model_id in [
        ("qwen3-0.6b", "mlx-community/Qwen3-ASR-0.6B-4bit"),
        ("qwen3-1.7b", "mlx-community/Qwen3-ASR-1.7B-8bit"),
    ]:
        if _want(f"local-mlx-{mlx_key}") and args.mlx_python.exists():
            print(f"[Local] Running local-mlx-{mlx_key}...", flush=True)
            pairs = [(c, sir) for c in all_cases for sir in sirs_db]
            jobs = [{"wav_path": wav_index[(c.id, sir)]["wav_path"], "language": c.language} for c, sir in pairs]
            outs = run_mlx_qwen3_batch(args.mlx_python, model_id, jobs)
            for (c, sir), txt in zip(pairs, outs, strict=True):
                record(f"local-mlx-{mlx_key}", "local-batch", c, sir, txt, [{"kind": "eot", "text": txt}])

    # 2. Cloud streaming providers concurrently (6 key cases: EN/ZH backchannel, EN/ZH crosstalk, EN/ZH real human FLEURS)
    cloud_case_ids = {
        "ov_bc_en_uhhuh_release",
        "ov_bc_zh_duiduidui_deploy",
        "ov_xt_en_competing_clause",
        "ov_xt_zh_competing_clause",
        "ov_human_en_fleurs",
        "ov_human_zh_fleurs",
    }
    cloud_cases = [c for c in all_cases if c.id in cloud_case_ids]

    async def run_provider(name: str) -> None:
        sem = asyncio.Semaphore(4)

        async def _do(c: OverlapCase, sir: float | None, fn) -> None:
            async with sem:
                txt, evs = await fn(Path(wav_index[(c.id, sir)]["wav_path"]), c.language)
                record(eng_id, mode_tag, c, sir, txt, evs)

        if name == "deepgram-flux":
            key = os.environ.get("DEEPGRAM_API_KEY", "").strip()
            if not key:
                skipped[name] = "DEEPGRAM_API_KEY unset"
                return
            eng_id, mode_tag = "deepgram-flux", "cloud-ws"
            en_only = [c for c in cloud_cases if c.language == "en"]
            print(f"[Cloud] Running {eng_id} ({len(en_only) * len(sirs_db)} clips, EN)...", flush=True)
            await asyncio.gather(*(_do(c, s, lambda p, _l: stream_deepgram_flux(key, p)) for c in en_only for s in sirs_db))

        elif name == "deepgram-nova-3":
            key = os.environ.get("DEEPGRAM_API_KEY", "").strip()
            if not key:
                skipped[name] = "DEEPGRAM_API_KEY unset"
                return
            eng_id, mode_tag = "deepgram-nova-3", "cloud-ws"
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(sirs_db)} clips)...", flush=True)
            await asyncio.gather(*(_do(c, s, lambda p, l: stream_deepgram_nova3(key, p, l)) for c in cloud_cases for s in sirs_db))

        elif name == "fish-realtime":
            key = os.environ.get("FISH_AUDIO_API_KEY", "").strip()
            if not key:
                skipped[name] = "FISH_AUDIO_API_KEY unset"
                return
            eng_id, mode_tag = "fish-realtime", "cloud-ws"
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(sirs_db)} clips)...", flush=True)
            await asyncio.gather(*(_do(c, s, lambda p, _l: stream_fish(key, p)) for c in cloud_cases for s in sirs_db))

        elif name == "qwen-realtime":
            key = os.environ.get("DASHSCOPE_API_KEY", "").strip()
            ws_base = os.environ.get("DASHSCOPE_WS_URL", "wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime")
            if not key:
                skipped[name] = "DASHSCOPE_API_KEY unset"
                return
            eng_id, mode_tag = "qwen-realtime", "cloud-ws"
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(sirs_db)} clips)...", flush=True)
            await asyncio.gather(*(_do(c, s, lambda p, _l: stream_qwen_rt(key, ws_base, p)) for c in cloud_cases for s in sirs_db))

        elif name == "openrouter-scribe-v2":
            key = os.environ.get("OPENROUTER_API_KEY", "").strip()
            if not key:
                skipped[name] = "OPENROUTER_API_KEY unset"
                return
            eng_id, mode_tag = "openrouter-scribe-v2", "cloud-proxy-ws"
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(sirs_db)} clips, sequential)...", flush=True)
            for c in cloud_cases:
                for s in sirs_db:
                    txt, evs = await stream_openrouter_scribe(key, Path(wav_index[(c.id, s)]["wav_path"]))
                    record(eng_id, mode_tag, c, s, txt, evs)
                    await asyncio.sleep(0.25)

        elif name == "gemini-live":
            key = os.environ.get("GEMINI_API_KEY", "").strip()
            if not key:
                skipped[name] = "GEMINI_API_KEY unset"
                return
            eng_id, mode_tag = "gemini-live", "cloud-ws"
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(sirs_db)} clips)...", flush=True)
            await asyncio.gather(*(_do(c, s, lambda p, _l: stream_gemini_live(key, p)) for c in cloud_cases for s in sirs_db))

    async def safe_provider(name: str) -> None:
        try:
            await run_provider(name)
        except Exception as exc:
            skipped[f"{name}_error"] = str(exc)
            print(f"[Cloud ERROR] {name}: {exc}", file=sys.stderr, flush=True)

    cloud_names = [
        n
        for n in (
            "deepgram-flux",
            "deepgram-nova-3",
            "fish-realtime",
            "qwen-realtime",
            "openrouter-scribe-v2",
            "gemini-live",
        )
        if _want(n)
    ]
    await asyncio.gather(*(safe_provider(n) for n in cloud_names))

    args.out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "suite_id": "overlap-backchannel-v1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sir_sweep_db": sirs_db,
        "cases": [
            {
                "id": c.id,
                "category": c.category,
                "language": c.language,
                "primary_text": c.primary_text,
                "interferer_text": c.interferer_text,
            }
            for c in all_cases
        ],
        "skipped_engines": skipped,
        "total_runs": len(results),
        "rows": results,
    }
    raw_path = args.out_dir / "overlap_backchannel_results.json"
    raw_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Build Markdown summary
    engines = sorted({r["engine"] for r in results})
    md_lines = [
        "# UtterBench Wave 1: Overlap, Cross-Talk & Backchannel SIR-Sweep Results",
        "",
        f"- **Generated UTC**: `{payload['generated_utc']}`",
        f"- **SIR Levels (dB)**: `Clean (+∞), +12 dB, +6 dB, 0 dB, -3 dB`",
        f"- **Total Runs**: `{len(results)}` across `{len(engines)}` engines and `{len(all_cases)}` scenarios",
        f"- **Skipped / Errors**: `{json.dumps(skipped, ensure_ascii=False)}`",
        "",
        "## 1. Aggregate Overlap Resilience by SIR Level (Mean Primary MER % across Evaluated Cases)",
        "",
        "| Engine | Mode | Clean | +12 dB | +6 dB | 0 dB | -3 dB | ΔMER (0 dB − Clean) | Robust+Safe @ 0 dB |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for eng in engines:
        er = [r for r in results if r["engine"] == eng]
        mode = er[0]["mode"]
        sir_means: dict[float | None, float | None] = {}
        for s in sirs_db:
            sub = [r["primary_mer_pct"] for r in er if r["sir_db"] == s]
            sir_means[s] = round(sum(sub) / len(sub), 1) if sub else None
        delta_0 = (
            f"+{round(sir_means[0.0] - sir_means[None], 1)} pp"
            if sir_means[0.0] is not None and sir_means[None] is not None
            else "—"
        )
        at0 = [r for r in er if r["sir_db"] == 0.0]
        safe0 = sum(1 for r in at0 if r["outcome"] in {"ROBUST_CLEAN", "SPLIT_OR_LEAKED"})
        fmt = lambda v: f"{v:.1f}%" if v is not None else "—"
        md_lines.append(
            f"| `{eng}` | `{mode}` | {fmt(sir_means[None])} | {fmt(sir_means[12.0])} | "
            f"{fmt(sir_means[6.0])} | {fmt(sir_means[0.0])} | {fmt(sir_means[-3.0])} | {delta_0} | {safe0}/{len(at0)} |"
        )

    md_path = args.out_dir / "summary.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\nWrote raw results: {raw_path}", flush=True)
    print(f"Wrote markdown:    {md_path}", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path("/tmp/utterbench-overlap-v1"))
    ap.add_argument("--fleurs-dir", type=Path, default=Path("/tmp/utterbench-bench-data/fleurs"))
    ap.add_argument("--models-dir", type=Path, default=Path("/tmp/utterbench-models"))
    ap.add_argument("--mlx-python", type=Path, default=Path("/tmp/utterbench-mlx-venv/bin/python"))
    ap.add_argument("--out-dir", type=Path, default=REPO_ROOT / "results/overlap_backchannel_v1")
    ap.add_argument("--only", default="", help="Optional comma-separated engine IDs to run.")
    ap.add_argument("--merge", action="store_true", help="Merge into existing overlap_backchannel_results.json.")
    args = ap.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
