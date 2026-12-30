"""Unicode NFC and locale-aware text normalization for ASR & MT evaluation.

Enforces three strict rules:
1. Normalize all inputs to Unicode NFC before comparison.
2. Apply locale-aware case folding (e.g., Turkish `İ -> i` without leaking
   combining `U+0307`, and `I -> ı`) rather than bare ASCII `.lower()`.
3. Preserve intra-word apostrophes (`API'nin`, `Zoom'da`, `2026'da`) and
   split CJK characters individually so mixed ZH-EN code-switching is scored
   fairly without collapsing whole Chinese clauses into one token.
"""

from __future__ import annotations

import re
import unicodedata

# Matches either a single CJK ideograph / Kana / Hangul char, or an alphanumeric
# token that may contain intra-word apostrophes, hyphens, dots, or plus signs
# (e.g., `API'nin`, `Qwen3-ASR`, `chrF++`, `2026'da`).
_MIXED_TOKEN_RE = re.compile(
    r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]"
    r"|[0-9a-zA-Z\u00c0-\u024f\u0400-\u04ff\u0130\u0131]+"
    r"(?:['’\-\.\+][0-9a-zA-Z\u00c0-\u024f\u0400-\u04ff\u0130\u0131]+|\+\+)*"
)


def locale_fold(text: str, locale: str = "en") -> str:
    """Apply Unicode NFC normalization followed by locale-aware lowercasing."""
    nfc = unicodedata.normalize("NFC", text)
    lang = locale.lower().replace("_", "-").split("-")[0]
    if lang in {"tr", "az"}:
        # Handle dotted/dotless I explicitly before general lowercasing so
        # U+0130 (İ) never decomposes into `i + U+0307` and `I` maps to `ı`.
        out_chars: list[str] = []
        for ch in nfc:
            if ch == "\u0130":  # İ
                out_chars.append("i")
            elif ch == "I":
                out_chars.append("\u0131")  # ı
            else:
                out_chars.append(ch.lower())
        return unicodedata.normalize("NFC", "".join(out_chars))
    return unicodedata.normalize("NFC", nfc.lower())


def normalize_text(text: str, locale: str = "en") -> str:
    """Normalize punctuation spacing, curly apostrophes, NFC, and locale case."""
    folded = locale_fold(text, locale=locale)
    folded = folded.replace("\u2019", "'").replace("\u2018", "'")
    # Collapse whitespace cleanly while keeping apostrophes inside tokens.
    return " ".join(folded.split())


def tokenize_mixed(text: str, locale: str = "en") -> list[str]:
    """Tokenize multilingual and code-switched utterances deterministically."""
    norm = normalize_text(text, locale=locale)
    return _MIXED_TOKEN_RE.findall(norm)
