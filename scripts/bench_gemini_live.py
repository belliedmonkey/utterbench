#!/usr/bin/env python3
"""Run live Google Gemini 3.5 Transcribe Live WebSocket benchmark on identical UtterBench suites.

Evaluates `models/gemini-3.5-transcribe-live` over direct v1beta WebSocket on:
  - Track 2: 25 real human speech clips from `google/fleurs` (CC-BY-4.0: en_us, cmn_hans_cn, ja_jp)
  - Track 3: 10 multi-accent Deck-30 clips (Bare vs Native systemInstruction vs +UtterBench Phonetic)
  - Track 4: Real cloud streaming partial->final caption flicker rate & normalized edit churn
  - GSREval: 3 bundled CC0 non-speech WAV probes (`silence_3s`, `pink_noise_3s`, `room_tone_clicks_3s`)

Loads `GEMINI_API_KEY` from local `.env` (gitignored); never prints or writes secrets.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import websockets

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


def _load_key(env_path: Path) -> str:
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"].strip()
    if env_path.exists():
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            s = raw.strip()
            if s.startswith("GEMINI_API_KEY="):
                val = s.split("=", 1)[1].strip().strip('"').strip("'")
                if val:
                    return val
    raise RuntimeError("GEMINI_API_KEY not found in environment or .env")


def _load_pcm16(wav_path: Path) -> tuple[bytes, float]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        return wf.readframes(n), n / float(sr)


@dataclass
class LiveClipResult:
    final_text: str
    partials: list[str]
    ttft_ms: float | None
    ttfs_ms: float
    audio_dur_sec: float
    flicker_rate_pct: float
    edit_churn: float


async def stream_clip_gemini_live(
    api_key: str,
    wav_path: Path,
    model: str = "models/gemini-3.5-transcribe-live",
    hotwords: list[str] | None = None,
    idle_timeout_sec: float = 3.0,
) -> LiveClipResult:
    pcm, dur_sec = _load_pcm16(wav_path)
    url = (
        "wss://generativelanguage.googleapis.com/ws/"
        "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
        f"?key={api_key}"
    )

    setup: dict[str, Any] = {
        "model": model,
        "generationConfig": {"responseModalities": ["TEXT"]},
        "inputAudioTranscription": {},
    }
    if hotwords:
        setup["systemInstruction"] = {
            "parts": [
                {
                    "text": (
                        "Transcribe verbatim. Prefer these exact domain spellings when spoken: "
                        + ", ".join(hotwords)
                    )
                }
            ]
        }

    partials: list[str] = []
    finals: list[str] = []
    ttft_ms: float | None = None

    async with websockets.connect(url, max_size=None, open_timeout=20) as ws:
        await ws.send(json.dumps({"setup": setup}))
        _ = await asyncio.wait_for(ws.recv(), timeout=15)

        t0 = time.perf_counter_ns()
        chunk_bytes = 16000 * 2 // 5  # 200ms frames
        for off in range(0, len(pcm), chunk_bytes):
            chunk = pcm[off : off + chunk_bytes]
            await ws.send(
                json.dumps(
                    {
                        "realtimeInput": {
                            "audio": {
                                "mimeType": "audio/pcm;rate=16000",
                                "data": base64.b64encode(chunk).decode("ascii"),
                            }
                        }
                    }
                )
            )
            await asyncio.sleep(0.015)
        await ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))

        for _ in range(120):
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=idle_timeout_sec)
            except asyncio.TimeoutError:
                break
            msg = json.loads(raw)
            sc = msg.get("serverContent") or {}
            inter = (sc.get("interimInputTranscription") or {}).get("text")
            fin = (sc.get("inputTranscription") or {}).get("text")
            if inter:
                if ttft_ms is None:
                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                partials.append(inter.strip())
            if fin:
                if ttft_ms is None:
                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                finals.append(fin.strip())
            if sc.get("turnComplete") or fin:
                break

        ttfs_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)

    final_text = " ".join(finals).strip() or (partials[-1] if partials else "")
    fl = compute_flicker_metrics(partials, final_text)
    return LiveClipResult(
        final_text=final_text,
        partials=partials,
        ttft_ms=ttft_ms,
        ttfs_ms=ttfs_ms,
        audio_dur_sec=dur_sec,
        flicker_rate_pct=fl.flicker_rate_pct,
        edit_churn=fl.normalized_edit_churn,
    )


async def run_all(args: argparse.Namespace) -> None:
    api_key = _load_key(REPO_ROOT / ".env")
    fleurs_items = json.loads((args.data_dir / "fleurs/fleurs_slice.json").read_text(encoding="utf-8"))
    deck30_items = json.loads((args.data_dir / "deck30/deck30_audio_index.json").read_text(encoding="utf-8"))
    gsr_wavs = sorted((REPO_ROOT / "datasets/gsr_mini").glob("*.wav"))

    manifest_hash = hashlib.sha256(
        json.dumps(
            {
                "fleurs_ids": [x["id"] for x in fleurs_items],
                "deck30_ids": [x["id"] for x in deck30_items],
                "gsr": [p.name for p in gsr_wavs],
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    # 1. Track 2: 25 real human FLEURS clips
    print(f"[Gemini Live] Running {len(fleurs_items)} real human FLEURS clips...")
    fleurs_mers: list[float] = []
    fleurs_chrfs: list[float] = []
    per_lang_mer: dict[str, list[float]] = {}
    l1_pass = 0
    ttfts: list[float] = []
    ttfss: list[float] = []
    flickers: list[float] = []
    churns: list[float] = []
    dur_total = 0.0
    wall_total = 0.0

    for item in fleurs_items:
        res = await stream_clip_gemini_live(api_key, Path(item["audio_path"]), model=args.model)
        loc = item["language"]
        mer = round(mixed_error_rate(item["reference_text"], res.final_text, locale=loc) * 100.0, 2)
        chrf = chrf_plus_plus(item["reference_text"], res.final_text, locale=loc)
        l1 = evaluate_layer1_hard_defects(item["reference_text"], res.final_text, locale=loc)
        fleurs_mers.append(mer)
        fleurs_chrfs.append(chrf)
        per_lang_mer.setdefault(loc, []).append(mer)
        if l1.passed:
            l1_pass += 1
        if res.ttft_ms is not None:
            ttfts.append(res.ttft_ms)
        ttfss.append(res.ttfs_ms)
        flickers.append(res.flicker_rate_pct)
        churns.append(res.edit_churn)
        dur_total += res.audio_dur_sec
        wall_total += res.ttfs_ms / 1000.0

    # 2. Track 3: 10 Deck-30 clips (Bare + Phonetic + Native systemInstruction)
    print(f"[Gemini Live] Running {len(deck30_items)} Deck-30 clips (Bare & Native systemInstruction)...")
    bare_hits = biased_hits = native_hits = 0
    bare_fp = biased_fp = native_fp = 0
    target_total = 0
    rerank_lats: list[float] = []
    deck_bare_lats: list[float] = []
    deck_nat_lats: list[float] = []
    case_details: list[dict[str, Any]] = []

    for item in deck30_items:
        loc = item["language"]
        hw = item["hotwords"]
        targets = item["target_terms"]

        r_bare = await stream_clip_gemini_live(api_key, Path(item["wav_path"]), model=args.model)
        r_nat = await stream_clip_gemini_live(
            api_key, Path(item["wav_path"]), model=args.model, hotwords=hw
        )
        bm = compute_hotword_metrics(r_bare.final_text, targets, all_hotwords=hw, locale=loc)
        nm = compute_hotword_metrics(r_nat.final_text, targets, all_hotwords=hw, locale=loc)

        ph_res = PhoneticHotwordCorrector(hw).correct(r_bare.final_text)
        pm = compute_hotword_metrics(ph_res.corrected_text, targets, all_hotwords=hw, locale=loc)

        bare_hits += bm.target_hits
        native_hits += nm.target_hits
        biased_hits += pm.target_hits
        bare_fp += bm.false_positives
        native_fp += nm.false_positives
        biased_fp += pm.false_positives
        target_total += bm.target_total
        rerank_lats.append(ph_res.elapsed_ms)
        deck_bare_lats.append(r_bare.ttfs_ms)
        deck_nat_lats.append(r_nat.ttfs_ms)
        flickers.append(r_bare.flicker_rate_pct)
        churns.append(r_bare.edit_churn)

        case_details.append(
            {
                "id": item["id"],
                "language": loc,
                "voice": f"{item['voice']} ({item['voice_locale']})",
                "bare_recall_pct": bm.term_recall_pct,
                "native_recall_pct": nm.term_recall_pct,
                "biased_recall_pct": pm.term_recall_pct,
                "delta_recall_pct": round(pm.term_recall_pct - bm.term_recall_pct, 2),
                "rerank_ms": ph_res.elapsed_ms,
                "false_positives": pm.false_positives,
            }
        )

    # 3. GSREval Non-Speech
    print(f"[Gemini Live] Running {len(gsr_wavs)} CC0 non-speech GSREval probes...")
    gsr_texts: list[str] = []
    gsr_map: dict[str, str] = {}
    for p in gsr_wavs:
        r_gsr = await stream_clip_gemini_live(api_key, p, model=args.model, idle_timeout_sec=2.5)
        gsr_texts.append(r_gsr.final_text)
        gsr_map[p.name] = r_gsr.final_text
    gsr_report = evaluate_gsr_non_speech(gsr_texts)
    gsr_report["probe_outputs"] = gsr_map

    bare_recall = round((bare_hits / target_total) * 100.0, 2)
    native_recall = round((native_hits / target_total) * 100.0, 2)
    biased_recall = round((biased_hits / target_total) * 100.0, 2)
    delta_nat = round(native_recall - bare_recall, 2)
    delta_ph = round(biased_recall - bare_recall, 2)
    rerank_sum = summarize_latencies(rerank_lats)
    ttft_sum = summarize_latencies(ttfts)
    ttfs_sum = summarize_latencies(ttfss)
    rtfx = round(dur_total / wall_total, 2) if wall_total > 0 else 0.0
    rtf = round(wall_total / dur_total, 4) if dur_total > 0 else 0.0
    lang_breakdown = {k: round(sum(v) / len(v), 2) for k, v in sorted(per_lang_mer.items())}

    t2_common = {
        "corpus": "google/fleurs (CC-BY-4.0 human speech)",
        "clips": len(fleurs_items),
        "languages": sorted(per_lang_mer.keys()),
        "per_language_mer_pct": lang_breakdown,
        "mer_pct": round(sum(fleurs_mers) / len(fleurs_mers), 2),
        "chrf_pp": round(sum(fleurs_chrfs) / len(fleurs_chrfs), 2),
        "layer1_pass_rate_pct": round((l1_pass / len(fleurs_items)) * 100.0, 2),
    }
    t4_common = {
        "flicker_rate_pct": summarize_latencies(flickers).p50_ms,
        "normalized_edit_churn": summarize_latencies(churns).p50_ms,
    }
    t5_common = {
        "device": "Cloud WebSocket (client: Apple M2 Pro)",
        "audio_duration_sec": round(dur_total, 2),
        "peak_rss_mb": 0.0,
        "rtf": rtf,
        "rtfx": rtfx,
    }

    # Emit 3 verified cloud scorecards
    sc_bare = build_scorecard(
        run_id=f"{args.run_date}-gemini-3.5-transcribe-live-bare",
        adapter_id="gemini-live",
        model_version="gemini-3.5-transcribe-live",
        mode="cloud",
        transport="direct-ws",
        license_tag="proprietary",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="global-ws",
        tracks={
            "track1_latency": {"ttft_ms": ttft_sum.to_dict(), "ttfs_ms": ttfs_sum.to_dict()},
            "track2_accuracy": t2_common,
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
            "track4_flicker": t4_common,
            "track5_hardware": t5_common,
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_bare, args.out_root / f"{args.run_date}-gemini-live-cloud")

    nat_lat_delta = round(
        max(summarize_latencies(deck_nat_lats).p95_ms - summarize_latencies(deck_bare_lats).p95_ms, 0.0),
        2,
    )
    sc_nat = build_scorecard(
        run_id=f"{args.run_date}-gemini-3.5-transcribe-live-native-hw",
        adapter_id="gemini-live+native-hotwords",
        model_version="gemini-3.5-transcribe-live+systemInstruction",
        mode="cloud",
        transport="direct-ws",
        license_tag="proprietary",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="global-ws",
        tracks={
            "track1_latency": {"ttft_ms": ttft_sum.to_dict(), "ttfs_ms": ttfs_sum.to_dict()},
            "track2_accuracy": t2_common,
            "track3_hotwords": {
                "audio_source": "macos-say-multi-accent-16khz (Deck-30 v1)",
                "clips": len(deck30_items),
                "target_total": target_total,
                "bare_recall_pct": bare_recall,
                "biased_recall_pct": native_recall,
                "delta_recall_pct": delta_nat,
                "delta_latency_ms": nat_lat_delta,
                "false_positives": native_fp,
                "meets_hypothesis_gate": (delta_nat >= 30.0) and (nat_lat_delta <= 80.0),
            },
            "track4_flicker": t4_common,
            "track5_hardware": t5_common,
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_nat, args.out_root / f"{args.run_date}-gemini-live-native-hw-cloud")

    sc_ph = build_scorecard(
        run_id=f"{args.run_date}-gemini-3.5-transcribe-live-phonetic",
        adapter_id="gemini-live+phonetic-deck30",
        model_version="gemini-3.5-transcribe-live+utterbench-phonetic-v0.1",
        mode="hybrid",
        transport="direct-ws",
        license_tag="proprietary+Apache-2.0",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="global-ws",
        tracks={
            "track1_latency": {
                "ttft_ms": ttft_sum.to_dict(),
                "ttfs_ms": summarize_latencies([x + rerank_sum.p50_ms for x in ttfss]).to_dict(),
                "added_rerank_ms": rerank_sum.to_dict(),
            },
            "track2_accuracy": t2_common,
            "track3_hotwords": {
                "audio_source": "macos-say-multi-accent-16khz (Deck-30 v1)",
                "clips": len(deck30_items),
                "target_total": target_total,
                "bare_hits": bare_hits,
                "biased_hits": biased_hits,
                "bare_recall_pct": bare_recall,
                "biased_recall_pct": biased_recall,
                "delta_recall_pct": delta_ph,
                "delta_latency_ms": rerank_sum.p95_ms,
                "false_positives": biased_fp,
                "meets_hypothesis_gate": (delta_ph >= 30.0) and (rerank_sum.p95_ms <= 80.0),
                "cases": case_details,
            },
            "track4_flicker": t4_common,
            "track5_hardware": t5_common,
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_ph, args.out_root / f"{args.run_date}-gemini-live-phonetic-cloud")

    print(
        f"[gemini-3.5-transcribe-live] FLEURS MER={t2_common['mer_pct']}% (langs={lang_breakdown}) | "
        f"TTFT P50={ttft_sum.p50_ms}ms | Flicker={t4_common['flicker_rate_pct']}% (churn={t4_common['normalized_edit_churn']}) | "
        f"Deck-30 Bare={bare_recall}% | Native={native_recall}% ({delta_nat:+.2f}%) | "
        f"Phonetic={biased_recall}% ({delta_ph:+.2f}%, P95 +{rerank_sum.p95_ms}ms, FP={biased_fp}) | "
        f"GSR HTR={gsr_report['htr_pct']}%"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path("/tmp/utterbench-bench-data"))
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "results/runs")
    ap.add_argument("--run-date", default="2026-12-30")
    ap.add_argument("--model", default="models/gemini-3.5-transcribe-live")
    args = ap.parse_args()
    asyncio.run(run_all(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
