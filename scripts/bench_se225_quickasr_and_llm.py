#!/usr/bin/env python3
"""UtterBench SE-225 Real Benchmark Suite (Apple Silicon M2 Pro):

1. quickasr (MIT) Cohere Transcribe 2 Nano & 2B (Offline + 1s/2s Pseudo-Streaming)
   + Qwen3-ASR 0.6B (`--speech-gate 0.5` vs `0`) on the exact pinned UtterBench suites:
   - Track 2: 25 real human FLEURS clips (CC-BY-4.0: en_us, cmn_hans_cn, ja_jp)
   - Track 3: 10 multi-accent Deck-30 clips (100 targets + 200 distractors)
   - Track 4: Real pseudo-streaming commit/tail caption flicker & normalized edit churn
   - Track 5: M2 Pro RTFx, latency P50/P95/P99, peak memory footprint
   - GSREval: 3 CC0 non-speech probes + 0.5s digital-silence probe + noisy-meeting & loud-babble ablation
2. Deck-30 Phonetic (<19ms) vs. Post-ASR LLM Post-Edit vs. Hybrid Pareto Benchmark:
   - Measures Term Recall, False Positives, Precision, Added P50/P95 Latency,
     Layer-1 Hard-Defect Rate (entities/numbers/negation), and $/1k utterances.

Never prints secrets or API keys.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import struct
import subprocess
import sys
import time
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from utterbench.adapters.post_corrector import PhoneticHotwordCorrector
from utterbench.metrics.accuracy import (
    chrf_plus_plus,
    evaluate_gsr_non_speech,
    evaluate_layer1_hard_defects,
    mixed_error_rate,
)
from utterbench.metrics.flicker import compute_flicker_metrics
from utterbench.metrics.hotwords import compute_hotword_metrics
from utterbench.metrics.latency import summarize_latencies
from utterbench.report.scorecard import build_scorecard, write_scorecard_bundle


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


def wav_duration_sec(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass
class ClipResult:
    text: str
    elapsed_ms: float
    peak_mem_mb: float
    flicker_rate_pct: float = 0.0
    edit_churn: float = 0.0
    partials_count: int = 0


def _quickasr_lang(lang: str) -> str | None:
    return {
        "en": "English",
        "zh": "Chinese",
        "ja": "Japanese",
        "zh-en": None,
        "zxx": None,
    }.get(lang)


def run_quickasr_offline(
    quickasr_bin: Path,
    model_name: str,
    wav_path: Path,
    language: str,
    device: str = "gpu",
    extra_args: list[str] | None = None,
) -> ClipResult:
    cmd = [
        "/usr/bin/time",
        "-l",
        str(quickasr_bin),
        "-m",
        model_name,
        "--device",
        device,
        "--silent",
    ]
    qlang = _quickasr_lang(language)
    if qlang:
        cmd.extend(["--language", qlang])
    if extra_args:
        cmd.extend(extra_args)
    cmd.append(str(wav_path))

    t0 = time.perf_counter_ns()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
    if proc.returncode != 0:
        raise RuntimeError(f"quickasr offline failed ({proc.returncode}): {proc.stderr[-600:]}")
    peak_mb = 0.0
    m = re.search(r"(\d+)\s+peak memory footprint", proc.stderr)
    if m:
        peak_mb = round(int(m.group(1)) / (1024.0 * 1024.0), 2)
    else:
        m2 = re.search(r"(\d+)\s+maximum resident set size", proc.stderr)
        if m2:
            peak_mb = round(int(m2.group(1)) / (1024.0 * 1024.0), 2)
    text = " ".join(ln.strip() for ln in proc.stdout.splitlines() if ln.strip()).strip()
    return ClipResult(text=text, elapsed_ms=round(elapsed_ms, 2), peak_mem_mb=peak_mb)


def run_quickasr_stream(
    quickasr_bin: Path,
    model_name: str,
    wav_path: Path,
    language: str,
    chunk_sec: int = 1,
    device: str = "gpu",
    extra_args: list[str] | None = None,
) -> ClipResult:
    cmd = [
        "/usr/bin/time",
        "-l",
        str(quickasr_bin),
        "-m",
        model_name,
        "--device",
        device,
        "--stream",
        "--stream-json",
        "--stream-chunk-sec",
        str(chunk_sec),
        "--silent",
    ]
    qlang = _quickasr_lang(language)
    if qlang:
        cmd.extend(["--language", qlang])
    if extra_args:
        cmd.extend(extra_args)
    cmd.append(str(wav_path))

    t0 = time.perf_counter_ns()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
    if proc.returncode != 0:
        raise RuntimeError(f"quickasr stream failed ({proc.returncode}): {proc.stderr[-600:]}")
    peak_mb = 0.0
    m = re.search(r"(\d+)\s+peak memory footprint", proc.stderr)
    if m:
        peak_mb = round(int(m.group(1)) / (1024.0 * 1024.0), 2)
    else:
        m2 = re.search(r"(\d+)\s+maximum resident set size", proc.stderr)
        if m2:
            peak_mb = round(int(m2.group(1)) / (1024.0 * 1024.0), 2)

    committed = ""
    partials: list[str] = []
    for raw in proc.stdout.splitlines():
        s = raw.strip()
        if not s.startswith("{"):
            continue
        obj = json.loads(s)
        if "error" in obj:
            raise RuntimeError(f"quickasr stream error: {obj['error']}")
        committed += obj.get("commit", "")
        tail = obj.get("tail", "")
        cur = (committed + tail).strip()
        if cur:
            partials.append(cur)
    final_text = committed.strip() or (partials[-1] if partials else "")
    fl = compute_flicker_metrics(partials, final_text)
    return ClipResult(
        text=final_text,
        elapsed_ms=round(elapsed_ms, 2),
        peak_mem_mb=peak_mb,
        flicker_rate_pct=fl.flicker_rate_pct,
        edit_churn=fl.normalized_edit_churn,
        partials_count=len(partials),
    )


def evaluate_quickasr_model(
    *,
    quickasr_bin: Path,
    model_name: str,
    engine_id: str,
    model_version: str,
    stream_chunk_sec: int | None,
    device: str,
    fleurs_items: list[dict[str, Any]],
    deck30_items: list[dict[str, Any]],
    gsr_wavs: list[Path],
    out_root: Path,
    run_date: str,
    extra_args: list[str] | None = None,
) -> dict[str, Any]:
    """Run one quickasr configuration across FLEURS, Deck-30, and GSREval."""
    manifest_hash = sha256_json(
        {
            "fleurs_ids": [x["id"] for x in fleurs_items],
            "deck30_ids": [x["id"] for x in deck30_items],
            "gsr": [p.name for p in gsr_wavs],
        }
    )

    def _run(wav_path: Path, lang: str) -> ClipResult:
        if stream_chunk_sec is not None:
            return run_quickasr_stream(
                quickasr_bin, model_name, wav_path, lang, chunk_sec=stream_chunk_sec, device=device, extra_args=extra_args
            )
        return run_quickasr_offline(quickasr_bin, model_name, wav_path, lang, device=device, extra_args=extra_args)

    # Warmup 1 pass on first clip
    _ = _run(Path(fleurs_items[0]["audio_path"]), fleurs_items[0]["language"])

    fleurs_mers: list[float] = []
    fleurs_chrfs: list[float] = []
    fleurs_l1_pass = 0
    fleurs_lats: list[float] = []
    fleurs_dur = 0.0
    fleurs_wall = 0.0
    peak_mem = 0.0
    flickers: list[float] = []
    churns: list[float] = []
    per_lang_mer: dict[str, list[float]] = {}

    for item in fleurs_items:
        loc = item["language"]
        tr = _run(Path(item["audio_path"]), loc)
        mer = round(mixed_error_rate(item["reference_text"], tr.text, locale=loc) * 100.0, 2)
        chrf = chrf_plus_plus(item["reference_text"], tr.text, locale=loc)
        l1 = evaluate_layer1_hard_defects(item["reference_text"], tr.text, locale=loc)
        fleurs_mers.append(mer)
        fleurs_chrfs.append(chrf)
        per_lang_mer.setdefault(loc, []).append(mer)
        if l1.passed:
            fleurs_l1_pass += 1
        fleurs_lats.append(tr.elapsed_ms)
        fleurs_dur += wav_duration_sec(Path(item["audio_path"]))
        fleurs_wall += tr.elapsed_ms / 1000.0
        peak_mem = max(peak_mem, tr.peak_mem_mb)
        if stream_chunk_sec is not None:
            flickers.append(tr.flicker_rate_pct)
            churns.append(tr.edit_churn)

    bare_hits = 0
    biased_hits = 0
    target_total = 0
    bare_fp = 0
    biased_fp = 0
    rerank_lats: list[float] = []
    deck_lats: list[float] = []
    deck_bare_records: list[dict[str, Any]] = []
    deck_case_details: list[dict[str, Any]] = []

    for item in deck30_items:
        loc = item["language"]
        tr = _run(Path(item["wav_path"]), loc)
        hw = item["hotwords"]
        targets = item["target_terms"]
        bm = compute_hotword_metrics(tr.text, targets, all_hotwords=hw, locale=loc)
        corr = PhoneticHotwordCorrector(hw)
        res = corr.correct(tr.text)
        pm = compute_hotword_metrics(res.corrected_text, targets, all_hotwords=hw, locale=loc)

        bare_hits += bm.target_hits
        biased_hits += pm.target_hits
        bare_fp += bm.false_positives
        biased_fp += pm.false_positives
        target_total += bm.target_total
        rerank_lats.append(res.elapsed_ms)
        deck_lats.append(tr.elapsed_ms)
        peak_mem = max(peak_mem, tr.peak_mem_mb)
        deck_bare_records.append(
            {
                "id": item["id"],
                "language": loc,
                "reference_text": item["reference_text"],
                "hotwords": hw,
                "target_terms": targets,
                "bare_text": tr.text,
                "phonetic_text": res.corrected_text,
                "phonetic_ms": res.elapsed_ms,
                "asr_ms": tr.elapsed_ms,
            }
        )
        deck_case_details.append(
            {
                "id": item["id"],
                "language": loc,
                "voice": f"{item['voice']} ({item['voice_locale']})",
                "bare_recall_pct": bm.term_recall_pct,
                "biased_recall_pct": pm.term_recall_pct,
                "delta_recall_pct": round(pm.term_recall_pct - bm.term_recall_pct, 2),
                "rerank_ms": res.elapsed_ms,
                "false_positives": pm.false_positives,
            }
        )

    gsr_outs: list[ClipResult] = [_run(p, "en") for p in gsr_wavs]
    gsr_report = evaluate_gsr_non_speech([r.text for r in gsr_outs])
    gsr_report["probe_outputs"] = {p.name: r.text for p, r in zip(gsr_wavs, gsr_outs, strict=True)}

    bare_recall = round((bare_hits / target_total) * 100.0, 2) if target_total else 0.0
    biased_recall = round((biased_hits / target_total) * 100.0, 2) if target_total else 0.0
    delta_recall = round(biased_recall - bare_recall, 2)
    rerank_sum = summarize_latencies(rerank_lats)
    fleurs_lat_sum = summarize_latencies(fleurs_lats)
    rtfx = round(fleurs_dur / fleurs_wall, 2) if fleurs_wall > 0 else 0.0
    rtf = round(fleurs_wall / fleurs_dur, 4) if fleurs_dur > 0 else 0.0
    lang_breakdown = {k: round(sum(v) / len(v), 2) for k, v in sorted(per_lang_mer.items())}

    flicker_p50 = summarize_latencies(flickers).p50_ms if flickers else 0.0
    churn_p50 = summarize_latencies(churns).p50_ms if churns else 0.0

    sc_bare = build_scorecard(
        run_id=f"{run_date}-{engine_id}-m2pro-bare",
        adapter_id=engine_id,
        model_version=model_version,
        mode="local",
        transport="local-stdio",
        license_tag="Apache-2.0+MIT",
        shipping_status="commercial-eligible",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        tracks={
            "track1_latency": {
                "ttfs_ms": fleurs_lat_sum.to_dict(),
                "deck30_ms": summarize_latencies(deck_lats).to_dict(),
            },
            "track2_accuracy": {
                "corpus": "google/fleurs (CC-BY-4.0 human speech)",
                "clips": len(fleurs_items),
                "languages": sorted(per_lang_mer.keys()),
                "per_language_mer_pct": lang_breakdown,
                "mer_pct": round(sum(fleurs_mers) / len(fleurs_mers), 2),
                "chrf_pp": round(sum(fleurs_chrfs) / len(fleurs_chrfs), 2),
                "layer1_pass_rate_pct": round((fleurs_l1_pass / len(fleurs_items)) * 100.0, 2),
            },
            "track3_hotwords": {
                "audio_source": "macos-say-multi-accent-16khz (Deck-30 v1)",
                "clips": len(deck30_items),
                "target_total": target_total,
                "bare_recall_pct": bare_recall,
                "biased_recall_pct": bare_recall,
                "delta_recall_pct": 0.0,
                "delta_latency_ms": 0.0,
                "false_positives": bare_fp,
                "meets_hypothesis_gate": False,
            },
            "track4_flicker": {
                "flicker_rate_pct": flicker_p50,
                "normalized_edit_churn": churn_p50,
            },
            "track5_hardware": {
                "device": "Apple M2 Pro (16GB, macOS 27.0)",
                "audio_duration_sec": round(fleurs_dur, 2),
                "peak_rss_mb": peak_mem,
                "rtf": rtf,
                "rtfx": rtfx,
            },
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_bare, out_root / f"{run_date}-{engine_id}-m2pro")

    sc_ph = build_scorecard(
        run_id=f"{run_date}-{engine_id}-phonetic-m2pro",
        adapter_id=f"{engine_id}+phonetic-deck30",
        model_version=f"{model_version}+utterbench-phonetic-v0.1",
        mode="local",
        transport="local-stdio",
        license_tag="Apache-2.0+MIT",
        shipping_status="commercial-eligible",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        tracks={
            "track1_latency": {
                "ttfs_ms": summarize_latencies([x + rerank_sum.p50_ms for x in fleurs_lats]).to_dict(),
                "added_rerank_ms": rerank_sum.to_dict(),
            },
            "track2_accuracy": sc_bare["tracks"]["track2_accuracy"],
            "track3_hotwords": {
                "audio_source": "macos-say-multi-accent-16khz (Deck-30 v1)",
                "clips": len(deck30_items),
                "target_total": target_total,
                "bare_hits": bare_hits,
                "biased_hits": biased_hits,
                "bare_recall_pct": bare_recall,
                "biased_recall_pct": biased_recall,
                "delta_recall_pct": delta_recall,
                "delta_latency_ms": rerank_sum.p95_ms,
                "false_positives": biased_fp,
                "meets_hypothesis_gate": (delta_recall >= 30.0) and (rerank_sum.p95_ms <= 80.0),
                "cases": deck_case_details,
            },
            "track4_flicker": sc_bare["tracks"]["track4_flicker"],
            "track5_hardware": sc_bare["tracks"]["track5_hardware"],
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_ph, out_root / f"{run_date}-{engine_id}-phonetic-m2pro")

    print(
        f"[{engine_id}] FLEURS MER={sc_bare['tracks']['track2_accuracy']['mer_pct']}% "
        f"(langs={lang_breakdown}) | Deck-30 Bare={bare_recall}% -> Phonetic={biased_recall}% "
        f"({delta_recall:+.2f}%, P95 +{rerank_sum.p95_ms}ms, FP={biased_fp}) | "
        f"Flicker={flicker_p50}% (churn {churn_p50}) | RTFx={rtfx}x | Mem={peak_mem}MB | "
        f"GSR HTR={gsr_report['htr_pct']}%",
        flush=True,
    )
    return {
        "engine_id": engine_id,
        "bare_scorecard": sc_bare,
        "phonetic_scorecard": sc_ph,
        "deck_bare_records": deck_bare_records,
    }


# ---------------- Noisy Audio & Loud Babble Ablation ----------------


def _read_pcm16_floats(wav_path: Path) -> tuple[list[float], int]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    n = len(raw) // 2
    vals = struct.unpack(f"<{n}h", raw)
    return [v / 32768.0 for v in vals], sr


def _write_pcm16_wav(path: Path, samples: list[float], sr: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clamped = [max(-32767, min(32767, int(round(s * 32767.0)))) for s in samples]
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(clamped)}h", *clamped))


def _rms(samples: list[float]) -> float:
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def _simple_energy_vad_trim(samples: list[float], sr: int = 16000, thresh_db: float = -24.0) -> list[float]:
    """Simulates an aggressive energy/VAD gate on messy audio (30ms windows, 60ms hang)."""
    win = int(sr * 0.03)
    thresh = 10.0 ** (thresh_db / 20.0)
    keep: list[float] = []
    hang = 0
    for i in range(0, len(samples), win):
        blk = samples[i : i + win]
        if _rms(blk) >= thresh:
            keep.extend(blk)
            hang = 2
        elif hang > 0:
            keep.extend(blk)
            hang -= 1
    return keep


def run_noisy_and_speech_gate_ablation(
    quickasr_bin: Path,
    fleurs_items: list[dict[str, Any]],
    scratch_dir: Path,
    device: str = "gpu",
) -> dict[str, Any]:
    """Measure (1) 0.5s digital silence, (2) loud non-speaker babble, (3) +6dB noisy speech VAD-on vs off,
    and (4) Qwen3-ASR 0.6B --speech-gate 0.5 vs 0 across noise & messy speech."""
    probes_dir = scratch_dir / "se225_ablation_wavs"
    probes_dir.mkdir(parents=True, exist_ok=True)

    # 1. 0.5s digital silence
    sil_05 = probes_dir / "silence_0_5s.wav"
    _write_pcm16_wav(sil_05, [0.0] * 8000)

    # 2. Pink-like deterministic noise 5s (-24 dBFS)
    rng = random.Random(20261230)
    b0 = b1 = b2 = 0.0
    pink: list[float] = []
    for _ in range(16000 * 5):
        w = rng.uniform(-1.0, 1.0)
        b0 = 0.99765 * b0 + w * 0.099046
        b1 = 0.96300 * b1 + w * 0.2965164
        b2 = 0.57000 * b2 + w * 1.0526913
        pink.append(b0 + b1 + b2 + w * 0.1848)
    prms = _rms(pink) or 1.0
    target_noise = 10.0 ** (-24.0 / 20.0)
    pink = [s * (target_noise / prms) for s in pink]
    pink_5s = probes_dir / "noisy_street_5s.wav"
    _write_pcm16_wav(pink_5s, pink)

    # 3. Loud multi-speaker unintelligible babble (4 reversed/shifted real FLEURS voices overlapped at -18 dBFS)
    en_clips = [it for it in fleurs_items if it["language"] == "en"][:4]
    babble = [0.0] * (16000 * 5)
    for idx, it in enumerate(en_clips):
        s, _ = _read_pcm16_floats(Path(it["audio_path"]))
        s = list(reversed(s))  # unintelligible speech-spectrum babble
        off = idx * 4000
        for i in range(len(babble)):
            if i < len(s):
                babble[i] += s[(i + off) % len(s)] * 0.35
    brms = _rms(babble) or 1.0
    target_bab = 10.0 ** (-18.0 / 20.0)
    babble = [max(-0.95, min(0.95, s * (target_bab / brms))) for s in babble]
    babble_5s = probes_dir / "loud_babble_5s.wav"
    _write_pcm16_wav(babble_5s, babble)

    # 4. Messy +6 dB SNR speech (3 EN + 2 ZH + 1 JA FLEURS clips mixed with pink noise)
    messy_clips = (
        [it for it in fleurs_items if it["language"] == "en"][:3]
        + [it for it in fleurs_items if it["language"] == "zh"][:2]
        + [it for it in fleurs_items if it["language"] == "ja"][:1]
    )
    messy_entries: list[dict[str, Any]] = []
    for it in messy_clips:
        sp, sr = _read_pcm16_floats(Path(it["audio_path"]))
        s_rms = _rms(sp) or 1e-4
        # +6 dB SNR => noise_rms = s_rms / 2.0
        n_scale = (s_rms / 2.0) / (_rms(pink) or 1.0)
        mixed = [max(-0.99, min(0.99, sp[i] + pink[i % len(pink)] * n_scale)) for i in range(len(sp))]
        p_raw = probes_dir / f"messy6db_{it['id']}_raw.wav"
        _write_pcm16_wav(p_raw, mixed, sr=sr)
        # Also simulate aggressive VAD clipping quiet consonants/onsets on clean speech
        trimmed = _simple_energy_vad_trim(sp, sr=sr, thresh_db=-24.0)
        p_vad = probes_dir / f"aggvad_{it['id']}.wav"
        _write_pcm16_wav(p_vad, trimmed if len(trimmed) > 3200 else sp, sr=sr)
        messy_entries.append({"item": it, "messy_wav": p_raw, "aggvad_wav": p_vad})

    non_speech_probes = [
        ("silence_0_5s", sil_05),
        ("silence_3s", REPO_ROOT / "datasets/gsr_mini/silence_3s.wav"),
        ("pink_noise_3s", REPO_ROOT / "datasets/gsr_mini/pink_noise_3s.wav"),
        ("room_tone_clicks_3s", REPO_ROOT / "datasets/gsr_mini/room_tone_clicks_3s.wav"),
        ("noisy_street_5s", pink_5s),
        ("loud_babble_5s", babble_5s),
    ]

    configs = [
        ("quickasr-cohere-nano-novad", "cohere-nano", None, []),
        ("quickasr-cohere-2b-novad", "cohere", None, []),
        ("quickasr-qwen-0.6b-gate0", "qwen-0.6b", 2, ["--speech-gate", "0", "--no-skip-silence"]),
        ("quickasr-qwen-0.6b-gate0.5", "qwen-0.6b", 2, ["--speech-gate", "0.5", "--no-skip-silence"]),
        ("quickasr-qwen-0.6b-gate0.5-skipsil", "qwen-0.6b", 2, ["--speech-gate", "0.5", "--skip-silence"]),
    ]

    non_speech_matrix: dict[str, dict[str, str]] = {}
    for label, model_name, stream_chunk, extra in configs:
        non_speech_matrix[label] = {}
        for pname, pwav in non_speech_probes:
            if stream_chunk is not None:
                res = run_quickasr_stream(
                    quickasr_bin, model_name, pwav, "en", chunk_sec=stream_chunk, device=device, extra_args=extra
                )
            else:
                res = run_quickasr_offline(quickasr_bin, model_name, pwav, "en", device=device, extra_args=extra)
            non_speech_matrix[label][pname] = res.text

    messy_summary: dict[str, Any] = {}
    for label, model_name, stream_chunk, extra in [
        ("cohere-nano-clean", "cohere-nano", None, []),
        ("cohere-nano-messy6db-novad", "cohere-nano", None, []),
        ("cohere-nano-aggvad-clipped", "cohere-nano", None, []),
        ("qwen-0.6b-messy6db-gate0", "qwen-0.6b", 2, ["--speech-gate", "0", "--no-skip-silence"]),
        ("qwen-0.6b-messy6db-gate0.5", "qwen-0.6b", 2, ["--speech-gate", "0.5", "--no-skip-silence"]),
    ]:
        mers: list[float] = []
        for ent in messy_entries:
            it = ent["item"]
            if label.endswith("clean"):
                w = Path(it["audio_path"])
            elif "aggvad" in label:
                w = ent["aggvad_wav"]
            else:
                w = ent["messy_wav"]
            if stream_chunk is not None:
                res = run_quickasr_stream(
                    quickasr_bin, model_name, w, it["language"], chunk_sec=stream_chunk, device=device, extra_args=extra
                )
            else:
                res = run_quickasr_offline(quickasr_bin, model_name, w, it["language"], device=device, extra_args=extra)
            mers.append(round(mixed_error_rate(it["reference_text"], res.text, locale=it["language"]) * 100.0, 2))
        messy_summary[label] = {
            "clips": len(mers),
            "avg_mer_pct": round(sum(mers) / len(mers), 2),
            "per_clip_mer_pct": mers,
        }

    return {
        "non_speech_matrix": non_speech_matrix,
        "messy_speech_ablation": messy_summary,
    }


# ---------------- Experiment C: Deck-30 Phonetic vs LLM Post-Edit ----------------


def call_llm_post_edit(
    bare_text: str,
    hotwords: list[str],
    language: str,
    provider: str,
    model: str,
) -> tuple[str, float, int, int]:
    """Call OpenRouter or DashScope OpenAI-compatible chat endpoint to post-edit ASR transcript."""
    if provider == "openrouter":
        api_key = os.environ["OPENROUTER_API_KEY"]
        url = "https://openrouter.ai/api/v1/chat/completions"
    elif provider == "dashscope":
        api_key = os.environ["DASHSCOPE_API_KEY"]
        url = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions"
    else:
        raise ValueError(f"Unknown provider: {provider}")

    system_prompt = (
        "You are an exact ASR transcript post-editor. Fix ONLY clear speech-recognition spelling "
        "errors or misheard domain acronyms using the provided glossary. "
        "NEVER invent terms that were not spoken, NEVER change numbers, dates, or negation polarity, "
        "NEVER translate or summarize, and output ONLY the corrected transcript with no explanation."
    )
    user_prompt = f"<glossary>{', '.join(hotwords)}</glossary>\n<transcript>{bare_text}</transcript>"

    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.0,
        "max_tokens": 256,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if "deepseek" in model or "qwen" in model:
        payload["enable_thinking"] = False

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    t0 = time.perf_counter_ns()
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
    out = data["choices"][0]["message"]["content"].strip()
    out = re.sub(r"^<transcript>\s*|\s*</transcript>$", "", out).strip()
    usage = data.get("usage", {})
    in_tok = int(usage.get("prompt_tokens", 0))
    out_tok = int(usage.get("completion_tokens", 0))
    return out, round(elapsed_ms, 2), in_tok, out_tok


def run_deck30_llm_pareto(
    engine_label: str,
    deck_records: list[dict[str, Any]],
    provider: str,
    model: str,
    in_price_per_1m: float,
    out_price_per_1m: float,
) -> dict[str, Any]:
    """Compare Bare vs +Phonetic vs +LLM vs +Phonetic+LLM on exact same ASR outputs."""
    modes = ("bare", "phonetic", "llm", "phonetic_plus_llm")
    stats: dict[str, dict[str, Any]] = {
        m: {
            "hits": 0,
            "total": 0,
            "fp": 0,
            "lats": [],
            "l1_pass": 0,
            "mers": [],
            "in_tok": 0,
            "out_tok": 0,
            "defects": [],
        }
        for m in modes
    }

    for rec in deck_records:
        loc = rec["language"]
        ref = rec["reference_text"]
        hw = rec["hotwords"]
        targets = rec["target_terms"]
        bare_text = rec["bare_text"]
        ph_text = rec["phonetic_text"]
        ph_ms = float(rec["phonetic_ms"])

        llm_text, llm_ms, in1, out1 = call_llm_post_edit(bare_text, hw, loc, provider, model)
        both_text, both_ms, in2, out2 = call_llm_post_edit(ph_text, hw, loc, provider, model)

        evals = {
            "bare": (bare_text, 0.0, 0, 0),
            "phonetic": (ph_text, ph_ms, 0, 0),
            "llm": (llm_text, llm_ms, in1, out1),
            "phonetic_plus_llm": (both_text, round(ph_ms + both_ms, 2), in2, out2),
        }
        for m, (txt, lat, itok, otok) in evals.items():
            hm = compute_hotword_metrics(txt, targets, all_hotwords=hw, locale=loc)
            l1 = evaluate_layer1_hard_defects(ref, txt, locale=loc)
            mer = round(mixed_error_rate(ref, txt, locale=loc) * 100.0, 2)
            st = stats[m]
            st["hits"] += hm.target_hits
            st["total"] += hm.target_total
            st["fp"] += hm.false_positives
            st["lats"].append(lat)
            st["mers"].append(mer)
            st["in_tok"] += itok
            st["out_tok"] += otok
            if l1.passed:
                st["l1_pass"] += 1
            else:
                reasons = []
                if l1.missing_numbers:
                    reasons.append(f"missing_numbers:{list(l1.missing_numbers)}")
                if l1.missing_entities:
                    reasons.append(f"missing_entities:{list(l1.missing_entities)}")
                if l1.negation_polarity_flip:
                    reasons.append("negation_polarity_flip")
                if l1.clause_omission:
                    reasons.append("clause_omission")
                if l1.hallucination_bloat:
                    reasons.append("hallucination_bloat")
                if l1.echo_leak:
                    reasons.append("echo_leak")
                st["defects"].append({"id": rec["id"], "reasons": reasons, "text": txt})

    summary: dict[str, Any] = {"engine": engine_label, "llm_provider": provider, "llm_model": model, "modes": {}}
    for m in modes:
        st = stats[m]
        n = len(deck_records)
        rec_pct = round((st["hits"] / st["total"]) * 100.0, 2) if st["total"] else 0.0
        prec_pct = round((st["hits"] / (st["hits"] + st["fp"])) * 100.0, 2) if (st["hits"] + st["fp"]) else 100.0
        lat_s = summarize_latencies(st["lats"])
        cost_10 = (st["in_tok"] * in_price_per_1m + st["out_tok"] * out_price_per_1m) / 1e6
        cost_1k = round(cost_10 * (1000.0 / max(n, 1)), 4)
        summary["modes"][m] = {
            "term_recall_pct": rec_pct,
            "target_hits": st["hits"],
            "target_total": st["total"],
            "false_positives": st["fp"],
            "precision_pct": prec_pct,
            "avg_mer_pct": round(sum(st["mers"]) / max(n, 1), 2),
            "added_latency_p50_ms": lat_s.p50_ms,
            "added_latency_p95_ms": lat_s.p95_ms,
            "layer1_pass_rate_pct": round((st["l1_pass"] / max(n, 1)) * 100.0, 2),
            "layer1_defects": st["defects"],
            "total_input_tokens": st["in_tok"],
            "total_output_tokens": st["out_tok"],
            "est_cost_usd_per_1k_utterances": cost_1k,
        }
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quickasr-bin", type=Path, default=Path("/tmp/utterbench-quickasr/quickasr-0.8.0-darwin-arm64/quickasr"))
    ap.add_argument("--data-dir", type=Path, default=Path("/tmp/utterbench-bench-data"))
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "results/runs")
    ap.add_argument("--report-json", type=Path, required=True)
    ap.add_argument("--run-date", default="2026-12-30")
    ap.add_argument("--device", default="gpu")
    ap.add_argument("--skip-llm", action="store_true")
    ap.add_argument("--only-ablation-and-llm", action="store_true")
    ap.add_argument("--llm-provider", default="openrouter", choices=["openrouter", "dashscope"])
    ap.add_argument("--llm-model", default="deepseek/deepseek-chat")
    ap.add_argument("--in-price-1m", type=float, default=0.28)
    ap.add_argument("--out-price-1m", type=float, default=0.42)
    args = ap.parse_args()

    _load_dotenv(REPO_ROOT / ".env")
    fleurs_items = json.loads((args.data_dir / "fleurs/fleurs_slice.json").read_text(encoding="utf-8"))
    deck30_items = json.loads((args.data_dir / "deck30/deck30_audio_index.json").read_text(encoding="utf-8"))
    gsr_wavs = sorted((REPO_ROOT / "datasets/gsr_mini").glob("*.wav"))

    results: dict[str, Any] = {
        "issue": "SE-225",
        "run_date": args.run_date,
        "device": args.device,
        "models": {},
    }

    def _collect_deck_records(model_name: str) -> list[dict[str, Any]]:
        recs = []
        for item in deck30_items:
            loc = item["language"]
            tr = run_quickasr_offline(args.quickasr_bin, model_name, Path(item["wav_path"]), loc, device=args.device)
            res = PhoneticHotwordCorrector(item["hotwords"]).correct(tr.text)
            recs.append(
                {
                    "id": item["id"],
                    "language": loc,
                    "reference_text": item["reference_text"],
                    "hotwords": item["hotwords"],
                    "target_terms": item["target_terms"],
                    "bare_text": tr.text,
                    "phonetic_text": res.corrected_text,
                    "phonetic_ms": res.elapsed_ms,
                    "asr_ms": tr.elapsed_ms,
                }
            )
        return recs

    if not args.only_ablation_and_llm:
        # 1. Cohere Transcribe 2 Nano (Offline + 1s Pseudo-Streaming)
        res_nano_off = evaluate_quickasr_model(
            quickasr_bin=args.quickasr_bin,
            model_name="cohere-nano",
            engine_id="local-quickasr-cohere-nano",
            model_version="Cohere-Transcribe-2-Nano-Q8_0-quickasr-metal",
            stream_chunk_sec=None,
            device=args.device,
            fleurs_items=fleurs_items,
            deck30_items=deck30_items,
            gsr_wavs=gsr_wavs,
            out_root=args.out_root,
            run_date=args.run_date,
        )
        results["models"]["cohere_nano_offline"] = res_nano_off["bare_scorecard"]
        nano_deck_records = res_nano_off["deck_bare_records"]

        res_nano_s1 = evaluate_quickasr_model(
            quickasr_bin=args.quickasr_bin,
            model_name="cohere-nano",
            engine_id="local-quickasr-cohere-nano-stream1s",
            model_version="Cohere-Transcribe-2-Nano-Q8_0-quickasr-stream1s-metal",
            stream_chunk_sec=1,
            device=args.device,
            fleurs_items=fleurs_items,
            deck30_items=deck30_items,
            gsr_wavs=gsr_wavs,
            out_root=args.out_root,
            run_date=args.run_date,
        )
        results["models"]["cohere_nano_stream1s"] = res_nano_s1["bare_scorecard"]

        # 2. Cohere Transcribe 2 (2B) (Offline + 2s Pseudo-Streaming)
        res_2b_off = evaluate_quickasr_model(
            quickasr_bin=args.quickasr_bin,
            model_name="cohere",
            engine_id="local-quickasr-cohere-2b",
            model_version="Cohere-Transcribe-2-2B-Q8_0-quickasr-metal",
            stream_chunk_sec=None,
            device=args.device,
            fleurs_items=fleurs_items,
            deck30_items=deck30_items,
            gsr_wavs=gsr_wavs,
            out_root=args.out_root,
            run_date=args.run_date,
        )
        results["models"]["cohere_2b_offline"] = res_2b_off["bare_scorecard"]
        c2b_deck_records = res_2b_off["deck_bare_records"]

        res_2b_s2 = evaluate_quickasr_model(
            quickasr_bin=args.quickasr_bin,
            model_name="cohere",
            engine_id="local-quickasr-cohere-2b-stream2s",
            model_version="Cohere-Transcribe-2-2B-Q8_0-quickasr-stream2s-metal",
            stream_chunk_sec=2,
            device=args.device,
            fleurs_items=fleurs_items,
            deck30_items=deck30_items,
            gsr_wavs=gsr_wavs,
            out_root=args.out_root,
            run_date=args.run_date,
        )
        results["models"]["cohere_2b_stream2s"] = res_2b_s2["bare_scorecard"]
    else:
        nano_deck_records = _collect_deck_records("cohere-nano")
        c2b_deck_records = _collect_deck_records("cohere")

    # 3. Noisy-meeting & loud-babble & Qwen3 --speech-gate ablation
    results["ablation"] = run_noisy_and_speech_gate_ablation(
        args.quickasr_bin, fleurs_items, args.report_json.parent, device=args.device
    )

    # 4. Experiment C: Deck-30 Phonetic vs Post-ASR LLM Post-Edit Pareto
    if not args.skip_llm:
        pareto_list = []
        pareto_list.append(
            run_deck30_llm_pareto(
                "Cohere-Transcribe-2-Nano (quickasr)",
                nano_deck_records,
                args.llm_provider,
                args.llm_model,
                args.in_price_1m,
                args.out_price_1m,
            )
        )
        pareto_list.append(
            run_deck30_llm_pareto(
                "Cohere-Transcribe-2-2B (quickasr)",
                c2b_deck_records,
                args.llm_provider,
                args.llm_model,
                args.in_price_1m,
                args.out_price_1m,
            )
        )
        # Also include Whisper Large v3 Turbo real bare outputs (lower bare recall = 37% -> sharpest stress test!)
        whisper_model = Path("/tmp/utterbench-models/ggml-large-v3-turbo-q5_0.bin")
        if whisper_model.exists():
            wh_records: list[dict[str, Any]] = []
            for item in deck30_items:
                loc = item["language"]
                lang_code = "zh" if loc.startswith("zh") else ("ja" if loc == "ja" else "en")
                t0 = time.perf_counter_ns()
                p = subprocess.run(
                    ["whisper-cli", "-m", str(whisper_model), "-f", item["wav_path"], "-l", lang_code, "-nt", "-np"],
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=True,
                )
                asr_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                bare = " ".join(ln.strip() for ln in p.stdout.splitlines() if ln.strip())
                res = PhoneticHotwordCorrector(item["hotwords"]).correct(bare)
                wh_records.append(
                    {
                        "id": item["id"],
                        "language": loc,
                        "reference_text": item["reference_text"],
                        "hotwords": item["hotwords"],
                        "target_terms": item["target_terms"],
                        "bare_text": bare,
                        "phonetic_text": res.corrected_text,
                        "phonetic_ms": res.elapsed_ms,
                        "asr_ms": asr_ms,
                    }
                )
            pareto_list.append(
                run_deck30_llm_pareto(
                    "Whisper-Large-v3-Turbo (whisper.cpp)",
                    wh_records,
                    args.llm_provider,
                    args.llm_model,
                    args.in_price_1m,
                    args.out_price_1m,
                )
            )
        results["deck30_llm_pareto"] = pareto_list

    args.report_json.parent.mkdir(parents=True, exist_ok=True)
    args.report_json.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote SE-225 full results to {args.report_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
