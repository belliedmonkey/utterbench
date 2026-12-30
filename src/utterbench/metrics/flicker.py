"""Track 4 streaming caption & translation flicker / re-translation instability metrics."""

from __future__ import annotations

from dataclasses import asdict, dataclass


def _longest_common_prefix_len(a: str, b: str) -> int:
    limit = min(len(a), len(b))
    i = 0
    while i < limit and a[i] == b[i]:
        i += 1
    return i


@dataclass(frozen=True)
class FlickerMetrics:
    """Captures visual instability of live streaming captions or translations.

    - `flicker_rate_pct`: fraction of partial transitions that rewrote already
      displayed prefix characters (instead of purely appending).
    - `normalized_edit_churn`: total erased/replaced characters across all
      transitions divided by final transcript length. Lower is calmer.
    - `revision_count`: number of partial-to-partial or partial-to-final edits
      that invalidated previously shown text.
    """

    transitions: int
    revision_count: int
    flicker_rate_pct: float
    erased_chars_total: int
    final_length: int
    normalized_edit_churn: float

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


def compute_flicker_metrics(partial_texts: list[str], final_text: str) -> FlickerMetrics:
    """Compute flicker rate and normalized edit churn over one utterance stream."""
    sequence = [t.strip() for t in partial_texts if t.strip()]
    final_clean = final_text.strip()
    if final_clean and (not sequence or sequence[-1] != final_clean):
        sequence.append(final_clean)

    if len(sequence) <= 1:
        return FlickerMetrics(
            transitions=0,
            revision_count=0,
            flicker_rate_pct=0.0,
            erased_chars_total=0,
            final_length=len(final_clean),
            normalized_edit_churn=0.0,
        )

    transitions = len(sequence) - 1
    revisions = 0
    erased_chars = 0

    for prev, curr in zip(sequence, sequence[1:], strict=False):
        lcp = _longest_common_prefix_len(prev, curr)
        erased = len(prev) - lcp
        if erased > 0:
            revisions += 1
            erased_chars += erased

    denom_len = max(len(final_clean), 1)
    return FlickerMetrics(
        transitions=transitions,
        revision_count=revisions,
        flicker_rate_pct=round((revisions / transitions) * 100.0, 2),
        erased_chars_total=erased_chars,
        final_length=len(final_clean),
        normalized_edit_churn=round(erased_chars / denom_len, 3),
    )
