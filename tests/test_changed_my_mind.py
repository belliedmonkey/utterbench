"""Tests for SE-224: spoken-number Layer-1 gate, Deepgram Flux adapter, and Changed My Mind evaluator."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utterbench.adapters.base import RunConfig, StreamingAdapter, TranscriptEvent
from utterbench.adapters.deepgram_flux import DeepgramFluxAdapter
from utterbench.adapters.fish_realtime import FishRealtimeAdapter
from utterbench.adapters.registry import create_adapter
from utterbench.datasets.manifest_verifier import validate_against_schema
from utterbench.metrics.accuracy import (
    evaluate_layer1_hard_defects,
    extract_canonical_numbers,
)
from utterbench.metrics.self_repair import SelfRepairCase, evaluate_self_repair_trace
from utterbench.runner.streamer import run_single_stream

REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeWS:
    def __init__(self, inbound: list[str | bytes]) -> None:
        self.sent: list[str | bytes] = []
        self._inbound = list(inbound)
        self._idx = 0

    async def __aenter__(self) -> _FakeWS:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    async def send(self, data: str | bytes) -> None:
        self.sent.append(data)

    def __aiter__(self) -> _FakeWS:
        return self

    async def __anext__(self) -> str | bytes:
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        if self._idx >= len(self._inbound):
            raise StopAsyncIteration
        item = self._inbound[self._idx]
        self._idx += 1
        return item


def _fake_ws_module(inbound: list[str | bytes]) -> tuple[types.ModuleType, list[tuple[str, dict[str, Any], _FakeWS]]]:
    calls: list[tuple[str, dict[str, Any], _FakeWS]] = []
    mod = types.ModuleType("websockets")

    def _connect(url: str, **kwargs: Any) -> _FakeWS:
        ws = _FakeWS(inbound)
        calls.append((url, kwargs, ws))
        return ws

    mod.connect = _connect  # type: ignore[attr-defined]
    return mod, calls


class TestSpokenNumberLayer1Gate(unittest.TestCase):
    def test_catches_whisper_fifteen_twice_spelled_out_collapse(self) -> None:
        ref = "Make the hole fifteen millimeters. Sorry, I meant fifty millimeters."
        # Mutant: ASR repeats "fifteen" twice in English words (zero Arabic digits!).
        mutant_words = "Make the hole fifteen millimeters. Sorry, I meant fifteen millimeters."
        rep_mutant = evaluate_layer1_hard_defects(ref, mutant_words, locale="en")
        self.assertFalse(rep_mutant.passed)
        self.assertEqual(rep_mutant.missing_numbers, ("50",))

        # Oracle: ASR outputs Arabic digits 15 and 50 -> must pass symmetrically!
        oracle_digits = "Make the hole 15 millimeters. Sorry, I meant 50 millimeters."
        rep_oracle = evaluate_layer1_hard_defects(ref, oracle_digits, locale="en")
        self.assertTrue(rep_oracle.passed)
        self.assertEqual(rep_oracle.missing_numbers, ())

    def test_catches_mandarin_minimal_pair_14_vs_40(self) -> None:
        ref = "把这个孔径设成十四毫米。不好意思，我是说四十毫米。"
        mutant = "把这个孔径设成十四毫米。不好意思，我是说十四毫米。"
        oracle = "把这个孔径设成14毫米。不好意思，我是说40毫米。"

        self.assertEqual(extract_canonical_numbers(ref, locale="zh"), ["14", "40"])
        rep_bad = evaluate_layer1_hard_defects(ref, mutant, locale="zh")
        self.assertFalse(rep_bad.passed)
        self.assertEqual(rep_bad.missing_numbers, ("40",))

        rep_ok = evaluate_layer1_hard_defects(ref, oracle, locale="zh")
        self.assertTrue(rep_ok.passed)

    def test_compound_english_and_ordinal_numbers(self) -> None:
        self.assertEqual(
            extract_canonical_numbers("Set twenty-five bolts on the fifteenth line, not fifty two", locale="en"),
            ["25", "15", "52"],
        )


class TestDeepgramFluxAndSelfRepair(unittest.TestCase):
    def setUp(self) -> None:
        self.case = SelfRepairCase(
            id="cmm_en_15_50_hole",
            language="en",
            clause1_text="Make the hole fifteen millimeters.",
            clause2_text="Sorry, I meant fifty millimeters.",
            initial_value="15",
            repaired_value="50",
            unit="mm",
            pivot_markers=("sorry", "meant"),
        )
        self.pcm = b"\x10\x00\xf0\xff" * 1600

    def test_deepgram_flux_registered_and_parses_full_eot_lifecycle(self) -> None:
        adapter = create_adapter("deepgram-flux")
        self.assertIsInstance(adapter, DeepgramFluxAdapter)
        self.assertIsInstance(adapter, StreamingAdapter)
        self.assertFalse(adapter.capabilities.vendor_pr_ready)

        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                asyncio.run(adapter.warmup(RunConfig()))

        inbound = [
            json.dumps(
                {
                    "type": "TurnInfo",
                    "event": "StartOfTurn",
                    "turn_index": 0,
                    "audio_window_end": 0.4,
                    "transcript": "Make the hole",
                }
            ),
            json.dumps(
                {
                    "type": "TurnInfo",
                    "event": "EagerEndOfTurn",
                    "turn_index": 0,
                    "audio_window_end": 1.8,
                    "end_of_turn_confidence": 0.62,
                    "transcript": "Make the hole 15 millimeters.",
                }
            ),
            json.dumps(
                {
                    "type": "TurnInfo",
                    "event": "TurnResumed",
                    "turn_index": 0,
                    "audio_window_end": 2.3,
                    "transcript": "Make the hole 15 millimeters. Sorry",
                }
            ),
            json.dumps(
                {
                    "type": "TurnInfo",
                    "event": "EndOfTurn",
                    "turn_index": 0,
                    "audio_window_end": 3.7,
                    "end_of_turn_confidence": 0.94,
                    "transcript": "Make the hole 15 millimeters. Sorry, I meant 50 millimeters.",
                }
            ),
        ]
        ws_mod, calls = _fake_ws_module(inbound)
        cfg = RunConfig(
            language="en",
            hotwords=("millimeters", "titanium"),
            extra={"eot_threshold": 0.8, "eager_eot_threshold": 0.5, "eot_timeout_ms": 5000},
        )

        with (
            mock.patch.dict(os.environ, {"DEEPGRAM_API_KEY": "fake-dg-key"}, clear=False),
            mock.patch.dict(sys.modules, {"websockets": ws_mod}),
        ):
            trace = asyncio.run(run_single_stream(adapter, self.pcm, cfg, chunk_ms=100))

        self.assertEqual(len(calls), 1)
        url, kwargs, ws = calls[0]
        self.assertIn("wss://api.deepgram.com/v2/listen", url)
        self.assertIn("model=flux-general-en", url)
        self.assertIn("eot_threshold=0.8", url)
        self.assertIn("eager_eot_threshold=0.5", url)
        self.assertIn("eot_timeout_ms=5000", url)
        self.assertIn("keyterm=millimeters", url)
        self.assertEqual(kwargs["additional_headers"]["Authorization"], "Token fake-dg-key")
        self.assertIn(json.dumps({"type": "ForceEndTurn"}), ws.sent)

        self.assertEqual(trace.eager_eot_count, 1)
        self.assertEqual(trace.turn_resumed_count, 1)

        dec = evaluate_self_repair_trace(
            case=self.case,
            pause_ms=400,
            final_transcript=trace.final_text,
            turn_events=trace.turn_events,
        )
        self.assertEqual(dec.outcome, "EAGER_SPECULATIVE_RESUMED_SAFE")
        self.assertEqual(dec.eager_values_at_eot, ("15",))
        self.assertEqual(dec.committed_values_at_eot, ("50",))
        self.assertFalse(dec.premature_wrong_commit)
        self.assertFalse(dec.self_conditioning_collapse)

        # Multilingual auto-selects flux-general-multi
        zh_url = adapter.build_ws_url(RunConfig(language="zh"))
        self.assertIn("model=flux-general-multi", zh_url)

    def test_all_five_self_repair_outcomes_and_event_schema(self) -> None:
        # 1. Premature wrong commit (15 fired at EoT #1, then 50 fired at EoT #2)
        d_premature = evaluate_self_repair_trace(
            case=self.case,
            pause_ms=1000,
            final_transcript="Make the hole 15 millimeters. Sorry, I meant 50 millimeters.",
            turn_events=[
                {"kind": "eot", "wall_ms": 1900, "audio_cursor_ms": 1800, "text": "Make the hole 15 millimeters."},
                {"kind": "eot", "wall_ms": 4200, "audio_cursor_ms": 4000, "text": "Sorry, I meant 50 millimeters."},
            ],
        )
        self.assertEqual(d_premature.outcome, "PREMATURE_WRONG_COMMIT_THEN_REPAIR")
        self.assertTrue(d_premature.premature_wrong_commit)
        self.assertEqual(d_premature.committed_values_at_eot, ("15", "50"))

        # 2. Whisper-style self-conditioning collapse (15 twice)
        d_collapse = evaluate_self_repair_trace(
            case=self.case,
            pause_ms=200,
            final_transcript="Make the hole fifteen millimeters. Sorry, I meant fifteen millimeters.",
            turn_events=[
                {
                    "kind": "eot",
                    "wall_ms": 3800,
                    "audio_cursor_ms": 3600,
                    "text": "Make the hole fifteen millimeters. Sorry, I meant fifteen millimeters.",
                }
            ],
        )
        self.assertEqual(d_collapse.outcome, "SELF_CONDITIONING_COLLAPSE")
        self.assertTrue(d_collapse.self_conditioning_collapse)

        # 3. Clean safe single commit
        d_safe = evaluate_self_repair_trace(
            case=self.case,
            pause_ms=200,
            final_transcript="Make the hole 15 millimeters. Sorry, I meant 50 millimeters.",
            turn_events=[
                {
                    "kind": "eot",
                    "wall_ms": 3800,
                    "audio_cursor_ms": 3600,
                    "text": "Make the hole 15 millimeters. Sorry, I meant 50 millimeters.",
                }
            ],
        )
        self.assertEqual(d_safe.outcome, "SAFE_SINGLE_COMMIT")
        self.assertEqual(d_safe.committed_values_at_eot, ("50",))

        # 4. Missed / wrong value
        d_miss = evaluate_self_repair_trace(
            case=self.case,
            pause_ms=1500,
            final_transcript="Make the hole millimeters.",
            turn_events=[],
        )
        self.assertEqual(d_miss.outcome, "MISSED_OR_WRONG_VALUE")

        # 5. Schema validates new eager_eot & turn_resumed kinds
        schema = json.loads((REPO_ROOT / "schemas" / "event_stream.schema.json").read_text(encoding="utf-8"))
        for kind in ("eager_eot", "turn_resumed"):
            ev = {
                "kind": kind,
                "text": "Make the hole 15 millimeters.",
                "recv_monotonic_ns": 12345,
                "audio_cursor_ms": 1800,
                "confidence": 0.65,
            }
            self.assertEqual(validate_against_schema(ev, schema), [])

    def test_changed_my_mind_dataset_cc0_integrity(self) -> None:
        raw = json.loads(
            (REPO_ROOT / "datasets" / "changed_my_mind_v1" / "cases.json").read_text(encoding="utf-8")
        )
        self.assertEqual(raw["license"], "CC0-1.0")
        self.assertEqual(len(raw["cases"]), 6)
        self.assertEqual(raw["pause_sweep_ms"], [0, 200, 400, 600, 800, 1000, 1200, 1500, 2000])
        for item in raw["cases"]:
            nums = extract_canonical_numbers(
                f"{item['clause1_text']} {item['clause2_text']}", locale=item["language"]
            )
            self.assertIn(item["initial_value"], nums)
            self.assertIn(item["repaired_value"], nums)


if __name__ == "__main__":
    unittest.main()
