#!/usr/bin/env python3
"""Run live Qwen3-ASR-Flash-Realtime (DashScope Intl) & ElevenLabs Scribe v2 Realtime (OpenRouter)
benchmarks on the exact same UtterBench suites as local M2 Pro & Gemini Live runs:
  - Track 2: 25 real human speech clips from `google/fleurs` (CC-BY-4.0: en_us, cmn_hans_cn, ja_jp)
  - Track 3: 10 multi-accent Deck-30 clips (Bare vs Native corpus [Qwen3] vs +UtterBench Phonetic)
  - Track 4: Real cloud streaming partial->final caption flicker rate & normalized edit churn
  - GSREval: 3 bundled CC0 non-speech WAV probes (`silence_3s`, `pink_noise_3s`, `room_tone_clicks_3s`)

Loads keys strictly from local `.env` (gitignored); never prints or writes secrets.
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
import uuid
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


async def stream_clip_qwen3_realtime(
    api_key: str,
    ws_base_url: str,
    wav_path: Path,
    model: str = "qwen3-asr-flash-realtime",
    hotwords: list[str] | None = None,
    idle_timeout_sec: float = 8.0,
) -> LiveClipResult:
    pcm, dur_sec = _load_pcm16(wav_path)
    base = ws_base_url.rstrip("/")
    url = f"{base}?model={model}" if "model=" not in base else base
    headers = {
        "Authorization": f"Bearer {api_key}",
        "OpenAI-Beta": "realtime=v1",
    }

    trans_cfg: dict[str, Any] = {}
    if hotwords:
        trans_cfg["corpus"] = {"text": ", ".join(hotwords)}

    sess_update = {
        "event_id": f"evt_{uuid.uuid4().hex[:12]}",
        "type": "session.update",
        "session": {
            "modalities": ["text"],
            "input_audio_format": "pcm",
            "sample_rate": 16000,
            "input_audio_transcription": trans_cfg,
            "turn_detection": {
                "type": "server_vad",
                "threshold": 0.2,
                "silence_duration_ms": 800,
            },
        },
    }

    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=20) as ws:
                await ws.send(json.dumps(sess_update))
                # Wait briefly for session.created / session.updated
                t0 = time.perf_counter_ns()

                async def _sender() -> None:
                    chunk_bytes = 6400  # 200ms @ 16kHz PCM16LE
                    for off in range(0, len(pcm), chunk_bytes):
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "input_audio_buffer.append",
                                    "audio": base64.b64encode(pcm[off : off + chunk_bytes]).decode(
                                        "ascii"
                                    ),
                                }
                            )
                        )
                        await asyncio.sleep(0.03)
                    # 1.0s trailing silence so server_vad commits the final segment cleanly
                    silence_b64 = base64.b64encode(b"\x00" * 6400).decode("ascii")
                    for _ in range(5):
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "input_audio_buffer.append",
                                    "audio": silence_b64,
                                }
                            )
                        )
                        await asyncio.sleep(0.03)
                    await ws.send(json.dumps({"type": "session.finish"}))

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
                        except asyncio.TimeoutError:
                            break
                        msg = json.loads(raw)
                        ev_type = str(msg.get("type") or "")
                        if ev_type == "conversation.item.input_audio_transcription.text":
                            live = f"{msg.get('text') or ''}{msg.get('stash') or ''}".strip()
                            if live:
                                if ttft_ms is None:
                                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                                cur_partials.append(live)
                        elif ev_type == "conversation.item.input_audio_transcription.completed":
                            tr = str(msg.get("transcript") or "").strip()
                            if tr:
                                if ttft_ms is None:
                                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                                finals.append(tr)
                                fl = compute_flicker_metrics(cur_partials, tr)
                                turn_flickers.append(fl.flicker_rate_pct)
                                turn_churns.append(fl.normalized_edit_churn)
                            cur_partials = []
                        elif ev_type in {"session.finished", "error"}:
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
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
    raise RuntimeError(f"qwen3-asr-flash-realtime failed on {wav_path.name}: {last_exc}")


async def stream_clip_openrouter_scribe(
    api_key: str,
    wav_path: Path,
    model: str = "elevenlabs/scribe-v2-realtime",
    idle_timeout_sec: float = 8.0,
) -> LiveClipResult:
    pcm, dur_sec = _load_pcm16(wav_path)
    url = f"wss://openrouter.ai/api/alpha/realtime?model={model}"
    headers = {"Authorization": f"Bearer {api_key}"}

    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=20) as ws:
                _ = await asyncio.wait_for(ws.recv(), timeout=10.0)  # session_started
                t0 = time.perf_counter_ns()
                commit_sent = asyncio.Event()

                async def _sender() -> None:
                    chunk_bytes = 6400  # 200ms
                    offsets = list(range(0, len(pcm), chunk_bytes))
                    for idx, off in enumerate(offsets):
                        is_last = idx == len(offsets) - 1
                        await ws.send(
                            json.dumps(
                                {
                                    "message_type": "input_audio_chunk",
                                    "audio_base_64": base64.b64encode(
                                        pcm[off : off + chunk_bytes]
                                    ).decode("ascii"),
                                    "commit": is_last,
                                    "sample_rate": 16000,
                                }
                            )
                        )
                        if is_last:
                            commit_sent.set()
                        else:
                            await asyncio.sleep(0.03)

                sender_task = asyncio.create_task(_sender())
                ttft_ms: float | None = None
                partials: list[str] = []
                finals: list[str] = []

                try:
                    while True:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=idle_timeout_sec)
                        except asyncio.TimeoutError:
                            break
                        msg = json.loads(raw)
                        mt = str(msg.get("message_type") or "")
                        txt = str(msg.get("text") or "").strip()
                        if mt == "partial_transcript" and txt:
                            if ttft_ms is None:
                                ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                            partials.append(txt)
                        elif mt in {"committed_transcript", "committed_transcript_with_timestamps"}:
                            if txt:
                                if ttft_ms is None:
                                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                                finals.append(txt)
                            if commit_sent.is_set():
                                break
                        elif "error" in mt:
                            break
                finally:
                    sender_task.cancel()

                ttfs_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                final_text = " ".join(finals).strip() or (partials[-1] if partials else "")
                fl = compute_flicker_metrics(partials, final_text)
                return LiveClipResult(
                    final_text=final_text,
                    ttft_ms=ttft_ms,
                    ttfs_ms=ttfs_ms,
                    audio_dur_sec=dur_sec,
                    flicker_rate_pct=fl.flicker_rate_pct,
                    edit_churn=fl.normalized_edit_churn,
                )
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
    raise RuntimeError(f"openrouter {model} failed on {wav_path.name}: {last_exc}")


async def run_qwen3_suite(
    args: argparse.Namespace,
    fleurs_items: list[dict[str, Any]],
    deck30_items: list[dict[str, Any]],
    gsr_wavs: list[Path],
    manifest_hash: str,
) -> None:
    api_key = os.environ.get("DASHSCOPE_API_KEY", "").strip()
    if not api_key:
        print("[Qwen3 Realtime] DASHSCOPE_API_KEY missing; skipping.")
        return
    ws_base = os.environ.get(
        "DASHSCOPE_WS_URL", "wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime"
    )
    model = "qwen3-asr-flash-realtime"

    print(f"[Qwen3 Realtime] Running {len(fleurs_items)} real human FLEURS clips...")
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
        res = await stream_clip_qwen3_realtime(api_key, ws_base, Path(item["audio_path"]), model=model)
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

    print(f"[Qwen3 Realtime] Running {len(deck30_items)} Deck-30 clips (Bare & Native corpus)...")
    bare_hits = native_hits = biased_hits = stacked_hits = 0
    bare_fp = native_fp = biased_fp = stacked_fp = 0
    target_total = 0
    rerank_lats: list[float] = []
    deck_bare_lats: list[float] = []
    deck_nat_lats: list[float] = []
    case_details: list[dict[str, Any]] = []

    for item in deck30_items:
        loc = item["language"]
        hw = item["hotwords"]
        targets = item["target_terms"]

        r_bare = await stream_clip_qwen3_realtime(api_key, ws_base, Path(item["wav_path"]), model=model)
        r_nat = await stream_clip_qwen3_realtime(
            api_key, ws_base, Path(item["wav_path"]), model=model, hotwords=hw
        )
        bm = compute_hotword_metrics(r_bare.final_text, targets, all_hotwords=hw, locale=loc)
        nm = compute_hotword_metrics(r_nat.final_text, targets, all_hotwords=hw, locale=loc)

        corrector = PhoneticHotwordCorrector(hw)
        ph_res = corrector.correct(r_bare.final_text)
        pm = compute_hotword_metrics(ph_res.corrected_text, targets, all_hotwords=hw, locale=loc)

        # Also check stacked native+phonetic for engineering insight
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

        case_details.append(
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

    print(f"[Qwen3 Realtime] Running {len(gsr_wavs)} CC0 non-speech GSREval probes...")
    gsr_texts: list[str] = []
    gsr_map: dict[str, str] = {}
    for p in gsr_wavs:
        r_gsr = await stream_clip_qwen3_realtime(api_key, ws_base, p, model=model, idle_timeout_sec=4.0)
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
        "device": "Cloud WebSocket DashScope Intl (client: Apple M2 Pro)",
        "audio_duration_sec": round(dur_total, 2),
        "peak_rss_mb": 0.0,
        "rtf": rtf,
        "rtfx": rtfx,
    }

    sc_bare = build_scorecard(
        run_id=f"{args.run_date}-qwen3-asr-flash-realtime-bare",
        adapter_id="qwen-realtime",
        model_version="qwen3-asr-flash-realtime",
        mode="cloud",
        transport="direct-ws",
        license_tag="proprietary",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="ap-southeast-1",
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
    write_scorecard_bundle(sc_bare, args.out_root / f"{args.run_date}-qwen3-asr-realtime-cloud")

    nat_lat_delta = round(
        max(summarize_latencies(deck_nat_lats).p95_ms - summarize_latencies(deck_bare_lats).p95_ms, 0.0),
        2,
    )
    sc_nat = build_scorecard(
        run_id=f"{args.run_date}-qwen3-asr-flash-realtime-native-hw",
        adapter_id="qwen-realtime+native-hotwords",
        model_version="qwen3-asr-flash-realtime+corpus",
        mode="cloud",
        transport="direct-ws",
        license_tag="proprietary",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="ap-southeast-1",
        tracks={
            "track1_latency": {"ttft_ms": ttft_sum.to_dict(), "ttfs_ms": ttfs_sum.to_dict()},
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
                "term_precision_pct": round((native_hits / (native_hits + native_fp)) * 100.0, 2)
                if (native_hits + native_fp) > 0
                else 0.0,
                "meets_hypothesis_gate": (delta_nat >= 30.0)
                and (nat_lat_delta <= 80.0)
                and (native_fp <= 2),
                "stacked_with_phonetic_recall_pct": stacked_recall,
                "stacked_with_phonetic_fp": stacked_fp,
            },
            "track4_flicker": t4_common,
            "track5_hardware": t5_common,
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_nat, args.out_root / f"{args.run_date}-qwen3-asr-realtime-native-hw-cloud")

    sc_ph = build_scorecard(
        run_id=f"{args.run_date}-qwen3-asr-flash-realtime-phonetic",
        adapter_id="qwen-realtime+phonetic-deck30",
        model_version="qwen3-asr-flash-realtime+utterbench-phonetic-v0.1",
        mode="hybrid",
        transport="direct-ws",
        license_tag="proprietary+Apache-2.0",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="ap-southeast-1",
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
    write_scorecard_bundle(sc_ph, args.out_root / f"{args.run_date}-qwen3-asr-realtime-phonetic-cloud")

    print(
        f"[qwen3-asr-flash-realtime] FLEURS MER={t2_common['mer_pct']}% (langs={lang_breakdown}) | "
        f"TTFT P50={ttft_sum.p50_ms}ms | Flicker={t4_common['flicker_rate_pct']}% (churn={t4_common['normalized_edit_churn']}) | "
        f"Deck-30 Bare={bare_recall}% | Native={native_recall}% ({delta_nat:+.2f}%, Δlat={nat_lat_delta}ms, FP={native_fp}) | "
        f"Phonetic={biased_recall}% ({delta_ph:+.2f}%, P95 +{rerank_sum.p95_ms}ms, FP={biased_fp}) | "
        f"Native+Phonetic={stacked_recall}% (FP={stacked_fp}) | GSR HTR={gsr_report['htr_pct']}%"
    )


async def run_openrouter_scribe_suite(
    args: argparse.Namespace,
    fleurs_items: list[dict[str, Any]],
    deck30_items: list[dict[str, Any]],
    gsr_wavs: list[Path],
    manifest_hash: str,
) -> None:
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        print("[OpenRouter Scribe v2] OPENROUTER_API_KEY missing; skipping.")
        return
    model = "elevenlabs/scribe-v2-realtime"

    print(f"[OpenRouter Scribe v2] Running {len(fleurs_items)} real human FLEURS clips...")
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
        res = await stream_clip_openrouter_scribe(api_key, Path(item["audio_path"]), model=model)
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

    print(f"[OpenRouter Scribe v2] Running {len(deck30_items)} Deck-30 clips (Bare + Phonetic)...")
    bare_hits = biased_hits = 0
    bare_fp = biased_fp = 0
    target_total = 0
    rerank_lats: list[float] = []
    case_details: list[dict[str, Any]] = []

    for item in deck30_items:
        loc = item["language"]
        hw = item["hotwords"]
        targets = item["target_terms"]

        r_bare = await stream_clip_openrouter_scribe(api_key, Path(item["wav_path"]), model=model)
        bm = compute_hotword_metrics(r_bare.final_text, targets, all_hotwords=hw, locale=loc)
        ph_res = PhoneticHotwordCorrector(hw).correct(r_bare.final_text)
        pm = compute_hotword_metrics(ph_res.corrected_text, targets, all_hotwords=hw, locale=loc)

        bare_hits += bm.target_hits
        biased_hits += pm.target_hits
        bare_fp += bm.false_positives
        biased_fp += pm.false_positives
        target_total += bm.target_total
        rerank_lats.append(ph_res.elapsed_ms)
        flickers.append(r_bare.flicker_rate_pct)
        churns.append(r_bare.edit_churn)

        case_details.append(
            {
                "id": item["id"],
                "language": loc,
                "voice": f"{item['voice']} ({item['voice_locale']})",
                "bare_recall_pct": bm.term_recall_pct,
                "biased_recall_pct": pm.term_recall_pct,
                "delta_recall_pct": round(pm.term_recall_pct - bm.term_recall_pct, 2),
                "rerank_ms": ph_res.elapsed_ms,
                "false_positives": pm.false_positives,
            }
        )

    print(f"[OpenRouter Scribe v2] Running {len(gsr_wavs)} CC0 non-speech GSREval probes...")
    gsr_texts: list[str] = []
    gsr_map: dict[str, str] = {}
    for p in gsr_wavs:
        r_gsr = await stream_clip_openrouter_scribe(api_key, p, model=model, idle_timeout_sec=4.0)
        gsr_texts.append(r_gsr.final_text)
        gsr_map[p.name] = r_gsr.final_text
    gsr_report = evaluate_gsr_non_speech(gsr_texts)
    gsr_report["probe_outputs"] = gsr_map

    bare_recall = round((bare_hits / target_total) * 100.0, 2)
    biased_recall = round((biased_hits / target_total) * 100.0, 2)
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
        "device": "Cloud WebSocket via OpenRouter Proxy (client: Apple M2 Pro)",
        "audio_duration_sec": round(dur_total, 2),
        "peak_rss_mb": 0.0,
        "rtf": rtf,
        "rtfx": rtfx,
    }

    sc_bare = build_scorecard(
        run_id=f"{args.run_date}-openrouter-scribe-v2-bare",
        adapter_id="openrouter-realtime",
        model_version="elevenlabs/scribe-v2-realtime",
        mode="cloud",
        transport="openrouter-proxy",
        license_tag="proprietary",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="openrouter-global",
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
                "native_hotword_note": "OpenRouter realtime endpoint rejects update_keyterms as unsupported.",
            },
            "track4_flicker": t4_common,
            "track5_hardware": t5_common,
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_bare, args.out_root / f"{args.run_date}-openrouter-scribe-v2-cloud")

    sc_ph = build_scorecard(
        run_id=f"{args.run_date}-openrouter-scribe-v2-phonetic",
        adapter_id="openrouter-realtime+phonetic-deck30",
        model_version="elevenlabs/scribe-v2-realtime+utterbench-phonetic-v0.1",
        mode="hybrid",
        transport="openrouter-proxy",
        license_tag="proprietary+Apache-2.0",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="openrouter-global",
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
    write_scorecard_bundle(sc_ph, args.out_root / f"{args.run_date}-openrouter-scribe-v2-phonetic-cloud")

    print(
        f"[elevenlabs/scribe-v2-realtime via OpenRouter] FLEURS MER={t2_common['mer_pct']}% (langs={lang_breakdown}) | "
        f"TTFT P50={ttft_sum.p50_ms}ms | Flicker={t4_common['flicker_rate_pct']}% (churn={t4_common['normalized_edit_churn']}) | "
        f"Deck-30 Bare={bare_recall}% | Phonetic={biased_recall}% ({delta_ph:+.2f}%, P95 +{rerank_sum.p95_ms}ms, FP={biased_fp}) | "
        f"GSR HTR={gsr_report['htr_pct']}%"
    )


async def stream_clip_fish_realtime(
    api_key: str,
    wav_path: Path,
    model: str = "transcribe-stream-2",
    idle_timeout_sec: float = 10.0,
) -> tuple[LiveClipResult, int, int]:
    import msgpack  # type: ignore[import-not-found]

    pcm, dur_sec = _load_pcm16(wav_path)
    url = "wss://api.fish.audio/v1/asr/realtime"
    headers = {"Authorization": f"Bearer {api_key}", "model": model}

    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            async with websockets.connect(url, additional_headers=headers, open_timeout=20) as ws:
                await ws.send(
                    msgpack.packb(
                        {
                            "type": "config",
                            "audio": {
                                "format": "pcm_s16le",
                                "sample_rate": 16000,
                                "channels": 1,
                            },
                            "turn_detection": {"mode": "auto", "eager": True},
                            "results": {"drafts": True, "diarize": False},
                        }
                    )
                )
                t0 = time.perf_counter_ns()

                async def _sender() -> None:
                    chunk_bytes = 3200  # 100ms @ 16kHz PCM16LE
                    for off in range(0, len(pcm), chunk_bytes):
                        await ws.send(
                            msgpack.packb({"type": "audio", "data": pcm[off : off + chunk_bytes]})
                        )
                        await asyncio.sleep(0.03)
                    await ws.send(msgpack.packb({"type": "audio_done"}))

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
                        except asyncio.TimeoutError:
                            break
                        msg = msgpack.unpackb(raw, raw=False) if isinstance(raw, bytes) else {}
                        ev_type = str(msg.get("type") or "")
                        if ev_type == "draft":
                            txt = str(msg.get("text") or "").strip()
                            if txt:
                                if ttft_ms is None:
                                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                                cur_partials.append(txt)
                        elif ev_type == "eager_end_of_turn":
                            eager_eots += 1
                        elif ev_type == "turn_resumed":
                            turn_resumes += 1
                        elif ev_type == "committed":
                            txt = str(msg.get("text") or "").strip()
                            if txt:
                                if ttft_ms is None:
                                    ttft_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
                                finals.append(txt)
                                fl = compute_flicker_metrics(cur_partials, txt)
                                turn_flickers.append(fl.flicker_rate_pct)
                                turn_churns.append(fl.normalized_edit_churn)
                            cur_partials = []
                        elif ev_type in {"session_done", "error"}:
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
                return (
                    LiveClipResult(
                        final_text=final_text,
                        ttft_ms=ttft_ms,
                        ttfs_ms=ttfs_ms,
                        audio_dur_sec=dur_sec,
                        flicker_rate_pct=fl_pct,
                        edit_churn=churn,
                    ),
                    eager_eots,
                    turn_resumes,
                )
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
    raise RuntimeError(f"fish-realtime {model} failed on {wav_path.name}: {last_exc}")


async def run_fish_suite(
    args: argparse.Namespace,
    fleurs_items: list[dict[str, Any]],
    deck30_items: list[dict[str, Any]],
    gsr_wavs: list[Path],
    manifest_hash: str,
) -> None:
    api_key = os.environ.get("FISH_AUDIO_API_KEY", "").strip()
    if not api_key:
        print("[Fish Audio] FISH_AUDIO_API_KEY missing; skipping.")
        return
    model = "transcribe-stream-2"

    print(f"[Fish Audio] Running {len(fleurs_items)} real human FLEURS clips...")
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

    for item in fleurs_items:
        res, eots, resumes = await stream_clip_fish_realtime(
            api_key, Path(item["audio_path"]), model=model
        )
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
        total_eager_eots += eots
        total_turn_resumes += resumes
        dur_total += res.audio_dur_sec
        wall_total += res.ttfs_ms / 1000.0

    print(f"[Fish Audio] Running {len(deck30_items)} Deck-30 clips (Bare + Phonetic)...")
    bare_hits = biased_hits = 0
    bare_fp = biased_fp = 0
    target_total = 0
    rerank_lats: list[float] = []
    case_details: list[dict[str, Any]] = []

    for item in deck30_items:
        loc = item["language"]
        hw = item["hotwords"]
        targets = item["target_terms"]

        r_bare, eots, resumes = await stream_clip_fish_realtime(
            api_key, Path(item["wav_path"]), model=model
        )
        bm = compute_hotword_metrics(r_bare.final_text, targets, all_hotwords=hw, locale=loc)
        ph_res = PhoneticHotwordCorrector(hw).correct(r_bare.final_text)
        pm = compute_hotword_metrics(ph_res.corrected_text, targets, all_hotwords=hw, locale=loc)

        bare_hits += bm.target_hits
        biased_hits += pm.target_hits
        bare_fp += bm.false_positives
        biased_fp += pm.false_positives
        target_total += bm.target_total
        rerank_lats.append(ph_res.elapsed_ms)
        flickers.append(r_bare.flicker_rate_pct)
        churns.append(r_bare.edit_churn)
        total_eager_eots += eots
        total_turn_resumes += resumes

        case_details.append(
            {
                "id": item["id"],
                "language": loc,
                "voice": f"{item['voice']} ({item['voice_locale']})",
                "bare_recall_pct": bm.term_recall_pct,
                "biased_recall_pct": pm.term_recall_pct,
                "delta_recall_pct": round(pm.term_recall_pct - bm.term_recall_pct, 2),
                "rerank_ms": ph_res.elapsed_ms,
                "false_positives": pm.false_positives,
            }
        )

    print(f"[Fish Audio] Running {len(gsr_wavs)} CC0 non-speech GSREval probes...")
    gsr_texts: list[str] = []
    gsr_map: dict[str, str] = {}
    for p in gsr_wavs:
        r_gsr, _, _ = await stream_clip_fish_realtime(api_key, p, model=model, idle_timeout_sec=5.0)
        gsr_texts.append(r_gsr.final_text)
        gsr_map[p.name] = r_gsr.final_text
    gsr_report = evaluate_gsr_non_speech(gsr_texts)
    gsr_report["probe_outputs"] = gsr_map

    bare_recall = round((bare_hits / target_total) * 100.0, 2)
    biased_recall = round((biased_hits / target_total) * 100.0, 2)
    delta_ph = round(biased_recall - bare_recall, 2)
    rerank_sum = summarize_latencies(rerank_lats)
    ttft_sum = summarize_latencies(ttfts)
    ttfs_sum = summarize_latencies(ttfss)
    rtfx = round(dur_total / wall_total, 2) if wall_total > 0 else 0.0
    rtf = round(wall_total / dur_total, 4) if dur_total > 0 else 0.0
    lang_breakdown = {k: round(sum(v) / len(v), 2) for k, v in sorted(per_lang_mer.items())}
    fcr_pct = (
        round((total_turn_resumes / total_eager_eots) * 100.0, 2)
        if total_eager_eots > 0
        else 0.0
    )

    t1_eot = {
        "eager_eot_events": total_eager_eots,
        "turn_resumed_false_cutoffs": total_turn_resumes,
        "false_cutoff_rate_pct": fcr_pct,
    }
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
        "device": "Cloud WebSocket Fish Audio MessagePack (client: Apple M2 Pro)",
        "audio_duration_sec": round(dur_total, 2),
        "peak_rss_mb": 0.0,
        "rtf": rtf,
        "rtfx": rtfx,
    }

    sc_bare = build_scorecard(
        run_id=f"{args.run_date}-fish-transcribe-stream-2-bare",
        adapter_id="fish-realtime",
        model_version="transcribe-stream-2",
        mode="cloud",
        transport="direct-ws",
        license_tag="proprietary",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="fish-global-ws",
        tracks={
            "track1_latency": {
                "ttft_ms": ttft_sum.to_dict(),
                "ttfs_ms": ttfs_sum.to_dict(),
                "eot": t1_eot,
            },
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
                "native_hotword_note": "Fish Audio transcribe-stream-2 exposes no native hotword list parameter.",
            },
            "track4_flicker": t4_common,
            "track5_hardware": t5_common,
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_bare, args.out_root / f"{args.run_date}-fish-realtime-cloud")

    sc_ph = build_scorecard(
        run_id=f"{args.run_date}-fish-transcribe-stream-2-phonetic",
        adapter_id="fish-realtime+phonetic-deck30",
        model_version="transcribe-stream-2+utterbench-phonetic-v0.1",
        mode="hybrid",
        transport="direct-ws",
        license_tag="proprietary+Apache-2.0",
        shipping_status="proprietary-api",
        provenance="self-measured",
        pass_k=1,
        manifest_sha256=manifest_hash,
        network_region="fish-global-ws",
        tracks={
            "track1_latency": {
                "ttft_ms": ttft_sum.to_dict(),
                "ttfs_ms": summarize_latencies([x + rerank_sum.p50_ms for x in ttfss]).to_dict(),
                "added_rerank_ms": rerank_sum.to_dict(),
                "eot": t1_eot,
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
                "meets_hypothesis_gate": (delta_ph >= 30.0)
                and (rerank_sum.p95_ms <= 80.0)
                and (biased_fp <= 2),
                "cases": case_details,
            },
            "track4_flicker": t4_common,
            "track5_hardware": t5_common,
            "gsr_non_speech": gsr_report,
        },
        repo_root=REPO_ROOT,
    )
    write_scorecard_bundle(sc_ph, args.out_root / f"{args.run_date}-fish-realtime-phonetic-cloud")

    print(
        f"[fish-audio/transcribe-stream-2] FLEURS MER={t2_common['mer_pct']}% (langs={lang_breakdown}) | "
        f"TTFT P50={ttft_sum.p50_ms}ms | EagerEoT={total_eager_eots} (Resumed={total_turn_resumes}, FCR={fcr_pct}%) | "
        f"Flicker={t4_common['flicker_rate_pct']}% (churn={t4_common['normalized_edit_churn']}) | "
        f"Deck-30 Bare={bare_recall}% | Phonetic={biased_recall}% ({delta_ph:+.2f}%, P95 +{rerank_sum.p95_ms}ms, FP={biased_fp}) | "
        f"GSR HTR={gsr_report['htr_pct']}%"
    )


async def run_all(args: argparse.Namespace) -> None:
    _load_dotenv(REPO_ROOT / ".env")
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

    targets = set(args.only.split(",")) if args.only else {"qwen", "openrouter", "fish"}
    tasks = []
    if "qwen" in targets:
        tasks.append(run_qwen3_suite(args, fleurs_items, deck30_items, gsr_wavs, manifest_hash))
    if "openrouter" in targets:
        tasks.append(
            run_openrouter_scribe_suite(args, fleurs_items, deck30_items, gsr_wavs, manifest_hash)
        )
    if "fish" in targets:
        tasks.append(run_fish_suite(args, fleurs_items, deck30_items, gsr_wavs, manifest_hash))
    await asyncio.gather(*tasks)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path("/tmp/utterbench-bench-data"))
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "results/runs")
    ap.add_argument("--run-date", default="2026-12-30")
    ap.add_argument("--only", default="", help="Comma-separated subset: qwen,openrouter,fish")
    args = ap.parse_args()
    asyncio.run(run_all(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
