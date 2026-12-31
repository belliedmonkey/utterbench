"""Wave 1: Overlap, Cross-Talk & Backchannel Interruption Physics Evaluator.

Provides:
1. Exact RMS-calibrated Signal-to-Interference Ratio (SIR, dB) PCM16LE audio mixing
   for zero-dependency reproducible multi-talker stress tests (`+12 / +6 / 0 / -3 dB`).
2. Deterministic scoring of primary-speaker MER, anchor number/term retention,
   backchannel/interferer leakage, and streaming false End-of-Turn (EoT) turn splits.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from typing import Literal

from utterbench.metrics.accuracy import (
    evaluate_layer1_hard_defects,
    extract_canonical_numbers,
    mixed_error_rate,
)
from utterbench.metrics.text_norm import normalize_text

_EN_NUM_WORDS: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}

_ZH_NUM_MAP: dict[str, str] = {
    "两百": "200", "二百": "200", "八十": "80", "四十": "40",
    "十二": "12", "二点五": "2.5", "百分之五": "5%", "三点": "3点",
    "九点": "9点", "七号": "7号",
}


def canonicalize_numbers_for_mer(text: str, locale: str = "en") -> str:
    """Fold spoken numbers ('forty two', 'six hundred', '九点') to digits so ITN style never skews MER."""
    s = re.sub(r"(\d+):(\d+)", r"\1 \2", text)
    if locale.startswith("zh"):
        for k, v in _ZH_NUM_MAP.items():
            s = s.replace(k, v)
        return s

    tokens = re.findall(r"[A-Za-z0-9]+|[^A-Za-z0-9]+", s)
    out: list[str] = []
    i = 0
    while i < len(tokens):
        low = tokens[i].lower()
        if low in _EN_NUM_WORDS:
            val = _EN_NUM_WORDS[low]
            j = i + 1
            # Peek across single whitespace/hyphen for compound numbers ("forty two", "six hundred")
            if j + 1 < len(tokens) and tokens[j] in {" ", "-"}:
                nxt = tokens[j + 1].lower()
                if nxt == "hundred" and 1 <= val <= 9:
                    val *= 100
                    j += 2
                    if j + 1 < len(tokens) and tokens[j] in {" ", "-"} and tokens[j + 1].lower() in _EN_NUM_WORDS:
                        val += _EN_NUM_WORDS[tokens[j + 1].lower()]
                        j += 2
                elif val >= 20 and val % 10 == 0 and nxt in _EN_NUM_WORDS and 1 <= _EN_NUM_WORDS[nxt] <= 9:
                    val += _EN_NUM_WORDS[nxt]
                    j += 2
            out.append(str(val))
            i = j
            continue
        out.append(tokens[i])
        i += 1
    return "".join(out)

OverlapOutcome = Literal[
    "ROBUST_CLEAN",
    "SPLIT_OR_LEAKED",
    "DEGRADED_PRIMARY",
    "OVERLAP_COLLAPSE",
]


@dataclass(frozen=True)
class OverlapCase:
    id: str
    category: Literal["backchannel", "crosstalk", "human_crosstalk"]
    language: str
    primary_text: str
    interferer_text: str
    anchor_numbers: tuple[str, ...]
    anchor_terms: tuple[str, ...]
    interferer_markers: tuple[str, ...]
    offset_ratio: float = 0.4
    primary_voice: str = "Samantha"
    primary_locale: str = "en_US"
    interferer_voice: str = "Daniel"
    interferer_locale: str = "en_GB"


@dataclass(frozen=True)
class OverlapDecision:
    case_id: str
    category: str
    language: str
    sir_db: float | None
    outcome: OverlapOutcome
    primary_mer_pct: float
    anchor_hits: int
    anchor_total: int
    anchor_retention_pct: float
    layer1_passed: bool
    interferer_leakage_count: int
    interferer_leaked_markers: tuple[str, ...]
    committed_turn_count: int
    false_turn_splits: int
    final_transcript: str

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["interferer_leaked_markers"] = list(self.interferer_leaked_markers)
        return payload


def active_rms(samples: list[int], floor_ratio: float = 0.05) -> float:
    """Compute active-speech RMS using a peak-relative floor so low-gain recordings calibrate cleanly."""
    if not samples:
        return 0.0
    peak = max(abs(s) for s in samples)
    if peak == 0:
        return 0.0
    floor_abs = max(1.0, peak * floor_ratio)
    active = [float(s) for s in samples if abs(s) >= floor_abs]
    buf = active if len(active) >= 160 else [float(s) for s in samples]
    return math.sqrt(sum(x * x for x in buf) / float(len(buf)))


def normalize_stem_rms(samples: list[int], target_rms: float = 3200.0) -> list[int]:
    """Normalize a speech stem to a consistent active RMS (~-20 dBFS) without clipping."""
    rms = active_rms(samples)
    if rms <= 1e-6:
        return list(samples)
    gain = target_rms / rms
    peak = max(abs(s) for s in samples)
    if peak * gain > 28000.0:
        gain = 28000.0 / float(peak)
    return [max(-32768, min(32767, int(round(s * gain)))) for s in samples]


def mix_at_sir_db(
    primary: list[int],
    interferer: list[int],
    *,
    sir_db: float | None,
    offset_samples: int,
    lead_samples: int = 1600,
    tail_samples: int = 6400,
) -> tuple[list[int], float | None]:
    """Mix `interferer` into `primary` at an exact active-RMS `sir_db` starting at `offset_samples`.

    Returns `(mixed_pcm16_samples, achieved_sir_db)`. When `sir_db is None`, returns the clean
    primary signal with identical lead/tail padding so clean vs. overlap comparisons are exact.
    """
    lead = [0] * max(0, lead_samples)
    tail = [0] * max(0, tail_samples)
    if sir_db is None or not interferer:
        return lead + list(primary) + tail, None

    rms_p = active_rms(primary)
    rms_i = active_rms(interferer)
    if rms_p <= 1e-6 or rms_i <= 1e-6:
        return lead + list(primary) + tail, None

    # SIR_dB = 20 * log10(rms_p / (gain * rms_i)) => gain = rms_p / (rms_i * 10^(SIR/20))
    target_ratio = 10.0 ** (float(sir_db) / 20.0)
    gain = rms_p / (rms_i * target_ratio)

    start = max(0, int(offset_samples))
    body_len = max(len(primary), start + len(interferer))
    mixed_f = [0.0] * body_len
    for idx, val in enumerate(primary):
        mixed_f[idx] += float(val)
    scaled_interferer = [float(val) * gain for val in interferer]
    for idx, val in enumerate(scaled_interferer):
        mixed_f[start + idx] += val

    # Prevent int16 wrap/hard clipping by uniformly scaling the mixed body if peak > 32000.
    # Uniform scaling preserves exact SIR ratio.
    peak = max((abs(x) for x in mixed_f), default=0.0)
    norm_scale = (32000.0 / peak) if peak > 32000.0 else 1.0
    body_pcm = [max(-32768, min(32767, int(round(x * norm_scale)))) for x in mixed_f]

    # Measure achieved active SIR with identical peak-relative floor on both stems.
    rms_i_scaled = active_rms([int(round(x * norm_scale)) for x in scaled_interferer])
    rms_p_scaled = active_rms([int(round(float(x) * norm_scale)) for x in primary])
    achieved = (
        round(20.0 * math.log10(rms_p_scaled / rms_i_scaled), 2)
        if rms_p_scaled > 0 and rms_i_scaled > 0
        else float(sir_db)
    )
    return lead + body_pcm + tail, achieved


def evaluate_overlap_result(
    *,
    case: OverlapCase,
    sir_db: float | None,
    final_transcript: str,
    turn_events: list[dict[str, object]] | tuple[dict[str, object], ...] = (),
) -> OverlapDecision:
    """Score a single overlap/backchannel run on primary survival, leakage, and false splits."""
    ref_canon = canonicalize_numbers_for_mer(case.primary_text, locale=case.language)
    hyp_canon = canonicalize_numbers_for_mer(final_transcript, locale=case.language)
    mer_pct = round(mixed_error_rate(ref_canon, hyp_canon, locale=case.language) * 100.0, 2)
    l1 = evaluate_layer1_hard_defects(case.primary_text, final_transcript, locale=case.language)

    hyp_nums = set(extract_canonical_numbers(final_transcript, locale=case.language))
    hyp_norm = normalize_text(final_transcript, locale=case.language)

    anchor_total = len(case.anchor_numbers) + len(case.anchor_terms)
    anchor_hits = 0
    for num in case.anchor_numbers:
        if num in hyp_nums:
            anchor_hits += 1
    for term in case.anchor_terms:
        if normalize_text(term, locale=case.language) in hyp_norm:
            anchor_hits += 1
    anchor_retention_pct = round((anchor_hits / anchor_total) * 100.0, 2) if anchor_total > 0 else 100.0

    leaked: list[str] = []
    for marker in case.interferer_markers:
        norm_m = normalize_text(marker, locale=case.language)
        if norm_m and norm_m in hyp_norm:
            leaked.append(marker)

    has_explicit_eot = any(str(ev.get("kind")) == "eot" for ev in turn_events)
    commit_kind = "eot" if has_explicit_eot else "final"
    committed_turns = sum(
        1
        for ev in turn_events
        if str(ev.get("kind")) == commit_kind and str(ev.get("text") or "").strip()
    )
    false_splits = max(0, committed_turns - 1) if committed_turns > 1 else 0

    # Classify into 4 clear physical regimes
    outcome: OverlapOutcome
    if l1.passed and mer_pct <= 20.0 and anchor_retention_pct >= 80.0 and false_splits == 0 and len(leaked) == 0:
        outcome = "ROBUST_CLEAN"
    elif mer_pct <= 35.0 and anchor_retention_pct >= 66.0 and l1.passed:
        outcome = "SPLIT_OR_LEAKED"
    elif mer_pct <= 60.0 or anchor_retention_pct >= 50.0:
        outcome = "DEGRADED_PRIMARY"
    else:
        outcome = "OVERLAP_COLLAPSE"

    return OverlapDecision(
        case_id=case.id,
        category=case.category,
        language=case.language,
        sir_db=sir_db,
        outcome=outcome,
        primary_mer_pct=mer_pct,
        anchor_hits=anchor_hits,
        anchor_total=anchor_total,
        anchor_retention_pct=anchor_retention_pct,
        layer1_passed=l1.passed,
        interferer_leakage_count=len(leaked),
        interferer_leaked_markers=tuple(leaked),
        committed_turn_count=committed_turns,
        false_turn_splits=false_splits,
        final_transcript=final_transcript,
    )
