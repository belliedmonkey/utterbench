"""Tests for Deck-30 10-case dataset, deterministic GSR probes, and schema/manifest verifier."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utterbench.adapters.post_corrector import PhoneticHotwordCorrector
from utterbench.datasets.gsr_generator import (
    CHANNELS,
    DEFAULT_SEED,
    DURATION_SEC,
    SAMPLE_RATE_HZ,
    SAMPLE_WIDTH_BYTES,
    generate_gsr_probes,
)
from utterbench.datasets.manifest_verifier import (
    has_banned_license,
    sha256_file,
    validate_against_schema,
    validate_leaderboard_data,
    validate_manifest_data,
    validate_scorecard_data,
    verify_repository,
)
from utterbench.metrics.accuracy import (
    chrf_plus_plus,
    evaluate_layer1_hard_defects,
    mixed_error_rate,
)
from utterbench.metrics.hotwords import compare_hotword_ab, compute_hotword_metrics
from utterbench.metrics.latency import summarize_latencies
from utterbench.metrics.text_norm import normalize_text

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestDeck30TenCaseSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.cases_path = REPO_ROOT / "datasets" / "deck30_mini" / "deck30_cases.json"
        self.data = json.loads(self.cases_path.read_text(encoding="utf-8"))
        self.cases = self.data["cases"]

    def test_ten_cases_structure_and_domain_coverage(self) -> None:
        self.assertEqual(self.data["license"], "CC0-1.0")
        self.assertEqual(len(self.cases), 10)

        ids = [c["id"] for c in self.cases]
        self.assertEqual(len(set(ids)), 10, "Case IDs must be unique")

        zh_en_cases = [c for c in self.cases if c["language"] == "zh-en"]
        en_cases = [c for c in self.cases if c["language"] == "en"]
        self.assertEqual(len(zh_en_cases), 3, "Expected 3 Mandarin-English code-switching cases")
        self.assertEqual(len(en_cases), 7, "Expected 7 accented English domain cases")

        domains = {c["domain"] for c in en_cases}
        expected_en_domains = {
            "biotech-clinical",
            "fintech-trading",
            "cloud-security",
            "semiconductor-eda",
            "robotics-ros2",
            "kubernetes-observability",
            "healthcare-fhir",
        }
        self.assertEqual(domains, expected_en_domains)

        total_distractors = 0
        for case in self.cases:
            locale = case["language"]
            hotwords = case["hotwords"]
            targets = case["target_terms"]

            self.assertEqual(len(hotwords), 30, f"{case['id']} must have exactly 30 hotwords")
            self.assertEqual(len(targets), 10, f"{case['id']} must have exactly 10 target_terms")

            norm_hw = [normalize_text(h, locale=locale) for h in hotwords]
            self.assertEqual(len(set(norm_hw)), 30, f"{case['id']} has duplicate hotwords")

            norm_targets = {normalize_text(t, locale=locale) for t in targets}
            self.assertTrue(
                norm_targets.issubset(set(norm_hw)),
                f"{case['id']} target_terms must be a subset of hotwords",
            )

            distractors = [h for h in hotwords if normalize_text(h, locale=locale) not in norm_targets]
            self.assertEqual(len(distractors), 20, f"{case['id']} must have exactly 20 distractors")
            total_distractors += len(distractors)

            ref_m = compute_hotword_metrics(
                case["reference_text"], targets, all_hotwords=hotwords, locale=locale
            )
            self.assertEqual(
                ref_m.target_hits,
                10,
                f"{case['id']} reference_text missing targets: {ref_m.missed_terms}",
            )
            self.assertEqual(
                ref_m.false_positives,
                0,
                f"{case['id']} distractor leaked into reference_text",
            )

            bare_m = compute_hotword_metrics(
                case["bare_asr_hypothesis"], targets, all_hotwords=hotwords, locale=locale
            )
            self.assertEqual(
                bare_m.false_positives,
                0,
                f"{case['id']} distractor leaked into bare_asr_hypothesis",
            )
            self.assertLess(
                bare_m.target_hits,
                10,
                f"{case['id']} bare_asr_hypothesis must contain realistic ASR errors",
            )

        self.assertEqual(total_distractors, 200)

    def test_ten_cases_pass_deck30_hypothesis_gate_with_zero_false_positives(self) -> None:
        bare_hits = 0
        biased_hits = 0
        total_targets = 0
        biased_fp = 0
        all_latencies_ms: list[float] = []

        for case in self.cases:
            locale = case["language"]
            ref = case["reference_text"]
            bare_hyp = case["bare_asr_hypothesis"]
            hotwords = case["hotwords"]
            targets = case["target_terms"]

            bare_m = compute_hotword_metrics(bare_hyp, targets, all_hotwords=hotwords, locale=locale)
            corrector = PhoneticHotwordCorrector(hotwords)

            rep_latencies: list[float] = []
            res = None
            for _ in range(5):
                res = corrector.correct(bare_hyp)
                rep_latencies.append(res.elapsed_ms)
            assert res is not None
            all_latencies_ms.extend(rep_latencies)

            biased_m = compute_hotword_metrics(
                res.corrected_text, targets, all_hotwords=hotwords, locale=locale
            )
            ab = compare_hotword_ab(
                bare_m,
                biased_m,
                delta_latency_ms=summarize_latencies(rep_latencies).p50_ms,
                min_gain_pct=30.0,
                max_added_latency_ms=80.0,
            )
            self.assertTrue(
                ab.meets_hypothesis_gate,
                f"{case['id']} failed Deck-30 gate: delta={ab.delta_recall_pct}%, lat={ab.delta_latency_ms}ms",
            )
            self.assertEqual(
                biased_m.false_positives,
                0,
                f"{case['id']} produced distractor false positives in: {res.corrected_text}",
            )
            self.assertEqual(
                mixed_error_rate(ref, res.corrected_text, locale=locale),
                0.0,
                f"{case['id']} residual MER in: {res.corrected_text}",
            )
            self.assertEqual(chrf_plus_plus(ref, res.corrected_text, locale=locale), 100.0)

            l1 = evaluate_layer1_hard_defects(
                ref,
                res.corrected_text,
                locale=locale,
                required_entities=tuple(targets),
            )
            self.assertTrue(l1.passed, f"{case['id']} failed Layer-1 gate: {l1}")

            # Verify invariance to hotword list ordering (no hidden tie-breaking on target-first order).
            rev_res = PhoneticHotwordCorrector(list(reversed(hotwords))).correct(bare_hyp)
            rev_m = compute_hotword_metrics(
                rev_res.corrected_text, targets, all_hotwords=hotwords, locale=locale
            )
            self.assertEqual(rev_m.target_hits, 10, f"{case['id']} degraded under reversed hotwords")
            self.assertEqual(rev_m.false_positives, 0, f"{case['id']} FP under reversed hotwords")

            bare_hits += bare_m.target_hits
            biased_hits += biased_m.target_hits
            biased_fp += biased_m.false_positives
            total_targets += bare_m.target_total

        self.assertEqual(total_targets, 100)
        bare_recall = (bare_hits / total_targets) * 100.0
        biased_recall = (biased_hits / total_targets) * 100.0
        delta_recall = biased_recall - bare_recall
        p95_ms = summarize_latencies(all_latencies_ms).p95_ms

        self.assertGreaterEqual(delta_recall, 30.0)
        self.assertLessEqual(p95_ms, 80.0)
        self.assertEqual(biased_fp, 0)

    def test_deck30_manifest_in_sync_with_cases(self) -> None:
        manifest = json.loads((REPO_ROOT / "manifests" / "deck30-v1.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["items"]), 10)
        for case, item in zip(self.cases, manifest["items"], strict=True):
            self.assertEqual(case["reference_text"], item["reference_text"])
            self.assertEqual(case["hotwords"], item["hotwords"])
            self.assertEqual(case["target_terms"], item["target_terms"])


class TestGsrDeterministicProbes(unittest.TestCase):
    def test_bundled_gsr_wavs_reproducible_and_match_manifest(self) -> None:
        manifest_path = REPO_ROOT / "manifests" / "non-speech-gsr-v1.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["license"], "CC0-1.0")
        self.assertEqual(manifest["redistribution_policy"], "bundled-cc0")
        self.assertEqual(len(manifest["items"]), 3)

        expected_files = {
            "gsr_silence_3s": "datasets/gsr_mini/silence_3s.wav",
            "gsr_pink_noise_3s": "datasets/gsr_mini/pink_noise_3s.wav",
            "gsr_room_tone_clicks_3s": "datasets/gsr_mini/room_tone_clicks_3s.wav",
        }

        total_bytes = 0
        manifest_hashes: dict[str, str] = {}
        for item in manifest["items"]:
            self.assertEqual(item["audio_path"], expected_files[item["id"]])
            self.assertTrue(item["is_non_speech"])
            self.assertEqual(item["reference_text"], "")
            self.assertEqual(item["duration_sec"], DURATION_SEC)

            wav_path = REPO_ROOT / item["audio_path"]
            self.assertTrue(wav_path.is_file(), f"Missing bundled WAV: {wav_path}")
            total_bytes += wav_path.stat().st_size

            actual_sha = sha256_file(wav_path)
            self.assertEqual(actual_sha, item["sha256"])
            manifest_hashes[item["id"]] = item["sha256"]

            with wave.open(str(wav_path), "rb") as wf:
                self.assertEqual(wf.getnchannels(), CHANNELS)
                self.assertEqual(wf.getsampwidth(), SAMPLE_WIDTH_BYTES)
                self.assertEqual(wf.getframerate(), SAMPLE_RATE_HZ)
                self.assertEqual(wf.getnframes(), int(SAMPLE_RATE_HZ * DURATION_SEC))

        self.assertLess(total_bytes, 300_000, f"Bundled GSR WAVs exceed 300 KB: {total_bytes} B")

        # Regenerate into a fresh temporary directory and verify bit-exact SHA-256 match.
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = generate_gsr_probes(Path(tmp), seed=DEFAULT_SEED)
            self.assertEqual(len(artifacts), 3)
            by_id = {a.id: a for a in artifacts}
            for probe_id, expected_sha in manifest_hashes.items():
                self.assertEqual(by_id[probe_id].sha256, expected_sha)

            # Verify acoustic characteristics of each synthetic probe.
            self.assertEqual(by_id["gsr_silence_3s"].peak_abs, 0)
            self.assertEqual(by_id["gsr_silence_3s"].rms, 0.0)
            self.assertGreater(by_id["gsr_pink_noise_3s"].rms, 100.0)
            self.assertLess(by_id["gsr_pink_noise_3s"].peak_abs, 10000)
            clicks = by_id["gsr_room_tone_clicks_3s"]
            self.assertGreater(clicks.peak_abs, 2500)
            self.assertGreater(clicks.peak_abs / max(clicks.rms, 1.0), 10.0)


class TestManifestAndSchemaVerifier(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest_schema = json.loads(
            (REPO_ROOT / "schemas" / "manifest.schema.json").read_text(encoding="utf-8")
        )
        self.scorecard_schema = json.loads(
            (REPO_ROOT / "schemas" / "scorecard.schema.json").read_text(encoding="utf-8")
        )
        self.audio_frame_schema = json.loads(
            (REPO_ROOT / "schemas" / "audio_frame.schema.json").read_text(encoding="utf-8")
        )
        self.event_stream_schema = json.loads(
            (REPO_ROOT / "schemas" / "event_stream.schema.json").read_text(encoding="utf-8")
        )

    def test_verify_repository_passes_all_manifests_scorecards_and_leaderboard(self) -> None:
        report = verify_repository(REPO_ROOT)
        self.assertTrue(report.passed, f"Repository verification failed: {report.errors}")
        self.assertEqual(report.errors, ())
        self.assertEqual(
            set(report.checked_manifests),
            {
                "manifests/deck30-v1.json",
                "manifests/meetings-ccby-v1.json",
                "manifests/non-speech-gsr-v1.json",
            },
        )
        self.assertGreaterEqual(len(report.checked_scorecards), 1)
        self.assertEqual(report.checked_leaderboards, ("results/summary/leaderboard.json",))
        self.assertEqual(report.verified_audio_files, 3)

    def test_audio_frame_and_event_stream_schema_validation(self) -> None:
        valid_frame = {
            "frame_seq": 0,
            "sample_rate_hz": 16000,
            "channels": 1,
            "encoding": "pcm16le",
            "capture_monotonic_ns": 1000,
            "audio_cursor_ms": 0,
            "duration_ms": 100,
            "transport_type": "file-replay",
            "is_final": False,
        }
        self.assertEqual(validate_against_schema(valid_frame, self.audio_frame_schema), [])

        bad_frame = dict(valid_frame, sample_rate_hz=44100, extra_field=True)
        errs = validate_against_schema(bad_frame, self.audio_frame_schema)
        self.assertTrue(any("sample_rate_hz" in e for e in errs))
        self.assertTrue(any("extra_field" in e for e in errs))

        valid_event = {
            "kind": "final",
            "text": "Semaglutide cohort ready",
            "recv_monotonic_ns": 4200,
            "audio_cursor_ms": 1200,
            "confidence": 0.96,
            "language": "en",
            "hotword_matches": ["Semaglutide"],
        }
        self.assertEqual(validate_against_schema(valid_event, self.event_stream_schema), [])

        bad_event = dict(valid_event, kind="invalid_kind", confidence=1.5)
        ev_errs = validate_against_schema(bad_event, self.event_stream_schema)
        self.assertTrue(any("kind" in e for e in ev_errs))
        self.assertTrue(any("confidence" in e for e in ev_errs))

    def test_verifier_rejects_banned_licenses_and_corrupted_hashes(self) -> None:
        for lic in ("GPL-3.0", "AGPL-3.0-only", "CC-BY-NC-4.0", "CC BY-NC 2.0", "GPLv2"):
            self.assertIsNotNone(has_banned_license(lic), f"Failed to flag banned license {lic}")
        for ok_lic in ("Apache-2.0", "MIT", "CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0"):
            self.assertIsNone(has_banned_license(ok_lic), f"Falsely flagged allowed license {ok_lic}")

        # Tampered manifest: banned license + bad sha256 + bad track enum.
        gsr_manifest = json.loads(
            (REPO_ROOT / "manifests" / "non-speech-gsr-v1.json").read_text(encoding="utf-8")
        )
        tampered = copy.deepcopy(gsr_manifest)
        tampered["track"] = "track99_invalid"
        tampered["license"] = "CC-BY-NC-4.0"
        tampered["items"][0]["sha256"] = "0" * 64
        errs, _ = validate_manifest_data(
            tampered,
            manifest_name="tampered.json",
            repo_root=REPO_ROOT,
            manifest_schema=self.manifest_schema,
        )
        self.assertTrue(any("track" in e for e in errs))
        self.assertTrue(any("banned license" in e for e in errs))
        self.assertTrue(any("sha256 mismatch" in e for e in errs))

        # Tampered scorecard: banned license + boolean pass_k (must not pass integer check).
        sc = json.loads(
            (REPO_ROOT / "results" / "runs" / "dryrun-deck30-ab" / "scorecard.json").read_text(
                encoding="utf-8"
            )
        )
        bad_sc = copy.deepcopy(sc)
        bad_sc["license_tag"] = "GPL-3.0"
        bad_sc["pass_k"] = True
        bad_sc["mode"] = "quantum"
        sc_errs = validate_scorecard_data(
            bad_sc,
            scorecard_name="bad_scorecard.json",
            scorecard_schema=self.scorecard_schema,
        )
        self.assertTrue(any("banned license" in e for e in sc_errs))
        self.assertTrue(any("pass_k" in e for e in sc_errs))
        self.assertTrue(any("mode" in e for e in sc_errs))

        # Tampered leaderboard: mismatched entry_count.
        lb = json.loads(
            (REPO_ROOT / "results" / "summary" / "leaderboard.json").read_text(encoding="utf-8")
        )
        bad_lb = copy.deepcopy(lb)
        bad_lb["entry_count"] = 99
        lb_errs = validate_leaderboard_data(
            bad_lb,
            leaderboard_name="bad_leaderboard.json",
            scorecard_schema=self.scorecard_schema,
        )
        self.assertTrue(any("entry_count" in e for e in lb_errs))


if __name__ == "__main__":
    unittest.main()
