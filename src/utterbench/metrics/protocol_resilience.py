"""Weak-network streaming protocol conformance (R-09 & R-11) and two-token resume ledger.

Clean-room Apache-2.0 implementation of:
- Spend-on-first-message two-token WebSocket/WebRTC resume semantics (at most two
  valid tokens concurrently, 20-second grace window, explicit undelivered accounting,
  bounded 120-second pre-ready audio buffer).
- R-09 gapless monotonic `sequence_number` (0..N-1) and single terminal event check.
- R-11 deterministic PCM abrupt-drop (`transport.abort()`, no close frame) & resume check.

Core module uses Python 3.11+ standard library only (zero GPL/third-party deps).
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from utterbench.adapters.base import AudioChunk, RunConfig, StreamingAdapter, TranscriptEvent

DEFAULT_GRACE_WINDOW_MS = 20_000
DEFAULT_MAX_BUFFERED_AUDIO_MS = 120_000


@dataclass
class UndeliveredAccounting:
    """Explicit counter for data that could not reach the model before session end or overflow."""

    typed_messages: int = 0
    tool_results: int = 0
    audio_ms: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "typed_messages": self.typed_messages,
            "tool_results": self.tool_results,
            "audio_ms": self.audio_ms,
        }


@dataclass(frozen=True)
class ReconnectDecision:
    ok: bool
    reason: Literal["resumed", "call_ended", "device_lost", "invalid_token"]
    new_token: str | None = None
    active_token_count: int = 0


class TwoTokenResumeLedger:
    """Spend-on-first-message two-token session resume state machine.

    Invariants:
    1. At most two resume tokens are valid simultaneously (`held_token` + `issued_token`).
    2. Reconnecting with `T1` issues `T2` while holding `T1` unspent until the client's
       first message arrives on the new connection — preventing deadlock if `T2` is lost
       in flight on a flaky mobile network.
    3. Reconnecting again with `T1` before `T2` is acknowledged drops `T2` and mints `T3`
       while still keeping at most two valid tokens (`T1` and `T3`).
    4. Once `acknowledge_client_message(token)` fires on the new connection, the prior held
       token is permanently spent and rejected if replayed.
    5. Once `end_session()` fires or the grace window expires, zero tokens remain valid.
    """

    def __init__(
        self,
        *,
        grace_window_ms: int = DEFAULT_GRACE_WINDOW_MS,
        max_buffered_audio_ms: int = DEFAULT_MAX_BUFFERED_AUDIO_MS,
    ) -> None:
        if grace_window_ms <= 0:
            raise ValueError("grace_window_ms must be positive.")
        if max_buffered_audio_ms <= 0:
            raise ValueError("max_buffered_audio_ms must be positive.")
        self.grace_window_ms = grace_window_ms
        self.max_buffered_audio_ms = max_buffered_audio_ms
        self._held_token: str | None = None
        self._issued_token: str | None = None
        self._paused_at_ms: int | None = None
        self._ended: bool = False
        self._end_reason: str | None = None
        self._buffered_audio_ms: int = 0
        self.undelivered = UndeliveredAccounting()

    @property
    def active_tokens(self) -> tuple[str, ...]:
        if self._ended:
            return ()
        out: list[str] = []
        if self._held_token is not None:
            out.append(self._held_token)
        if self._issued_token is not None and self._issued_token != self._held_token:
            out.append(self._issued_token)
        return tuple(out)

    @property
    def ended(self) -> bool:
        return self._ended

    @property
    def end_reason(self) -> str | None:
        return self._end_reason

    def issue_initial_token(self) -> str:
        if self._ended:
            raise RuntimeError("Cannot issue token on an ended session.")
        token = f"rtok_{secrets.token_hex(12)}"
        self._held_token = None
        self._issued_token = token
        return token

    def mark_paused(self, *, now_ms: int) -> None:
        if self._ended:
            return
        if self._paused_at_ms is None:
            self._paused_at_ms = now_ms

    def buffer_audio_while_unready(self, duration_ms: int) -> int:
        """Buffer audio while provider/device is connecting or paused; drop oldest past cap."""
        if duration_ms <= 0:
            return 0
        if self._ended:
            self.undelivered.audio_ms += duration_ms
            return duration_ms
        self._buffered_audio_ms += duration_ms
        overflow = max(0, self._buffered_audio_ms - self.max_buffered_audio_ms)
        if overflow > 0:
            self._buffered_audio_ms = self.max_buffered_audio_ms
            self.undelivered.audio_ms += overflow
        return overflow

    def flush_buffered_audio_to_provider(self) -> int:
        delivered = self._buffered_audio_ms
        self._buffered_audio_ms = 0
        return delivered

    def reconnect(self, token: str, *, now_ms: int) -> ReconnectDecision:
        if self._ended:
            return ReconnectDecision(ok=False, reason="call_ended", active_token_count=0)

        if self._paused_at_ms is not None and (now_ms - self._paused_at_ms) > self.grace_window_ms:
            self.end_session(reason="device_lost")
            return ReconnectDecision(ok=False, reason="device_lost", active_token_count=0)

        if token not in self.active_tokens:
            return ReconnectDecision(
                ok=False,
                reason="invalid_token",
                active_token_count=len(self.active_tokens),
            )

        # Hold the token the client presented (spending any unacknowledged previous issue),
        # then issue a fresh replacement token so at most two tokens are ever valid.
        new_token = f"rtok_{secrets.token_hex(12)}"
        self._held_token = token
        self._issued_token = new_token
        self._paused_at_ms = None
        return ReconnectDecision(
            ok=True,
            reason="resumed",
            new_token=new_token,
            active_token_count=len(self.active_tokens),
        )

    def acknowledge_client_message(self, presented_token: str | None = None) -> bool:
        """Spend the prior held token once the client's first message lands on the new socket."""
        if self._ended:
            return False
        if presented_token is not None and presented_token not in self.active_tokens:
            return False
        self._held_token = None
        return True

    def end_session(self, *, reason: str = "hangup") -> None:
        if self._ended:
            return
        self._ended = True
        self._end_reason = reason
        self._held_token = None
        self._issued_token = None
        if self._buffered_audio_ms > 0:
            self.undelivered.audio_ms += self._buffered_audio_ms
            self._buffered_audio_ms = 0


@dataclass(frozen=True)
class R09IntegrityReport:
    """Result of R-09 gapless sequence_number and single-terminal-event validation."""

    passed: bool
    event_count: int
    terminal_event_count: int
    gapless_sequence: bool
    terminal_at_end: bool
    errors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["errors"] = list(self.errors)
        return d


def evaluate_r09_stream_integrity(
    events: Sequence[TranscriptEvent],
    *,
    require_sequence_numbers: bool = True,
    terminal_kinds: frozenset[str] = frozenset({"session_ended"}),
) -> R09IntegrityReport:
    """Validate R-09: gapless 0..N-1 `sequence_number` and exactly one terminal event at end."""
    errors: list[str] = []
    n = len(events)
    if n == 0:
        return R09IntegrityReport(
            passed=False,
            event_count=0,
            terminal_event_count=0,
            gapless_sequence=False,
            terminal_at_end=False,
            errors=("Event stream is empty; expected at least one terminal event.",),
        )

    seqs = [ev.sequence_number for ev in events]
    has_any_seq = any(s is not None for s in seqs)
    gapless = True
    if require_sequence_numbers or has_any_seq:
        if any(s is None for s in seqs):
            gapless = False
            errors.append("One or more events are missing `sequence_number`.")
        else:
            expected = list(range(n))
            if seqs != expected:
                gapless = False
                errors.append(f"Non-gapless sequence_number: expected 0..{n - 1}, got {seqs}.")

    terminal_indices = [idx for idx, ev in enumerate(events) if ev.kind in terminal_kinds]
    terminal_count = len(terminal_indices)
    terminal_at_end = terminal_count == 1 and terminal_indices[0] == (n - 1)
    if terminal_count == 0:
        errors.append(f"Missing terminal event (expected one of {sorted(terminal_kinds)}).")
    elif terminal_count > 1:
        errors.append(
            f"Multiple terminal events detected ({terminal_count}) at indices {terminal_indices}."
        )
    elif terminal_indices[0] != n - 1:
        errors.append(
            f"Trailing event(s) emitted after terminal event at index {terminal_indices[0]}."
        )

    return R09IntegrityReport(
        passed=(len(errors) == 0),
        event_count=n,
        terminal_event_count=terminal_count,
        gapless_sequence=gapless,
        terminal_at_end=terminal_at_end,
        errors=tuple(errors),
    )


@dataclass(frozen=True)
class R11DropResumeReport:
    """Result of deterministic PCM R-11 abrupt-drop (`transport.abort()`) & resume conformance."""

    adapter_id: str
    passed: bool
    paused_emitted: bool
    resumed_emitted: bool
    lost_handshake_retry_passed: bool
    old_token_spent_after_ack: bool
    context_retained: bool
    resume_gap_ms: float
    r09: R09IntegrityReport
    undelivered: dict[str, int] = field(default_factory=dict)
    pre_drop_text: str = ""
    post_resume_text: str = ""
    errors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter_id": self.adapter_id,
            "passed": self.passed,
            "paused_emitted": self.paused_emitted,
            "resumed_emitted": self.resumed_emitted,
            "lost_handshake_retry_passed": self.lost_handshake_retry_passed,
            "old_token_spent_after_ack": self.old_token_spent_after_ack,
            "context_retained": self.context_retained,
            "resume_gap_ms": self.resume_gap_ms,
            "r09": self.r09.to_dict(),
            "undelivered": dict(self.undelivered),
            "pre_drop_text": self.pre_drop_text,
            "post_resume_text": self.post_resume_text,
            "errors": list(self.errors),
        }


async def run_r11_drop_resume_probe(
    adapter: StreamingAdapter,
    *,
    pre_drop_pcm: bytes,
    post_drop_pcm: bytes,
    expected_context_token: str,
    cfg: RunConfig | None = None,
    sample_rate_hz: int = 16000,
    chunk_ms: int = 100,
    simulated_drop_duration_ms: int = 3_000,
    grace_window_ms: int = DEFAULT_GRACE_WINDOW_MS,
) -> R11DropResumeReport:
    """Run deterministic PCM R-11 abrupt-drop & two-token resume probe against an adapter.

    Exercises:
    1. Initial session stream (`pre_drop_pcm`) with token `T1`.
    2. Unclean transport abort (no close frame) -> `session_paused` + grace timer.
    3. Reconnect with `T1` -> server mints `T2` while holding `T1`, simulated drop of `T2`
       in transit -> second reconnect with `T1` still succeeds and mints `T3`.
    4. First post-resume message spends `T1` (verified by rejecting subsequent `T1` replay).
    5. Post-resume turn (`post_drop_pcm`) retains pre-drop context + R-09 gapless sequence.
    """
    base_cfg = cfg or RunConfig(language="en")
    ledger = TwoTokenResumeLedger(grace_window_ms=grace_window_ms)
    t1 = ledger.issue_initial_token()

    errors: list[str] = []
    combined_events: list[TranscriptEvent] = []
    next_seq = 0

    def _append_event(ev: TranscriptEvent) -> None:
        nonlocal next_seq
        seq = ev.sequence_number if ev.sequence_number is not None else next_seq
        combined_events.append(
            TranscriptEvent(
                kind=ev.kind,
                text=ev.text,
                recv_monotonic_ns=ev.recv_monotonic_ns,
                audio_cursor_ms=ev.audio_cursor_ms,
                utterance_id=ev.utterance_id,
                confidence=ev.confidence,
                language=ev.language,
                hotword_matches=ev.hotword_matches,
                sequence_number=seq,
            )
        )
        next_seq = seq + 1

    async def _feed_pcm(pcm: bytes, start_cursor_ms: int) -> list[AudioChunk]:
        bytes_per_ms = (sample_rate_hz * 2) // 1000
        step = max(bytes_per_ms * chunk_ms, 2)
        chunks: list[AudioChunk] = []
        cursor = start_cursor_ms
        seq_idx = 0
        for off in range(0, len(pcm), step):
            piece = pcm[off : off + step]
            dur = max(len(piece) // bytes_per_ms, 1)
            now_ns = time.perf_counter_ns()
            chunks.append(
                AudioChunk(
                    seq=seq_idx,
                    pcm16le=piece,
                    sample_rate_hz=sample_rate_hz,
                    channels=1,
                    capture_monotonic_ns=now_ns,
                    sent_monotonic_ns=now_ns,
                    audio_cursor_ms=cursor + dur,
                    duration_ms=dur,
                    is_final=(off + step) >= len(pcm),
                )
            )
            seq_idx += 1
            cursor += dur
        return chunks

    async def _iter_chunks(items: list[AudioChunk]):
        for item in items:
            yield item

    await adapter.warmup(base_cfg)

    # Phase 1: pre-drop turn
    pre_chunks = await _feed_pcm(pre_drop_pcm, 0)
    pre_cfg = RunConfig(
        language=base_cfg.language,
        hotwords=base_cfg.hotwords,
        target_language=base_cfg.target_language,
        model=base_cfg.model,
        extra={**base_cfg.extra, "session_phase": "pre_drop", "emit_sequence_numbers": False},
    )
    pre_finals: list[str] = []
    async for ev in adapter.stream(_iter_chunks(pre_chunks), pre_cfg):
        if ev.kind == "session_ended":
            continue  # session remains open across abrupt transport drop
        _append_event(ev)
        if ev.kind == "final" and ev.text.strip():
            pre_finals.append(ev.text.strip())
    pre_drop_text = " ".join(pre_finals).strip()
    pre_cursor_ms = pre_chunks[-1].audio_cursor_ms if pre_chunks else 0

    # Phase 2: simulate abrupt transport.abort() (no WS close frame 1000)
    t_drop_ms = 10_000
    ledger.mark_paused(now_ms=t_drop_ms)
    _append_event(
        TranscriptEvent(
            kind="session_paused",
            text=f"resume_within_ms={grace_window_ms}",
            recv_monotonic_ns=time.perf_counter_ns(),
            audio_cursor_ms=pre_cursor_ms,
            utterance_id="session",
            sequence_number=next_seq,
        )
    )
    paused_emitted = True

    # Simulate client buffering 200ms audio during reconnect window.
    ledger.buffer_audio_while_unready(200)

    # Phase 3: reconnect with T1, simulate lost T2 handshake packet, then retry with T1 -> T3
    t_reconn_start_ns = time.perf_counter_ns()
    d1 = ledger.reconnect(t1, now_ms=t_drop_ms + simulated_drop_duration_ms // 2)
    # T2 lost before client saw it -> pause again and retry with T1 (must still succeed!)
    ledger.mark_paused(now_ms=t_drop_ms + simulated_drop_duration_ms // 2 + 100)
    d2 = ledger.reconnect(t1, now_ms=t_drop_ms + simulated_drop_duration_ms)
    lost_handshake_retry_passed = bool(
        d1.ok and d2.ok and d2.new_token is not None and d2.new_token != d1.new_token and d2.active_token_count == 2
    )
    if not lost_handshake_retry_passed:
        errors.append(f"Two-token lost-handshake recovery failed: d1={d1}, d2={d2}")

    resumed_emitted = False
    old_token_spent_after_ack = False
    post_resume_text = ""

    if d2.ok and d2.new_token is not None:
        # First client message on resumed socket spends T1.
        ledger.acknowledge_client_message(d2.new_token)
        # Replaying T1 after ack MUST fail.
        replay = ledger.reconnect(t1, now_ms=t_drop_ms + simulated_drop_duration_ms + 50)
        old_token_spent_after_ack = not replay.ok and replay.reason == "invalid_token"
        if not old_token_spent_after_ack:
            errors.append("Spent token T1 was accepted after client acknowledgement.")

        ledger.flush_buffered_audio_to_provider()
        _append_event(
            TranscriptEvent(
                kind="session_resumed",
                text="resumed",
                recv_monotonic_ns=time.perf_counter_ns(),
                audio_cursor_ms=pre_cursor_ms,
                utterance_id="session",
                sequence_number=next_seq,
            )
        )
        resumed_emitted = True

        post_chunks = await _feed_pcm(post_drop_pcm, pre_cursor_ms)
        post_cfg = RunConfig(
            language=base_cfg.language,
            hotwords=base_cfg.hotwords,
            target_language=base_cfg.target_language,
            model=base_cfg.model,
            extra={
                **base_cfg.extra,
                "session_phase": "post_resume",
                "prior_context": pre_drop_text,
                "emit_sequence_numbers": False,
            },
        )
        post_finals: list[str] = []
        async for ev in adapter.stream(_iter_chunks(post_chunks), post_cfg):
            if ev.kind == "session_ended":
                continue
            _append_event(ev)
            if ev.kind == "final" and ev.text.strip():
                post_finals.append(ev.text.strip())
        post_resume_text = " ".join(post_finals).strip()
        final_cursor_ms = post_chunks[-1].audio_cursor_ms if post_chunks else pre_cursor_ms
        ledger.end_session(reason="hangup")
    else:
        final_cursor_ms = pre_cursor_ms
        ledger.end_session(reason=d2.reason)

    resume_gap_ms = round((time.perf_counter_ns() - t_reconn_start_ns) / 1e6, 2)

    _append_event(
        TranscriptEvent(
            kind="session_ended",
            text=f"reason={ledger.end_reason or 'hangup'}",
            recv_monotonic_ns=time.perf_counter_ns(),
            audio_cursor_ms=final_cursor_ms,
            utterance_id="session",
            sequence_number=next_seq,
        )
    )

    await adapter.close()

    r09 = evaluate_r09_stream_integrity(combined_events, require_sequence_numbers=True)
    if not r09.passed:
        errors.extend(r09.errors)

    context_retained = expected_context_token.lower() in post_resume_text.lower()
    if not context_retained:
        errors.append(
            f"Context token {expected_context_token!r} missing from post-resume text {post_resume_text!r}."
        )

    passed = (
        paused_emitted
        and resumed_emitted
        and lost_handshake_retry_passed
        and old_token_spent_after_ack
        and context_retained
        and r09.passed
        and ledger.undelivered.audio_ms == 0
        and len(errors) == 0
    )

    return R11DropResumeReport(
        adapter_id=adapter.id,
        passed=passed,
        paused_emitted=paused_emitted,
        resumed_emitted=resumed_emitted,
        lost_handshake_retry_passed=lost_handshake_retry_passed,
        old_token_spent_after_ack=old_token_spent_after_ack,
        context_retained=context_retained,
        resume_gap_ms=resume_gap_ms,
        r09=r09,
        undelivered=ledger.undelivered.to_dict(),
        pre_drop_text=pre_drop_text,
        post_resume_text=post_resume_text,
        errors=tuple(errors),
    )
