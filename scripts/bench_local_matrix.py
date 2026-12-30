#!/usr/bin/env python3
"""Unified Apple Silicon multi-engine benchmark harness for UtterBench v0.1.

Evaluates on-device engines on the exact same pinned audio suites:
  - Track 2 (Real Human Speech): Google FLEURS (CC-BY-4.0) en_us + cmn_hans_cn + ja_jp
  - Track 3 (Deck-30 Multi-Accent Hotwords): 10 technical/bilingual clips (100 targets, 200 distractors)
  - GSREval (Non-Speech Hallucination): bundled CC0 silence, pink noise, room tone + clicks
  - Track 5 (Apple Silicon Hardware): RTFx, per-utterance latency P50/P95/P99, peak memory

Never bundles third-party audio in git; reads prepared clips from `--data-dir`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import resource
import subprocess
import sys
import time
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
from utterbench.metrics.hotwords import compare_hotword_ab, compute_hotword_metrics
from utterbench.metrics.latency import summarize_latencies
from utterbench.report.scorecard import build_scorecard, write_scorecard_bundle


def wav_duration_sec(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass
class ClipTranscript:
    text: str
    elapsed_ms: float
    peak_mem_mb: float | None = None
    flicker_rate_pct: float | None = None
    edit_churn: float | None = None


def _run_subprocess_with_rusage(cmd: list[str], timeout: int = 120) -> tuple[str, str, float, float]:
    """Run external binary and capture wall ms + peak child maxrss (MiB on macOS)."""
    t0 = time.perf_counter_ns()
    # Use `/usr/bin/time -l` on macOS to capture exact per-process peak memory footprint.
    wrapped = ["/usr/bin/time", "-l", *cmd]
    proc = subprocess.run(wrapped, capture_output=True, text=True, timeout=timeout)
    elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
    peak_mb = 0.0
    m = re.search(r"(\d+)\s+peak memory footprint", proc.stderr)
    if m:
        peak_mb = round(int(m.group(1)) / (1024.0 * 1024.0), 2)
    else:
        m2 = re.search(r"(\d+)\s+maximum resident set size", proc.stderr)
        if m2:
            peak_mb = round(int(m2.group(1)) / (1024.0 * 1024.0), 2)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr[-600:]}")
    return proc.stdout, proc.stderr, round(elapsed_ms, 2), peak_mb


# ---------------- Engine Drivers ----------------


def run_apple_speech(
    wav_path: Path,
    language: str,
    probe_bin: Path,
    hotwords: list[str] | None = None,
) -> ClipTranscript:
    loc_map = {"en": "en-US", "zh": "zh-CN", "zh-en": "zh-CN", "ja": "ja-JP"}
    locale = loc_map.get(language, "en-US")
    cmd = [str(probe_bin), "--wav", str(wav_path), "--locale", locale]
    if hotwords:
        cmd.extend(["--hotwords", "|".join(hotwords)])
    stdout, _stderr, wall_ms, _ = _run_subprocess_with_rusage(cmd)
    partials: list[str] = []
    finals: list[str] = []
    peak_fp: float | None = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        ev = json.loads(line)
        fp = ev.get("phys_footprint_mb")
        if fp is not None:
            peak_fp = max(peak_fp or 0.0, float(fp))
        if ev.get("kind") == "partial" and ev.get("text"):
            partials.append(ev["text"])
        elif ev.get("kind") == "final" and ev.get("text"):
            finals.append(ev["text"])
    text = " ".join(finals).strip() or (partials[-1] if partials else "")
    from utterbench.metrics.flicker import compute_flicker_metrics

    fl = compute_flicker_metrics(partials, text)
    return ClipTranscript(
        text=text,
        elapsed_ms=wall_ms,
        peak_mem_mb=peak_fp,
        flicker_rate_pct=fl.flicker_rate_pct,
        edit_churn=fl.normalized_edit_churn,
    )


def run_parakeet_cli(wav_path: Path, model_path: Path) -> ClipTranscript:
    cmd = [
        "parakeet-cli",
        "-m",
        str(model_path),
        "-f",
        str(wav_path),
        "-np",
    ]
    stdout, _stderr, wall_ms, peak_mb = _run_subprocess_with_rusage(cmd)
    lines = [ln.strip() for ln in stdout.splitlines() if ln.strip() and not ln.startswith("load_backend")]
    text = " ".join(lines).strip()
    return ClipTranscript(text=text, elapsed_ms=wall_ms, peak_mem_mb=peak_mb)


def run_whisper_cli(
    wav_path: Path,
    model_path: Path,
    language: str,
    prompt_terms: list[str] | None = None,
) -> ClipTranscript:
    lang_code = "zh" if language.startswith("zh") else ("ja" if language == "ja" else "en")
    cmd = [
        "whisper-cli",
        "-m",
        str(model_path),
        "-f",
        str(wav_path),
        "-l",
        lang_code,
        "-nt",
        "-np",
    ]
    if prompt_terms:
        cmd.extend(["--prompt", ", ".join(prompt_terms)])
    stdout, _stderr, wall_ms, peak_mb = _run_subprocess_with_rusage(cmd)
    # Strip blank audio markers whisper.cpp occasionally emits as literal tokens
    text = " ".join(ln.strip() for ln in stdout.splitlines() if ln.strip())
    if text in {"[BLANK_AUDIO]", "(silence)", "[Silence]"}:
        text = ""
    return ClipTranscript(text=text, elapsed_ms=wall_ms, peak_mem_mb=peak_mb)


class MlxQwen3Session:
    """Keeps a Qwen3-ASR MLX model warm in-process via isolated venv worker."""

    def __init__(self, python_bin: Path, model_id: str) -> None:
        self.python_bin = python_bin
        self.model_id = model_id

    def transcribe_batch(self, items: list[dict[str, Any]]) -> list[ClipTranscript]:
        worker_code = r"""
import json, resource, sys, time
from mlx_audio.stt import load

model_id = sys.argv[1]
jobs = json.loads(sys.stdin.read())
model = load(model_id)
lang_map = {"en": "English", "zh": "Chinese", "zh-en": None, "ja": "Japanese", "zxx": None}

# Warmup one tiny pass on first clip so cold compile isn't conflated with steady state
if jobs:
    try:
        _ = model.generate(jobs[0]["wav_path"])
    except Exception:
        pass

results = []
for job in jobs:
    lang = lang_map.get(job.get("language", "en"))
    t0 = time.perf_counter_ns()
    try:
        if lang:
            res = model.generate(job["wav_path"], language=lang)
        else:
            res = model.generate(job["wav_path"])
        text = getattr(res, "text", str(res)).strip()
    except TypeError:
        res = model.generate(job["wav_path"])
        text = getattr(res, "text", str(res)).strip()
    elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
    peak_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0), 2)
    results.append({"text": text, "elapsed_ms": round(elapsed_ms, 2), "peak_mem_mb": peak_mb})

print("__UTTERBENCH_JSON__" + json.dumps(results, ensure_ascii=False))
"""
        proc = subprocess.run(
            [str(self.python_bin), "-c", worker_code, self.model_id],
            input=json.dumps(items),
            capture_output=True,
            text=True,
            timeout=600,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"MLX worker failed for {self.model_id}:\n{proc.stderr[-800:]}")
        marker = "__UTTERBENCH_JSON__"
        idx = proc.stdout.rfind(marker)
        if idx < 0:
            raise RuntimeError(f"Missing JSON marker from MLX worker:\n{proc.stdout[-500:]}")
        parsed = json.loads(proc.stdout[idx + len(marker) :])
        return [
            ClipTranscript(
                text=r["text"],
                elapsed_ms=float(r["elapsed_ms"]),
                peak_mem_mb=float(r["peak_mem_mb"]),
            )
            for r in parsed
        ]


# ---------------- Evaluation & Scorecard Builder ----------------


def evaluate_engine(
    *,
    engine_id: str,
    model_version: str,
    license_tag: str,
    languages_supported: set[str],
    fleurs_items: list[dict[str, Any]],
    deck30_items: list[dict[str, Any]],
    gsr_wavs: list[Path],
    transcribe_fn: Any,
    native_hotword_fn: Any | None,
    out_root: Path,
    run_date: str,
) -> list[dict[str, Any]]:
    """Evaluate one engine across Track 2 (FLEURS), Track 3 (Deck-30), GSREval, and Hardware."""
    fleurs_sel = [it for it in fleurs_items if it["language"] in languages_supported]
    deck_sel = [it for it in deck30_items if it["language"] in languages_supported]

    manifest_hash = sha256_json(
        {
            "fleurs_ids": [x["id"] for x in fleurs_sel],
            "deck30_ids": [x["id"] for x in deck_sel],
            "gsr": [p.name for p in gsr_wavs],
        }
    )

    # 1. Track 2: Real Human Speech (Google FLEURS, CC-BY-4.0)
    fleurs_jobs = [{"wav_path": x["audio_path"], "language": x["language"]} for x in fleurs_sel]
    fleurs_out: list[ClipTranscript] = transcribe_fn(fleurs_jobs)

    fleurs_mers: list[float] = []
    fleurs_chrfs: list[float] = []
    fleurs_l1_pass = 0
    fleurs_latencies: list[float] = []
    fleurs_dur_total = 0.0
    fleurs_wall_total = 0.0
    peak_mem_mb = 0.0
    flickers: list[float] = []
    churns: list[float] = []
    per_lang_mer: dict[str, list[float]] = {}

    for item, tr in zip(fleurs_sel, fleurs_out, strict=True):
        loc = item["language"]
        mer = round(mixed_error_rate(item["reference_text"], tr.text, locale=loc) * 100.0, 2)
        chrf = chrf_plus_plus(item["reference_text"], tr.text, locale=loc)
        l1 = evaluate_layer1_hard_defects(item["reference_text"], tr.text, locale=loc)
        fleurs_mers.append(mer)
        fleurs_chrfs.append(chrf)
        per_lang_mer.setdefault(loc, []).append(mer)
        if l1.passed:
            fleurs_l1_pass += 1
        fleurs_latencies.append(tr.elapsed_ms)
        dur = wav_duration_sec(Path(item["audio_path"]))
        fleurs_dur_total += dur
        fleurs_wall_total += tr.elapsed_ms / 1000.0
        if tr.peak_mem_mb:
            peak_mem_mb = max(peak_mem_mb, tr.peak_mem_mb)
        if tr.flicker_rate_pct is not None:
            flickers.append(tr.flicker_rate_pct)
        if tr.edit_churn is not None:
            churns.append(tr.edit_churn)

    # 2. Track 3: Deck-30 Multi-Accent Hotword Evaluation (Bare vs Phonetic vs optional Native)
    deck_jobs = [{"wav_path": x["wav_path"], "language": x["language"]} for x in deck_sel]
    deck_bare_out: list[ClipTranscript] = transcribe_fn(deck_jobs)

    bare_hits = 0
    biased_hits = 0
    target_total = 0
    bare_fp = 0
    biased_fp = 0
    rerank_latencies: list[float] = []
    deck_latencies: list[float] = []
    deck_case_details: list[dict[str, Any]] = []

    for item, tr in zip(deck_sel, deck_bare_out, strict=True):
        loc = item["language"]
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
        rerank_latencies.append(res.elapsed_ms)
        deck_latencies.append(tr.elapsed_ms)
        if tr.peak_mem_mb:
            peak_mem_mb = max(peak_mem_mb, tr.peak_mem_mb)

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

    # 3. GSREval Non-Speech Hallucination check on bundled CC0 probes
    gsr_jobs = [{"wav_path": str(p), "language": "en"} for p in gsr_wavs]
    gsr_out: list[ClipTranscript] = transcribe_fn(gsr_jobs)
    gsr_report = evaluate_gsr_non_speech([r.text for r in gsr_out])
    gsr_report["probe_outputs"] = {p.name: r.text for p, r in zip(gsr_wavs, gsr_out, strict=True)}

    bare_recall = round((bare_hits / target_total) * 100.0, 2) if target_total else 0.0
    biased_recall = round((biased_hits / target_total) * 100.0, 2) if target_total else 0.0
    delta_recall = round(biased_recall - bare_recall, 2)
    rerank_sum = summarize_latencies(rerank_latencies)
    fleurs_lat_sum = summarize_latencies(fleurs_latencies)
    rtfx = round(fleurs_dur_total / fleurs_wall_total, 2) if fleurs_wall_total > 0 else 0.0
    rtf = round(fleurs_wall_total / fleurs_dur_total, 4) if fleurs_dur_total > 0 else 0.0

    lang_breakdown = {k: round(sum(v) / len(v), 2) for k, v in sorted(per_lang_mer.items())}

    emitted: list[dict[str, Any]] = []

    # Scorecard A: Bare Engine
    sc_bare = build_scorecard(
        run_id=f"{run_date}-{engine_id}-m2pro-bare",
        adapter_id=engine_id,
        model_version=model_version,
        mode="local",
        transport="local-stdio",
        license_tag=license_tag,
        shipping_status="commercial-eligible",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        tracks={
            "track1_latency": {
                "ttfs_ms": fleurs_lat_sum.to_dict(),
                "deck30_ms": summarize_latencies(deck_latencies).to_dict(),
            },
            "track2_accuracy": {
                "corpus": "google/fleurs (CC-BY-4.0 human speech)",
                "clips": len(fleurs_sel),
                "languages": sorted(per_lang_mer.keys()),
                "per_language_mer_pct": lang_breakdown,
                "mer_pct": round(sum(fleurs_mers) / len(fleurs_mers), 2) if fleurs_mers else 0.0,
                "chrf_pp": round(sum(fleurs_chrfs) / len(fleurs_chrfs), 2) if fleurs_chrfs else 0.0,
                "layer1_pass_rate_pct": round((fleurs_l1_pass / len(fleurs_sel)) * 100.0, 2) if fleurs_sel else 0.0,
            },
            "track3_hotwords": {
                "audio_source": "macos-say-multi-accent-16khz (Deck-30 v1)",
                "clips": len(deck_sel),
                "target_total": target_total,
                "bare_recall_pct": bare_recall,
                "biased_recall_pct": bare_recall,
                "delta_recall_pct": 0.0,
                "delta_latency_ms": 0.0,
                "false_positives": bare_fp,
                "meets_hypothesis_gate": False,
            },
            "track4_flicker": {
                "flicker_rate_pct": summarize_latencies(flickers).p50_ms if flickers else 0.0,
                "normalized_edit_churn": summarize_latencies(churns).p50_ms if churns else 0.0,
            },
            "track5_hardware": {
                "device": "Apple M2 Pro (16GB, macOS 27.0)",
                "audio_duration_sec": round(fleurs_dur_total, 2),
                "peak_rss_mb": peak_mem_mb,
                "rtf": rtf,
                "rtfx": rtfx,
            },
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_bare, out_root / f"{run_date}-{engine_id}-m2pro")
    emitted.append(sc_bare)

    # Scorecard B: Engine + UtterBench PhoneticHotwordCorrector
    ph_gate = (delta_recall >= 30.0) and (rerank_sum.p95_ms <= 80.0)
    sc_ph = build_scorecard(
        run_id=f"{run_date}-{engine_id}-phonetic-m2pro",
        adapter_id=f"{engine_id}+phonetic-deck30",
        model_version=f"{model_version}+utterbench-phonetic-v0.1",
        mode="local",
        transport="local-stdio",
        license_tag=f"{license_tag}+Apache-2.0",
        shipping_status="commercial-eligible",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        tracks={
            "track1_latency": {
                "ttfs_ms": summarize_latencies([x + rerank_sum.p50_ms for x in fleurs_latencies]).to_dict(),
                "added_rerank_ms": rerank_sum.to_dict(),
            },
            "track2_accuracy": sc_bare["tracks"]["track2_accuracy"],
            "track3_hotwords": {
                "audio_source": "macos-say-multi-accent-16khz (Deck-30 v1)",
                "clips": len(deck_sel),
                "target_total": target_total,
                "bare_hits": bare_hits,
                "biased_hits": biased_hits,
                "bare_recall_pct": bare_recall,
                "biased_recall_pct": biased_recall,
                "delta_recall_pct": delta_recall,
                "delta_latency_ms": rerank_sum.p95_ms,
                "false_positives": biased_fp,
                "meets_hypothesis_gate": ph_gate,
                "cases": deck_case_details,
            },
            "track4_flicker": sc_bare["tracks"]["track4_flicker"],
            "track5_hardware": sc_bare["tracks"]["track5_hardware"],
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_ph, out_root / f"{run_date}-{engine_id}-phonetic-m2pro")
    emitted.append(sc_ph)

    # Optional Scorecard C: Native vendor/OS hotword prompting (Apple contextualStrings / Whisper --prompt)
    if native_hotword_fn is not None:
        native_out: list[ClipTranscript] = native_hotword_fn(deck_sel)
        nat_hits = 0
        nat_fp = 0
        nat_lats: list[float] = []
        for item, tr in zip(deck_sel, native_out, strict=True):
            nm = compute_hotword_metrics(
                tr.text, item["target_terms"], all_hotwords=item["hotwords"], locale=item["language"]
            )
            nat_hits += nm.target_hits
            nat_fp += nm.false_positives
            nat_lats.append(tr.elapsed_ms)
        nat_recall = round((nat_hits / target_total) * 100.0, 2) if target_total else 0.0
        nat_delta = round(nat_recall - bare_recall, 2)
        nat_lat_delta = round(
            max(summarize_latencies(nat_lats).p95_ms - summarize_latencies(deck_latencies).p95_ms, 0.0),
            2,
        )
        sc_nat = build_scorecard(
            run_id=f"{run_date}-{engine_id}-native-hw-m2pro",
            adapter_id=f"{engine_id}+native-hotwords",
            model_version=f"{model_version}+native-prompt-bias",
            mode="local",
            transport="local-stdio",
            license_tag=license_tag,
            shipping_status="commercial-eligible",
            provenance="self-measured",
            pass_k=1,
            manifest_sha256=manifest_hash,
            tracks={
                "track1_latency": {
                    "ttfs_ms": fleurs_lat_sum.to_dict(),
                    "deck30_ms": summarize_latencies(nat_lats).to_dict(),
                },
                "track2_accuracy": sc_bare["tracks"]["track2_accuracy"],
                "track3_hotwords": {
                    "audio_source": "macos-say-multi-accent-16khz (Deck-30 v1)",
                    "clips": len(deck_sel),
                    "target_total": target_total,
                    "bare_recall_pct": bare_recall,
                    "biased_recall_pct": nat_recall,
                    "delta_recall_pct": nat_delta,
                    "delta_latency_ms": nat_lat_delta,
                    "false_positives": nat_fp,
                    "meets_hypothesis_gate": (nat_delta >= 30.0) and (nat_lat_delta <= 80.0),
                },
                "track4_flicker": sc_bare["tracks"]["track4_flicker"],
                "track5_hardware": sc_bare["tracks"]["track5_hardware"],
                "gsr_non_speech": gsr_report,
            },
            repo_root=REPO_ROOT,
        )
        write_scorecard_bundle(sc_nat, out_root / f"{run_date}-{engine_id}-native-hw-m2pro")
        emitted.append(sc_nat)

    print(
        f"[{engine_id}] FLEURS MER={sc_bare['tracks']['track2_accuracy']['mer_pct']}% "
        f"(langs={lang_breakdown}) | Deck-30 Bare={bare_recall}% -> Phonetic={biased_recall}% "
        f"({delta_recall:+.2f}%, P95 +{rerank_sum.p95_ms}ms, FP={biased_fp}) | "
        f"RTFx={rtfx}x | Mem={peak_mem_mb}MB | GSR HTR={gsr_report['htr_pct']}%"
    )
    return emitted


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path("/tmp/utterbench-bench-data"))
    ap.add_argument("--models-dir", type=Path, default=Path("/tmp/utterbench-models"))
    ap.add_argument("--mlx-python", type=Path, default=Path("/tmp/utterbench-mlx-venv/bin/python"))
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "results/runs")
    ap.add_argument("--run-date", default="2026-12-30")
    ap.add_argument(
        "--engines",
        default="apple,parakeet,whisper-turbo,qwen3-0.6b,qwen3-1.7b",
        help="Comma-separated engines to run.",
    )
    args = ap.parse_args()

    fleurs_items = json.loads((args.data_dir / "fleurs/fleurs_slice.json").read_text(encoding="utf-8"))
    deck30_items = json.loads((args.data_dir / "deck30/deck30_audio_index.json").read_text(encoding="utf-8"))
    gsr_wavs = sorted((REPO_ROOT / "datasets/gsr_mini").glob("*.wav"))
    wanted = {e.strip() for e in args.engines.split(",") if e.strip()}

    probe_bin = REPO_ROOT / "probes/apple-speech-probe/.build/release/apple-speech-probe"

    if "apple" in wanted and probe_bin.exists():
        evaluate_engine(
            engine_id="apple-speechanalyzer",
            model_version="macOS-27-SpeechTranscriber",
            license_tag="Apple-OS-Framework",
            languages_supported={"en", "zh", "zh-en", "ja"},
            fleurs_items=fleurs_items,
            deck30_items=deck30_items,
            gsr_wavs=gsr_wavs,
            transcribe_fn=lambda jobs: [
                run_apple_speech(Path(j["wav_path"]), j["language"], probe_bin) for j in jobs
            ],
            native_hotword_fn=lambda items: [
                run_apple_speech(Path(it["wav_path"]), it["language"], probe_bin, hotwords=it["hotwords"])
                for it in items
            ],
            out_root=args.out_root,
            run_date=args.run_date,
        )

    parakeet_model = args.models_dir / "ggml-parakeet-tdt-0.6b-v3-q8_0.bin"
    if "parakeet" in wanted and parakeet_model.exists():
        evaluate_engine(
            engine_id="local-parakeet-tdt",
            model_version="nvidia-parakeet-tdt-0.6b-v3-q8_0-metal",
            license_tag="CC-BY-4.0",
            languages_supported={"en"},  # Parakeet TDT v3 targets English + 24 EU languages (not CJK)
            fleurs_items=fleurs_items,
            deck30_items=deck30_items,
            gsr_wavs=gsr_wavs,
            transcribe_fn=lambda jobs: [run_parakeet_cli(Path(j["wav_path"]), parakeet_model) for j in jobs],
            native_hotword_fn=None,
            out_root=args.out_root,
            run_date=args.run_date,
        )

    whisper_model = args.models_dir / "ggml-large-v3-turbo-q5_0.bin"
    if "whisper-turbo" in wanted and whisper_model.exists():
        evaluate_engine(
            engine_id="local-whisper-turbo",
            model_version="whisper-large-v3-turbo-q5_0-metal",
            license_tag="MIT",
            languages_supported={"en", "zh", "zh-en", "ja"},
            fleurs_items=fleurs_items,
            deck30_items=deck30_items,
            gsr_wavs=gsr_wavs,
            transcribe_fn=lambda jobs: [
                run_whisper_cli(Path(j["wav_path"]), whisper_model, j["language"]) for j in jobs
            ],
            native_hotword_fn=lambda items: [
                run_whisper_cli(Path(it["wav_path"]), whisper_model, it["language"], prompt_terms=it["hotwords"])
                for it in items
            ],
            out_root=args.out_root,
            run_date=args.run_date,
        )

    if "qwen3-0.6b" in wanted and args.mlx_python.exists():
        sess = MlxQwen3Session(args.mlx_python, "mlx-community/Qwen3-ASR-0.6B-4bit")
        evaluate_engine(
            engine_id="local-mlx-qwen3-0.6b",
            model_version="Qwen3-ASR-0.6B-4bit-MLX",
            license_tag="Apache-2.0",
            languages_supported={"en", "zh", "zh-en", "ja"},
            fleurs_items=fleurs_items,
            deck30_items=deck30_items,
            gsr_wavs=gsr_wavs,
            transcribe_fn=sess.transcribe_batch,
            native_hotword_fn=None,
            out_root=args.out_root,
            run_date=args.run_date,
        )

    if "qwen3-1.7b" in wanted and args.mlx_python.exists():
        sess = MlxQwen3Session(args.mlx_python, "mlx-community/Qwen3-ASR-1.7B-8bit")
        evaluate_engine(
            engine_id="local-mlx-qwen3-1.7b",
            model_version="Qwen3-ASR-1.7B-8bit-MLX",
            license_tag="Apache-2.0",
            languages_supported={"en", "zh", "zh-en", "ja"},
            fleurs_items=fleurs_items,
            deck30_items=deck30_items,
            gsr_wavs=gsr_wavs,
            transcribe_fn=sess.transcribe_batch,
            native_hotword_fn=None,
            out_root=args.out_root,
            run_date=args.run_date,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
