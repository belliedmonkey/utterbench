"""Unit tests for Unicode NFC, locale-aware folding, chrF++, Layer-1 hard-defect gate, and GSREval."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utterbench.metrics.accuracy import (
    chrf_plus_plus,
    evaluate_gsr_non_speech,
    evaluate_layer1_hard_defects,
    mixed_error_rate,
    word_error_rate,
)
from utterbench.metrics.text_norm import locale_fold, tokenize_mixed


class TestMetricsAccuracy(unittest.TestCase):
    def test_turkish_locale_folding_no_combining_dot_leak(self) -> None:
        folded = locale_fold("İSTANBUL IŞIK API'nin Zoom'da", locale="tr-TR")
        self.assertNotIn("\u0307", folded)
        self.assertIn("istanbul", folded)
        self.assertIn("ışık", folded)
        # In tr-TR, dotless `I` folds to `ı` while dotted `İ` folds to `i`,
        # and intra-word apostrophes (`API'nin`, `Zoom'da`, `2026'da`) stay intact.
        tokens = tokenize_mixed("İSTANBUL API'nin Zoom'da 2026'da", locale="tr-TR")
        self.assertEqual(tokens, ["istanbul", "apı'nin", "zoom'da", "2026'da"])

    def test_zh_en_code_switching_mer(self) -> None:
        ref = "我们今天迁到了 Qwen3-ASR 和 Parakeet TDT"
        hyp = "我们今天迁到了 Qwen3-ASR 和 Parakeet TDT"
        self.assertEqual(mixed_error_rate(ref, hyp, locale="zh-en"), 0.0)
        tokens = tokenize_mixed(ref, locale="zh-en")
        self.assertIn("qwen3-asr", tokens)
        self.assertIn("我", tokens)

    def test_chrf_plus_plus_identical_and_partial(self) -> None:
        self.assertEqual(chrf_plus_plus("API'nin yanıtı hazır", "API'nin yanıtı hazır", locale="tr"), 100.0)
        partial = chrf_plus_plus("API'nin yanıtı hazır", "API'nin yanıtı hazır değil", locale="tr")
        self.assertGreater(partial, 60.0)
        self.assertLess(partial, 95.0)

    def test_layer1_hard_defect_veto_catches_sov_negation_and_numbers(self) -> None:
        # Japanese SOV tail-negation flip must fail Layer-1 one-strike veto.
        rep_ja = evaluate_layer1_hard_defects(
            "この設定は変更しません",
            "この設定は変更します",
            locale="ja",
        )
        self.assertFalse(rep_ja.passed)
        self.assertTrue(rep_ja.negation_polarity_flip)

        # Missing number must fail Layer-1 one-strike veto.
        rep_num = evaluate_layer1_hard_defects(
            "Latency dropped to 42ms on M4",
            "Latency dropped to 80ms on M4",
            locale="en",
        )
        self.assertFalse(rep_num.passed)
        self.assertEqual(rep_num.missing_numbers, ("42",))

    def test_gsr_non_speech_htr(self) -> None:
        ok = evaluate_gsr_non_speech(["", "   ", ""])
        self.assertTrue(ok["passed"])
        self.assertEqual(ok["htr_pct"], 0.0)

        bad = evaluate_gsr_non_speech(["", "Thank you for watching."])
        self.assertFalse(bad["passed"])
        self.assertEqual(bad["htr_pct"], 50.0)

    def test_wer_basic(self) -> None:
        self.assertAlmostEqual(word_error_rate("hello world", "hello there"), 0.5)


if __name__ == "__main__":
    unittest.main()
