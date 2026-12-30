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
from functools import lru_cache

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    StreamingAdapter,
    TranscriptEvent,
)

# Tokenizes Latin/alphanumeric spans (preserving exact byte offsets in mixed CJK/English text).
_LATIN_SPAN_RE = re.compile(r"[0-9A-Za-z]+(?:[\-\+\.'][0-9A-Za-z]+|\+\+)*")
_COMPACT_RE = re.compile(r"[^0-9a-z]+")
_DIGITS_RE = re.compile(r"\d+")
_SEP_RE = re.compile(r"[\s\-/]+")


def _compact(text: str) -> str:
    return _COMPACT_RE.sub("", text.lower())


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
    compact_len: int
    skeleton: str
    skel_len: int
    digits: tuple[str, ...]
    max_words: int


@lru_cache(maxsize=64)
def _compile_hotword_table(
    hotwords: tuple[str, ...],
) -> tuple[tuple[_CompiledHotword, ...], int, dict[str, str], dict[str, tuple[str, str]]]:
    compiled: list[_CompiledHotword] = []
    for hw in hotwords:
        comp = _compact(hw)
        if not comp:
            continue
        skel = phonetic_skeleton(hw)
        words = max(len(_LATIN_SPAN_RE.findall(hw)), 1)
        compiled.append(
            _CompiledHotword(
                canonical=hw,
                compact=comp,
                compact_len=len(comp),
                skeleton=skel,
                skel_len=len(skel),
                digits=tuple(_DIGITS_RE.findall(comp)),
                max_words=min(words + 2, 5),
            )
        )
    max_ngram = max((c.max_words for c in compiled), default=1)
    by_compact = {c.compact: c.canonical for c in compiled}
    glued_pairs: dict[str, tuple[str, str]] = {}
    for a in compiled:
        if a.compact_len < 3:
            continue
        for b in compiled:
            if b.compact_len < 3 or a.canonical == b.canonical:
                continue
            glued_pairs[a.compact + b.compact] = (a.canonical, b.canonical)
    return tuple(compiled), max_ngram, by_compact, glued_pairs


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
        (
            self._compiled,
            self._max_ngram,
            self._by_compact,
            self._glued_pairs,
        ) = _compile_hotword_table(tuple(hotwords))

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
                if hw.compact_len < 7:
                    continue
                score = self._score_candidate(tail, tail_skel, hw, req=0.78)
                if score >= 0.78 and (best is None or score > best[0]):
                    best = (score, f"{restored_word} {hw.canonical}", hw.canonical)
        return best

    def _score_candidate(
        self, cand_compact: str, cand_skel: str, hw: _CompiledHotword, req: float = 0.72
    ) -> float:
        if cand_compact == hw.compact:
            return 1.0
        c_len = len(cand_compact)
        h_len = hw.compact_len
        max_len = c_len if c_len >= h_len else h_len
        min_len = h_len if c_len >= h_len else c_len
        # Guard against wildly mismatched lengths (e.g., matching a 1-char word to a 12-char drug).
        if min_len / max_len < 0.55:
            return 0.0

        # Exact lossless lower-bound pruning on short phonetic skeleton before full lexical DP.
        cs_len = len(cand_skel)
        hs_len = hw.skel_len
        s_max = cs_len if cs_len >= hs_len else hs_len
        if s_max > 0:
            s_min = hs_len if cs_len >= hs_len else cs_len
            max_possible_skel = s_min / s_max
            if 0.55 * max_possible_skel + 0.45 < req:
                return 0.0

        skel_sim = _sim(cand_skel, hw.skeleton)
        # Even if lexical similarity were 1.0, total score cannot reach `req` -> lossless prune.
        if 0.55 * skel_sim + 0.45 < req:
            return 0.0

        lex_sim = _sim(cand_compact, hw.compact)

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
                if j - 1 > i:
                    between = text[spans[j - 2].end() : spans[j - 1].start()]
                    if not _SEP_RE.fullmatch(between):
                        break

                raw_slice = text[spans[i].start() : spans[j - 1].end()]
                cand_compact = _compact(raw_slice)
                if len(cand_compact) < 3:
                    continue

                # 0. Exact compact match (O(1) hash lookup).
                exact = self._by_compact.get(cand_compact)
                if exact is not None:
                    candidates.append((1.0, j - i, i, j, exact))
                    continue

                # 1. Exact adjacent-hotword gluing split (e.g., `FHIRHL 7` -> `FHIR HL7`).
                glued = self._glued_pairs.get(cand_compact)
                if glued is not None:
                    candidates.append((1.05, j - i, i, j, f"{glued[0]} {glued[1]}"))
                    continue

                cand_skel = phonetic_skeleton(raw_slice)
                cand_digits = tuple(_DIGITS_RE.findall(cand_compact))

                best_score = 0.0
                best_term: str | None = None
                for hw in self._compiled:
                    # Preserve digit fidelity when hotword contains explicit digits
                    # (e.g., `Qwen3-ASR` must not match `Qwen2-ASR`, `HL7` vs `HL8`).
                    if hw.digits and hw.digits != cand_digits:
                        continue
                    req = self.short_term_threshold if hw.compact_len <= 4 else self.threshold
                    score = self._score_candidate(cand_compact, cand_skel, hw, req=req)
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
