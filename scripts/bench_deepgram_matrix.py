#!/usr/bin/env python3
"""Run live Deepgram Nova-3 (/v1/listen) and Deepgram Flux (/v2/listen) benchmarks
on the exact same UtterBench suites as local M2 Pro & cloud realtime runs:
  - Track 2: Real human speech from `google/fleurs` (CC-BY-4.0: en_us, cmn_hans_cn, ja_jp)
             * Nova-3 runs all 25 clips (en/zh/ja).
             * Flux runs all 10 EN clips (`flux-general-en`, since `flux-general-multi`
               does not currently support Mandarin; tagged EN-only like Parakeet TDT v3).
  - Track 3: Deck-30 multi-accent clips:
             * Bare vs. Native `keyterm` (30 terms) vs. +UtterBench Phonetic rerank
  - Track 4: Real cloud streaming partial->final caption flicker & normalized edit churn
  - GSREval: 3 bundled CC0 non-speech WAV probes (`silence_3s`, `pink_noise_3s`, `room_tone_clicks_3s`)

Loads `DEEPGRAM_API_KEY` strictly from local `.env` (gitignored); never prints or writes secrets.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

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


def _load_pcm16(wav_path: Path) -> tuple[bytes, float]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        return wf.readframes(n), n / float(sr)


@dataclass
class LiveClipResult:
    final_text: str
    ttft_ms: float | None
    ttfs_ms: float
    audio_dur_sec: float
    flicker_rate_pct: float
    edit_churn: float
    eager_eots: int = 0
    turn_resumes: int = 0


def _nova_lang(locale: str) -> str:
    loc = (locale or "en").lower()
    if loc.startswith("zh"):
        return "zh"
    if loc.startswith("ja"):
        return "ja"
    return "en"


async def stream_clip_deepgram_nova3(
    api_key: str,
    wav_path: Path,
    *,
    locale: str = "en",
    hotwords: list[str] | None = None,
    idle_timeout_sec: float = 15.0,
) -> LiveClipResult:
    pcm, dur_sec = _load_pcm16(wav_path)
    params: list[tuple[str, str]] = [
        ("model", "nova-3"),
        ("language", _nova_lang(locale)),
        ("encoding", "linear16"),
        ("sample_rate", "16000"),
        ("interim_results", "true"),
        ("punctuate", "true"),
    ]
    if hotwords:
        for term in hotwords:
            clean = term.strip()
            if clean:
                params.append(("keyterm", clean))

    url = f"wss://api.deepgram.com/v1/listen?{urlencode(params)}"
    headers = {"Authorization": f"Token {api_key}"}

    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=15) as ws:
                t0 = time.perf_counter_ns()

                async def _sender() -> None:
                    chunk_bytes = 6400  # 200ms @ 16kHz PCM16LE
                    for off in range(0, len(pcm), chunk_bytes):
                        await ws.send(pcm[off : off + chunk_bytes])
                        await asyncio.sleep(0.015)
                    await ws.send(json.dumps({"type": "Finalize"}))
                    await ws.send(json.dumps({"type": "CloseStream"}))

                sender_task = asyncio.create_task(_sender())
                ttft_ms: float | None = None
                finals: list[str] = []
                cur_partials: list[str] = []
                turn_flickers: list[float] = []
                turn_churns: list[float] = []

                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=idle_timeout_sec)
                        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
                            break
                        if isinstance(raw, bytes):
                            continue
                        msg = json.loads(raw)
                        mtype = str(msg.get("type") or "")
                        if mtype == "Results":
                            alts = msg.get("channel", {}).get("alternatives") or []
                            tr = str(alts[0].get("transcript") or "").strip() if alts else ""
                            is_final = bool(msg.get("is_final"))
                            if tr:
                                if ttft_ms is None:
                                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                                if is_final:
                                    finals.append(tr)
                                    fl = compute_flicker_metrics(cur_partials, tr)
                                    turn_flickers.append(fl.flicker_rate_pct)
                                    turn_churns.append(fl.normalized_edit_churn)
                                    cur_partials = []
                                else:
                                    cur_partials.append(tr)
                        elif mtype in {"Metadata", "Error"}:
                            break
                finally:
                    sender_task.cancel()

                ttfs_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                final_text = " ".join(finals).strip()
                if not final_text and cur_partials:
                    final_text = cur_partials[-1]
                    fl = compute_flicker_metrics(cur_partials, final_text)
                    turn_flickers.append(fl.flicker_rate_pct)
                    turn_churns.append(fl.normalized_edit_churn)

                fl_pct = round(sum(turn_flickers) / len(turn_flickers), 2) if turn_flickers else 0.0
                churn = round(sum(turn_churns) / len(turn_churns), 4) if turn_churns else 0.0
                return LiveClipResult(
                    final_text=final_text,
                    ttft_ms=ttft_ms,
                    ttfs_ms=ttfs_ms,
                    audio_dur_sec=dur_sec,
                    flicker_rate_pct=fl_pct,
                    edit_churn=churn,
                )
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                await asyncio.sleep(1.0 * (attempt + 1))
                continue
    raise RuntimeError(f"deepgram-nova-3 failed on {wav_path.name}: {last_exc}")


async def stream_clip_deepgram_flux(
    api_key: str,
    wav_path: Path,
    *,
    model: str = "flux-general-en",
    hotwords: list[str] | None = None,
    idle_timeout_sec: float = 15.0,
) -> LiveClipResult:
    pcm, dur_sec = _load_pcm16(wav_path)
    params: list[tuple[str, str]] = [
        ("model", model),
        ("encoding", "linear16"),
        ("sample_rate", "16000"),
        ("eot_threshold", "0.7"),
        ("eager_eot_threshold", "0.5"),
        ("eot_timeout_ms", "5000"),
    ]
    if hotwords:
        for term in hotwords:
            clean = term.strip()
            if clean:
                params.append(("keyterm", clean))

    url = f"wss://api.deepgram.com/v2/listen?{urlencode(params)}"
    headers = {"Authorization": f"Token {api_key}"}

    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=15) as ws:
                t0 = time.perf_counter_ns()

                async def _sender() -> None:
                    chunk_bytes = 3200  # 100ms @ 16kHz PCM16LE
                    for off in range(0, len(pcm), chunk_bytes):
                        await ws.send(pcm[off : off + chunk_bytes])
                        await asyncio.sleep(0.015)
                    for _ in range(4):
                        await ws.send(b"\x00" * chunk_bytes)
                        await asyncio.sleep(0.015)
                    await ws.send(json.dumps({"type": "ForceEndTurn"}))
                    await ws.send(json.dumps({"type": "CloseStream"}))

                sender_task = asyncio.create_task(_sender())
                ttft_ms: float | None = None
                finals: list[str] = []
                cur_partials: list[str] = []
                turn_flickers: list[float] = []
                turn_churns: list[float] = []
                eager_eots = 0
                turn_resumes = 0

                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=idle_timeout_sec)
                        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
                            break
                        if isinstance(raw, bytes):
                            continue
                        msg = json.loads(raw)
                        mtype = str(msg.get("type") or "")
                        if mtype == "Error":
                            break
                        if mtype != "TurnInfo":
                            continue
                        ev_name = str(msg.get("event") or "")
                        tr = str(msg.get("transcript") or "").strip()
                        if ev_name in {"StartOfTurn", "Update"}:
                            if tr:
                                if ttft_ms is None:
                                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                                cur_partials.append(tr)
                        elif ev_name == "EagerEndOfTurn":
                            eager_eots += 1
                        elif ev_name == "TurnResumed":
                            turn_resumes += 1
                        elif ev_name == "EndOfTurn":
                            if tr:
                                if ttft_ms is None:
                                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                                finals.append(tr)
                                fl = compute_flicker_metrics(cur_partials, tr)
                                turn_flickers.append(fl.flicker_rate_pct)
                                turn_churns.append(fl.normalized_edit_churn)
                            cur_partials = []
                finally:
                    sender_task.cancel()

                ttfs_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                final_text = " ".join(finals).strip()
                if not final_text and cur_partials:
                    final_text = cur_partials[-1]
                    fl = compute_flicker_metrics(cur_partials, final_text)
                    turn_flickers.append(fl.flicker_rate_pct)
                    turn_churns.append(fl.normalized_edit_churn)

                fl_pct = round(sum(turn_flickers) / len(turn_flickers), 2) if turn_flickers else 0.0
                churn = round(sum(turn_churns) / len(turn_churns), 4) if turn_churns else 0.0
                return LiveClipResult(
                    final_text=final_text,
                    ttft_ms=ttft_ms,
                    ttfs_ms=ttfs_ms,
                    audio_dur_sec=dur_sec,
                    flicker_rate_pct=fl_pct,
                    edit_churn=churn,
                    eager_eots=eager_eots,
                    turn_resumes=turn_resumes,
                )
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                await asyncio.sleep(1.0 * (attempt + 1))
                continue
    raise RuntimeError(f"deepgram-flux ({model}) failed on {wav_path.name}: {last_exc}")


async def run_engine_suite(
    *,
    engine_id: str,
    model_version: str,
    dir_slug: str,
    api_key: str,
    args: argparse.Namespace,
    fleurs_items: list[dict[str, Any]],
    deck30_items: list[dict[str, Any]],
    gsr_wavs: list[Path],
    manifest_hash: str,
    is_flux: bool,
    extra_note: str = "",
) -> None:
    print(f"[{engine_id}] Running {len(fleurs_items)} real human FLEURS clips...", flush=True)
    fleurs_mers: list[float] = []
    fleurs_chrfs: list[float] = []
    per_lang_mer: dict[str, list[float]] = {}
    l1_pass = 0
    ttfts: list[float] = []
    ttfss: list[float] = []
    flickers: list[float] = []
    churns: list[float] = []
    total_eager_eots = 0
    total_turn_resumes = 0
    dur_total = 0.0
    wall_total = 0.0

    sem = asyncio.Semaphore(6)

    async def _run_fleurs_one(item: dict[str, Any]) -> tuple[dict[str, Any], LiveClipResult]:
        async with sem:
            loc = item["language"]
            if is_flux:
                res = await stream_clip_deepgram_flux(api_key, Path(item["audio_path"]), model=model_version)
            else:
                res = await stream_clip_deepgram_nova3(api_key, Path(item["audio_path"]), locale=loc)
            return item, res

    fleurs_results = await asyncio.gather(*(_run_fleurs_one(it) for it in fleurs_items))
    for item, res in fleurs_results:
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
        total_eager_eots += res.eager_eots
        total_turn_resumes += res.turn_resumes
        dur_total += res.audio_dur_sec
        wall_total += res.ttfs_ms / 1000.0

    print(f"[{engine_id}] FLEURS done ({len(fleurs_results)} clips). Running {len(deck30_items)} Deck-30 clips...", flush=True)
    bare_hits = native_hits = biased_hits = stacked_hits = 0
    bare_fp = native_fp = biased_fp = stacked_fp = 0
    target_total = 0
    rerank_lats: list[float] = []
    deck_bare_lats: list[float] = []
    deck_nat_lats: list[float] = []
    case_details_ph: list[dict[str, Any]] = []
    case_details_nat: list[dict[str, Any]] = []

    async def _run_deck_one(item: dict[str, Any]) -> tuple[dict[str, Any], LiveClipResult, LiveClipResult]:
        async with sem:
            loc = item["language"]
            hw = item["hotwords"]
            if is_flux:
                r_bare = await stream_clip_deepgram_flux(api_key, Path(item["wav_path"]), model=model_version)
                r_nat = await stream_clip_deepgram_flux(
                    api_key, Path(item["wav_path"]), model=model_version, hotwords=hw
                )
            else:
                r_bare = await stream_clip_deepgram_nova3(api_key, Path(item["wav_path"]), locale=loc)
                r_nat = await stream_clip_deepgram_nova3(
                    api_key, Path(item["wav_path"]), locale=loc, hotwords=hw
                )
            return item, r_bare, r_nat

    deck_results = await asyncio.gather(*(_run_deck_one(it) for it in deck30_items))
    for item, r_bare, r_nat in deck_results:
        loc = item["language"]
        hw = item["hotwords"]
        targets = item["target_terms"]

        bm = compute_hotword_metrics(r_bare.final_text, targets, all_hotwords=hw, locale=loc)
        nm = compute_hotword_metrics(r_nat.final_text, targets, all_hotwords=hw, locale=loc)

        corrector = PhoneticHotwordCorrector(hw)
        ph_res = corrector.correct(r_bare.final_text)
        pm = compute_hotword_metrics(ph_res.corrected_text, targets, all_hotwords=hw, locale=loc)

        st_res = corrector.correct(r_nat.final_text)
        sm = compute_hotword_metrics(st_res.corrected_text, targets, all_hotwords=hw, locale=loc)

        bare_hits += bm.target_hits
        native_hits += nm.target_hits
        biased_hits += pm.target_hits
        stacked_hits += sm.target_hits
        bare_fp += bm.false_positives
        native_fp += nm.false_positives
        biased_fp += pm.false_positives
        stacked_fp += sm.false_positives
        target_total += bm.target_total
        rerank_lats.append(ph_res.elapsed_ms)
        deck_bare_lats.append(r_bare.ttfs_ms)
        deck_nat_lats.append(r_nat.ttfs_ms)
        flickers.append(r_bare.flicker_rate_pct)
        churns.append(r_bare.edit_churn)
        total_eager_eots += r_bare.eager_eots
        total_turn_resumes += r_bare.turn_resumes

        case_details_ph.append(
            {
                "id": item["id"],
                "language": loc,
                "voice": f"{item['voice']} ({item['voice_locale']})",
                "bare_recall_pct": bm.term_recall_pct,
                "native_recall_pct": nm.term_recall_pct,
                "biased_recall_pct": pm.term_recall_pct,
                "stacked_recall_pct": sm.term_recall_pct,
                "delta_recall_pct": round(pm.term_recall_pct - bm.term_recall_pct, 2),
                "rerank_ms": ph_res.elapsed_ms,
                "false_positives": pm.false_positives,
            }
        )
        case_details_nat.append(
            {
                "id": item["id"],
                "language": loc,
                "voice": f"{item['voice']} ({item['voice_locale']})",
                "bare_recall_pct": bm.term_recall_pct,
                "biased_recall_pct": nm.term_recall_pct,
                "delta_recall_pct": round(nm.term_recall_pct - bm.term_recall_pct, 2),
                "false_positives": nm.false_positives,
            }
        )

    print(f"[{engine_id}] Running {len(gsr_wavs)} CC0 non-speech GSREval probes...", flush=True)
    gsr_texts: list[str] = []
    gsr_map: dict[str, str] = {}
    for p in gsr_wavs:
        if is_flux:
            r_gsr = await stream_clip_deepgram_flux(
                api_key, p, model=model_version, idle_timeout_sec=5.0
            )
        else:
            r_gsr = await stream_clip_deepgram_nova3(
                api_key, p, locale="en", idle_timeout_sec=5.0
            )
        gsr_texts.append(r_gsr.final_text)
        gsr_map[p.name] = r_gsr.final_text
    gsr_report = evaluate_gsr_non_speech(gsr_texts)
    gsr_report["probe_outputs"] = gsr_map

    bare_recall = round((bare_hits / target_total) * 100.0, 2)
    native_recall = round((native_hits / target_total) * 100.0, 2)
    biased_recall = round((biased_hits / target_total) * 100.0, 2)
    stacked_recall = round((stacked_hits / target_total) * 100.0, 2)
    delta_nat = round(native_recall - bare_recall, 2)
    delta_ph = round(biased_recall - bare_recall, 2)
    rerank_sum = summarize_latencies(rerank_lats)
    ttft_sum = summarize_latencies(ttfts)
    ttfs_sum = summarize_latencies(ttfss)
    nat_lat_delta = max(
        0.0,
        round(summarize_latencies(deck_nat_lats).p95_ms - summarize_latencies(deck_bare_lats).p95_ms, 2),
    )
    rtfx = round(dur_total / wall_total, 2) if wall_total > 0 else 0.0
    rtf = round(wall_total / dur_total, 4) if dur_total > 0 else 0.0
    lang_breakdown = {k: round(sum(v) / len(v), 2) for k, v in sorted(per_lang_mer.items())}

    t1_base: dict[str, Any] = {
        "ttft_ms": ttft_sum.to_dict(),
        "ttfs_ms": ttfs_sum.to_dict(),
    }
    if is_flux:
        fcr_pct = (
            round((total_turn_resumes / total_eager_eots) * 100.0, 2)
            if total_eager_eots > 0
            else 0.0
        )
        t1_base["eot"] = {
            "eager_eot_events": total_eager_eots,
            "turn_resumed_false_cutoffs": total_turn_resumes,
            "false_cutoff_rate_pct": fcr_pct,
        }

    t2_common: dict[str, Any] = {
        "corpus": "google/fleurs (CC-BY-4.0 human speech)",
        "clips": len(fleurs_items),
        "languages": sorted(per_lang_mer.keys()),
        "per_language_mer_pct": lang_breakdown,
        "mer_pct": round(sum(fleurs_mers) / len(fleurs_mers), 2),
        "chrf_pp": round(sum(fleurs_chrfs) / len(fleurs_chrfs), 2),
        "layer1_pass_rate_pct": round((l1_pass / len(fleurs_items)) * 100.0, 2),
    }
    if extra_note:
        t2_common["scope_note"] = extra_note

    t4_common = {
        "flicker_rate_pct": summarize_latencies(flickers).p50_ms,
        "normalized_edit_churn": summarize_latencies(churns).p50_ms,
    }
    t5_common = {
        "device": f"Cloud WebSocket Deepgram {'/v2/listen' if is_flux else '/v1/listen'} (client: Apple M2 Pro)",
        "audio_duration_sec": round(dur_total, 2),
        "peak_rss_mb": 0.0,
        "rtf": rtf,
        "rtfx": rtfx,
    }

    # 1. Bare
    sc_bare = build_scorecard(
        run_id=f"{args.run_date}-{dir_slug}-bare",
        adapter_id=engine_id,
        model_version=model_version,
        mode="cloud",
        transport="direct-ws",
        license_tag="proprietary",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="deepgram-global-ws",
        tracks={
            "track1_latency": t1_base,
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
    write_scorecard_bundle(sc_bare, args.out_root / f"{args.run_date}-{dir_slug}-cloud")

    # 2. Native keyterm
    sc_nat = build_scorecard(
        run_id=f"{args.run_date}-{dir_slug}-native-hw",
        adapter_id=f"{engine_id}+native-hotwords",
        model_version=f"{model_version}+keyterm-30",
        mode="cloud",
        transport="direct-ws",
        license_tag="proprietary",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="deepgram-global-ws",
        tracks={
            "track1_latency": {
                **t1_base,
                "ttfs_ms": summarize_latencies(deck_nat_lats).to_dict(),
            },
            "track2_accuracy": t2_common,
            "track3_hotwords": {
                "audio_source": "macos-say-multi-accent-16khz (Deck-30 v1)",
                "clips": len(deck30_items),
                "target_total": target_total,
                "bare_hits": bare_hits,
                "biased_hits": native_hits,
                "bare_recall_pct": bare_recall,
                "biased_recall_pct": native_recall,
                "delta_recall_pct": delta_nat,
                "delta_latency_ms": nat_lat_delta,
                "false_positives": native_fp,
                "stacked_native_plus_phonetic_recall_pct": stacked_recall,
                "stacked_false_positives": stacked_fp,
                "meets_hypothesis_gate": (delta_nat >= 30.0)
                and (nat_lat_delta <= 80.0)
                and (native_fp <= 2),
                "cases": case_details_nat,
            },
            "track4_flicker": t4_common,
            "track5_hardware": t5_common,
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_nat, args.out_root / f"{args.run_date}-{dir_slug}-native-hw-cloud")

    # 3. +Phonetic
    sc_ph = build_scorecard(
        run_id=f"{args.run_date}-{dir_slug}-phonetic",
        adapter_id=f"{engine_id}+phonetic-deck30",
        model_version=f"{model_version}+utterbench-phonetic-v0.1",
        mode="hybrid",
        transport="direct-ws",
        license_tag="proprietary+Apache-2.0",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="deepgram-global-ws",
        tracks={
            "track1_latency": {
                **t1_base,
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
                "stacked_native_plus_phonetic_recall_pct": stacked_recall,
                "stacked_false_positives": stacked_fp,
                "meets_hypothesis_gate": (delta_ph >= 30.0)
                and (rerank_sum.p95_ms <= 80.0)
                and (biased_fp <= 2),
                "cases": case_details_ph,
            },
            "track4_flicker": t4_common,
            "track5_hardware": t5_common,
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_ph, args.out_root / f"{args.run_date}-{dir_slug}-phonetic-cloud")

    print(
        f"[{engine_id}] DONE | FLEURS MER={t2_common['mer_pct']}% (chrF++={t2_common['chrf_pp']}, langs={lang_breakdown}) | "
        f"TTFT P50={ttft_sum.p50_ms}ms TTFS P95={ttfs_sum.p95_ms}ms | "
        f"Flicker={t4_common['flicker_rate_pct']}% | "
        f"Deck-30 Bare={bare_recall}% | Native keyterm={native_recall}% ({delta_nat:+.2f}%, FP={native_fp}) | "
        f"+Phonetic={biased_recall}% ({delta_ph:+.2f}%, P95 +{rerank_sum.p95_ms}ms, FP={biased_fp}) | "
        f"Stacked={stacked_recall}% (FP={stacked_fp}) | GSR HTR={gsr_report['htr_pct']}%",
        flush=True,
    )


async def run_all(args: argparse.Namespace) -> None:
    _load_dotenv(REPO_ROOT / ".env")
    api_key = os.environ.get("DEEPGRAM_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("DEEPGRAM_API_KEY unset in .env or environment.")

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

    fleurs_en = [x for x in fleurs_items if x["language"] == "en"]
    deck30_en = [x for x in deck30_items if x["language"] == "en"]

    targets = set(args.only.split(",")) if args.only else {"nova3", "flux"}
    tasks = []
    if "nova3" in targets:
        tasks.append(
            run_engine_suite(
                engine_id="deepgram-nova-3",
                model_version="nova-3",
                dir_slug="deepgram-nova-3",
                api_key=api_key,
                args=args,
                fleurs_items=fleurs_items,
                deck30_items=deck30_items,
                gsr_wavs=gsr_wavs,
                manifest_hash=manifest_hash,
                is_flux=False,
            )
        )
    if "flux" in targets:
        tasks.append(
            run_engine_suite(
                engine_id="deepgram-flux",
                model_version="flux-general-en",
                dir_slug="deepgram-flux",
                api_key=api_key,
                args=args,
                fleurs_items=fleurs_en,
                deck30_items=deck30_en,
                gsr_wavs=gsr_wavs,
                manifest_hash=manifest_hash,
                is_flux=True,
                extra_note="English-only Track 2/3 slice (flux-general-en); flux-general-multi does not currently support Mandarin.",
            )
        )
    await asyncio.gather(*tasks)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path("/tmp/utterbench-bench-data"))
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "results/runs")
    ap.add_argument("--run-date", default="2026-12-31")
    ap.add_argument("--only", default="", help="Comma-separated subset: nova3,flux")
    args = ap.parse_args()
    asyncio.run(run_all(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
