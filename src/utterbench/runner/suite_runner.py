"""Reusable Pass^k interleaved suite runner and validated scorecard emitter."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from utterbench.adapters.base import RunConfig, StreamingAdapter
from utterbench.adapters.post_corrector import PhoneticBiasWrapperAdapter
from utterbench.metrics.accuracy import (
    chrf_plus_plus,
    evaluate_gsr_non_speech,
    evaluate_layer1_hard_defects,
    mixed_error_rate,
)
from utterbench.metrics.hardware import capture_process_memory_mb, compute_rtf
from utterbench.metrics.hotwords import HotwordMetrics, compare_hotword_ab, compute_hotword_metrics
from utterbench.metrics.latency import summarize_latencies
from utterbench.report.scorecard import (
    DISQUALIFYING_FINDING_CODES,
    SCHEMA_VERSION,
    build_scorecard,
    normalize_model_id,
    sha256_file,
    write_scorecard_bundle,
)
from utterbench.runner.cooldown import (
    CooldownReport,
    build_interleaved_schedule,
    wait_thermal_cooldown,
)
from utterbench.runner.streamer import StreamRunTrace, load_wav_pcm16le, run_single_stream

_VALID_MODES = frozenset({"local", "cloud", "hybrid"})
_VALID_TRANSPORTS = frozenset(
    {"in-process", "local-stdio", "direct-ws", "openrouter-proxy", "mock"}
)
_VALID_SHIPPING = frozenset(
    {"commercial-eligible", "benchmark-reference-only", "proprietary-api"}
)
_VALID_PROVENANCE = frozenset(
    {"self-measured", "vendor-submitted", "reproduced-by-ci", "dry-run-simulation"}
)
_REQUIRED_SCORECARD_FIELDS = (
    "schema_version",
    "run_id",
    "timestamp_utc",
    "adapter_id",
    "mode",
    "transport",
    "license_tag",
    "provenance",
    "pass_k",
    "hardware_profile",
    "manifest_sha256",
    "tracks",
)


@dataclass(frozen=True)
class SuiteCaseSpec:
    """Single audio/evaluation case consumed by `run_adapter_suite`."""

    case_id: str
    reference_text: str = ""
    language: str = "en"
    pcm16le: bytes | None = None
    audio_path: Path | None = None
    sample_rate_hz: int = 16000
    duration_sec: float = 0.6
    hotwords: tuple[str, ...] = ()
    target_terms: tuple[str, ...] = ()
    required_entities: tuple[str, ...] = ()
    is_non_speech: bool = False
    target_language: str | None = None
    extra: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> SuiteCaseSpec:
        case_id = str(raw.get("case_id") or raw.get("id") or "").strip()
        if not case_id:
            raise ValueError("Suite case mapping must include a non-empty `case_id` or `id`.")
        audio_raw = raw.get("audio_path")
        audio_path = Path(audio_raw) if audio_raw is not None else None
        extra_raw = raw.get("extra")
        extra = dict(extra_raw) if isinstance(extra_raw, Mapping) else {}
        return cls(
            case_id=case_id,
            reference_text=str(raw.get("reference_text") or ""),
            language=str(raw.get("language") or "en"),
            pcm16le=raw.get("pcm16le"),
            audio_path=audio_path,
            sample_rate_hz=int(raw.get("sample_rate_hz") or 16000),
            duration_sec=float(raw.get("duration_sec") or 0.6),
            hotwords=tuple(str(h) for h in (raw.get("hotwords") or ())),
            target_terms=tuple(str(t) for t in (raw.get("target_terms") or ())),
            required_entities=tuple(str(e) for e in (raw.get("required_entities") or ())),
            is_non_speech=bool(raw.get("is_non_speech", False)),
            target_language=(
                str(raw["target_language"]) if raw.get("target_language") is not None else None
            ),
            extra=extra,
        )


@dataclass(frozen=True)
class _ResolvedCase:
    spec: SuiteCaseSpec
    pcm16le: bytes
    sample_rate_hz: int


@dataclass
class _AdapterAccumulator:
    ttft_ms: list[float] = field(default_factory=list)
    ttfs_ms: list[float] = field(default_factory=list)
    eot_ms: list[float] = field(default_factory=list)
    bare_ttfs_ms: list[float] = field(default_factory=list)

    mers_pct: list[float] = field(default_factory=list)
    bare_mers_pct: list[float] = field(default_factory=list)
    chrfs: list[float] = field(default_factory=list)
    layer1_passed: int = 0
    speech_runs: int = 0

    bare_hits: int = 0
    biased_hits: int = 0
    bare_fp: int = 0
    biased_fp: int = 0
    target_total: int = 0
    bare_missed: list[str] = field(default_factory=list)
    biased_missed: list[str] = field(default_factory=list)
    delta_latencies_ms: list[float] = field(default_factory=list)
    per_case_ab: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    flicker_rates: list[float] = field(default_factory=list)
    edit_churns: list[float] = field(default_factory=list)
    revision_counts: list[int] = field(default_factory=list)
    transitions_total: int = 0
    erased_chars_total: int = 0

    peak_rss_mb: float = 0.0
    wall_sec_total: float = 0.0
    audio_duration_sec_total: float = 0.0
    cooldown_reports: list[CooldownReport] = field(default_factory=list)

    non_speech_hypotheses: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SuiteRunResult:
    """Result returned by `run_adapter_suite` containing all scorecards and bundle paths."""

    run_id: str
    pass_k: int
    schedule: tuple[tuple[int, str], ...]
    scorecards: dict[str, dict[str, Any]]
    bundle_paths: dict[str, tuple[Path, Path]]
    cooldown_reports: tuple[CooldownReport, ...]


def validate_scorecard(scorecard: Mapping[str, Any]) -> None:
    """Validate a scorecard dict against `schemas/scorecard.schema.json` (stdlib-only)."""
    missing = [key for key in _REQUIRED_SCORECARD_FIELDS if key not in scorecard]
    if missing:
        raise ValueError(f"Scorecard missing required field(s): {', '.join(missing)}")

    if scorecard["schema_version"] != SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported schema_version `{scorecard['schema_version']}` (expected `{SCHEMA_VERSION}`)."
        )
    if scorecard["mode"] not in _VALID_MODES:
        raise ValueError(f"Invalid scorecard mode `{scorecard['mode']}`.")
    if scorecard["transport"] not in _VALID_TRANSPORTS:
        raise ValueError(f"Invalid scorecard transport `{scorecard['transport']}`.")
    shipping = scorecard.get("shipping_status")
    if shipping is not None and shipping not in _VALID_SHIPPING:
        raise ValueError(f"Invalid shipping_status `{shipping}`.")
    if scorecard["provenance"] not in _VALID_PROVENANCE:
        raise ValueError(f"Invalid provenance `{scorecard['provenance']}`.")

    pass_k = scorecard["pass_k"]
    if isinstance(pass_k, bool) or not isinstance(pass_k, int) or pass_k < 1:
        raise ValueError(f"Invalid pass_k `{pass_k}`; must be an integer >= 1.")

    hw = scorecard["hardware_profile"]
    if not isinstance(hw, Mapping) or not isinstance(hw.get("os"), str) or not isinstance(
        hw.get("arch"), str
    ):
        raise ValueError("Scorecard `hardware_profile` must include string `os` and `arch`.")

    if not isinstance(scorecard["tracks"], Mapping):
        raise ValueError("Scorecard `tracks` must be an object.")

    srv_status = scorecard.get("served_model_status")
    srv_model = scorecard.get("served_model")
    req_model = scorecard.get("model_version")
    findings = scorecard.get("findings")
    if srv_status is not None and srv_status not in {"confirmed", "unconfirmed", "mismatch"}:
        raise ValueError(f"Invalid served_model_status `{srv_status}`.")
    if srv_status == "confirmed":
        if not isinstance(srv_model, str) or not srv_model.strip():
            raise ValueError("served_model_status='confirmed' requires non-empty served_model.")
        if (
            isinstance(req_model, str)
            and req_model.strip()
            and normalize_model_id(srv_model) != normalize_model_id(req_model)
        ):
            raise ValueError(
                f"served_model_status='confirmed' conflicts with requested `{req_model}` vs served `{srv_model}`."
            )
    if srv_status == "mismatch":
        has_mismatch = isinstance(findings, Sequence) and any(
            isinstance(f, Mapping)
            and f.get("code") == "served_model_mismatch"
            and f.get("disqualifying") is True
            for f in findings
        )
        if not has_mismatch:
            raise ValueError(
                "served_model_status='mismatch' requires a disqualifying served_model_mismatch finding."
            )
    if isinstance(findings, Sequence) and not isinstance(findings, (str, bytes)):
        for fobj in findings:
            if not isinstance(fobj, Mapping):
                raise ValueError("Each finding entry must be an object.")
            code = fobj.get("code")
            if code in DISQUALIFYING_FINDING_CODES and fobj.get("disqualifying") is not True:
                raise ValueError(f"Finding `{code}` must mark disqualifying=True.")


def _safe_dirname(name: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z._+\-]+", "-", name.strip())
    return cleaned.strip("-") or "adapter"


def _synthesize_pcm16le(duration_sec: float, sample_rate_hz: int, is_non_speech: bool) -> bytes:
    samples = max(int(round(duration_sec * sample_rate_hz)), 1)
    n_bytes = samples * 2
    if is_non_speech:
        return b"\x00" * n_bytes
    pattern = b"\x10\x00\xf0\xff"
    reps = (n_bytes // len(pattern)) + 1
    return (pattern * reps)[:n_bytes]


def _resolve_case(raw_case: SuiteCaseSpec | Mapping[str, Any]) -> _ResolvedCase:
    spec = (
        raw_case
        if isinstance(raw_case, SuiteCaseSpec)
        else SuiteCaseSpec.from_mapping(raw_case)
    )
    if spec.pcm16le is not None:
        return _ResolvedCase(spec=spec, pcm16le=spec.pcm16le, sample_rate_hz=spec.sample_rate_hz)
    if spec.audio_path is not None:
        pcm, sr, _dur = load_wav_pcm16le(spec.audio_path)
        return _ResolvedCase(spec=spec, pcm16le=pcm, sample_rate_hz=sr)
    pcm = _synthesize_pcm16le(spec.duration_sec, spec.sample_rate_hz, spec.is_non_speech)
    return _ResolvedCase(spec=spec, pcm16le=pcm, sample_rate_hz=spec.sample_rate_hz)


def _compute_cases_sha256(cases: Sequence[_ResolvedCase]) -> str:
    canonical = [
        {
            "case_id": rc.spec.case_id,
            "language": rc.spec.language,
            "reference_text": rc.spec.reference_text,
            "hotwords": list(rc.spec.hotwords),
            "target_terms": list(rc.spec.target_terms),
            "required_entities": list(rc.spec.required_entities),
            "is_non_speech": rc.spec.is_non_speech,
            "sample_rate_hz": rc.sample_rate_hz,
            "pcm_sha256": hashlib.sha256(rc.pcm16le).hexdigest(),
        }
        for rc in cases
    ]
    blob = json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _aggregate_hotword_metrics(
    target_total: int,
    hits: int,
    false_positives: int,
    missed_terms: list[str],
) -> HotwordMetrics:
    recall = (hits / target_total) * 100.0 if target_total > 0 else 0.0
    precision = (hits / (hits + false_positives)) * 100.0 if (hits + false_positives) > 0 else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    unique_missed = tuple(dict.fromkeys(missed_terms))
    return HotwordMetrics(
        target_total=target_total,
        target_hits=hits,
        false_positives=false_positives,
        term_recall_pct=round(recall, 2),
        term_precision_pct=round(precision, 2),
        term_f1_pct=round(f1, 2),
        missed_terms=unique_missed,
    )


def _record_hardware_trace(acc: _AdapterAccumulator, trace: StreamRunTrace) -> None:
    acc.peak_rss_mb = max(acc.peak_rss_mb, trace.peak_rss_mb)
    acc.wall_sec_total += trace.wall_sec
    acc.audio_duration_sec_total += trace.audio_duration_sec


def _build_adapter_tracks(
    acc: _AdapterAccumulator,
    *,
    cooldown_sec: float,
    min_gain_pct: float,
    max_added_latency_ms: float,
) -> dict[str, Any]:
    track1: dict[str, Any] = {
        "ttft_ms": summarize_latencies(acc.ttft_ms).to_dict(),
        "ttfs_ms": summarize_latencies(acc.ttfs_ms).to_dict(),
        "eot_ms": summarize_latencies(acc.eot_ms).to_dict(),
    }
    if acc.bare_ttfs_ms:
        track1["bare_ttfs_ms"] = summarize_latencies(acc.bare_ttfs_ms).to_dict()

    if acc.speech_runs > 0:
        mer_pct = round(sum(acc.mers_pct) / len(acc.mers_pct), 2)
        chrf_pp = round(sum(acc.chrfs) / len(acc.chrfs), 2)
        layer1_rate = round((acc.layer1_passed / acc.speech_runs) * 100.0, 2)
    else:
        mer_pct = 0.0
        chrf_pp = 0.0
        layer1_rate = 100.0

    track2: dict[str, Any] = {
        "mer_pct": mer_pct,
        "chrf_pp": chrf_pp,
        "layer1_pass_rate_pct": layer1_rate,
        "speech_runs": acc.speech_runs,
        "layer1_passed_runs": acc.layer1_passed,
    }
    if acc.bare_mers_pct:
        track2["bare_mer_pct"] = round(sum(acc.bare_mers_pct) / len(acc.bare_mers_pct), 2)

    bare_agg = _aggregate_hotword_metrics(
        acc.target_total, acc.bare_hits, acc.bare_fp, acc.bare_missed
    )
    biased_agg = _aggregate_hotword_metrics(
        acc.target_total, acc.biased_hits, acc.biased_fp, acc.biased_missed
    )
    delta_lat_summary = summarize_latencies(acc.delta_latencies_ms)
    ab_delta = compare_hotword_ab(
        bare_agg,
        biased_agg,
        delta_latency_ms=delta_lat_summary.p50_ms,
        min_gain_pct=min_gain_pct,
        max_added_latency_ms=max_added_latency_ms,
    )
    if acc.target_total == 0:
        meets_gate = False
    else:
        meets_gate = ab_delta.meets_hypothesis_gate

    case_summaries: list[dict[str, Any]] = []
    for case_id, entries in acc.per_case_ab.items():
        c_total = sum(e["target_total"] for e in entries)
        c_bare_hits = sum(e["bare_hits"] for e in entries)
        c_biased_hits = sum(e["biased_hits"] for e in entries)
        c_bare_rec = round((c_bare_hits / c_total) * 100.0, 2) if c_total else 0.0
        c_biased_rec = round((c_biased_hits / c_total) * 100.0, 2) if c_total else 0.0
        c_delta_rec = round(c_biased_rec - c_bare_rec, 2)
        c_delta_lat = summarize_latencies([e["delta_latency_ms"] for e in entries]).p50_ms
        case_summaries.append(
            {
                "case_id": case_id,
                "language": entries[-1]["language"],
                "repetitions": len(entries),
                "bare_recall_pct": c_bare_rec,
                "biased_recall_pct": c_biased_rec,
                "delta_recall_pct": c_delta_rec,
                "delta_latency_ms": c_delta_lat,
                "meets_hypothesis_gate": (c_delta_rec >= min_gain_pct)
                and (c_delta_lat <= max_added_latency_ms),
            }
        )

    track3: dict[str, Any] = {
        "bare": ab_delta.bare.to_dict(),
        "biased": ab_delta.biased.to_dict(),
        "target_total": acc.target_total,
        "bare_hits": acc.bare_hits,
        "biased_hits": acc.biased_hits,
        "bare_false_positives": acc.bare_fp,
        "biased_false_positives": acc.biased_fp,
        "bare_recall_pct": ab_delta.bare.term_recall_pct,
        "biased_recall_pct": ab_delta.biased.term_recall_pct,
        "delta_recall_pct": ab_delta.delta_recall_pct,
        "delta_f1_pct": ab_delta.delta_f1_pct,
        "delta_latency_ms": ab_delta.delta_latency_ms,
        "delta_latency_summary": delta_lat_summary.to_dict(),
        "meets_hypothesis_gate": meets_gate,
        "gate_spec": ab_delta.gate_spec,
        "cases": case_summaries,
    }

    if acc.flicker_rates:
        flicker_rate_mean = round(sum(acc.flicker_rates) / len(acc.flicker_rates), 2)
        edit_churn_mean = round(sum(acc.edit_churns) / len(acc.edit_churns), 3)
        rev_mean = round(sum(acc.revision_counts) / len(acc.revision_counts), 2)
    else:
        flicker_rate_mean = 0.0
        edit_churn_mean = 0.0
        rev_mean = 0.0

    track4: dict[str, Any] = {
        "utterances": len(acc.flicker_rates),
        "flicker_rate_pct": flicker_rate_mean,
        "normalized_edit_churn": edit_churn_mean,
        "revision_count_mean": rev_mean,
        "transitions_total": acc.transitions_total,
        "erased_chars_total": acc.erased_chars_total,
    }

    rtf, rtfx = compute_rtf(acc.wall_sec_total, acc.audio_duration_sec_total)
    peak_rss = acc.peak_rss_mb if acc.peak_rss_mb > 0.0 else capture_process_memory_mb()
    cooldown_passed = all(r.passed_gate for r in acc.cooldown_reports)
    track5: dict[str, Any] = {
        "peak_rss_mb": round(peak_rss, 2),
        "rtf": rtf,
        "rtfx": rtfx,
        "wall_sec_total": round(acc.wall_sec_total, 4),
        "audio_duration_sec_total": round(acc.audio_duration_sec_total, 4),
        "cooldown_sec": cooldown_sec,
        "cooldown_checks": len(acc.cooldown_reports),
        "cooldown_passed": cooldown_passed,
        "cooldown_reports": [asdict(r) for r in acc.cooldown_reports],
    }

    gsr = evaluate_gsr_non_speech(acc.non_speech_hypotheses)

    return {
        "track1_latency": track1,
        "track2_accuracy": track2,
        "track3_hotwords": track3,
        "track4_flicker": track4,
        "track5_hardware": track5,
        "gsr_non_speech": gsr,
    }


async def run_adapter_suite(
    adapters: StreamingAdapter | Sequence[StreamingAdapter],
    cases: Sequence[SuiteCaseSpec | Mapping[str, Any]],
    *,
    out_dir: Path | None = None,
    run_id: str | None = None,
    pass_k: int = 5,
    cooldown_sec: float = 0.0,
    max_load_avg_ratio: float = 0.85,
    realtime: bool = False,
    chunk_ms: int = 100,
    wrap_phonetic_ab: bool = False,
    min_term_accuracy_gain_pct: float = 30.0,
    max_added_latency_ms: float = 80.0,
    provenance: str = "self-measured",
    manifest_sha256: str | None = None,
    manifest_path: Path | None = None,
    model_versions: Mapping[str, str] | None = None,
    network_region: str = "local",
    repo_root: Path | None = None,
) -> SuiteRunResult:
    """Run a Pass^k interleaved streaming benchmark suite across one or more adapters.

    Executes rotation-balanced repetitions via `build_interleaved_schedule`, enforces
    `wait_thermal_cooldown`, computes Tracks 1–5 plus GSREval non-speech HTR, validates
    every emitted scorecard, and writes `scorecard.json` + `summary.md` bundles when
    `out_dir` is provided.
    """
    if pass_k < 1:
        raise ValueError(f"pass_k must be >= 1, got {pass_k}.")
    if not cases:
        raise ValueError("cases must be a non-empty sequence of SuiteCaseSpec or mappings.")

    raw_adapters: list[StreamingAdapter] = (
        [adapters] if isinstance(adapters, StreamingAdapter) else list(adapters)
    )
    if not raw_adapters:
        raise ValueError("adapters must include at least one StreamingAdapter.")

    active_adapters: list[StreamingAdapter] = []
    seen_ids: set[str] = set()
    for adapter in raw_adapters:
        if not isinstance(adapter, StreamingAdapter):
            raise TypeError(f"{adapter!r} does not satisfy the StreamingAdapter protocol.")
        if adapter.id in seen_ids:
            raise ValueError(f"Duplicate adapter id `{adapter.id}` in suite.")
        active_adapters.append(adapter)
        seen_ids.add(adapter.id)

    if wrap_phonetic_ab:
        for adapter in list(active_adapters):
            if isinstance(adapter, PhoneticBiasWrapperAdapter):
                continue
            wrapped = PhoneticBiasWrapperAdapter(adapter)
            if wrapped.id not in seen_ids:
                active_adapters.append(wrapped)
                seen_ids.add(wrapped.id)

    resolved_cases = [_resolve_case(c) for c in cases]
    effective_manifest_sha = (
        manifest_sha256
        or (sha256_file(manifest_path) if manifest_path is not None else None)
        or _compute_cases_sha256(resolved_cases)
    )

    first_speech = next((rc.spec for rc in resolved_cases if not rc.spec.is_non_speech), None)
    warmup_cfg = RunConfig(
        language=first_speech.language if first_speech else "en",
        hotwords=first_speech.hotwords if first_speech else (),
        target_language=first_speech.target_language if first_speech else None,
    )

    adapter_map = {a.id: a for a in active_adapters}
    accumulators = {a.id: _AdapterAccumulator() for a in active_adapters}
    schedule = build_interleaved_schedule([a.id for a in active_adapters], pass_k=pass_k)
    all_cooldowns: list[CooldownReport] = []

    warmed: list[StreamingAdapter] = []
    try:
        for adapter in active_adapters:
            await adapter.warmup(warmup_cfg)
            warmed.append(adapter)

        for step_idx, (rep_idx, aid) in enumerate(schedule):
            cd_report = await wait_thermal_cooldown(
                cooldown_sec=cooldown_sec if step_idx > 0 else 0.0,
                max_load_avg_ratio=max_load_avg_ratio,
            )
            all_cooldowns.append(cd_report)
            acc = accumulators[aid]
            acc.cooldown_reports.append(cd_report)
            adapter = adapter_map[aid]

            for case_idx, rc in enumerate(resolved_cases):
                spec = rc.spec
                if spec.is_non_speech:
                    ns_extra = dict(spec.extra)
                    ns_extra["is_non_speech"] = True
                    ns_cfg = RunConfig(
                        language=spec.language,
                        hotwords=(),
                        target_language=spec.target_language,
                        extra=ns_extra,
                    )
                    ns_trace = await run_single_stream(
                        adapter,
                        rc.pcm16le,
                        ns_cfg,
                        sample_rate_hz=rc.sample_rate_hz,
                        chunk_ms=chunk_ms,
                        realtime=realtime,
                    )
                    acc.non_speech_hypotheses.append(ns_trace.final_text)
                    _record_hardware_trace(acc, ns_trace)
                    continue

                run_ab = bool(spec.hotwords) and bool(spec.target_terms)
                bare_trace: StreamRunTrace | None = None
                if run_ab:
                    bare_cfg = RunConfig(
                        language=spec.language,
                        hotwords=(),
                        target_language=spec.target_language,
                        extra=dict(spec.extra),
                    )
                    biased_cfg = RunConfig(
                        language=spec.language,
                        hotwords=spec.hotwords,
                        target_language=spec.target_language,
                        extra=dict(spec.extra),
                    )
                    if (rep_idx + case_idx) % 2 == 1:
                        bare_trace = await run_single_stream(
                            adapter,
                            rc.pcm16le,
                            bare_cfg,
                            sample_rate_hz=rc.sample_rate_hz,
                            chunk_ms=chunk_ms,
                            realtime=realtime,
                        )
                        primary_trace = await run_single_stream(
                            adapter,
                            rc.pcm16le,
                            biased_cfg,
                            sample_rate_hz=rc.sample_rate_hz,
                            chunk_ms=chunk_ms,
                            realtime=realtime,
                        )
                    else:
                        primary_trace = await run_single_stream(
                            adapter,
                            rc.pcm16le,
                            biased_cfg,
                            sample_rate_hz=rc.sample_rate_hz,
                            chunk_ms=chunk_ms,
                            realtime=realtime,
                        )
                        bare_trace = await run_single_stream(
                            adapter,
                            rc.pcm16le,
                            bare_cfg,
                            sample_rate_hz=rc.sample_rate_hz,
                            chunk_ms=chunk_ms,
                            realtime=realtime,
                        )
                    _record_hardware_trace(acc, bare_trace)
                    if bare_trace.ttfs_ms is not None:
                        acc.bare_ttfs_ms.append(bare_trace.ttfs_ms)
                else:
                    cfg = RunConfig(
                        language=spec.language,
                        hotwords=spec.hotwords,
                        target_language=spec.target_language,
                        extra=dict(spec.extra),
                    )
                    primary_trace = await run_single_stream(
                        adapter,
                        rc.pcm16le,
                        cfg,
                        sample_rate_hz=rc.sample_rate_hz,
                        chunk_ms=chunk_ms,
                        realtime=realtime,
                    )

                _record_hardware_trace(acc, primary_trace)

                if primary_trace.ttft_ms is not None:
                    acc.ttft_ms.append(primary_trace.ttft_ms)
                if primary_trace.ttfs_ms is not None:
                    acc.ttfs_ms.append(primary_trace.ttfs_ms)
                if primary_trace.eot_ms is not None:
                    acc.eot_ms.append(primary_trace.eot_ms)

                acc.speech_runs += 1
                mer = round(
                    mixed_error_rate(spec.reference_text, primary_trace.final_text, locale=spec.language)
                    * 100.0,
                    2,
                )
                acc.mers_pct.append(mer)
                acc.chrfs.append(
                    chrf_plus_plus(
                        spec.reference_text, primary_trace.final_text, locale=spec.language
                    )
                )
                req_entities = spec.required_entities or spec.target_terms
                l1 = evaluate_layer1_hard_defects(
                    spec.reference_text,
                    primary_trace.final_text,
                    locale=spec.language,
                    required_entities=req_entities,
                )
                if l1.passed:
                    acc.layer1_passed += 1

                acc.flicker_rates.append(primary_trace.flicker.flicker_rate_pct)
                acc.edit_churns.append(primary_trace.flicker.normalized_edit_churn)
                acc.revision_counts.append(primary_trace.flicker.revision_count)
                acc.transitions_total += primary_trace.flicker.transitions
                acc.erased_chars_total += primary_trace.flicker.erased_chars_total

                if bare_trace is not None:
                    bare_mer = round(
                        mixed_error_rate(
                            spec.reference_text, bare_trace.final_text, locale=spec.language
                        )
                        * 100.0,
                        2,
                    )
                    acc.bare_mers_pct.append(bare_mer)

                    bare_hw = compute_hotword_metrics(
                        bare_trace.final_text,
                        list(spec.target_terms),
                        all_hotwords=list(spec.hotwords),
                        locale=spec.language,
                    )
                    biased_hw = compute_hotword_metrics(
                        primary_trace.final_text,
                        list(spec.target_terms),
                        all_hotwords=list(spec.hotwords),
                        locale=spec.language,
                    )
                    if primary_trace.ttfs_ms is not None and bare_trace.ttfs_ms is not None:
                        pair_delta_ms = primary_trace.ttfs_ms - bare_trace.ttfs_ms
                    else:
                        pair_delta_ms = (primary_trace.wall_sec - bare_trace.wall_sec) * 1000.0

                    acc.bare_hits += bare_hw.target_hits
                    acc.biased_hits += biased_hw.target_hits
                    acc.bare_fp += bare_hw.false_positives
                    acc.biased_fp += biased_hw.false_positives
                    acc.target_total += bare_hw.target_total
                    acc.bare_missed.extend(bare_hw.missed_terms)
                    acc.biased_missed.extend(biased_hw.missed_terms)
                    acc.delta_latencies_ms.append(round(pair_delta_ms, 3))
                    acc.per_case_ab.setdefault(spec.case_id, []).append(
                        {
                            "language": spec.language,
                            "target_total": bare_hw.target_total,
                            "bare_hits": bare_hw.target_hits,
                            "biased_hits": biased_hw.target_hits,
                            "delta_latency_ms": round(pair_delta_ms, 3),
                        }
                    )
    finally:
        for adapter in warmed:
            await adapter.close()

    base_run_id = run_id or f"suite-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    scorecards: dict[str, dict[str, Any]] = {}
    bundle_paths: dict[str, tuple[Path, Path]] = {}

    for adapter in active_adapters:
        aid = adapter.id
        cap = adapter.capabilities
        tracks = _build_adapter_tracks(
            accumulators[aid],
            cooldown_sec=cooldown_sec,
            min_gain_pct=min_term_accuracy_gain_pct,
            max_added_latency_ms=max_added_latency_ms,
        )
        model_ver = (
            (model_versions.get(aid) if model_versions else None)
            or getattr(adapter, "_default_model", None)
            or getattr(getattr(adapter, "_inner", None), "_default_model", None)
            or aid
        )
        card_run_id = base_run_id if len(active_adapters) == 1 else f"{base_run_id}-{_safe_dirname(aid)}"
        scorecard = build_scorecard(
            run_id=card_run_id,
            adapter_id=aid,
            model_version=str(model_ver),
            mode=cap.mode,
            transport=cap.transport,
            license_tag=cap.license_tag,
            shipping_status=cap.shipping_status,
            provenance=provenance,
            pass_k=pass_k,
            manifest_sha256=effective_manifest_sha,
            tracks=tracks,
            network_region=network_region,
            repo_root=repo_root,
        )
        validate_scorecard(scorecard)
        scorecards[aid] = scorecard

        if out_dir is not None:
            target_dir = out_dir if len(active_adapters) == 1 else (out_dir / _safe_dirname(aid))
            bundle_paths[aid] = write_scorecard_bundle(scorecard, target_dir)

    return SuiteRunResult(
        run_id=base_run_id,
        pass_k=pass_k,
        schedule=tuple(schedule),
        scorecards=scorecards,
        bundle_paths=bundle_paths,
        cooldown_reports=tuple(all_cooldowns),
    )
