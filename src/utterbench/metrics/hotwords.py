"""Track 3 dynamic context hotword biasing & Deck-30 A/B delta metrics."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from utterbench.metrics.text_norm import normalize_text


@dataclass(frozen=True)
class HotwordMetrics:
    target_total: int
    target_hits: int
    false_positives: int
    term_recall_pct: float
    term_precision_pct: float
    term_f1_pct: float
    missed_terms: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["missed_terms"] = list(self.missed_terms)
        return data


@dataclass(frozen=True)
class HotwordABDelta:
    bare: HotwordMetrics
    biased: HotwordMetrics
    delta_recall_pct: float
    delta_f1_pct: float
    delta_latency_ms: float
    meets_hypothesis_gate: bool
    gate_spec: dict[str, float]

    def to_dict(self) -> dict[str, object]:
        return {
            "bare": self.bare.to_dict(),
            "biased": self.biased.to_dict(),
            "delta_recall_pct": self.delta_recall_pct,
            "delta_f1_pct": self.delta_f1_pct,
            "delta_latency_ms": self.delta_latency_ms,
            "meets_hypothesis_gate": self.meets_hypothesis_gate,
            "gate_spec": self.gate_spec,
        }


def _term_present(text: str, term: str, locale: str) -> bool:
    norm_text = normalize_text(text, locale=locale)
    norm_term = normalize_text(term, locale=locale)
    if not norm_term:
        return False
    # For ASCII/Latin terms, require non-alphanumeric boundaries so short
    # acronyms like `xDS` or `ANE` do not falsely match inside unrelated words.
    if re.fullmatch(r"[0-9a-zA-Z\-\.\+\s']+", norm_term):
        pattern = rf"(?<![0-9a-zA-Z]){re.escape(norm_term)}(?![0-9a-zA-Z])"
        return bool(re.search(pattern, norm_text))
    return norm_term in norm_text


def compute_hotword_metrics(
    hypothesis: str,
    target_terms: list[str],
    all_hotwords: list[str] | None = None,
    locale: str = "en",
) -> HotwordMetrics:
    """Measure term recall, precision against distractor hotwords, and F1."""
    hits = 0
    missed: list[str] = []
    target_norm_set = {normalize_text(t, locale=locale) for t in target_terms}

    for term in target_terms:
        if _term_present(hypothesis, term, locale=locale):
            hits += 1
        else:
            missed.append(term)

    false_positives = 0
    if all_hotwords:
        for hw in all_hotwords:
            if normalize_text(hw, locale=locale) in target_norm_set:
                continue
            if _term_present(hypothesis, hw, locale=locale):
                false_positives += 1

    total = len(target_terms)
    recall = (hits / total) * 100.0 if total > 0 else 100.0
    precision = (hits / (hits + false_positives)) * 100.0 if (hits + false_positives) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return HotwordMetrics(
        target_total=total,
        target_hits=hits,
        false_positives=false_positives,
        term_recall_pct=round(recall, 2),
        term_precision_pct=round(precision, 2),
        term_f1_pct=round(f1, 2),
        missed_terms=tuple(missed),
    )


def compare_hotword_ab(
    bare_metrics: HotwordMetrics,
    biased_metrics: HotwordMetrics,
    delta_latency_ms: float,
    min_gain_pct: float = 30.0,
    max_added_latency_ms: float = 80.0,
) -> HotwordABDelta:
    """Compare bare vs. 30-term biased performance against hypothesis gate."""
    delta_recall = round(biased_metrics.term_recall_pct - bare_metrics.term_recall_pct, 2)
    delta_f1 = round(biased_metrics.term_f1_pct - bare_metrics.term_f1_pct, 2)
    delta_lat = round(delta_latency_ms, 3)
    meets = (delta_recall >= min_gain_pct) and (delta_lat <= max_added_latency_ms)
    return HotwordABDelta(
        bare=bare_metrics,
        biased=biased_metrics,
        delta_recall_pct=delta_recall,
        delta_f1_pct=delta_f1,
        delta_latency_ms=delta_lat,
        meets_hypothesis_gate=meets,
        gate_spec={
            "min_term_accuracy_gain_pct": min_gain_pct,
            "max_added_latency_ms": max_added_latency_ms,
        },
    )
