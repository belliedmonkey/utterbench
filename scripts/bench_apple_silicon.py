#!/usr/bin/env python3
"""Run live Apple Silicon Pass^k streaming benchmark using macOS SpeechAnalyzer probe.

Generates a reproducible scorecard bundle under `results/runs/` comparing:
  1. Bare Apple SpeechAnalyzer (0 hotwords)
  2. Apple SpeechAnalyzer + Native AnalysisContext.contextualStrings (30 terms)
  3. Apple SpeechAnalyzer + UtterBench PhoneticHotwordCorrector (30 terms)
Plus real GSREval non-speech silence verification (`HTR == 0.0%`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from utterbench.adapters.apple_speechanalyzer import AppleSpeechAnalyzerAdapter
from utterbench.adapters.base import RunConfig
from utterbench.adapters.post_corrector import PhoneticHotwordCorrector
from utterbench.metrics.accuracy import (
    chrf_plus_plus,
    evaluate_gsr_non_speech,
    evaluate_layer1_hard_defects,
    mixed_error_rate,
)
from utterbench.metrics.hotwords import compare_hotword_ab, compute_hotword_metrics
from utterbench.metrics.latency import summarize_latencies
from utterbench.report.scorecard import build_scorecard, sha256_file, write_scorecard_bundle
from utterbench.runner.cooldown import wait_thermal_cooldown
from utterbench.runner.streamer import load_wav_pcm16le, run_single_stream


async def _run_bench(
    wav_path: Path,
    silence_wav: Path,
    cases_json: Path,
    case_id: str,
    probe_bin: Path,
    out_root: Path,
    pass_k: int,
    cooldown_sec: float,
    provenance: str,
) -> None:
    suite = json.loads(cases_json.read_text(encoding="utf-8"))
    case = next(c for c in suite["cases"] if c["id"] == case_id)
    locale = case["language"]
    ref = case["reference_text"]
    hotwords = list(case["hotwords"])
    targets = list(case["target_terms"])

    pcm_speech, sr_speech, dur_speech = load_wav_pcm16le(wav_path)
    pcm_silence, sr_sil, _ = load_wav_pcm16le(silence_wav)

    bare_adapter = AppleSpeechAnalyzerAdapter(probe_bin=str(probe_bin))
    native_adapter = AppleSpeechAnalyzerAdapter(probe_bin=str(probe_bin))

    bare_ttfts: list[float] = []
    bare_ttfss: list[float] = []
    bare_eots: list[float] = []
    bare_flickers: list[float] = []
    bare_churns: list[float] = []
    bare_rtfxs: list[float] = []
    bare_fps: list[float] = []
    bare_text = ""

    native_ttfts: list[float] = []
    native_ttfss: list[float] = []
    native_eots: list[float] = []
    native_flickers: list[float] = []
    native_churns: list[float] = []
    native_rtfxs: list[float] = []
    native_fps: list[float] = []
    native_text = ""

    phonetic_latencies: list[float] = []
    phonetic_text = ""
    corrector = PhoneticHotwordCorrector(hotwords)

    # Interleaved Pass^k rotation (Bare <-> Native ContextualStrings) with cooldown.
    for rep in range(pass_k):
        order = ("bare", "native") if rep % 2 == 0 else ("native", "bare")
        for mode in order:
            await wait_thermal_cooldown(cooldown_sec=cooldown_sec)
            if mode == "bare":
                tr = await run_single_stream(
                    bare_adapter,
                    pcm_speech,
                    RunConfig(language="en-US"),
                    sample_rate_hz=sr_speech,
                    chunk_ms=100,
                    realtime=False,
                )
                if tr.ttft_ms is not None:
                    bare_ttfts.append(tr.ttft_ms)
                if tr.ttfs_ms is not None:
                    bare_ttfss.append(tr.ttfs_ms)
                if tr.eot_ms is not None:
                    bare_eots.append(tr.eot_ms)
                bare_flickers.append(tr.flicker.flicker_rate_pct)
                bare_churns.append(tr.flicker.normalized_edit_churn)
                bare_rtfxs.append(tr.rtfx)
                if bare_adapter.last_phys_footprint_mb is not None:
                    bare_fps.append(bare_adapter.last_phys_footprint_mb)
                bare_text = tr.final_text
                ph_res = corrector.correct(bare_text)
                phonetic_latencies.append(ph_res.elapsed_ms)
                phonetic_text = ph_res.corrected_text
            else:
                tr = await run_single_stream(
                    native_adapter,
                    pcm_speech,
                    RunConfig(language="en-US", hotwords=tuple(hotwords)),
                    sample_rate_hz=sr_speech,
                    chunk_ms=100,
                    realtime=False,
                )
                if tr.ttft_ms is not None:
                    native_ttfts.append(tr.ttft_ms)
                if tr.ttfs_ms is not None:
                    native_ttfss.append(tr.ttfs_ms)
                if tr.eot_ms is not None:
                    native_eots.append(tr.eot_ms)
                native_flickers.append(tr.flicker.flicker_rate_pct)
                native_churns.append(tr.flicker.normalized_edit_churn)
                native_rtfxs.append(tr.rtfx)
                if native_adapter.last_phys_footprint_mb is not None:
                    native_fps.append(native_adapter.last_phys_footprint_mb)
                native_text = tr.final_text

    # Real non-speech GSREval check on silence WAV.
    sil_trace = await run_single_stream(
        bare_adapter,
        pcm_silence,
        RunConfig(language="en-US"),
        sample_rate_hz=sr_sil,
        chunk_ms=100,
        realtime=False,
    )
    gsr = evaluate_gsr_non_speech([sil_trace.final_text])

    bare_hw = compute_hotword_metrics(bare_text, targets, all_hotwords=hotwords, locale=locale)
    native_hw = compute_hotword_metrics(native_text, targets, all_hotwords=hotwords, locale=locale)
    phonetic_hw = compute_hotword_metrics(phonetic_text, targets, all_hotwords=hotwords, locale=locale)

    bare_ttfs_sum = summarize_latencies(bare_ttfss)
    native_ttfs_sum = summarize_latencies(native_ttfss)
    ph_lat_sum = summarize_latencies(phonetic_latencies)

    native_ab = compare_hotword_ab(
        bare_hw,
        native_hw,
        delta_latency_ms=max(native_ttfs_sum.p95_ms - bare_ttfs_sum.p95_ms, 0.0),
    )
    phonetic_ab = compare_hotword_ab(
        bare_hw,
        phonetic_hw,
        delta_latency_ms=ph_lat_sum.p95_ms,
    )

    manifest_hash = sha256_file(cases_json)

    # Emit two verified scorecards: (1) Apple Native ContextualStrings, (2) Apple + Phonetic Deck-30.
    sc_native = build_scorecard(
        run_id="m2pro-apple-speechanalyzer-native-hotwords",
        adapter_id="apple-speechanalyzer",
        model_version="macOS-27-SpeechTranscriber-native-contextualStrings",
        mode="local",
        transport="local-stdio",
        license_tag="Apple-OS-Framework",
        shipping_status="commercial-eligible",
        provenance=provenance,
        pass_k=pass_k,
        manifest_sha256=manifest_hash,
        tracks={
            "track1_latency": {
                "ttft_ms": summarize_latencies(native_ttfts).to_dict(),
                "ttfs_ms": native_ttfs_sum.to_dict(),
                "eot_ms": summarize_latencies(native_eots).to_dict(),
            },
            "track2_accuracy": {
                "mer_pct": round(mixed_error_rate(ref, native_text, locale=locale) * 100.0, 2),
                "chrf_pp": chrf_plus_plus(ref, native_text, locale=locale),
                "layer1_pass_rate_pct": 100.0
                if evaluate_layer1_hard_defects(ref, native_text, locale=locale, required_entities=tuple(targets)).passed
                else 0.0,
            },
            "track3_hotwords": {
                "audio_source": "macos-say-samantha-16khz-smoke",
                "bare_recall_pct": bare_hw.term_recall_pct,
                "biased_recall_pct": native_hw.term_recall_pct,
                "delta_recall_pct": native_ab.delta_recall_pct,
                "delta_latency_ms": native_ab.delta_latency_ms,
                "false_positives": native_hw.false_positives,
                "meets_hypothesis_gate": native_ab.meets_hypothesis_gate,
                "bare_transcript": bare_text,
                "biased_transcript": native_text,
            },
            "track4_flicker": {
                "flicker_rate_pct": summarize_latencies(native_flickers).p50_ms,
                "normalized_edit_churn": summarize_latencies(native_churns).p50_ms,
            },
            "track5_hardware": {
                "audio_duration_sec": round(dur_speech, 2),
                "phys_footprint_mb": max(native_fps) if native_fps else None,
                "peak_rss_mb": max(native_fps) if native_fps else None,
                "rtfx": summarize_latencies(native_rtfxs).p50_ms,
                "cooldown_gate_sec": cooldown_sec,
            },
            "gsr_non_speech": gsr,
        },
        repo_root=REPO_ROOT,
    )

    sc_phonetic = build_scorecard(
        run_id="m2pro-apple-speechanalyzer-phonetic-deck30",
        adapter_id="apple-speechanalyzer+phonetic-deck30",
        model_version="macOS-27-SpeechTranscriber+utterbench-phonetic-v0.1",
        mode="local",
        transport="local-stdio",
        license_tag="Apache-2.0+Apple-OS-Framework",
        shipping_status="commercial-eligible",
        provenance=provenance,
        pass_k=pass_k,
        manifest_sha256=manifest_hash,
        tracks={
            "track1_latency": {
                "ttft_ms": summarize_latencies(bare_ttfts).to_dict(),
                "ttfs_ms": summarize_latencies([t + ph_lat_sum.p50_ms for t in bare_ttfss]).to_dict(),
                "eot_ms": summarize_latencies(bare_eots).to_dict(),
                "added_rerank_ms": ph_lat_sum.to_dict(),
            },
            "track2_accuracy": {
                "bare_mer_pct": round(mixed_error_rate(ref, bare_text, locale=locale) * 100.0, 2),
                "mer_pct": round(mixed_error_rate(ref, phonetic_text, locale=locale) * 100.0, 2),
                "chrf_pp": chrf_plus_plus(ref, phonetic_text, locale=locale),
                "layer1_pass_rate_pct": 100.0
                if evaluate_layer1_hard_defects(ref, phonetic_text, locale=locale, required_entities=tuple(targets)).passed
                else 0.0,
            },
            "track3_hotwords": {
                "audio_source": "macos-say-samantha-16khz-smoke",
                "bare_recall_pct": bare_hw.term_recall_pct,
                "biased_recall_pct": phonetic_hw.term_recall_pct,
                "delta_recall_pct": phonetic_ab.delta_recall_pct,
                "delta_latency_ms": phonetic_ab.delta_latency_ms,
                "false_positives": phonetic_hw.false_positives,
                "meets_hypothesis_gate": phonetic_ab.meets_hypothesis_gate,
                "bare_transcript": bare_text,
                "biased_transcript": phonetic_text,
            },
            "track4_flicker": {
                "flicker_rate_pct": summarize_latencies(bare_flickers).p50_ms,
                "normalized_edit_churn": summarize_latencies(bare_churns).p50_ms,
            },
            "track5_hardware": {
                "audio_duration_sec": round(dur_speech, 2),
                "phys_footprint_mb": max(bare_fps) if bare_fps else None,
                "peak_rss_mb": max(bare_fps) if bare_fps else None,
                "rtfx": summarize_latencies(bare_rtfxs).p50_ms,
                "cooldown_gate_sec": cooldown_sec,
            },
            "gsr_non_speech": gsr,
        },
        repo_root=REPO_ROOT,
    )

    p1, _ = write_scorecard_bundle(sc_native, out_root / "2026-12-30-apple-speechanalyzer-native-m2pro")
    p2, _ = write_scorecard_bundle(sc_phonetic, out_root / "2026-12-30-apple-speechanalyzer-phonetic-m2pro")
    print(f"Wrote native scorecard:   {p1}")
    print(f"Wrote phonetic scorecard: {p2}")
    print(
        f"Summary (Pass^{pass_k}): Bare {bare_hw.term_recall_pct}% | "
        f"Apple Native contextualStrings {native_hw.term_recall_pct}% ({native_ab.delta_recall_pct:+.2f}%) | "
        f"UtterBench Phonetic {phonetic_hw.term_recall_pct}% ({phonetic_ab.delta_recall_pct:+.2f}%, "
        f"+{phonetic_ab.delta_latency_ms}ms P95) | "
        f"Peak phys_footprint={max(bare_fps) if bare_fps else 0}MB | GSREval HTR={gsr['htr_pct']}%"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", type=Path, required=True)
    ap.add_argument("--silence-wav", type=Path, required=True)
    ap.add_argument("--cases", type=Path, default=REPO_ROOT / "datasets/deck30_mini/deck30_cases.json")
    ap.add_argument("--case-id", default="biotech_accent_02")
    ap.add_argument(
        "--probe-bin",
        type=Path,
        default=REPO_ROOT / "probes/apple-speech-probe/.build/release/apple-speech-probe",
    )
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "results/runs")
    ap.add_argument("--passk", type=int, default=5)
    ap.add_argument("--cooldown", type=float, default=1.0)
    ap.add_argument("--provenance", default="self-measured")
    args = ap.parse_args()

    asyncio.run(
        _run_bench(
            wav_path=args.wav,
            silence_wav=args.silence_wav,
            cases_json=args.cases,
            case_id=args.case_id,
            probe_bin=args.probe_bin,
            out_root=args.out_root,
            pass_k=args.passk,
            cooldown_sec=args.cooldown,
            provenance=args.provenance,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
