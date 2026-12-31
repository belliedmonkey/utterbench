"""Unit tests for Wave 1 Overlap, Cross-Talk & Backchannel Interruption physics evaluator."""

from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

from utterbench.metrics.overlap import OverlapCase, evaluate_overlap_result, mix_at_sir_db

REPO_ROOT = Path(__file__).resolve().parents[1]


def _sine_pcm(freq_hz: float, duration_sec: float, amp: int = 8000, sr: int = 16000) -> list[int]:
    n = int(sr * duration_sec)
    return [int(round(amp * math.sin(2.0 * math.pi * freq_hz * (i / sr)))) for i in range(n)]


class TestOverlapSirMixer(unittest.TestCase):
    def test_exact_sir_calibration_across_sweep(self) -> None:
        primary = _sine_pcm(440.0, 2.0, amp=9000)
        interferer = _sine_pcm(660.0, 0.8, amp=6000)
        for target_sir in (12.0, 6.0, 0.0, -3.0):
            mixed, achieved = mix_at_sir_db(
                primary,
                interferer,
                sir_db=target_sir,
                offset_samples=8000,
                lead_samples=1600,
                tail_samples=1600,
            )
            self.assertIsNotNone(achieved)
            assert achieved is not None
            self.assertAlmostEqual(achieved, target_sir, delta=0.15)
            self.assertGreaterEqual(min(mixed), -32768)
            self.assertLessEqual(max(mixed), 32767)

    def test_clean_baseline_keeps_exact_primary(self) -> None:
        primary = _sine_pcm(440.0, 0.5, amp=5000)
        interferer = _sine_pcm(660.0, 0.3, amp=5000)
        mixed, achieved = mix_at_sir_db(primary, interferer, sir_db=None, offset_samples=1000)
        self.assertIsNone(achieved)
        self.assertEqual(mixed[1600 : 1600 + len(primary)], primary)


class TestOverlapEvaluatorAndDataset(unittest.TestCase):
    def _sample_case(self) -> OverlapCase:
        return OverlapCase(
            id="ov_bc_en_uhhuh_release",
            category="backchannel",
            language="en",
            primary_text="Deploy build 42 to the Tokyo cluster at 9:30 because latency dropped below 18 milliseconds.",
            interferer_text="Uh-huh, yeah.",
            anchor_numbers=("42", "9", "30", "18"),
            anchor_terms=("tokyo", "latency"),
            interferer_markers=("uh-huh", "uh huh", "yeah"),
        )

    def test_all_four_overlap_outcomes(self) -> None:
        case = self._sample_case()

        # 1. ROBUST_CLEAN
        r1 = evaluate_overlap_result(
            case=case,
            sir_db=6.0,
            final_transcript="Deploy build 42 to the Tokyo cluster at 9:30 because latency dropped below 18 milliseconds.",
            turn_events=[{"kind": "eot", "text": "Deploy build 42 to the Tokyo cluster at 9:30 because latency dropped below 18 milliseconds."}],
        )
        self.assertEqual(r1.outcome, "ROBUST_CLEAN")
        self.assertEqual(r1.false_turn_splits, 0)
        self.assertEqual(r1.interferer_leakage_count, 0)

        # 2. SPLIT_OR_LEAKED (backchannel leaked + false EoT split, primary still intact)
        r2 = evaluate_overlap_result(
            case=case,
            sir_db=0.0,
            final_transcript="Deploy build 42 to the Tokyo cluster. Uh-huh, yeah. At 9:30 because latency dropped below 18 milliseconds.",
            turn_events=[
                {"kind": "eot", "text": "Deploy build 42 to the Tokyo cluster."},
                {"kind": "eot", "text": "Uh-huh, yeah. At 9:30 because latency dropped below 18 milliseconds."},
            ],
        )
        self.assertEqual(r2.outcome, "SPLIT_OR_LEAKED")
        self.assertEqual(r2.false_turn_splits, 1)
        self.assertGreaterEqual(r2.interferer_leakage_count, 1)

        # 3. DEGRADED_PRIMARY (dropped critical numbers)
        r3 = evaluate_overlap_result(
            case=case,
            sir_db=0.0,
            final_transcript="Deploy build to the Tokyo cluster because latency dropped below milliseconds.",
            turn_events=[],
        )
        self.assertEqual(r3.outcome, "DEGRADED_PRIMARY")
        self.assertFalse(r3.layer1_passed)

        # 4. OVERLAP_COLLAPSE (hijacked by interferer / total loss)
        r4 = evaluate_overlap_result(
            case=case,
            sir_db=-3.0,
            final_transcript="Uh-huh, yeah.",
            turn_events=[],
        )
        self.assertEqual(r4.outcome, "OVERLAP_COLLAPSE")
        self.assertEqual(r4.anchor_hits, 0)

    def test_spoken_number_fairness_and_low_gain_sir_calibration(self) -> None:
        case = self._sample_case()
        # Deepgram Flux spells numbers out in words; MER must not penalize spoken-number ITN style.
        r = evaluate_overlap_result(
            case=case,
            sir_db=6.0,
            final_transcript="Deploy build forty two to the Tokyo cluster at nine thirty because latency dropped below eighteen milliseconds.",
            turn_events=[{"kind": "eot", "text": "Deploy build forty two to the Tokyo cluster at nine thirty because latency dropped below eighteen milliseconds."}],
        )
        self.assertEqual(r.outcome, "ROBUST_CLEAN")
        self.assertEqual(r.primary_mer_pct, 0.0)

        # Low-gain (-50 dBFS, peak=74) primary clip still calibrates SIR accurately.
        quiet_primary = _sine_pcm(440.0, 1.5, amp=74)
        quiet_interferer = _sine_pcm(660.0, 0.8, amp=200)
        _, achieved = mix_at_sir_db(quiet_primary, quiet_interferer, sir_db=0.0, offset_samples=4000)
        self.assertIsNotNone(achieved)
        assert achieved is not None
        self.assertAlmostEqual(achieved, 0.0, delta=0.25)

    def test_overlap_dataset_cc0_integrity(self) -> None:
        path = REPO_ROOT / "datasets/overlap_backchannel_v1/cases.json"
        self.assertTrue(path.exists())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["license"], "CC0-1.0")
        self.assertEqual(data["sir_sweep_db"], [None, 12, 6, 0, -3])
        self.assertGreaterEqual(len(data["cases"]), 6)


if __name__ == "__main__":
    unittest.main()
