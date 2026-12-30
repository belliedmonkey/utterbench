"""Lightweight sub-millisecond phonetic + lexical hotword reranker (Track 3).

Clean-room Apache-2.0 implementation designed to test the core Deck-30 hypothesis:
injecting 30 domain slide terms + phonetic fuzzy correction on top of bare ASR
should raise term recall by >= +30% while adding << 80ms latency.
"""

from __future__ import annotations

import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    StreamingAdapter,
    TranscriptEvent,
)

# Tokenizes Latin/alphanumeric spans (preserving exact byte offsets in mixed CJK/English text).
_LATIN_SPAN_RE = re.compile(r"[0-9A-Za-z]+(?:[\-\+\.'][0-9A-Za-z]+|\+\+)*")


def _compact(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", text.lower())


def phonetic_skeleton(text: str) -> str:
    """Compute a fast, accent-tolerant English/technical phonetic key.

    Designed specifically for technical acronyms, CamelCase product names,
    and accented/code-switched transcriptions (e.g., `pie torch` -> `PyTorch`,
    `sema glue tide` -> `Semaglutide`, `ray surf` -> `Ray Serve`,
    `q win 3 asr` -> `Qwen3-ASR`, `fire` -> `FHIR`).
    """
    s = _compact(text)
    if not s:
        return ""

    # Digraph & technical pronunciation normalizations before vowel folding.
    replacements = (
        ("ph", "f"),
        ("ght", "t"),
        ("gh", ""),
        ("ck", "k"),
        ("qu", "kw"),
        ("qw", "kw"),
        ("kn", "n"),
        ("wr", "r"),
        ("wh", "w"),
        ("sh", "x"),
        ("ch", "x"),
        ("th", "t"),
        ("dg", "j"),
        ("ce", "se"),
        ("ci", "si"),
        ("cy", "sy"),
        ("v", "f"),
        ("z", "s"),
        ("q", "k"),
        ("c", "k"),
        ("w", "w"),
        ("y", "i"),
        ("d", "t"),
        ("g", "k"),
        ("b", "p"),
    )
    for src, dst in replacements:
        s = s.replace(src, dst)

    # Collapse adjacent duplicates, then keep leading char + consonants/digits.
    deduped: list[str] = []
    for ch in s:
        if not deduped or deduped[-1] != ch:
            deduped.append(ch)
    s = "".join(deduped)

    if len(s) <= 2:
        return s

    vowels = set("aeiouh")
    head = s[0]
    tail = [ch for ch in s[1:] if ch not in vowels]
    # Keep first vowel only when no consonants remain (e.g., `EMEA` -> `em`).
    if not tail:
        return s
    return head + "".join(tail)


def _levenshtein_chars(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i] + [0] * len(b)
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[-1]


def _sim(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    denom = max(len(a), len(b))
    return 1.0 - (_levenshtein_chars(a, b) / denom)


@dataclass(frozen=True)
class _CompiledHotword:
    canonical: str
    compact: str
    skeleton: str
    max_words: int


@dataclass(frozen=True)
class CorrectionResult:
    corrected_text: str
    matched_terms: tuple[str, ...]
    elapsed_ms: float


class PhoneticHotwordCorrector:
    """Sub-millisecond fuzzy lexical + phonetic hotword bias layer."""

    def __init__(
        self,
        hotwords: tuple[str, ...] | list[str],
        threshold: float = 0.72,
        short_term_threshold: float = 0.82,
    ) -> None:
        self.threshold = threshold
        self.short_term_threshold = short_term_threshold
        self._compiled: list[_CompiledHotword] = []
        for hw in hotwords:
            comp = _compact(hw)
            if not comp:
                continue
            words = max(len(_LATIN_SPAN_RE.findall(hw)), 1)
            self._compiled.append(
                _CompiledHotword(
                    canonical=hw,
                    compact=comp,
                    skeleton=phonetic_skeleton(hw),
                    max_words=min(words + 2, 5),
                )
            )
        self._max_ngram = max((c.max_words for c in self._compiled), default=1)
        # Precompute compact lookup for adjacent-hotword gluing (e.g. `FHIRHL 7` -> `FHIR HL7`).
        self._by_compact: dict[str, str] = {c.compact: c.canonical for c in self._compiled}
        self._glued_pairs: dict[str, tuple[str, str]] = {}
        for a in self._compiled:
            for b in self._compiled:
                if a.canonical == b.canonical:
                    continue
                if len(a.compact) >= 3 and len(b.compact) >= 3:
                    self._glued_pairs[a.compact + b.compact] = (a.canonical, b.canonical)

    def _match_prefix_coarticulation(self, cand_compact: str) -> tuple[float, str, str] | None:
        """Recover long domain terms glued to a preceding unstressed function syllable
        (e.g. spoken `and Tirzepatide` transcribed as `intersepetide`)."""
        if len(cand_compact) < 9:
            return None
        coartic_prefixes = (("in", "and"), ("an", "and"), ("un", "and"), ("en", "and"))
        best: tuple[float, str, str] | None = None
        for pfx, restored_word in coartic_prefixes:
            if not cand_compact.startswith(pfx):
                continue
            tail = cand_compact[len(pfx) :]
            if len(tail) < 7:
                continue
            tail_skel = phonetic_skeleton(tail)
            for hw in self._compiled:
                if len(hw.compact) < 7:
                    continue
                score = self._score_candidate(tail, tail_skel, hw)
                if score >= 0.78 and (best is None or score > best[0]):
                    best = (score, f"{restored_word} {hw.canonical}", hw.canonical)
        return best

    def _score_candidate(self, cand_compact: str, cand_skel: str, hw: _CompiledHotword) -> float:
        if cand_compact == hw.compact:
            return 1.0
        # Guard against wildly mismatched lengths (e.g., matching a 1-char word to a 12-char drug).
        len_ratio = min(len(cand_compact), len(hw.compact)) / max(len(cand_compact), len(hw.compact))
        if len_ratio < 0.55:
            return 0.0

        lex_sim = _sim(cand_compact, hw.compact)
        skel_sim = _sim(cand_skel, hw.skeleton)

        # Require both reasonable phonetic alignment and non-trivial lexical overlap
        # to avoid false positives on short unrelated English function words.
        if skel_sim == 1.0 and lex_sim >= 0.48:
            return 0.55 * skel_sim + 0.45 * max(lex_sim, 0.70)
        return 0.55 * skel_sim + 0.45 * lex_sim

    def correct(self, text: str) -> CorrectionResult:
        """Apply non-overlapping phonetic hotword corrections with ns timing."""
        t0 = time.perf_counter_ns()
        if not self._compiled or not text:
            return CorrectionResult(text, (), (time.perf_counter_ns() - t0) / 1e6)

        spans = list(_LATIN_SPAN_RE.finditer(text))
        if not spans:
            return CorrectionResult(text, (), (time.perf_counter_ns() - t0) / 1e6)

        # Collect candidate window matches (score, span_len, start_idx, end_idx, canonical).
        candidates: list[tuple[float, int, int, int, str]] = []
        n = len(spans)
        for i in range(n):
            max_end = min(n, i + self._max_ngram)
            for j in range(i + 1, max_end + 1):
                # Do not bridge across non-space separators (commas, Chinese chars, etc.).
                contiguous = True
                for k in range(i, j - 1):
                    between = text[spans[k].end() : spans[k + 1].start()]
                    if not re.fullmatch(r"[\s\-/]+", between):
                        contiguous = False
                        break
                if not contiguous:
                    break

                raw_slice = text[spans[i].start() : spans[j - 1].end()]
                cand_compact = _compact(raw_slice)
                if len(cand_compact) < 3:
                    continue

                # 1. Exact adjacent-hotword gluing split (e.g., `FHIRHL 7` -> `FHIR HL7`).
                if cand_compact in self._glued_pairs:
                    t1, t2 = self._glued_pairs[cand_compact]
                    candidates.append((1.05, j - i, i, j, f"{t1} {t2}"))
                    continue

                cand_skel = phonetic_skeleton(raw_slice)

                best_score = 0.0
                best_term: str | None = None
                for hw in self._compiled:
                    # Preserve digit fidelity when hotword contains explicit digits
                    # (e.g., `Qwen3-ASR` must not match `Qwen2-ASR`, `HL7` vs `HL8`).
                    hw_digits = re.findall(r"\d+", hw.compact)
                    cand_digits = re.findall(r"\d+", cand_compact)
                    if hw_digits and hw_digits != cand_digits:
                        continue
                    score = self._score_candidate(cand_compact, cand_skel, hw)
                    req = self.short_term_threshold if len(hw.compact) <= 4 else self.threshold
                    if score >= req and score > best_score:
                        best_score = score
                        best_term = hw.canonical

                # 2. Single-token prefix coarticulation recovery for long technical terms.
                if best_term is None and (j - i) == 1:
                    coartic = self._match_prefix_coarticulation(cand_compact)
                    if coartic is not None:
                        best_score, best_term, _ = coartic

                if best_term is not None:
                    candidates.append((best_score, j - i, i, j, best_term))

        # Greedy non-overlapping selection: highest score first, then wider span.
        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        used = [False] * n
        chosen: list[tuple[int, int, str]] = []
        matched_terms: list[str] = []

        for _score, _width, i, j, term in candidates:
            if any(used[k] for k in range(i, j)):
                continue
            for k in range(i, j):
                used[k] = True
            chosen.append((spans[i].start(), spans[j - 1].end(), term))
            if term not in matched_terms:
                matched_terms.append(term)

        if not chosen:
            elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
            return CorrectionResult(text, (), round(elapsed_ms, 4))

        chosen.sort(key=lambda item: item[0])
        pieces: list[str] = []
        cursor = 0
        for start, end, replacement in chosen:
            pieces.append(text[cursor:start])
            pieces.append(replacement)
            cursor = end
        pieces.append(text[cursor:])

        elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
        return CorrectionResult(
            corrected_text="".join(pieces),
            matched_terms=tuple(matched_terms),
            elapsed_ms=round(elapsed_ms, 4),
        )


class PhoneticBiasWrapperAdapter:
    """Composable StreamingAdapter wrapper that adds Deck-30 phonetic correction."""

    def __init__(self, inner: StreamingAdapter) -> None:
        self._inner = inner
        self.id = f"{inner.id}+phonetic-deck30"
        self.capabilities = AdapterCapabilities(
            mode="hybrid" if inner.capabilities.mode == "cloud" else inner.capabilities.mode,
            transport=inner.capabilities.transport,
            supports_partials=inner.capabilities.supports_partials,
            supports_hotwords=True,
            supports_eot=inner.capabilities.supports_eot,
            supports_translation=inner.capabilities.supports_translation,
            license_tag=inner.capabilities.license_tag,
            shipping_status=inner.capabilities.shipping_status,
        )

    async def warmup(self, cfg: RunConfig) -> None:
        await self._inner.warmup(cfg)

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        corrector = PhoneticHotwordCorrector(cfg.hotwords)
        async for ev in self._inner.stream(chunks, cfg):
            if ev.kind in {"partial", "final"} and cfg.hotwords:
                res = corrector.correct(ev.text)
                yield TranscriptEvent(
                    kind=ev.kind,
                    text=res.corrected_text,
                    recv_monotonic_ns=time.perf_counter_ns(),
                    audio_cursor_ms=ev.audio_cursor_ms,
                    utterance_id=ev.utterance_id,
                    confidence=ev.confidence,
                    language=ev.language,
                    hotword_matches=res.matched_terms,
                )
            else:
                yield ev

    async def close(self) -> None:
        await self._inner.close()
