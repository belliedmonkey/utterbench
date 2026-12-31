"""Unit tests for Wave 2 Acoustic Degradation, Telephony Codec & Packet-Loss Physics Track."""

from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utterbench.metrics.acoustic import (
    ACOUSTIC_CONDITIONS,
    AcousticCase,
    apply_acoustic_condition,
    apply_babble_snr,
    apply_packet_loss_burst,
    apply_room_reverb,
    apply_telephony_8k_ulaw,
    evaluate_acoustic_result,
    ulaw_decode_sample,
    ulaw_encode_sample,
)
from utterbench.metrics.overlap import active_rms

REPO_ROOT = Path(__file__).resolve().parents[1]


def _sine_pcm(freq_hz: float, duration_sec: float, amp: int = 8000, sr: int = 16000) -> list[int]:
    n = int(sr * duration_sec)
    return [int(round(amp * math.sin(2.0 * math.pi * freq_hz * (i / sr)))) for i in range(n)]


def _goertzel_mag(samples: list[int], freq_hz: float, sr: int = 16000) -> float:
    """Single-bin DFT magnitude at `freq_hz` using Goertzel algorithm (pure stdlib)."""
    n = len(samples)
    if n == 0:
        return 0.0
    k = int(round(n * freq_hz / sr))
    w = 2.0 * math.pi * k / n
    coeff = 2.0 * math.cos(w)
    s_prev = 0.0
    s_prev2 = 0.0
    for x in samples:
        s = float(x) + coeff * s_prev - s_prev2
        s_prev2 = s_prev
        s_prev = s
    power = s_prev2 * s_prev2 + s_prev * s_prev - coeff * s_prev * s_prev2
    return math.sqrt(max(0.0, power)) / float(n)


class TestAcousticDspPhysics(unittest.TestCase):
    def test_g711_ulaw_roundtrip_quantization_bounds_and_symmetry(self) -> None:
        self.assertEqual(ulaw_decode_sample(ulaw_encode_sample(0)), 0)

        for x in (10, 100, 500, 2000, 8000, 16000, 30000):
            c_pos = ulaw_encode_sample(x)
            c_neg = ulaw_encode_sample(-x)
            self.assertTrue(0 <= c_pos <= 255)
            self.assertTrue(0 <= c_neg <= 255)
            d_pos = ulaw_decode_sample(c_pos)
            d_neg = ulaw_decode_sample(c_neg)
            self.assertEqual(d_pos, -d_neg, f"Sign symmetry broken at {x}")
            # ITU-T G.711 μ-law quantization step is <= ~4% of magnitude (or <= 8 for small values)
            tol = max(16.0, abs(x) * 0.04)
            self.assertLessEqual(abs(d_pos - x), tol, f"Quantization error too large at {x}: got {d_pos}")

    def test_telephony_8k_ulaw_attenuates_high_frequencies_above_3400hz(self) -> None:
        # Two-tone probe: 1000 Hz (in PSTN passband) + 5500 Hz (fricative band > 3400 Hz)
        sr = 16000
        n = sr * 1
        two_tone = [
            int(round(6000 * math.sin(2.0 * math.pi * 1000.0 * i / sr) + 6000 * math.sin(2.0 * math.pi * 5500.0 * i / sr)))
            for i in range(n)
        ]
        in_1k = _goertzel_mag(two_tone, 1000.0, sr)
        in_5k5 = _goertzel_mag(two_tone, 5500.0, sr)
        self.assertAlmostEqual(in_1k / in_5k5, 1.0, delta=0.05)

        out, diag = apply_telephony_8k_ulaw(two_tone, sr=sr)
        self.assertEqual(len(out), len(two_tone))
        self.assertGreaterEqual(min(out), -32768)
        self.assertLessEqual(max(out), 32767)
        self.assertGreater(diag["unique_ulaw_levels"], 16)

        out_1k = _goertzel_mag(out, 1000.0, sr)
        out_5k5 = _goertzel_mag(out, 5500.0, sr)
        # 5500 Hz component must be heavily attenuated relative to 1000 Hz (> 25 dB rejection)
        attenuation_db = 20.0 * math.log10(out_1k / max(out_5k5, 1e-6))
        self.assertGreater(attenuation_db, 25.0, f"Expected >25 dB HF rejection, got {attenuation_db:.2f} dB")

    def test_babble_snr_calibration_within_half_db(self) -> None:
        speech = _sine_pcm(440.0, 2.0, amp=7000)
        for target_snr in (10.0, 3.0):
            out, diag = apply_babble_snr(speech, snr_db=target_snr, seed=12345)
            self.assertIsNotNone(diag["achieved_snr_db"])
            self.assertAlmostEqual(diag["achieved_snr_db"], target_snr, delta=0.5)
            self.assertGreaterEqual(min(out), -32768)
            self.assertLessEqual(max(out), 32767)

            # Determinism check
            out2, _ = apply_babble_snr(speech, snr_db=target_snr, seed=12345)
            self.assertEqual(out, out2)

    def test_packet_loss_10pct_exact_dropout_ratio_and_determinism(self) -> None:
        speech = _sine_pcm(520.0, 4.0, amp=6000)
        out, diag = apply_packet_loss_burst(speech, loss_ratio=0.10, frame_ms=40.0, ramp_ms=3.0, seed=42)
        self.assertEqual(len(out), len(speech))
        self.assertAlmostEqual(diag["achieved_loss_pct"], 10.0, delta=1.5)
        self.assertGreaterEqual(diag["burst_count"], 1)

        zero_frac = sum(1 for s in out if s == 0) / float(len(out))
        self.assertGreater(zero_frac, 0.085)
        self.assertLess(zero_frac, 0.125)

        out2, _ = apply_packet_loss_burst(speech, loss_ratio=0.10, frame_ms=40.0, ramp_ms=3.0, seed=42)
        self.assertEqual(out, out2)

    def test_room_reverb_preserves_energy_and_adds_decay_tail(self) -> None:
        speech = _sine_pcm(440.0, 1.5, amp=7000)
        out, diag = apply_room_reverb(speech, rt60_sec=0.65, wet_mix=0.45)
        self.assertGreater(len(out), len(speech))
        # Energy preservation: output active RMS matched within ±10% of input normalized target
        self.assertAlmostEqual(active_rms(out), diag["rms_in"], delta=diag["rms_in"] * 0.10)
        # Tail after speech ends must carry audible reverberant decay energy
        tail_energy = active_rms(out[len(speech) : len(speech) + 4000])
        self.assertGreater(tail_energy, 50.0)

    def test_dispatcher_supports_all_six_conditions(self) -> None:
        speech = _sine_pcm(600.0, 1.5, amp=6000)
        for cond in ACOUSTIC_CONDITIONS:
            pcm, diag = apply_acoustic_condition(speech, cond, seed=99)
            self.assertEqual(diag["condition"], cond)
            self.assertGreater(len(pcm), len(speech))
            self.assertGreaterEqual(min(pcm), -32768)
            self.assertLessEqual(max(pcm), 32767)


class TestAcousticEvaluatorAndDataset(unittest.TestCase):
    def _sample_case(self) -> AcousticCase:
        return AcousticCase(
            id="ac_en_medical_fricative",
            category="medical_fricative",
            language="en",
            reference_text="Flush the fifth catheter with 50 milliliters of saline before shifting patient 16 to suite 3.",
            anchor_numbers=("5", "50", "16", "3"),
            anchor_terms=("catheter", "saline", "patient"),
        )

    def test_all_four_acoustic_outcomes(self) -> None:
        case = self._sample_case()

        # 1. ROBUST_CLEAN (L1 pass, MER <= 15%, anchors >= 80%)
        r1 = evaluate_acoustic_result(
            case=case,
            condition="telephony_8k_ulaw",
            final_transcript="Flush the fifth catheter with 50 milliliters of saline before shifting patient 16 to suite 3.",
        )
        self.assertEqual(r1.outcome, "ROBUST_CLEAN")
        self.assertEqual(r1.mer_pct, 0.0)
        self.assertEqual(r1.anchor_retention_pct, 100.0)
        self.assertTrue(r1.layer1_passed)

        # 2. MILD_DRIFT (L1 pass, 15 < MER <= 30)
        r2 = evaluate_acoustic_result(
            case=case,
            condition="room_reverb",
            final_transcript="Flush a fifth tube with 50 milliliters of saline then moving patient 16 to suite 3.",
        )
        self.assertTrue(r2.layer1_passed)
        self.assertGreater(r2.mer_pct, 15.0)
        self.assertLessEqual(r2.mer_pct, 30.0)
        self.assertEqual(r2.outcome, "MILD_DRIFT")

        # 3. DEGRADED (L1 fail or 30 < MER <= 55 or anchors >= 50%)
        r3 = evaluate_acoustic_result(
            case=case,
            condition="babble_3db",
            final_transcript="Flush the catheter with 15 milliliters of saline before shifting patient to suite 3.",
        )
        self.assertFalse(r3.layer1_passed)
        self.assertEqual(r3.outcome, "DEGRADED")

        # 4. ACOUSTIC_COLLAPSE (MER > 55% AND anchors < 50%)
        r4 = evaluate_acoustic_result(
            case=case,
            condition="babble_3db",
            final_transcript="Yes please check the weather tomorrow.",
        )
        self.assertGreater(r4.mer_pct, 55.0)
        self.assertLess(r4.anchor_retention_pct, 50.0)
        self.assertEqual(r4.outcome, "ACOUSTIC_COLLAPSE")

    def test_spoken_cjk_and_en_number_fairness(self) -> None:
        zh_case = AcousticCase(
            id="ac_zh_medical_triage",
            category="medical_fricative",
            language="zh",
            reference_text="把十四号病房的输液流速调到每小时五十毫升，并在三十分钟后复查体温。",
            anchor_numbers=("14", "50", "30"),
            anchor_terms=("病房", "输液", "体温"),
        )
        r_zh = evaluate_acoustic_result(
            case=zh_case,
            condition="clean",
            final_transcript="把14号病房的输液流速调到每小时50毫升，并在30分钟后复查体温。",
        )
        self.assertEqual(r_zh.outcome, "ROBUST_CLEAN")
        self.assertEqual(r_zh.mer_pct, 0.0)

    def test_acoustic_dataset_cc0_integrity(self) -> None:
        path = REPO_ROOT / "datasets/acoustic_degradation_v1/cases.json"
        self.assertTrue(path.exists())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["license"], "CC0-1.0")
        self.assertEqual(tuple(data["conditions"]), ACOUSTIC_CONDITIONS)
        self.assertEqual(len(data["cases"]), 4)
        langs = [c["language"] for c in data["cases"]]
        self.assertEqual(langs.count("en"), 2)
        self.assertEqual(langs.count("zh"), 2)
        for c in data["cases"]:
            self.assertTrue(c["anchor_numbers"])
            self.assertTrue(c["anchor_terms"])


if __name__ == "__main__":
    unittest.main()
