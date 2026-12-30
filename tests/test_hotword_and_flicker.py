"""Unit tests for Track 3 Deck-30 phonetic hotword biasing & Track 4 flicker metrics."""

from __future__ import annotations

import asyncio
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utterbench.adapters.base import RunConfig
from utterbench.adapters.mock_streaming import MockStreamingAdapter
from utterbench.adapters.post_corrector import PhoneticHotwordCorrector
from utterbench.metrics.flicker import compute_flicker_metrics
from utterbench.metrics.hotwords import compare_hotword_ab, compute_hotword_metrics
from utterbench.metrics.latency import summarize_latencies
from utterbench.runner.cooldown import build_interleaved_schedule
from utterbench.runner.streamer import run_single_stream

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestDeck30AndStreaming(unittest.TestCase):
    def test_deck30_mini_meets_day1_hypothesis_gate(self) -> None:
        cases_path = REPO_ROOT / "datasets" / "deck30_mini" / "deck30_cases.json"
        data = json.loads(cases_path.read_text(encoding="utf-8"))

        bare_hits = 0
        biased_hits = 0
        total = 0
        biased_fp = 0
        latencies: list[float] = []

        for case in data["cases"]:
            locale = case["language"]
            bare = compute_hotword_metrics(
                case["bare_asr_hypothesis"],
                case["target_terms"],
                all_hotwords=case["hotwords"],
                locale=locale,
            )
            corrector = PhoneticHotwordCorrector(case["hotwords"])
            res = corrector.correct(case["bare_asr_hypothesis"])
            latencies.append(res.elapsed_ms)
            biased = compute_hotword_metrics(
                res.corrected_text,
                case["target_terms"],
                all_hotwords=case["hotwords"],
                locale=locale,
            )
            bare_hits += bare.target_hits
            biased_hits += biased.target_hits
            biased_fp += biased.false_positives
            total += bare.target_total

        bare_recall = (bare_hits / total) * 100.0
        biased_recall = (biased_hits / total) * 100.0
        delta_recall = biased_recall - bare_recall
        p95_lat = summarize_latencies(latencies).p95_ms

        self.assertGreaterEqual(delta_recall, 30.0)
        self.assertLessEqual(p95_lat, 80.0)
        self.assertEqual(biased_fp, 0)

        ab = compare_hotword_ab(
            compute_hotword_metrics("none", ["A", "B"]),
            compute_hotword_metrics("A and B", ["A", "B"]),
            delta_latency_ms=1.2,
        )
        self.assertTrue(ab.meets_hypothesis_gate)

    def test_flicker_metrics_detect_rewrites_vs_monotonic_appends(self) -> None:
        calm = compute_flicker_metrics(["Hello", "Hello world"], "Hello world today")
        self.assertEqual(calm.revision_count, 0)
        self.assertEqual(calm.flicker_rate_pct, 0.0)

        flickery = compute_flicker_metrics(
            ["Before finalizing phase two", "Before finalizing Phase-2 sema glue tide"],
            "Before finalizing Phase-2 Semaglutide",
        )
        self.assertGreater(flickery.revision_count, 0)
        self.assertGreater(flickery.flicker_rate_pct, 0.0)
        self.assertGreater(flickery.normalized_edit_churn, 0.0)

    def test_mock_adapter_streaming_and_pass5_rotation(self) -> None:
        schedule = build_interleaved_schedule(["a", "b", "c"], pass_k=5)
        self.assertEqual(len(schedule), 15)
        self.assertEqual([x[1] for x in schedule[:3]], ["a", "b", "c"])
        self.assertEqual([x[1] for x in schedule[3:6]], ["b", "c", "a"])

        adapter = MockStreamingAdapter()
        cfg = RunConfig(language="en", hotwords=("Semaglutide", "EMEA", "FHIR", "HL7", "Snowflake"))
        pcm = b"\x10\x00\xf0\xff" * 4800
        trace = asyncio.run(run_single_stream(adapter, pcm, cfg, chunk_ms=100, realtime=False))
        self.assertIsNotNone(trace.ttft_ms)
        self.assertIsNotNone(trace.ttfs_ms)
        self.assertIn("Semaglutide", trace.final_text)
        self.assertIn("FHIR", trace.final_text)
        self.assertIn("Snowflake", trace.final_text)


if __name__ == "__main__":
    unittest.main()
