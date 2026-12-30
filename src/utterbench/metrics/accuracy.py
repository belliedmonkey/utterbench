"""Track 2 accuracy metrics: WER, mixed code-switching MER, chrF++, Layer-1 hard-defect gate, and GSREval."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from utterbench.metrics.text_norm import normalize_text, tokenize_mixed

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?%?")
_EN_NEGATION_RE = re.compile(r"\b(?:not|never|no|none|cannot|can't|won't|don't|doesn't|didn't|isn't|aren't|without)\b")
_ZH_NEGATION_RE = re.compile(r"(?:没有|不是|不能|不要|不会|未|无|并不|并非|别|不)")
_JA_NEGATION_RE = re.compile(r"(?:ない|ません|なかった|ませんでした|ず|ぬ)")
_KO_NEGATION_RE = re.compile(r"(?:않|못|없|아니)")
_TR_NEGATION_RE = re.compile(r"(?:\bdeğil\b|\byok\b|\bhiç\b|\bme(?:z|di|yecek|miş)\b|\bma(?:z|dı|yacak|mış)\b)")


def levenshtein_distance(ref: list[str], hyp: list[str]) -> int:
    """Compute exact Levenshtein edit distance between token sequences."""
    if not ref:
        return len(hyp)
    if not hyp:
        return len(ref)
    prev = list(range(len(hyp) + 1))
    for i, r_tok in enumerate(ref, start=1):
        curr = [i] + [0] * len(hyp)
        for j, h_tok in enumerate(hyp, start=1):
            cost = 0 if r_tok == h_tok else 1
            curr[j] = min(
                prev[j] + 1,        # deletion
                curr[j - 1] + 1,    # insertion
                prev[j - 1] + cost, # substitution
            )
        prev = curr
    return prev[-1]


def word_error_rate(reference: str, hypothesis: str, locale: str = "en") -> float:
    """Locale-aware WER using Unicode NFC normalization."""
    ref_tokens = tokenize_mixed(reference, locale=locale)
    hyp_tokens = tokenize_mixed(hypothesis, locale=locale)
    if not ref_tokens:
        return 0.0 if not hyp_tokens else 1.0
    return levenshtein_distance(ref_tokens, hyp_tokens) / len(ref_tokens)


def mixed_error_rate(reference: str, hypothesis: str, locale: str = "zh-en") -> float:
    """Mixed Error Rate (character-level CJK + word-level Latin) for code-switching."""
    return word_error_rate(reference, hypothesis, locale=locale)


def _extract_ngrams(seq: list[str] | str, max_n: int) -> list[Counter[str | tuple[str, ...]]]:
    counters: list[Counter[str | tuple[str, ...]]] = []
    for n in range(1, max_n + 1):
        c: Counter[str | tuple[str, ...]] = Counter()
        if len(seq) >= n:
            for i in range(len(seq) - n + 1):
                gram = seq[i : i + n] if isinstance(seq, str) else tuple(seq[i : i + n])
                c[gram] += 1
        counters.append(c)
    return counters


def chrf_plus_plus(
    reference: str,
    hypothesis: str,
    locale: str = "en",
    char_order: int = 6,
    word_order: int = 2,
    beta: float = 2.0,
) -> float:
    """Compute chrF++ score in [0.0, 100.0] (character 1-6g + word 1-2g, beta=2).

    Preferred over bare word-level BLEU for agglutinative & morphologically rich
    languages (tr, ja, ko, de, ru, ar, etc.).
    """
    ref_norm = normalize_text(reference, locale=locale)
    hyp_norm = normalize_text(hypothesis, locale=locale)
    if not ref_norm and not hyp_norm:
        return 100.0
    if not ref_norm or not hyp_norm:
        return 0.0

    ref_chars = ref_norm.replace(" ", "")
    hyp_chars = hyp_norm.replace(" ", "")
    ref_words = tokenize_mixed(reference, locale=locale)
    hyp_words = tokenize_mixed(hypothesis, locale=locale)

    precisions: list[float] = []
    recalls: list[float] = []

    for r_cnt, h_cnt in zip(
        _extract_ngrams(ref_chars, char_order),
        _extract_ngrams(hyp_chars, char_order),
        strict=True,
    ):
        total_h = sum(h_cnt.values())
        total_r = sum(r_cnt.values())
        if total_h == 0 or total_r == 0:
            continue
        overlap = sum((r_cnt & h_cnt).values())
        precisions.append(overlap / total_h)
        recalls.append(overlap / total_r)

    for r_cnt, h_cnt in zip(
        _extract_ngrams(ref_words, word_order),
        _extract_ngrams(hyp_words, word_order),
        strict=True,
    ):
        total_h = sum(h_cnt.values())
        total_r = sum(r_cnt.values())
        if total_h == 0 or total_r == 0:
            continue
        overlap = sum((r_cnt & h_cnt).values())
        precisions.append(overlap / total_h)
        recalls.append(overlap / total_r)

    if not precisions or not recalls:
        return 0.0

    avg_p = sum(precisions) / len(precisions)
    avg_r = sum(recalls) / len(recalls)
    if avg_p == 0.0 and avg_r == 0.0:
        return 0.0

    beta_sq = beta * beta
    score = (1.0 + beta_sq) * (avg_p * avg_r) / (beta_sq * avg_p + avg_r)
    return round(score * 100.0, 2)


def _has_negation(text: str, locale: str) -> bool:
    norm = normalize_text(text, locale=locale)
    lang = locale.lower().split("-")[0]
    if lang == "zh":
        return bool(_ZH_NEGATION_RE.search(norm) or _EN_NEGATION_RE.search(norm))
    if lang == "ja":
        return bool(_JA_NEGATION_RE.search(norm))
    if lang == "ko":
        return bool(_KO_NEGATION_RE.search(norm))
    if lang == "tr":
        return bool(_TR_NEGATION_RE.search(norm))
    return bool(_EN_NEGATION_RE.search(norm))


@dataclass(frozen=True)
class Layer1DefectReport:
    """Binary one-strike release-gate checklist for speech/MT outputs."""

    passed: bool
    missing_numbers: tuple[str, ...]
    missing_entities: tuple[str, ...]
    negation_polarity_flip: bool
    clause_omission: bool
    hallucination_bloat: bool
    echo_leak: bool
    vad_gated_htr: float


def evaluate_layer1_hard_defects(
    reference: str,
    hypothesis: str,
    locale: str = "en",
    required_entities: tuple[str, ...] = (),
    echo_leak: bool = False,
    vad_gated_htr: float = 0.0,
) -> Layer1DefectReport:
    """Run deterministic Layer-1 hard-defect checks (one-strike veto)."""
    ref_norm = normalize_text(reference, locale=locale)
    hyp_norm = normalize_text(hypothesis, locale=locale)

    ref_nums = _NUMBER_RE.findall(ref_norm)
    hyp_nums = Counter(_NUMBER_RE.findall(hyp_norm))
    missing_nums: list[str] = []
    for num in ref_nums:
        if hyp_nums[num] > 0:
            hyp_nums[num] -= 1
        else:
            missing_nums.append(num)

    missing_ents = [
        ent for ent in required_entities if normalize_text(ent, locale=locale) not in hyp_norm
    ]

    neg_flip = _has_negation(reference, locale) != _has_negation(hypothesis, locale)

    ref_len = max(len(tokenize_mixed(reference, locale=locale)), 1)
    hyp_len = len(tokenize_mixed(hypothesis, locale=locale))
    clause_omission = bool(ref_norm) and (hyp_len / ref_len < 0.45)
    hallucination_bloat = bool(ref_norm) and (hyp_len / ref_len > 2.0)

    passed = (
        not missing_nums
        and not missing_ents
        and not neg_flip
        and not clause_omission
        and not hallucination_bloat
        and not echo_leak
        and vad_gated_htr == 0.0
    )
    return Layer1DefectReport(
        passed=passed,
        missing_numbers=tuple(missing_nums),
        missing_entities=tuple(missing_ents),
        negation_polarity_flip=neg_flip,
        clause_omission=clause_omission,
        hallucination_bloat=hallucination_bloat,
        echo_leak=echo_leak,
        vad_gated_htr=vad_gated_htr,
    )


def evaluate_gsr_non_speech(hypotheses: list[str]) -> dict[str, float | int | bool]:
    """Compute GSREval Hallucination Text Rate (HTR) on silence/noise probes.

    Any non-empty transcript on a confirmed non-speech clip counts as a failure.
    """
    if not hypotheses:
        return {"clips": 0, "hallucinated_clips": 0, "htr_pct": 0.0, "passed": True}
    hallucinated = sum(1 for h in hypotheses if h.strip())
    htr_pct = round((hallucinated / len(hypotheses)) * 100.0, 2)
    return {
        "clips": len(hypotheses),
        "hallucinated_clips": hallucinated,
        "htr_pct": htr_pct,
        "passed": hallucinated == 0,
    }
