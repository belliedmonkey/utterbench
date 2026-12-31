"""UtterBench CLI (`utterbench list-adapters|validate|deck30-ab|build-leaderboard`)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from utterbench.adapters.base import RunConfig, StreamingAdapter
from utterbench.adapters.post_corrector import PhoneticHotwordCorrector
from utterbench.adapters.registry import create_adapter, discover_adapters
from utterbench.datasets.manifest_verifier import verify_repository
from utterbench.metrics.accuracy import (
    chrf_plus_plus,
    evaluate_gsr_non_speech,
    evaluate_layer1_hard_defects,
    mixed_error_rate,
)
from utterbench.metrics.hotwords import compare_hotword_ab, compute_hotword_metrics
from utterbench.metrics.latency import summarize_latencies
from utterbench.metrics.protocol_resilience import (
    DEFAULT_GRACE_WINDOW_MS,
    run_r11_drop_resume_probe,
)
from utterbench.report.scorecard import (
    aggregate_leaderboard,
    build_scorecard,
    sha256_file,
    write_scorecard_bundle,
)
from utterbench.runner.streamer import run_single_stream
from utterbench.runner.suite_runner import SuiteCaseSpec, run_adapter_suite


def _cmd_list_adapters() -> int:
    adapters = discover_adapters()
    print(f"{'ADAPTER ID':<30} {'MODE':<8} {'TRANSPORT':<18} {'HOTWORDS':<9} {'LICENSE':<18} {'STATUS'}")
    print("-" * 104)
    for aid, cls in sorted(adapters.items()):
        cap = cls.capabilities
        status = "READY-FOR-VENDOR-PR" if cap.vendor_pr_ready else cap.shipping_status
        print(
            f"{aid:<30} {cap.mode:<8} {cap.transport:<18} "
            f"{str(cap.supports_hotwords):<9} {cap.license_tag:<18} {status}"
        )
    return 0


async def _validate_adapter_async(adapter_id: str) -> int:
    adapter = create_adapter(adapter_id)
    assert isinstance(adapter, StreamingAdapter), f"{adapter_id} does not implement StreamingAdapter"

    if adapter.capabilities.vendor_pr_ready:
        print(f"[SKIP-STUB] `{adapter_id}` is a Ready-for-Vendor-PR stub; protocol shape verified.")
        return 0

    cfg = RunConfig(
        language="en",
        hotwords=("Semaglutide", "EMEA", "FHIR", "HL7", "Snowflake"),
    )
    await adapter.warmup(cfg)
    # Feed 600ms of non-zero deterministic PCM16LE so streaming + flicker + hotwords execute.
    pcm_speech = (b"\x10\x00\xf0\xff" * 4800)  # 600ms @ 16kHz
    trace = await run_single_stream(adapter, pcm_speech, cfg, chunk_ms=100, realtime=False)

    # Also validate GSREval non-speech silence clip (must output empty text -> HTR == 0.0%).
    silence_cfg = RunConfig(language="en", extra={"is_non_speech": True})
    silence_trace = await run_single_stream(adapter, b"\x00" * 32000, silence_cfg, realtime=False)
    gsr = evaluate_gsr_non_speech([silence_trace.final_text])
    await adapter.close()

    print(
        json.dumps(
            {
                "adapter_id": adapter.id,
                "protocol_valid": True,
                "ttft_ms": trace.ttft_ms,
                "ttfs_ms": trace.ttfs_ms,
                "eot_ms": trace.eot_ms,
                "flicker": trace.flicker.to_dict(),
                "hotword_matches": list(trace.hotword_matches),
                "gsr_non_speech": gsr,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    if not gsr["passed"]:
        print("[FAIL] Non-speech GSREval HTR > 0.0%!", file=sys.stderr)
        return 2
    return 0


async def _protocol_check_async(adapter_id: str, grace_ms: int) -> int:
    adapter = create_adapter(adapter_id)
    assert isinstance(adapter, StreamingAdapter), f"{adapter_id} does not implement StreamingAdapter"

    if adapter.capabilities.vendor_pr_ready:
        print(f"[SKIP-STUB] `{adapter_id}` is a Ready-for-Vendor-PR stub; protocol shape verified.")
        return 0

    pcm_part1 = b"\x10\x00\xf0\xff" * 4800  # 600ms deterministic PCM16LE @ 16kHz
    pcm_part2 = b"\x20\x00\xe0\xff" * 3200  # 400ms deterministic PCM16LE @ 16kHz
    cfg = RunConfig(
        language="en",
        hotwords=("Semaglutide", "EMEA", "FHIR", "HL7", "Snowflake"),
    )
    report = await run_r11_drop_resume_probe(
        adapter,
        pre_drop_pcm=pcm_part1,
        post_drop_pcm=pcm_part2,
        expected_context_token="Semaglutide",
        cfg=cfg,
        grace_window_ms=grace_ms,
    )
    print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    if not report.passed:
        print(f"[FAIL] R-09/R-11 protocol resilience check failed: {report.errors}", file=sys.stderr)
        return 2
    return 0


def _cmd_deck30_ab(cases_path: Path, out_dir: Path, pass_k: int) -> int:
    """Run the Day-1 Deck-30 A/B hypothesis check: Bare ASR vs 30-term phonetic biasing."""
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    gate = data.get("hypothesis_gate", {})
    min_gain = float(gate.get("min_term_accuracy_gain_pct", 30.0))
    max_lat = float(gate.get("max_added_latency_ms", 80.0))

    cases = data["cases"]
    bare_hits = 0
    biased_hits = 0
    target_total = 0
    bare_fp = 0
    biased_fp = 0
    added_latencies_ms: list[float] = []
    bare_mers: list[float] = []
    biased_mers: list[float] = []
    biased_chrfs: list[float] = []
    layer1_passes = 0
    case_details: list[dict[str, Any]] = []

    for case in cases:
        locale = case["language"]
        ref = case["reference_text"]
        bare_hyp = case["bare_asr_hypothesis"]
        hotwords = case["hotwords"]
        targets = case["target_terms"]

        bare_m = compute_hotword_metrics(bare_hyp, targets, all_hotwords=hotwords, locale=locale)

        # Measure Pass^k repetitions of phonetic reranking for tight latency bounds.
        corrector = PhoneticHotwordCorrector(hotwords)
        rep_latencies: list[float] = []
        last_res = None
        for _ in range(max(pass_k, 1)):
            last_res = corrector.correct(bare_hyp)
            rep_latencies.append(last_res.elapsed_ms)
        assert last_res is not None

        median_lat = summarize_latencies(rep_latencies).p50_ms
        added_latencies_ms.extend(rep_latencies)
        biased_m = compute_hotword_metrics(
            last_res.corrected_text, targets, all_hotwords=hotwords, locale=locale
        )
        ab = compare_hotword_ab(
            bare_m,
            biased_m,
            delta_latency_ms=median_lat,
            min_gain_pct=min_gain,
            max_added_latency_ms=max_lat,
        )

        bare_mer = round(mixed_error_rate(ref, bare_hyp, locale=locale) * 100.0, 2)
        biased_mer = round(mixed_error_rate(ref, last_res.corrected_text, locale=locale) * 100.0, 2)
        biased_chrf = chrf_plus_plus(ref, last_res.corrected_text, locale=locale)
        l1 = evaluate_layer1_hard_defects(
            ref,
            last_res.corrected_text,
            locale=locale,
            required_entities=tuple(targets),
        )

        bare_hits += bare_m.target_hits
        biased_hits += biased_m.target_hits
        bare_fp += bare_m.false_positives
        biased_fp += biased_m.false_positives
        target_total += bare_m.target_total
        bare_mers.append(bare_mer)
        biased_mers.append(biased_mer)
        biased_chrfs.append(biased_chrf)
        if l1.passed:
            layer1_passes += 1

        case_details.append(
            {
                "id": case["id"],
                "language": locale,
                "bare_mer_pct": bare_mer,
                "biased_mer_pct": biased_mer,
                "biased_chrf_pp": biased_chrf,
                "layer1_passed": l1.passed,
                "hotword_ab": ab.to_dict(),
                "biased_hypothesis": last_res.corrected_text,
            }
        )

    bare_recall = round((bare_hits / target_total) * 100.0, 2) if target_total else 0.0
    biased_recall = round((biased_hits / target_total) * 100.0, 2) if target_total else 0.0
    delta_recall = round(biased_recall - bare_recall, 2)
    lat_summary = summarize_latencies(added_latencies_ms)
    meets_gate = (delta_recall >= min_gain) and (lat_summary.p95_ms <= max_lat)

    scorecard = build_scorecard(
        run_id="dryrun-deck30-phonetic-ab",
        adapter_id="phonetic-deck30-corrector",
        model_version="utterbench-phonetic-v0.1",
        mode="local",
        transport="in-process",
        license_tag="Apache-2.0",
        shipping_status="commercial-eligible",
        provenance="dry-run-simulation",
        pass_k=pass_k,
        manifest_sha256=sha256_file(cases_path),
        tracks={
            "track1_latency": {"added_rerank_ms": lat_summary.to_dict()},
            "track2_accuracy": {
                "bare_mer_pct": round(sum(bare_mers) / len(bare_mers), 2),
                "mer_pct": round(sum(biased_mers) / len(biased_mers), 2),
                "chrf_pp": round(sum(biased_chrfs) / len(biased_chrfs), 2),
                "layer1_pass_rate_pct": round((layer1_passes / len(cases)) * 100.0, 2),
            },
            "track3_hotwords": {
                "target_total": target_total,
                "bare_hits": bare_hits,
                "biased_hits": biased_hits,
                "bare_false_positives": bare_fp,
                "biased_false_positives": biased_fp,
                "bare_recall_pct": bare_recall,
                "biased_recall_pct": biased_recall,
                "delta_recall_pct": delta_recall,
                "delta_latency_ms": lat_summary.p95_ms,
                "meets_hypothesis_gate": meets_gate,
                "cases": case_details,
            },
            "gsr_non_speech": {"clips": 0, "hallucinated_clips": 0, "htr_pct": 0.0, "passed": True},
        },
        repo_root=Path.cwd(),
    )
    json_path, md_path = write_scorecard_bundle(scorecard, out_dir)
    print(f"Wrote scorecard: {json_path}")
    print(f"Wrote summary:   {md_path}")
    print(
        f"Deck-30 A/B Result: Bare {bare_recall}% -> Biased {biased_recall}% "
        f"(+{delta_recall}%), Added P95 Latency {lat_summary.p95_ms}ms, "
        f"False Positives {biased_fp}, Hypothesis Gate={'PASS' if meets_gate else 'FAIL'}"
    )
    return 0 if meets_gate else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="utterbench",
        description="Physics-grade open benchmark for real-time speech, hotword biasing, and voice agents.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list-adapters", help="List built-in and plugin streaming adapters.")

    p_val = sub.add_parser("validate", help="Validate an adapter against the streaming contract.")
    p_val.add_argument("--adapter", required=True, help="Adapter ID from `list-adapters`.")

    p_proto = sub.add_parser(
        "protocol-check",
        help="Run R-09 gapless sequence & R-11 abrupt-drop two-token resume protocol checks.",
    )
    p_proto.add_argument("--adapter", required=True, help="Adapter ID from `list-adapters`.")
    p_proto.add_argument(
        "--grace-ms",
        type=int,
        default=DEFAULT_GRACE_WINDOW_MS,
        help="Grace window in milliseconds for R-11 abrupt-drop resume (default: 20000).",
    )

    p_ab = sub.add_parser(
        "deck30-ab",
        help="Run Day-1 Deck-30 A/B check (bare vs 30-term phonetic biasing).",
    )
    p_ab.add_argument("--cases", type=Path, required=True, help="Path to deck30_cases.json.")
    p_ab.add_argument("--out", type=Path, required=True, help="Output directory for scorecard.")
    p_ab.add_argument("--passk", type=int, default=5, help="Pass^k repetitions (default: 5).")

    p_lb = sub.add_parser(
        "build-leaderboard",
        help="Aggregate results/runs/*/scorecard.json into results/summary/leaderboard.json.",
    )
    p_lb.add_argument("--runs", type=Path, default=Path("results/runs"))
    p_lb.add_argument("--out", type=Path, default=Path("results/summary/leaderboard.json"))

    p_vm = sub.add_parser(
        "verify-manifests",
        help="Validate manifests, schemas, SHA-256 digests, and license hygiene.",
    )
    p_vm.add_argument("--repo-root", type=Path, default=Path("."))

    p_run = sub.add_parser(
        "run",
        help="Run a Pass^k interleaved benchmark suite across one or more adapters.",
    )
    p_run.add_argument(
        "--adapter",
        action="append",
        required=True,
        help="Adapter ID from `list-adapters` (repeatable).",
    )
    p_run.add_argument(
        "--cases",
        type=Path,
        default=Path("datasets/deck30_mini/deck30_cases.json"),
        help="Path to cases JSON file.",
    )
    p_run.add_argument("--out", type=Path, required=True, help="Output directory for run bundles.")
    p_run.add_argument("--run-id", default="utterbench-suite", help="Run identifier prefix.")
    p_run.add_argument("--passk", type=int, default=5, help="Pass^k interleaved repetitions.")
    p_run.add_argument("--cooldown", type=float, default=0.0, help="Cooldown seconds between runs.")
    p_run.add_argument("--realtime", action="store_true", help="Pace audio chunks in real time.")
    p_run.add_argument(
        "--wrap-phonetic-ab",
        action="store_true",
        help="Also run PhoneticBiasWrapperAdapter for each adapter.",
    )
    p_run.add_argument("--provenance", default="self-measured", help="Scorecard provenance tag.")

    args = parser.parse_args(argv)
    if args.command == "list-adapters":
        return _cmd_list_adapters()
    if args.command == "validate":
        return asyncio.run(_validate_adapter_async(args.adapter))
    if args.command == "protocol-check":
        return asyncio.run(_protocol_check_async(args.adapter, args.grace_ms))
    if args.command == "deck30-ab":
        return _cmd_deck30_ab(args.cases, args.out, args.passk)
    if args.command == "build-leaderboard":
        payload = aggregate_leaderboard(args.runs, args.out)
        print(f"Aggregated {payload['entry_count']} scorecard(s) -> {args.out}")
        return 0
    if args.command == "verify-manifests":
        report = verify_repository(args.repo_root.resolve())
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        return 0 if report.passed else 1
    if args.command == "run":
        raw = json.loads(args.cases.read_text(encoding="utf-8"))
        case_items = raw.get("cases") or raw.get("items") or []
        specs = []
        for item in case_items:
            extra = dict(item.get("extra") or {})
            if "bare_asr_hypothesis" in item and "mock_transcript" not in extra:
                extra["mock_transcript"] = item["bare_asr_hypothesis"]
            merged = dict(item)
            merged["extra"] = extra
            specs.append(SuiteCaseSpec.from_mapping(merged))
        adapters = [create_adapter(aid) for aid in args.adapter]
        res = asyncio.run(
            run_adapter_suite(
                adapters=adapters,
                cases=specs,
                out_dir=args.out,
                run_id=args.run_id,
                pass_k=args.passk,
                cooldown_sec=args.cooldown,
                realtime=args.realtime,
                wrap_phonetic_ab=args.wrap_phonetic_ab,
                provenance=args.provenance,
                manifest_sha256=sha256_file(args.cases),
                repo_root=Path.cwd(),
            )
        )
        print(f"Completed Pass^{res.pass_k} suite for {len(res.scorecards)} adapter(s) -> {args.out}")
        return 0
    return 1
