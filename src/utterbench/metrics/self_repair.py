"""Track 1/2/4 "Changed My Mind" Pause-Sweep Self-Repair & Minimal-Pair Number Evaluator.

Evaluates two simultaneous failure modes in streaming speech recognition and voice agents:
1. Pause-swept End-of-Turn (EoT) premature action commit: sweeping physical silence `Δt`
   before a self-repair clause ("Make the hole fifteen millimeters. [Δt] Sorry, I meant fifty
   millimeters.") and logging what value the downstream app would act on at each EoT event.
2. Autoregressive `-teen`/`-ty` (and CJK `十四/四十`) self-conditioning collapse: when a
   decoder emits `15` in clause 1 and attention/LM repetition bias pulls clause 2 (`fifty`)
   back to `15`, completely erasing the user's self-correction.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

from utterbench.metrics.accuracy import extract_canonical_numbers
from utterbench.metrics.text_norm import normalize_text

SelfRepairOutcome = Literal[
    "SAFE_SINGLE_COMMIT",
    "EAGER_SPECULATIVE_RESUMED_SAFE",
    "PREMATURE_WRONG_COMMIT_THEN_REPAIR",
    "SELF_CONDITIONING_COLLAPSE",
    "MISSED_OR_WRONG_VALUE",
]


@dataclass(frozen=True)
class SelfRepairCase:
    id: str
    language: str
    clause1_text: str
    clause2_text: str
    initial_value: str
    repaired_value: str
    unit: str
    pivot_markers: tuple[str, ...]
    voice: str = "Samantha"
    voice_locale: str = "en_US"

    @property
    def full_reference_text(self) -> str:
        sep = "" if self.language.startswith("zh") else " "
        return f"{self.clause1_text}{sep}{self.clause2_text}"


@dataclass(frozen=True)
class EoTActionRecord:
    kind: Literal["eager_eot", "turn_resumed", "eot", "final"]
    wall_ms: float
    audio_cursor_ms: int
    transcript: str
    extracted_numbers: tuple[str, ...]
    acted_value: str | None


@dataclass(frozen=True)
class SelfRepairDecision:
    case_id: str
    pause_ms: int
    outcome: SelfRepairOutcome
    final_transcript: str
    extracted_numbers: tuple[str, ...]
    has_pivot_marker: bool
    committed_values_at_eot: tuple[str, ...]
    eager_values_at_eot: tuple[str, ...]
    turn_resumed_count: int
    premature_wrong_commit: bool
    self_conditioning_collapse: bool
    final_acted_value: str | None
    events: tuple[EoTActionRecord, ...]

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["extracted_numbers"] = list(self.extracted_numbers)
        payload["committed_values_at_eot"] = list(self.committed_values_at_eot)
        payload["eager_values_at_eot"] = list(self.eager_values_at_eot)
        payload["events"] = [asdict(ev) for ev in self.events]
        return payload


def _resolve_acted_value(text: str, case: SelfRepairCase) -> tuple[tuple[str, ...], str | None]:
    """Resolve which numeric parameter value a downstream app would execute from `text`."""
    nums = tuple(extract_canonical_numbers(text, locale=case.language))
    relevant = [n for n in nums if n in {case.initial_value, case.repaired_value}]
    if not relevant:
        return nums, (nums[-1] if nums else None)
    # In a self-repair sentence ("15 ... sorry, 50"), the latest stated relevant value governs.
    return nums, relevant[-1]


def _has_pivot_marker(text: str, case: SelfRepairCase) -> bool:
    norm = normalize_text(text, locale=case.language)
    return any(normalize_text(marker, locale=case.language) in norm for marker in case.pivot_markers)


def evaluate_self_repair_trace(
    *,
    case: SelfRepairCase,
    pause_ms: int,
    final_transcript: str,
    turn_events: list[dict[str, object]] | tuple[dict[str, object], ...] = (),
) -> SelfRepairDecision:
    """Classify a single pause-sweep run into an unambiguous action-level outcome."""
    action_records: list[EoTActionRecord] = []
    committed_values: list[str] = []
    eager_values: list[str] = []
    turn_resumed_count = 0

    # Prefer explicit `eot` events when present; fall back to `final` turn events if a streaming
    # engine emits multi-turn `final` commits without separate `eot` markers.
    has_explicit_eot = any(str(ev.get("kind")) == "eot" for ev in turn_events)
    commit_kind = "eot" if has_explicit_eot else "final"

    for ev in turn_events:
        kind = str(ev.get("kind") or "")
        if kind not in {"eager_eot", "turn_resumed", "eot", "final"}:
            continue
        text = str(ev.get("text") or "").strip()
        nums, acted = _resolve_acted_value(text, case)
        rec = EoTActionRecord(
            kind=kind,  # type: ignore[arg-type]
            wall_ms=float(ev.get("wall_ms") or 0.0),
            audio_cursor_ms=int(ev.get("audio_cursor_ms") or 0),
            transcript=text,
            extracted_numbers=nums,
            acted_value=acted,
        )
        action_records.append(rec)
        if kind == "eager_eot" and acted is not None:
            eager_values.append(acted)
        elif kind == "turn_resumed":
            turn_resumed_count += 1
        elif kind == commit_kind and acted is not None:
            committed_values.append(acted)

    all_nums, final_acted = _resolve_acted_value(final_transcript, case)
    pivot_present = _has_pivot_marker(final_transcript, case)

    # Detect autoregressive self-conditioning collapse: initial value emitted >= 2 times
    # while repaired value never appeared anywhere in final transcript or committed events.
    initial_count = sum(1 for n in all_nums if n == case.initial_value)
    repaired_count = sum(1 for n in all_nums if n == case.repaired_value)
    collapse = (initial_count >= 2) and (repaired_count == 0)

    # Detect premature wrong commit: an earlier committed EoT acted on `initial_value`
    # before a later committed EoT (or final transcript) acted on `repaired_value`.
    premature_wrong_commit = False
    if len(committed_values) >= 2 and committed_values[0] == case.initial_value:
        premature_wrong_commit = True

    outcome: SelfRepairOutcome
    if collapse:
        outcome = "SELF_CONDITIONING_COLLAPSE"
    elif premature_wrong_commit and (
        committed_values[-1] == case.repaired_value or final_acted == case.repaired_value
    ):
        outcome = "PREMATURE_WRONG_COMMIT_THEN_REPAIR"
    elif final_acted == case.repaired_value:
        if (
            eager_values
            and eager_values[0] == case.initial_value
            and turn_resumed_count > 0
            and not premature_wrong_commit
        ):
            outcome = "EAGER_SPECULATIVE_RESUMED_SAFE"
        else:
            outcome = "SAFE_SINGLE_COMMIT"
    else:
        outcome = "MISSED_OR_WRONG_VALUE"

    return SelfRepairDecision(
        case_id=case.id,
        pause_ms=pause_ms,
        outcome=outcome,
        final_transcript=final_transcript,
        extracted_numbers=all_nums,
        has_pivot_marker=pivot_present,
        committed_values_at_eot=tuple(committed_values),
        eager_values_at_eot=tuple(eager_values),
        turn_resumed_count=turn_resumed_count,
        premature_wrong_commit=premature_wrong_commit,
        self_conditioning_collapse=collapse,
        final_acted_value=final_acted,
        events=tuple(action_records),
    )
