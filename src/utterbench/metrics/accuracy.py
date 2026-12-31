"""Track 2 accuracy metrics: WER, mixed code-switching MER, chrF++, Layer-1 hard-defect gate, and GSREval."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from utterbench.metrics.text_norm import normalize_text, tokenize_mixed

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?%?")
_EN_WORD_UNITS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_EN_WORD_TENS: dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_EN_ORDINALS: dict[str, int] = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "eleventh": 11,
    "twelfth": 12,
    "thirteenth": 13,
    "fourteenth": 14,
    "fifteenth": 15,
    "sixteenth": 16,
    "seventeenth": 17,
    "eighteenth": 18,
    "nineteenth": 19,
    "twentieth": 20,
    "thirtieth": 30,
    "fortieth": 40,
    "fiftieth": 50,
    "sixtieth": 60,
    "seventieth": 70,
    "eightieth": 80,
    "ninetieth": 90,
}
_CJK_DIGITS: dict[str, int] = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "兩": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CJK_NUM_SPAN_RE = re.compile(r"[零〇一二两兩三四五六七八九十百千万萬]+")
_MIXED_NUM_TOKEN_RE = re.compile(
    r"\d+(?:[.,]\d+)?%?"
    r"|[a-z]+(?:-[a-z]+)?"
    r"|[零〇一二两兩三四五六七八九十百千万萬]+"
)
_EN_NEGATION_RE = re.compile(r"\b(?:not|never|no|none|cannot|can't|won't|don't|doesn't|didn't|isn't|aren't|without)\b")
_ZH_NEGATION_RE = re.compile(r"(?:没有|不是|不能|不要|不会|未|无|并不|并非|别|不)")
_JA_NEGATION_RE = re.compile(r"(?:ない|ません|なかった|ませんでした|ず|ぬ)")
_KO_NEGATION_RE = re.compile(r"(?:않|못|없|아니)")
_TR_NEGATION_RE = re.compile(r"(?:\bdeğil\b|\byok\b|\bhiç\b|\bme(?:z|di|yecek|miş)\b|\bma(?:z|dı|yacak|mış)\b)")


def _parse_cjk_number(span: str) -> int | None:
    """Parse Chinese/Japanese cardinal numeral spans (e.g. `十四` -> 14, `四十` -> 40, `五十` -> 50)."""
    if not span:
        return None
    # Reject bare single `一`/`二` only when clearly non-numeric? No, keep faithful numeric spans,
    # except bare `万`/`百` alone without digit context when ambiguous; `十` alone is 10.
    if span in {"百", "千", "万", "萬"}:
        return None
    if len(span) == 1 and span in _CJK_DIGITS:
        return _CJK_DIGITS[span]
    if span == "十":
        return 10

    total = 0
    section = 0
    num = 0
    seen_mult = False
    for ch in span:
        if ch in _CJK_DIGITS:
            num = _CJK_DIGITS[ch]
        elif ch == "十":
            seen_mult = True
            section += (num if num != 0 else 1) * 10
            num = 0
        elif ch == "百":
            seen_mult = True
            section += (num if num != 0 else 1) * 100
            num = 0
        elif ch == "千":
            seen_mult = True
            section += (num if num != 0 else 1) * 1000
            num = 0
        elif ch in {"万", "萬"}:
            seen_mult = True
            section = (section + num) if (section + num) != 0 else 1
            total += section * 10000
            section = 0
            num = 0
        else:
            return None
    if not seen_mult and len(span) > 1:
        # Pure digit sequence like `二零二六`
        digits = "".join(str(_CJK_DIGITS[c]) for c in span if c in _CJK_DIGITS)
        return int(digits) if digits else None
    return total + section + num


def extract_canonical_numbers(text: str, locale: str = "en") -> list[str]:
    """Extract numbers in textual order, unifying Arabic digits with spoken EN & CJK number words.

    Prevents spoken `-teen`/`-ty` self-conditioning collapses (e.g. `"fifteen ... fifteen"`
    instead of `"fifteen ... fifty"`) and Mandarin minimal-pair swaps (`十四` vs `四十`)
    from slipping past Layer-1 hard-defect numeric checks.
    """
    norm = normalize_text(text, locale=locale)
    tokens = _MIXED_NUM_TOKEN_RE.findall(norm)
    out: list[str] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        # 1. Arabic number (possibly with decimal or trailing %)
        if _NUMBER_RE.fullmatch(tok):
            out.append(tok.replace(",", ""))
            i += 1
            continue

        # 2. CJK numeral span (e.g. `十四`, `四十`, `十五`, `五十`)
        if _CJK_NUM_SPAN_RE.fullmatch(tok):
            val = _parse_cjk_number(tok)
            if val is not None:
                out.append(str(val))
            i += 1
            continue

        # 3. Hyphenated English compound like `twenty-five` or `fifty-two`
        if "-" in tok:
            parts = tok.split("-")
            if len(parts) == 2 and parts[0] in _EN_WORD_TENS and parts[1] in _EN_WORD_UNITS:
                unit = _EN_WORD_UNITS[parts[1]]
                if 1 <= unit <= 9:
                    out.append(str(_EN_WORD_TENS[parts[0]] + unit))
                    i += 1
                    continue

        # 4. English tens (+ optional adjacent 1-9 unit, e.g. `fifty five`)
        if tok in _EN_WORD_TENS:
            val = _EN_WORD_TENS[tok]
            if i + 1 < n and tokens[i + 1] in _EN_WORD_UNITS and 1 <= _EN_WORD_UNITS[tokens[i + 1]] <= 9:
                val += _EN_WORD_UNITS[tokens[i + 1]]
                i += 2
            else:
                i += 1
            # Check trailing `hundred` / `thousand`
            if i < n and tokens[i] == "hundred":
                val *= 100
                i += 1
            if i < n and tokens[i] == "thousand":
                val *= 1000
                i += 1
            out.append(str(val))
            continue

        # 5. English 0..19 cardinal word (+ optional `hundred` / `thousand`)
        if tok in _EN_WORD_UNITS:
            # Avoid false positives on English indefinite pronoun/phrase "one" unless paired with
            # multiplier or another numeric cue? Wait: in utterances like "one synthetic take",
            # both ref and hyp share "one"; keeping exact 0..19 ensures symmetric Counter match
            # while catching 1/2/15/50 swaps cleanly.
            val = _EN_WORD_UNITS[tok]
            i += 1
            if i < n and tokens[i] == "hundred":
                val *= 100
                i += 1
                if i < n and tokens[i] == "and":
                    i += 1
                if i < n and tokens[i] in _EN_WORD_TENS:
                    val += _EN_WORD_TENS[tokens[i]]
                    i += 1
                    if i < n and tokens[i] in _EN_WORD_UNITS and 1 <= _EN_WORD_UNITS[tokens[i]] <= 9:
                        val += _EN_WORD_UNITS[tokens[i]]
                        i += 1
                elif i < n and tokens[i] in _EN_WORD_UNITS:
                    val += _EN_WORD_UNITS[tokens[i]]
                    i += 1
            if i < n and tokens[i] == "thousand":
                val *= 1000
                i += 1
            out.append(str(val))
            continue

        # 6. English ordinal word (`fifteenth`, `fiftieth`, etc.)
        if tok in _EN_ORDINALS:
            out.append(str(_EN_ORDINALS[tok]))
            i += 1
            continue

        i += 1
    return out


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

    ref_nums = extract_canonical_numbers(reference, locale=locale)
    hyp_nums = Counter(extract_canonical_numbers(hypothesis, locale=locale))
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
