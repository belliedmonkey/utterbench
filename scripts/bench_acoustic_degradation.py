#!/usr/bin/env python3
"""UtterBench Wave 2: Acoustic Degradation, Telephony Codec & Packet-Loss Physics Runner.

Generates deterministic, physically calibrated 16 kHz mono PCM16LE stress clips across 6 conditions:
  `[clean, telephony_8k_ulaw, room_reverb, babble_10db, babble_3db, packet_loss_10pct]`
for:
  - 4 CC0 high-value fricative/operational speech probes (2 EN + 2 ZH)
  - 2 real human `google/fleurs` (CC-BY-4.0) anchors (`fleurs_en_us_1914` EN + `fleurs_cmn_hans_cn_1843` ZH)

Evaluates all 6 local Apple Silicon engines (all 6 cases × 6 conditions = 36 clips; Parakeet EN 3×6 = 18)
and all 6 live cloud WebSocket engines on 4 core cases (`1 EN CC0 + 1 ZH CC0 + 1 EN FLEURS + 1 ZH FLEURS`
× 6 conditions = 24 clips; Deepgram Flux EN 2×6 = 12) with zero private paths or secrets persisted.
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

from utterbench.metrics.acoustic import (
    ACOUSTIC_CONDITIONS,
    AcousticCase,
    AcousticCondition,
    apply_acoustic_condition,
    evaluate_acoustic_result,
)
from utterbench.metrics.overlap import active_rms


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


# ---------------- Audio Preparation & Deterministic DSP Rendering ----------------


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
    if wav_path.exists():
        cached = _trim_silence(_read_pcm16(wav_path))
        if len(cached) >= 4000 and active_rms(cached) > 50.0:
            return cached
        wav_path.unlink(missing_ok=True)
    subprocess.run(["say", "-v", voice, "-o", str(aiff_path), text], check=True)
    subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff_path), str(wav_path)],
        check=True,
    )
    aiff_path.unlink(missing_ok=True)
    trimmed = _trim_silence(_read_pcm16(wav_path))
    if len(trimmed) < 4000 or active_rms(trimmed) <= 50.0:
        raise RuntimeError(
            f"TTS stem {stem!r} (voice={voice}) produced silent/short audio "
            f"(samples={len(trimmed)}, rms={active_rms(trimmed):.1f})."
        )
    return trimmed


def _load_wav_bytes(wav_path: Path) -> bytes:
    with wave.open(str(wav_path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def build_acoustic_audio(
    cases: list[AcousticCase],
    conditions: list[AcousticCondition],
    data_dir: Path,
    fleurs_dir: Path,
) -> tuple[list[AcousticCase], dict[tuple[str, AcousticCondition], dict[str, Any]]]:
    stems_dir = data_dir / "stems"
    degraded_dir = data_dir / "degraded"
    stems_dir.mkdir(parents=True, exist_ok=True)
    degraded_dir.mkdir(parents=True, exist_ok=True)

    all_cases = list(cases)
    clean_stems: dict[str, list[int]] = {}

    for c in cases:
        clean_stems[c.id] = _say_pcm(c.reference_text, c.voice, stems_dir, f"{c.id}_stem")

    # Automatically append 2 real human google/fleurs (CC-BY-4.0) anchors if present locally
    fleurs_idx_path = fleurs_dir / "fleurs_slice.json"
    if fleurs_idx_path.exists():
        fleurs = {x["id"]: x for x in json.loads(fleurs_idx_path.read_text(encoding="utf-8"))}
        human_specs = [
            (
                "ac_human_en_fleurs",
                "en",
                "fleurs_en_us_1914",
                ("2",),
                ("research", "genetic", "variation"),
            ),
            (
                "ac_human_zh_fleurs",
                "zh",
                "fleurs_cmn_hans_cn_1843",
                (),
                ("邓迪大学", "ferguson", "嫌疑人", "危害性"),
            ),
        ]
        for cid, lang, f_id, anc_n, anc_t in human_specs:
            if f_id in fleurs:
                pf = fleurs[f_id]
                pcm = _trim_silence(_read_pcm16(Path(pf["audio_path"])))
                hc = AcousticCase(
                    id=cid,
                    category="human_fleurs",
                    language=lang,
                    reference_text=pf["reference_text"],
                    anchor_numbers=anc_n,
                    anchor_terms=anc_t,
                    voice=f"FLEURS:{f_id}",
                    locale=pf["locale"],
                )
                all_cases.append(hc)
                clean_stems[cid] = pcm

    index: dict[tuple[str, AcousticCondition], dict[str, Any]] = {}
    for c_idx, c in enumerate(all_cases):
        stem = clean_stems[c.id]
        base_seed = 20261231 + c_idx * 1009
        for cond in conditions:
            pcm, diag = apply_acoustic_condition(stem, cond, seed=base_seed)
            if len(pcm) < 8000 or active_rms(pcm) <= 100.0:
                raise RuntimeError(
                    f"Degraded clip {c.id}_{cond} failed audio integrity gate "
                    f"(samples={len(pcm)}, rms={active_rms(pcm):.1f})."
                )
            wav_path = degraded_dir / f"{c.id}_{cond}.wav"
            _write_pcm16(wav_path, pcm)
            index[(c.id, cond)] = {
                "wav_path": str(wav_path),
                "condition": cond,
                "diagnostics": diag,
                "total_ms": round(len(pcm) / 16.0, 1),
            }
    return all_cases, index


# ---------------- Local Apple Silicon Drivers ----------------


def run_apple_speech(wav_path: Path, language: str, probe_bin: Path) -> str:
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
    return " ".join(finals).strip() or (partials[-1] if partials else "")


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
print("__AC_JSON__" + json.dumps(out, ensure_ascii=False))
"""
    proc = subprocess.run(
        [str(mlx_python), "-c", worker, model_id],
        input=json.dumps(jobs),
        capture_output=True,
        text=True,
        timeout=600,
        check=True,
    )
    marker = "__AC_JSON__"
    idx = proc.stdout.rfind(marker)
    if idx < 0:
        raise RuntimeError(f"MLX worker missing output marker for {model_id}")
    return list(json.loads(proc.stdout[idx + len(marker) :]))


# ---------------- Live Cloud Streaming WebSocket Drivers ----------------


async def stream_deepgram_flux(api_key: str, wav_path: Path) -> str:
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
                finally:
                    st.cancel()
                return " ".join(finals).strip() or last_partial
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return ""


async def stream_deepgram_nova3(api_key: str, wav_path: Path, language: str) -> str:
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
                        elif mt in {"Metadata", "Error"}:
                            break
                finally:
                    st.cancel()
                return " ".join(finals).strip()
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return ""


async def stream_fish(api_key: str, wav_path: Path) -> str:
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
                        elif ev in {"session_done", "error"}:
                            break
                finally:
                    st.cancel()
                return " ".join(finals).strip() or last_p
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return ""


async def stream_qwen_rt(api_key: str, ws_base: str, wav_path: Path) -> str:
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
                        elif mt in {"session.finished", "error"}:
                            break
                finally:
                    st.cancel()
                return " ".join(finals).strip() or last_p
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return ""


async def stream_openrouter_scribe(api_key: str, wav_path: Path) -> str:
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
                            if commit_sent.is_set():
                                break
                        elif "error" in mt:
                            break
                finally:
                    st.cancel()
                return " ".join(finals).strip() or last_p
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.2 * (attempt + 1))
    return ""


async def stream_gemini_live(api_key: str, wav_path: Path) -> str:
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
                        if sc.get("turnComplete") or sc.get("generationComplete"):
                            break
                finally:
                    st.cancel()
                return "".join(chunks_txt).strip()
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.5 * (attempt + 1))
    return ""


# ---------------- Main Orchestrator ----------------


async def main_async(args: argparse.Namespace) -> int:
    _load_dotenv(REPO_ROOT / ".env")
    suite = json.loads((REPO_ROOT / "datasets/acoustic_degradation_v1/cases.json").read_text(encoding="utf-8"))
    base_cases = [
        AcousticCase(
            id=c["id"],
            category=c["category"],
            language=c["language"],
            reference_text=c["reference_text"],
            anchor_numbers=tuple(c["anchor_numbers"]),
            anchor_terms=tuple(c["anchor_terms"]),
            voice=c["voice"],
            locale=c["locale"],
        )
        for c in suite["cases"]
    ]
    conditions: list[AcousticCondition] = list(ACOUSTIC_CONDITIONS)

    print(f"[Build Audio] Generating Wave 2 acoustic stress clips into {args.data_dir}...", flush=True)
    all_cases, wav_index = build_acoustic_audio(base_cases, conditions, args.data_dir, args.fleurs_dir)
    print(f"  Built {len(all_cases)} cases × {len(conditions)} conditions = {len(wav_index)} calibrated WAVs.", flush=True)

    results: list[dict[str, Any]] = []
    skipped: dict[str, str] = {}
    wanted = {x.strip() for x in args.only.split(",") if x.strip()} if args.only else None
    raw_path = args.out_dir / "acoustic_degradation_results.json"
    if args.merge and raw_path.exists():
        prev = json.loads(raw_path.read_text(encoding="utf-8"))
        prev_rows = list(prev.get("rows") or [])
        if wanted:
            results = [r for r in prev_rows if r["engine"] not in wanted]
        else:
            results = prev_rows

    def _want(name: str) -> bool:
        return wanted is None or name in wanted

    def record(engine: str, mode: str, case: AcousticCase, cond: AcousticCondition, text: str) -> None:
        meta = wav_index[(case.id, cond)]
        dec = evaluate_acoustic_result(case=case, condition=cond, final_transcript=text)
        diag = meta["diagnostics"]
        row: dict[str, Any] = {
            "engine": engine,
            "mode": mode,
            **dec.to_dict(),
        }
        if "achieved_snr_db" in diag:
            row["achieved_snr_db"] = diag["achieved_snr_db"]
        if "achieved_loss_pct" in diag:
            row["achieved_loss_pct"] = diag["achieved_loss_pct"]
        results.append(row)

    probe_bin = REPO_ROOT / "probes/apple-speech-probe/.build/release/apple-speech-probe"
    whisper_model = args.models_dir / "ggml-large-v3-turbo-q5_0.bin"
    parakeet_model = args.models_dir / "ggml-parakeet-tdt-0.6b-v3-q8_0.bin"
    quickasr_bin = Path("/tmp/utterbench-quickasr/quickasr-0.8.0-darwin-arm64/quickasr")

    # 1. Local Apple Silicon engines (sequential to prevent thermal/GPU contention)
    if _want("apple-speechanalyzer") and probe_bin.exists():
        print("[Local] Running apple-speechanalyzer (36 clips)...", flush=True)
        for c in all_cases:
            for cond in conditions:
                txt = run_apple_speech(Path(wav_index[(c.id, cond)]["wav_path"]), c.language, probe_bin)
                record("apple-speechanalyzer", "local-streaming", c, cond, txt)

    if _want("local-whisper-turbo") and whisper_model.exists():
        print("[Local] Running local-whisper-turbo (36 clips)...", flush=True)
        for c in all_cases:
            for cond in conditions:
                txt = run_whisper_cli(Path(wav_index[(c.id, cond)]["wav_path"]), whisper_model, c.language)
                record("local-whisper-turbo", "local-batch", c, cond, txt)

    if _want("local-parakeet-tdt") and parakeet_model.exists():
        en_cases = [x for x in all_cases if x.language == "en"]
        print(f"[Local] Running local-parakeet-tdt ({len(en_cases) * len(conditions)} clips, EN)...", flush=True)
        for c in en_cases:
            for cond in conditions:
                txt = run_parakeet_cli(Path(wav_index[(c.id, cond)]["wav_path"]), parakeet_model)
                record("local-parakeet-tdt", "local-batch", c, cond, txt)

    if _want("local-quickasr-cohere-2b") and quickasr_bin.exists():
        print("[Local] Running local-quickasr-cohere-2b (36 clips)...", flush=True)
        for c in all_cases:
            for cond in conditions:
                txt = run_quickasr_cohere(quickasr_bin, Path(wav_index[(c.id, cond)]["wav_path"]), c.language)
                record("local-quickasr-cohere-2b", "local-batch", c, cond, txt)

    for mlx_key, model_id in [
        ("qwen3-0.6b", "mlx-community/Qwen3-ASR-0.6B-4bit"),
        ("qwen3-1.7b", "mlx-community/Qwen3-ASR-1.7B-8bit"),
    ]:
        if _want(f"local-mlx-{mlx_key}") and args.mlx_python.exists():
            print(f"[Local] Running local-mlx-{mlx_key} (36 clips)...", flush=True)
            pairs = [(c, cond) for c in all_cases for cond in conditions]
            jobs = [{"wav_path": wav_index[(c.id, cond)]["wav_path"], "language": c.language} for c, cond in pairs]
            outs = run_mlx_qwen3_batch(args.mlx_python, model_id, jobs)
            for (c, cond), txt in zip(pairs, outs, strict=True):
                record(f"local-mlx-{mlx_key}", "local-batch", c, cond, txt)

    # 2. Live cloud streaming providers (4 core cases: 1 EN CC0 + 1 ZH CC0 + 1 EN FLEURS + 1 ZH FLEURS)
    cloud_case_ids = {
        "ac_en_medical_fricative",
        "ac_zh_medical_triage",
        "ac_human_en_fleurs",
        "ac_human_zh_fleurs",
    }
    cloud_cases = [c for c in all_cases if c.id in cloud_case_ids]

    async def run_provider(name: str) -> None:
        sem = asyncio.Semaphore(4)

        async def _do(c: AcousticCase, cond: AcousticCondition, fn) -> None:
            async with sem:
                txt = await fn(Path(wav_index[(c.id, cond)]["wav_path"]), c.language)
                record(eng_id, mode_tag, c, cond, txt)

        if name == "deepgram-flux":
            key = os.environ.get("DEEPGRAM_API_KEY", "").strip()
            if not key:
                skipped[name] = "DEEPGRAM_API_KEY unset"
                return
            eng_id, mode_tag = "deepgram-flux", "cloud-ws"
            en_only = [c for c in cloud_cases if c.language == "en"]
            print(f"[Cloud] Running {eng_id} ({len(en_only) * len(conditions)} clips, EN)...", flush=True)
            await asyncio.gather(*(_do(c, cond, lambda p, _l: stream_deepgram_flux(key, p)) for c in en_only for cond in conditions))

        elif name == "deepgram-nova-3":
            key = os.environ.get("DEEPGRAM_API_KEY", "").strip()
            if not key:
                skipped[name] = "DEEPGRAM_API_KEY unset"
                return
            eng_id, mode_tag = "deepgram-nova-3", "cloud-ws"
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(conditions)} clips)...", flush=True)
            await asyncio.gather(*(_do(c, cond, lambda p, l: stream_deepgram_nova3(key, p, l)) for c in cloud_cases for cond in conditions))

        elif name == "fish-realtime":
            key = os.environ.get("FISH_AUDIO_API_KEY", "").strip()
            if not key:
                skipped[name] = "FISH_AUDIO_API_KEY unset"
                return
            eng_id, mode_tag = "fish-realtime", "cloud-ws"
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(conditions)} clips)...", flush=True)
            await asyncio.gather(*(_do(c, cond, lambda p, _l: stream_fish(key, p)) for c in cloud_cases for cond in conditions))

        elif name == "qwen-realtime":
            key = os.environ.get("DASHSCOPE_API_KEY", "").strip()
            ws_base = os.environ.get("DASHSCOPE_WS_URL", "wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime")
            if not key:
                skipped[name] = "DASHSCOPE_API_KEY unset"
                return
            eng_id, mode_tag = "qwen-realtime", "cloud-ws"
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(conditions)} clips)...", flush=True)
            await asyncio.gather(*(_do(c, cond, lambda p, _l: stream_qwen_rt(key, ws_base, p)) for c in cloud_cases for cond in conditions))

        elif name == "openrouter-scribe-v2":
            key = os.environ.get("OPENROUTER_API_KEY", "").strip()
            if not key:
                skipped[name] = "OPENROUTER_API_KEY unset"
                return
            eng_id, mode_tag = "openrouter-scribe-v2", "cloud-proxy-ws"
            or_sem = asyncio.Semaphore(1)
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(conditions)} clips, sequential)...", flush=True)
            for c in cloud_cases:
                for cond in conditions:
                    async with or_sem:
                        txt = await stream_openrouter_scribe(key, Path(wav_index[(c.id, cond)]["wav_path"]))
                        record(eng_id, mode_tag, c, cond, txt)
                        await asyncio.sleep(0.25)

        elif name == "gemini-live":
            key = os.environ.get("GEMINI_API_KEY", "").strip()
            if not key:
                skipped[name] = "GEMINI_API_KEY unset"
                return
            eng_id, mode_tag = "gemini-live", "cloud-ws"
            print(f"[Cloud] Running {eng_id} ({len(cloud_cases) * len(conditions)} clips)...", flush=True)
            await asyncio.gather(*(_do(c, cond, lambda p, _l: stream_gemini_live(key, p)) for c in cloud_cases for cond in conditions))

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

    # Persist sanitized JSON (zero local home paths or secrets)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "suite_id": "acoustic-degradation-v1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "conditions": list(conditions),
        "cases": [
            {
                "id": c.id,
                "category": c.category,
                "language": c.language,
                "reference_text": c.reference_text,
                "anchor_numbers": list(c.anchor_numbers),
                "anchor_terms": list(c.anchor_terms),
            }
            for c in all_cases
        ],
        "skipped_engines": skipped,
        "total_runs": len(results),
        "rows": results,
    }
    raw_path = args.out_dir / "acoustic_degradation_results.json"
    raw_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Build Markdown summary
    engines = sorted({r["engine"] for r in results})
    md_lines = [
        "# UtterBench Wave 2: Acoustic Degradation, Telephony Codec & Packet-Loss Results",
        "",
        f"- **Generated UTC**: `{payload['generated_utc']}`",
        "- **Conditions**: `Clean (-20 dBFS), 8kHz G.711 μ-law, Room Reverb (RT60 0.65s), Babble +10 dB, Babble +3 dB, Packet Loss 10%`",
        f"- **Total Runs**: `{len(results)}` across `{len(engines)}` engines and `{len(all_cases)}` scenarios",
        f"- **Skipped / Errors**: `{json.dumps(skipped, ensure_ascii=False)}`",
        "",
        "## 1. Aggregate Acoustic Resilience by Degradation Channel (Mean MER % across Evaluated Cases)",
        "",
        "| Engine | Mode | Clean | 8k μ-law | Reverb | Babble +10dB | Babble +3dB | Loss 10% | Mean ΔMER (Degraded − Clean) | Robust/Mild @ +3dB |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for eng in engines:
        er = [r for r in results if r["engine"] == eng]
        mode = er[0]["mode"]
        c_means: dict[AcousticCondition, float | None] = {}
        for cond in conditions:
            sub = [r["mer_pct"] for r in er if r["condition"] == cond]
            c_means[cond] = round(sum(sub) / len(sub), 1) if sub else None
        clean_m = c_means["clean"]
        deg_vals = [c_means[c] for c in conditions if c != "clean" and c_means[c] is not None]
        mean_delta = (
            f"{round((sum(deg_vals) / len(deg_vals)) - clean_m, 1):+.1f} pp"
            if clean_m is not None and deg_vals
            else "—"
        )
        at3 = [r for r in er if r["condition"] == "babble_3db"]
        ok3 = sum(1 for r in at3 if r["outcome"] in {"ROBUST_CLEAN", "MILD_DRIFT"})
        fmt = lambda v: f"{v:.1f}%" if v is not None else "—"
        md_lines.append(
            f"| `{eng}` | `{mode}` | {fmt(c_means['clean'])} | {fmt(c_means['telephony_8k_ulaw'])} | "
            f"{fmt(c_means['room_reverb'])} | {fmt(c_means['babble_10db'])} | "
            f"{fmt(c_means['babble_3db'])} | {fmt(c_means['packet_loss_10pct'])} | {mean_delta} | {ok3}/{len(at3)} |"
        )

    md_path = args.out_dir / "summary.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\nWrote raw results: {raw_path}", flush=True)
    print(f"Wrote markdown:    {md_path}", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path("/tmp/utterbench-acoustic-v1"))
    ap.add_argument("--fleurs-dir", type=Path, default=Path("/tmp/utterbench-bench-data/fleurs"))
    ap.add_argument("--models-dir", type=Path, default=Path("/tmp/utterbench-models"))
    ap.add_argument("--mlx-python", type=Path, default=Path("/tmp/utterbench-mlx-venv/bin/python"))
    ap.add_argument("--out-dir", type=Path, default=REPO_ROOT / "results/acoustic_degradation_v1")
    ap.add_argument("--only", default="", help="Optional comma-separated engine IDs to run.")
    ap.add_argument("--merge", action="store_true", help="Merge into existing acoustic_degradation_results.json.")
    args = ap.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
