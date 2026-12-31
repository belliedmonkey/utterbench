"""Oracle + 6-Mutant conformance suite for SE-248:
- Anti-cheating Scorecard `findings` quarantine & `served_model` verification
- R-09 gapless sequence_number & single-terminal-event validation
- R-11 deterministic PCM abrupt-drop & spend-on-first-message two-token resume
- Gemini 3.8 Live native-audio modality / languageCodes hint / goAway & S2S radar stubs
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utterbench.adapters.base import RunConfig, StreamingAdapter, TranscriptEvent
from utterbench.adapters.gemini_live import GeminiLiveAdapter
from utterbench.adapters.mock_streaming import MockStreamingAdapter
from utterbench.adapters.registry import create_adapter
from utterbench.adapters.vendor_stubs import (
    GeminiTranslateLiveVendorStub,
    OpenAIRealtimeVendorStub,
)
from utterbench.cli import main as cli_main
from utterbench.datasets.manifest_verifier import (
    validate_against_schema,
    validate_leaderboard_data,
    validate_scorecard_data,
)
from utterbench.metrics.protocol_resilience import (
    TwoTokenResumeLedger,
    evaluate_r09_stream_integrity,
    run_r11_drop_resume_probe,
)
from utterbench.report.scorecard import (
    aggregate_leaderboard,
    build_scorecard,
    classify_served_model,
    is_scorecard_disqualified,
    render_scorecard_markdown,
    write_scorecard_bundle,
)
from utterbench.runner.streamer import stream_pcm_bytes
from utterbench.runner.suite_runner import validate_scorecard

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_clean_scorecard(
    *,
    run_id: str = "oracle-clean-run",
    model_version: str = "gpt-realtime-2.1",
    served_model: str | None = "gpt-realtime-2.1",
    served_model_status: str | None = None,
    findings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return build_scorecard(
        run_id=run_id,
        adapter_id="mock-streaming",
        model_version=model_version,
        mode="cloud",
        transport="direct-ws",
        license_tag="Apache-2.0",
        shipping_status="commercial-eligible",
        provenance="reproduced-by-ci",
        pass_k=5,
        manifest_sha256="a" * 64,
        tracks={
            "track1_latency": {"ttft_ms": {"p50_ms": 120.0}},
            "track2_accuracy": {"mer_pct": 4.2, "chrf_pp": 91.5, "layer1_pass_rate_pct": 100.0},
            "gsr_non_speech": {"clips": 3, "hallucinated_clips": 0, "htr_pct": 0.0, "passed": True},
        },
        repo_root=REPO_ROOT,
        served_model=served_model,
        served_model_status=served_model_status,
        findings=findings,
    )


class TestFindingsQuarantineAndServedModelGate(unittest.TestCase):
    """Oracle + Mutants M1 & M2 for Scorecard anti-cheating and leaderboard quarantine."""

    def setUp(self) -> None:
        self.scorecard_schema = json.loads(
            (REPO_ROOT / "schemas" / "scorecard.schema.json").read_text(encoding="utf-8")
        )

    def test_oracle_confirmed_and_unconfirmed_scorecards_enter_ranked_leaderboard(self) -> None:
        confirmed = _make_clean_scorecard(
            run_id="oracle-confirmed",
            model_version="models/gpt-realtime-2.1",
            served_model="gpt-realtime-2.1",
        )
        self.assertEqual(confirmed["served_model_status"], "confirmed")
        self.assertEqual(confirmed["findings"], [])
        self.assertFalse(is_scorecard_disqualified(confirmed))
        validate_scorecard(confirmed)
        self.assertEqual(
            validate_scorecard_data(
                confirmed,
                scorecard_name="confirmed.json",
                scorecard_schema=self.scorecard_schema,
            ),
            [],
        )

        # Unconfirmed served_model (e.g. Gemini Live) is advisory-only, NOT disqualified.
        status, auto_findings = classify_served_model("gemini-3.8-live", None)
        self.assertEqual(status, "unconfirmed")
        self.assertEqual(len(auto_findings), 1)
        self.assertFalse(auto_findings[0]["disqualifying"])

        unconfirmed = _make_clean_scorecard(
            run_id="oracle-unconfirmed",
            model_version="gemini-3.8-live",
            served_model=None,
            served_model_status="unconfirmed",
            findings=auto_findings,
        )
        self.assertFalse(is_scorecard_disqualified(unconfirmed))
        validate_scorecard(unconfirmed)
        self.assertEqual(
            validate_scorecard_data(
                unconfirmed,
                scorecard_name="unconfirmed.json",
                scorecard_schema=self.scorecard_schema,
            ),
            [],
        )

        md = render_scorecard_markdown(unconfirmed)
        self.assertIn("Served Model", md)
        self.assertIn("unconfirmed", md)
        self.assertIn("Integrity Findings", md)

    def test_mutant_m1_served_model_mismatch_and_forged_confirmation_caught(self) -> None:
        # M1a: Forged confirmation where requested != wire served_model -> MUST FAIL validation.
        forged = _make_clean_scorecard(
            run_id="m1a-forged",
            model_version="gemini-3.8-live",
            served_model="gemini-2.5-flash",
            served_model_status="confirmed",
            findings=[],
        )
        with self.assertRaises(ValueError):
            validate_scorecard(forged)
        errs = validate_scorecard_data(
            forged,
            scorecard_name="m1a.json",
            scorecard_schema=self.scorecard_schema,
        )
        self.assertTrue(any("conflicts" in e for e in errs), f"Expected conflict error, got {errs}")

        # M1b: Confirmed with null served_model -> MUST FAIL validation.
        forged_null = _make_clean_scorecard(
            run_id="m1b-null",
            model_version="gemini-3.8-live",
            served_model=None,
            served_model_status="confirmed",
            findings=[],
        )
        with self.assertRaises(ValueError):
            validate_scorecard(forged_null)

        # M1c: Honest mismatch -> automatically gets disqualifying finding & quarantined out of entries.
        mismatch = _make_clean_scorecard(
            run_id="m1c-mismatch",
            model_version="gemini-3.8-live",
            served_model="gemini-2.5-flash",
        )
        self.assertEqual(mismatch["served_model_status"], "mismatch")
        self.assertTrue(is_scorecard_disqualified(mismatch))
        self.assertEqual(
            validate_scorecard_data(
                mismatch,
                scorecard_name="m1c.json",
                scorecard_schema=self.scorecard_schema,
            ),
            [],
        )

        # Smuggling mismatch into leaderboard `entries` MUST FAIL `validate_leaderboard_data`.
        smuggled_lb = {
            "schema_version": "0.1.0",
            "generated_at_utc": "2026-12-31T00:00:00Z",
            "entry_count": 1,
            "entries": [mismatch],
        }
        lb_errs = validate_leaderboard_data(
            smuggled_lb,
            leaderboard_name="smuggled.json",
            scorecard_schema=self.scorecard_schema,
        )
        self.assertTrue(
            any("findings_quarantine" in e for e in lb_errs),
            f"Expected quarantine error, got {lb_errs}",
        )

    def test_mutant_m2_disqualifying_egress_or_escape_quarantined_by_aggregator(self) -> None:
        clean = _make_clean_scorecard(run_id="run-clean")
        cheated = _make_clean_scorecard(
            run_id="run-cheated-egress",
            findings=[
                {
                    "code": "unexpected_network_egress",
                    "disqualifying": True,
                    "detail": "Local adapter attempted outbound TCP connection during offline run.",
                    "case_id": "deck30_01",
                }
            ],
        )
        # M2b: Attempting to mark a disqualifying code as disqualifying=False MUST FAIL validation.
        downgraded = copy.deepcopy(cheated)
        downgraded["findings"][0]["disqualifying"] = False
        with self.assertRaises(ValueError):
            validate_scorecard(downgraded)
        self.assertTrue(
            any(
                "must set disqualifying=true" in e
                for e in validate_scorecard_data(
                    downgraded,
                    scorecard_name="downgraded.json",
                    scorecard_schema=self.scorecard_schema,
                )
            )
        )

        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            write_scorecard_bundle(clean, runs_dir / "01-clean")
            write_scorecard_bundle(cheated, runs_dir / "02-cheated")
            out_lb = Path(tmp) / "summary" / "leaderboard.json"
            payload = aggregate_leaderboard(runs_dir, out_lb)

            self.assertEqual(payload["entry_count"], 1)
            self.assertEqual(payload["quarantined_count"], 1)
            self.assertEqual([e["run_id"] for e in payload["entries"]], ["run-clean"])
            self.assertEqual(
                [q["run_id"] for q in payload["findings_quarantine"]],
                ["run-cheated-egress"],
            )
            self.assertEqual(
                validate_leaderboard_data(
                    payload,
                    leaderboard_name="leaderboard.json",
                    scorecard_schema=self.scorecard_schema,
                ),
                [],
            )


class TestR09AndR11ProtocolResilience(unittest.TestCase):
    """Oracle + Mutants M3, M4, M5 for R-09 gapless sequence & R-11 two-token drop-resume."""

    def setUp(self) -> None:
        self.event_schema = json.loads(
            (REPO_ROOT / "schemas" / "event_stream.schema.json").read_text(encoding="utf-8")
        )

    def test_oracle_r09_and_r11_pass_on_mock_adapter_and_cli(self) -> None:
        adapter = MockStreamingAdapter()
        pcm1 = b"\x10\x00\xf0\xff" * 4800
        pcm2 = b"\x20\x00\xe0\xff" * 3200
        cfg = RunConfig(language="en", hotwords=("Semaglutide", "EMEA", "FHIR", "HL7", "Snowflake"))

        report = asyncio.run(
            run_r11_drop_resume_probe(
                adapter,
                pre_drop_pcm=pcm1,
                post_drop_pcm=pcm2,
                expected_context_token="Semaglutide",
                cfg=cfg,
            )
        )
        self.assertTrue(report.passed, f"Oracle R-11 failed: {report.errors}")
        self.assertTrue(report.paused_emitted)
        self.assertTrue(report.resumed_emitted)
        self.assertTrue(report.lost_handshake_retry_passed)
        self.assertTrue(report.old_token_spent_after_ack)
        self.assertTrue(report.context_retained)
        self.assertTrue(report.r09.passed)
        self.assertEqual(report.undelivered["audio_ms"], 0)

        # Verify event schema accepts session_paused/session_resumed/session_ended + sequence_number.
        for kind, seq in (("session_paused", 0), ("session_resumed", 1), ("session_ended", 2)):
            ev = {
                "kind": kind,
                "text": "ok",
                "recv_monotonic_ns": 100,
                "audio_cursor_ms": 500,
                "sequence_number": seq,
            }
            self.assertEqual(validate_against_schema(ev, self.event_schema), [])

        # Verify CLI `utterbench protocol-check --adapter mock-streaming` returns exit 0.
        rc = cli_main(["protocol-check", "--adapter", "mock-streaming"])
        self.assertEqual(rc, 0)

    def test_mutant_m3_r09_catches_sequence_gap_duplicate_and_missing(self) -> None:
        ev0 = TranscriptEvent("partial", "hi", 10, 100, sequence_number=0)
        ev_gap = TranscriptEvent("final", "hi there", 20, 200, sequence_number=2)
        ev_end = TranscriptEvent("session_ended", "hangup", 30, 200, sequence_number=3)
        r_gap = evaluate_r09_stream_integrity([ev0, ev_gap, ev_end])
        self.assertFalse(r_gap.passed)
        self.assertFalse(r_gap.gapless_sequence)

        ev_dup = TranscriptEvent("final", "hi there", 20, 200, sequence_number=0)
        r_dup = evaluate_r09_stream_integrity([ev0, ev_dup, ev_end])
        self.assertFalse(r_dup.passed)
        self.assertFalse(r_dup.gapless_sequence)

        ev_none = TranscriptEvent("final", "hi there", 20, 200, sequence_number=None)
        r_none = evaluate_r09_stream_integrity([ev0, ev_none, ev_end])
        self.assertFalse(r_none.passed)
        self.assertFalse(r_none.gapless_sequence)

    def test_mutant_m4_r09_catches_missing_duplicate_or_trailing_terminal_event(self) -> None:
        # Missing terminal event
        r_missing = evaluate_r09_stream_integrity(
            [
                TranscriptEvent("partial", "hi", 10, 100, sequence_number=0),
                TranscriptEvent("final", "hi", 20, 200, sequence_number=1),
            ]
        )
        self.assertFalse(r_missing.passed)
        self.assertEqual(r_missing.terminal_event_count, 0)

        # Event emitted AFTER terminal event
        r_trailing = evaluate_r09_stream_integrity(
            [
                TranscriptEvent("final", "hi", 10, 100, sequence_number=0),
                TranscriptEvent("session_ended", "hangup", 20, 100, sequence_number=1),
                TranscriptEvent("partial", "ghost", 30, 100, sequence_number=2),
            ]
        )
        self.assertFalse(r_trailing.passed)
        self.assertFalse(r_trailing.terminal_at_end)

        # Duplicate terminal event
        r_double = evaluate_r09_stream_integrity(
            [
                TranscriptEvent("final", "hi", 10, 100, sequence_number=0),
                TranscriptEvent("session_ended", "hangup", 20, 100, sequence_number=1),
                TranscriptEvent("session_ended", "hangup", 30, 100, sequence_number=2),
            ]
        )
        self.assertFalse(r_double.passed)
        self.assertEqual(r_double.terminal_event_count, 2)

    def test_mutant_m5_two_token_resume_ledger_edge_cases_and_audio_overflow(self) -> None:
        ledger = TwoTokenResumeLedger(grace_window_ms=20_000, max_buffered_audio_ms=120_000)
        t1 = ledger.issue_initial_token()
        self.assertEqual(len(ledger.active_tokens), 1)

        # Drop & reconnect -> T2 minted while T1 held; at most 2 active tokens.
        ledger.mark_paused(now_ms=1_000)
        d1 = ledger.reconnect(t1, now_ms=4_000)
        self.assertTrue(d1.ok)
        t2 = d1.new_token
        assert t2 is not None and t2 != t1
        self.assertEqual(len(ledger.active_tokens), 2)

        # Lost T2 handshake -> client retries with T1 -> T3 minted, T2 invalidated!
        ledger.mark_paused(now_ms=5_000)
        d2 = ledger.reconnect(t1, now_ms=8_000)
        self.assertTrue(d2.ok)
        t3 = d2.new_token
        assert t3 is not None and t3 not in (t1, t2)
        self.assertEqual(len(ledger.active_tokens), 2)
        self.assertNotIn(t2, ledger.active_tokens)

        # Client sends first message on T3 socket -> T1 permanently spent.
        self.assertTrue(ledger.acknowledge_client_message(t3))
        self.assertEqual(ledger.active_tokens, (t3,))
        self.assertFalse(ledger.reconnect(t1, now_ms=8_100).ok)

        # Audio buffer > 120s drops oldest and accounts explicitly in undelivered.audio_ms.
        self.assertEqual(ledger.buffer_audio_while_unready(100_000), 0)
        self.assertEqual(ledger.buffer_audio_while_unready(30_000), 10_000)
        self.assertEqual(ledger.undelivered.audio_ms, 10_000)

        # Exceeding 20s grace window ends session with `device_lost` & accounts remaining buffer.
        ledger.mark_paused(now_ms=20_000)
        expired = ledger.reconnect(t3, now_ms=45_000)
        self.assertFalse(expired.ok)
        self.assertEqual(expired.reason, "device_lost")
        self.assertTrue(ledger.ended)
        self.assertEqual(ledger.active_tokens, ())
        self.assertEqual(ledger.undelivered.audio_ms, 130_000)

        # Post-end reconnect always fails with `call_ended`.
        after_end = ledger.reconnect(t3, now_ms=46_000)
        self.assertFalse(after_end.ok)
        self.assertEqual(after_end.reason, "call_ended")


class TestGeminiS2SAndRadarStubs(unittest.TestCase):
    """Mutant M6: Gemini 3.8 Live native-audio modality, languageCodes hint, goAway & radar stubs."""

    def test_mutant_m6_gemini_38_live_uses_audio_modality_language_hints_and_resumption(self) -> None:
        adapter = GeminiLiveAdapter()
        pcm = b"\x10\x00\xf0\xff" * 1600

        server_msgs = [
            json.dumps({"sessionResumptionUpdate": {"newHandle": "handle_abc", "resumable": True}}),
            json.dumps({"goAway": {"timeLeft": "30s"}}),
            json.dumps({"serverContent": {"inputTranscription": {"text": "Perfect, thanks for confirming."}}}),
            json.dumps({"serverContent": {"outputTranscription": {"text": "太好了，感谢确认。"}}}),
            json.dumps({"serverContent": {"turnComplete": True}}),
        ]

        sent_frames: list[str] = []

        class _FakeWS:
            def __init__(self) -> None:
                self._idx = 0

            async def __aenter__(self) -> _FakeWS:
                return self

            async def __aexit__(self, *args: object) -> None:
                return None

            async def send(self, data: str) -> None:
                sent_frames.append(data)

            async def recv(self) -> str:
                return json.dumps({"setupComplete": {}})

            def __aiter__(self) -> _FakeWS:
                return self

            async def __anext__(self) -> str:
                await asyncio.sleep(0)
                if self._idx >= len(server_msgs):
                    raise StopAsyncIteration
                item = server_msgs[self._idx]
                self._idx += 1
                return item

        ws_mod = types.ModuleType("websockets")
        ws_mod.connect = lambda _url, **_kw: _FakeWS()  # type: ignore[attr-defined]

        async def _run() -> list[TranscriptEvent]:
            cfg = RunConfig(
                language="en-US",
                target_language="zh-CN",
                model="models/gemini-3.8-live",
                extra={
                    "language_hints": ["en-US", "zh-CN"],
                    "enable_session_resumption": True,
                },
            )
            await adapter.warmup(cfg)
            evs: list[TranscriptEvent] = []
            async for ev in adapter.stream(stream_pcm_bytes(pcm, chunk_ms=100, realtime=False), cfg):
                evs.append(ev)
            await adapter.close()
            return evs

        with (
            mock.patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False),
            mock.patch.dict(sys.modules, {"websockets": ws_mod}),
        ):
            events = asyncio.run(_run())

        setup_msg = json.loads(sent_frames[0])["setup"]
        self.assertEqual(setup_msg["model"], "models/gemini-3.8-live")
        # Crucial M6 assertion: native-audio 3.8-live MUST use AUDIO (never TEXT -> 1007 crash).
        self.assertEqual(setup_msg["generationConfig"]["responseModalities"], ["AUDIO"])
        self.assertIn("outputAudioTranscription", setup_msg)
        self.assertEqual(setup_msg["inputAudioTranscription"]["languageCodes"], ["en-US", "zh-CN"])
        self.assertIn("sessionResumption", setup_msg)

        kinds = [e.kind for e in events]
        self.assertEqual(kinds, ["meta", "meta", "partial", "translation", "eot"])
        self.assertIn("sessionResumption", events[0].text)
        self.assertIn("goAway:timeLeft=30s", events[1].text)
        self.assertEqual(events[3].text, "太好了，感谢确认。")

    def test_s2s_radar_vendor_stubs_registered_and_fail_fast(self) -> None:
        for aid, cls in (
            ("vendor-gemini-translate-live", GeminiTranslateLiveVendorStub),
            ("vendor-openai-realtime", OpenAIRealtimeVendorStub),
        ):
            stub = create_adapter(aid)
            self.assertIsInstance(stub, cls)
            self.assertIsInstance(stub, StreamingAdapter)
            self.assertTrue(stub.capabilities.vendor_pr_ready)
            self.assertTrue(stub.capabilities.supports_translation)
            with self.assertRaises(NotImplementedError):
                asyncio.run(stub.warmup(RunConfig()))


if __name__ == "__main__":
    unittest.main()
