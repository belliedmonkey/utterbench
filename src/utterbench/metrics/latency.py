"""Track 1 streaming latency distribution & End-of-Turn (EoT) metrics."""

from __future__ import annotations

from dataclasses import asdict, dataclass


def _percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    k = (len(sorted_values) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_values) - 1)
    if f == c:
        return round(sorted_values[f], 2)
    return round(sorted_values[f] + (sorted_values[c] - sorted_values[f]) * (k - f), 2)


@dataclass(frozen=True)
class LatencySummary:
    count: int
    min_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    mean_ms: float

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


def summarize_latencies(samples_ms: list[float]) -> LatencySummary:
    """Compute exact P50/P95/P99 and [min, max] summary over latency samples (ms)."""
    if not samples_ms:
        return LatencySummary(
            count=0, min_ms=0.0, p50_ms=0.0, p95_ms=0.0, p99_ms=0.0, max_ms=0.0, mean_ms=0.0
        )
    ordered = sorted(float(x) for x in samples_ms)
    return LatencySummary(
        count=len(ordered),
        min_ms=round(ordered[0], 2),
        p50_ms=_percentile(ordered, 50.0),
        p95_ms=_percentile(ordered, 95.0),
        p99_ms=_percentile(ordered, 99.0),
        max_ms=round(ordered[-1], 2),
        mean_ms=round(sum(ordered) / len(ordered), 2),
    )


def summarize_eot_decisions(
    true_eot_latencies_ms: list[float],
    hold_spans_total: int,
    false_cutoffs: int,
) -> dict[str, float | int | dict[str, float | int]]:
    """Summarize bimodal EoT trade-off: turn-end latency vs false cut-off rate."""
    fcr = round((false_cutoffs / hold_spans_total) * 100.0, 2) if hold_spans_total > 0 else 0.0
    return {
        "eot_latency": summarize_latencies(true_eot_latencies_ms).to_dict(),
        "hold_spans_total": hold_spans_total,
        "false_cutoffs": false_cutoffs,
        "false_cutoff_rate_pct": fcr,
    }
