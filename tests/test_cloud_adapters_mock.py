"""End-to-end tests for Pass^k suite_runner, mocked cloud WS adapters, and vendor stubs."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import tempfile
import time
import types
import unittest
import wave
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    StreamingAdapter,
    TranscriptEvent,
)
from utterbench.adapters.fish_realtime import FishRealtimeAdapter
from utterbench.adapters.gemini_live import GeminiLiveAdapter
from utterbench.adapters.mock_streaming import MockStreamingAdapter
from utterbench.adapters.openrouter_realtime import OpenRouterRealtimeAdapter
from utterbench.adapters.post_corrector import PhoneticBiasWrapperAdapter
from utterbench.adapters.qwen_realtime import QwenRealtimeAdapter
from utterbench.adapters.registry import create_adapter
from utterbench.adapters.vendor_stubs import (
    AssemblyAIVendorStub,
    DeepgramVendorStub,
    SonioxVendorStub,
)
from utterbench.report.scorecard import aggregate_leaderboard
from utterbench.runner.streamer import run_single_stream
from utterbench.runner.suite_runner import (
    SuiteCaseSpec,
    run_adapter_suite,
    validate_scorecard,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeWebSocket:
    """In-memory async WebSocket recording outbound frames and streaming scripted inbound frames."""

    def __init__(
        self,
        inbound: list[str | bytes],
        *,
        recv_queue: list[str | bytes] | None = None,
    ) -> None:
        self.sent: list[str | bytes] = []
        self._inbound = list(inbound)
        self._recv_queue = list(recv_queue or [])
        self._idx = 0

    async def __aenter__(self) -> _FakeWebSocket:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    async def send(self, data: str | bytes) -> None:
        self.sent.append(data)

    async def recv(self) -> str | bytes:
        await asyncio.sleep(0)
        if not self._recv_queue:
            return "{}"
        return self._recv_queue.pop(0)

    def __aiter__(self) -> _FakeWebSocket:
        return self

    async def __anext__(self) -> str | bytes:
        # Let concurrent sender tasks flush audio frames before delivering server events.
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        if self._idx >= len(self._inbound):
            raise StopAsyncIteration
        item = self._inbound[self._idx]
        self._idx += 1
        return item


def _make_fake_websockets_module(
    inbound_factory: Callable[[str, dict[str, Any]], list[str | bytes]],
    *,
    recv_factory: Callable[[str, dict[str, Any]], list[str | bytes]] | None = None,
) -> tuple[types.ModuleType, list[tuple[str, dict[str, Any], _FakeWebSocket]]]:
    calls: list[tuple[str, dict[str, Any], _FakeWebSocket]] = []
    mod = types.ModuleType("websockets")

    def _connect(url: str, **kwargs: Any) -> _FakeWebSocket:
        inbound = inbound_factory(url, kwargs)
        recv_items = recv_factory(url, kwargs) if recv_factory else []
        ws = _FakeWebSocket(inbound=inbound, recv_queue=recv_items)
        calls.append((url, kwargs, ws))
        return ws

    mod.connect = _connect  # type: ignore[attr-defined]
    return mod, calls


def _make_fake_msgpack_module() -> types.ModuleType:
    """Stdlib-only MessagePack mock preserving binary bytes losslessly."""
    mod = types.ModuleType("msgpack")

    def _encode(obj: Any) -> Any:
        if isinstance(obj, bytes):
            return {"__bytes_b64__": base64.b64encode(obj).decode("ascii")}
        if isinstance(obj, dict):
            return {k: _encode(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_encode(v) for v in obj]
        return obj

    def _decode(obj: Any) -> Any:
        if isinstance(obj, dict):
            if set(obj.keys()) == {"__bytes_b64__"}:
                return base64.b64decode(obj["__bytes_b64__"].encode("ascii"))
            return {k: _decode(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_decode(v) for v in obj]
        return obj

    def packb(obj: Any) -> bytes:
        return json.dumps(_encode(obj)).encode("utf-8")

    def unpackb(packed: bytes, *, raw: bool = False, **kwargs: Any) -> Any:
        _ = (raw, kwargs)
        return _decode(json.loads(packed.decode("utf-8")))

    mod.packb = packb  # type: ignore[attr-defined]
    mod.unpackb = unpackb  # type: ignore[attr-defined]
    return mod


class _BareNoHotwordsMockAdapter:
    """Bare streaming adapter that ignores `cfg.hotwords` to prove Track 3 wrapper lift."""

    id = "bare-no-hotwords"
    capabilities = AdapterCapabilities(
        mode="local",
        transport="mock",
        supports_partials=True,
        supports_hotwords=False,
        supports_eot=True,
        supports_translation=False,
        license_tag="Apache-2.0",
        shipping_status="commercial-eligible",
    )

    async def warmup(self, cfg: RunConfig) -> None:
        await asyncio.sleep(0)

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        last_cursor = 0
        count = 0
        async for chunk in chunks:
            count += 1
            last_cursor = chunk.audio_cursor_ms
            if count == 2 and any(chunk.pcm16le):
                yield TranscriptEvent(
                    kind="partial",
                    text="Before finalizing the Phase-2 sema glue tide",
                    recv_monotonic_ns=chunk.sent_monotonic_ns + 100_000,
                    audio_cursor_ms=last_cursor,
                )
        if cfg.extra.get("is_non_speech"):
            return
        text = str(
            cfg.extra.get(
                "mock_transcript",
                "Before finalizing the Phase-2 sema glue tide cohort in emia, check fire hl 7 in snow flake.",
            )
        )
        yield TranscriptEvent(
            kind="final",
            text=text,
            recv_monotonic_ns=time.perf_counter_ns(),
            audio_cursor_ms=last_cursor,
        )
        yield TranscriptEvent(
            kind="eot",
            text="",
            recv_monotonic_ns=time.perf_counter_ns(),
            audio_cursor_ms=last_cursor,
        )

    async def close(self) -> None:
        await asyncio.sleep(0)


class TestSuiteRunnerEndToEnd(unittest.TestCase):
    def _build_deck30_and_gsr_cases(self) -> list[SuiteCaseSpec]:
        cases_path = REPO_ROOT / "datasets" / "deck30_mini" / "deck30_cases.json"
        data = json.loads(cases_path.read_text(encoding="utf-8"))
        specs: list[SuiteCaseSpec] = []
        for item in data["cases"]:
            specs.append(
                SuiteCaseSpec(
                    case_id=item["id"],
                    language=item["language"],
                    reference_text=item["reference_text"],
                    hotwords=tuple(item["hotwords"]),
                    target_terms=tuple(item["target_terms"]),
                    duration_sec=0.6,
                    extra={"mock_transcript": item["bare_asr_hypothesis"]},
                )
            )
        specs.append(
            SuiteCaseSpec(
                case_id="gsr_silence_probe",
                language="zxx",
                reference_text="",
                duration_sec=0.5,
                is_non_speech=True,
            )
        )
        return specs

    def test_run_adapter_suite_pass5_with_mock_and_phonetic_wrapper(self) -> None:
        cases = self._build_deck30_and_gsr_cases()
        mock_adapter = MockStreamingAdapter()
        wrapped_adapter = PhoneticBiasWrapperAdapter(MockStreamingAdapter())

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "runs"
            result = asyncio.run(
                run_adapter_suite(
                    adapters=[mock_adapter, wrapped_adapter],
                    cases=cases,
                    out_dir=out_dir,
                    run_id="ci-pass5-suite",
                    pass_k=5,
                    cooldown_sec=0.0,
                    max_load_avg_ratio=100.0,  # avoid flaky failure on busy host CPUs
                    realtime=False,
                    provenance="reproduced-by-ci",
                    repo_root=REPO_ROOT,
                )
            )

            self.assertEqual(result.pass_k, 5)
            # 2 adapters * 5 passes = 10 rotation-balanced schedule slots.
            self.assertEqual(len(result.schedule), 10)
            self.assertEqual(
                [aid for _rep, aid in result.schedule[:4]],
                [
                    "mock-streaming",
                    "mock-streaming+phonetic-deck30",
                    "mock-streaming+phonetic-deck30",
                    "mock-streaming",
                ],
            )
            self.assertEqual(len(result.cooldown_reports), 10)
            self.assertEqual(
                set(result.scorecards.keys()),
                {"mock-streaming", "mock-streaming+phonetic-deck30"},
            )

            for aid, scorecard in result.scorecards.items():
                validate_scorecard(scorecard)
                self.assertEqual(scorecard["adapter_id"], aid)
                self.assertEqual(scorecard["pass_k"], 5)
                self.assertEqual(scorecard["provenance"], "reproduced-by-ci")
                self.assertEqual(len(scorecard["manifest_sha256"]), 64)

                json_path, md_path = result.bundle_paths[aid]
                self.assertTrue(json_path.exists())
                self.assertTrue(md_path.exists())
                reloaded = json.loads(json_path.read_text(encoding="utf-8"))
                self.assertEqual(reloaded["adapter_id"], aid)
                self.assertIn(aid, md_path.read_text(encoding="utf-8"))

                tracks = reloaded["tracks"]
                expected_speech = sum(1 for c in cases if not c.is_non_speech) * 5
                # Track 1: speech cases * 5 passes samples each.
                t1 = tracks["track1_latency"]
                for metric in ("ttft_ms", "ttfs_ms", "eot_ms"):
                    summary = t1[metric]
                    self.assertEqual(summary["count"], expected_speech)
                    self.assertLessEqual(summary["min_ms"], summary["p50_ms"])
                    self.assertLessEqual(summary["p50_ms"], summary["p95_ms"])
                    self.assertLessEqual(summary["p95_ms"], summary["p99_ms"])
                    self.assertLessEqual(summary["p99_ms"], summary["max_ms"])

                # Track 2: Accuracy + Layer-1 gate.
                t2 = tracks["track2_accuracy"]
                self.assertEqual(t2["mer_pct"], 0.0)
                self.assertEqual(t2["chrf_pp"], 100.0)
                self.assertEqual(t2["layer1_pass_rate_pct"], 100.0)

                # Track 3: Deck-30 A/B gate (+30% recall, <= 80ms delta latency).
                t3 = tracks["track3_hotwords"]
                self.assertGreaterEqual(t3["delta_recall_pct"], 30.0)
                self.assertLessEqual(t3["delta_latency_ms"], 80.0)
                self.assertTrue(t3["meets_hypothesis_gate"])
                self.assertEqual(t3["biased_false_positives"], 0)
                self.assertEqual(t3["biased_recall_pct"], 100.0)
                self.assertIn("bare", t3)
                self.assertIn("biased", t3)

                # Track 4: Flicker metrics.
                t4 = tracks["track4_flicker"]
                self.assertEqual(t4["utterances"], expected_speech)
                self.assertGreaterEqual(t4["flicker_rate_pct"], 0.0)
                self.assertGreaterEqual(t4["normalized_edit_churn"], 0.0)

                # Track 5: Hardware + cooldown.
                t5 = tracks["track5_hardware"]
                self.assertGreater(t5["peak_rss_mb"], 0.0)
                self.assertGreaterEqual(t5["rtf"], 0.0)
                self.assertGreater(t5["rtfx"], 0.0)
                self.assertTrue(t5["cooldown_passed"])
                self.assertEqual(t5["cooldown_checks"], 5)

                # GSREval non-speech HTR == 0.0% across all 5 passes.
                gsr = tracks["gsr_non_speech"]
                self.assertEqual(gsr["clips"], 5)
                self.assertEqual(gsr["hallucinated_clips"], 0)
                self.assertEqual(gsr["htr_pct"], 0.0)
                self.assertTrue(gsr["passed"])

            # Verify emitted bundles aggregate cleanly into leaderboard.json.
            lb_out = Path(tmp) / "summary" / "leaderboard.json"
            lb = aggregate_leaderboard(out_dir, lb_out)
            self.assertEqual(lb["entry_count"], 2)

    def test_wrap_phonetic_ab_lifts_bare_non_hotword_adapter(self) -> None:
        cases = self._build_deck30_and_gsr_cases()
        bare = _BareNoHotwordsMockAdapter()
        res = asyncio.run(
            run_adapter_suite(
                adapters=bare,
                cases=cases,
                pass_k=2,
                wrap_phonetic_ab=True,
                max_load_avg_ratio=100.0,
            )
        )
        self.assertEqual(
            set(res.scorecards.keys()),
            {"bare-no-hotwords", "bare-no-hotwords+phonetic-deck30"},
        )
        bare_t3 = res.scorecards["bare-no-hotwords"]["tracks"]["track3_hotwords"]
        wrapped_t3 = res.scorecards["bare-no-hotwords+phonetic-deck30"]["tracks"]["track3_hotwords"]
        self.assertEqual(bare_t3["delta_recall_pct"], 0.0)
        self.assertFalse(bare_t3["meets_hypothesis_gate"])
        self.assertGreaterEqual(wrapped_t3["delta_recall_pct"], 30.0)
        self.assertTrue(wrapped_t3["meets_hypothesis_gate"])

    def test_validate_scorecard_rejects_invalid_enum_and_missing_fields(self) -> None:
        with self.assertRaises(ValueError):
            validate_scorecard({"schema_version": "0.1.0"})
        bad = {
            "schema_version": "0.1.0",
            "run_id": "r1",
            "timestamp_utc": "2026-12-30T00:00:00Z",
            "adapter_id": "x",
            "mode": "cloud",
            "transport": "invalid-transport",
            "license_tag": "Apache-2.0",
            "provenance": "self-measured",
            "pass_k": 5,
            "hardware_profile": {"os": "Linux", "arch": "x86_64"},
            "manifest_sha256": "0" * 64,
            "tracks": {},
        }
        with self.assertRaises(ValueError):
            validate_scorecard(bad)

    def test_single_adapter_wav_case_cooldown_and_realtime_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "clip.wav"
            pcm = b"\x10\x00\xf0\xff" * 1200  # 150ms @ 16kHz mono PCM16LE
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(pcm)

            out_dir = Path(tmp) / "single-run"
            result = asyncio.run(
                run_adapter_suite(
                    adapters=MockStreamingAdapter(),
                    cases=[
                        {
                            "id": "wav_case_01",
                            "language": "en",
                            "audio_path": str(wav_path),
                            "reference_text": (
                                "Before finalizing the Phase-2 Semaglutide cohort in EMEA, "
                                "check FHIR HL7 in Snowflake."
                            ),
                            "hotwords": ["Semaglutide", "EMEA", "FHIR", "HL7", "Snowflake"],
                            "target_terms": ["Semaglutide", "EMEA", "FHIR", "HL7", "Snowflake"],
                        }
                    ],
                    out_dir=out_dir,
                    run_id="single-wav-run",
                    pass_k=2,
                    cooldown_sec=0.005,
                    max_load_avg_ratio=100.0,
                    realtime=True,
                    chunk_ms=50,
                )
            )
            self.assertEqual(len(result.cooldown_reports), 2)
            self.assertEqual(result.cooldown_reports[0].waited_sec, 0.0)
            self.assertAlmostEqual(result.cooldown_reports[1].waited_sec, 0.005)
            json_path, md_path = result.bundle_paths["mock-streaming"]
            self.assertEqual(json_path, out_dir / "scorecard.json")
            self.assertEqual(md_path, out_dir / "summary.md")
            sc = result.scorecards["mock-streaming"]
            validate_scorecard(sc)
            self.assertEqual(sc["tracks"]["track5_hardware"]["cooldown_sec"], 0.005)
            self.assertTrue(sc["tracks"]["track5_hardware"]["cooldown_passed"])
            self.assertTrue(sc["tracks"]["track3_hotwords"]["meets_hypothesis_gate"])


class TestCloudAdaptersMocked(unittest.TestCase):
    def setUp(self) -> None:
        self.pcm = b"\x10\x00\xf0\xff" * 1600  # 200ms @ 16kHz mono PCM16LE
        self.hotwords = ("Semaglutide", "FHIR", "Snowflake")

    def test_gemini_live_handshake_hotwords_and_event_parsing(self) -> None:
        adapter = GeminiLiveAdapter()
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                asyncio.run(adapter.warmup(RunConfig()))

        server_msgs = [
            json.dumps({"serverContent": {"inputTranscription": {"text": "Check Semaglutide"}}}),
            json.dumps(
                {"serverContent": {"modelTurn": {"parts": [{"text": "请核对 Semaglutide 与 FHIR"}]}}}
            ),
            json.dumps({"serverContent": {"turnComplete": True}}),
        ]
        ws_mod, calls = _make_fake_websockets_module(
            lambda _u, _kw: server_msgs,
            recv_factory=lambda _u, _kw: [json.dumps({"setupComplete": {}})],
        )

        async def _run() -> list[TranscriptEvent]:
            cfg = RunConfig(language="en", hotwords=self.hotwords, target_language="zh")
            await adapter.warmup(cfg)
            from utterbench.runner.streamer import stream_pcm_bytes

            events: list[TranscriptEvent] = []
            async for ev in adapter.stream(
                stream_pcm_bytes(self.pcm, chunk_ms=100, realtime=False), cfg
            ):
                events.append(ev)
            await adapter.close()
            return events

        with (
            mock.patch.dict(os.environ, {"GEMINI_API_KEY": "fake-gemini-key"}, clear=False),
            mock.patch.dict(sys.modules, {"websockets": ws_mod}),
        ):
            events = asyncio.run(_run())

        self.assertEqual(len(calls), 1)
        url, kwargs, ws = calls[0]
        self.assertIn("BidiGenerateContent", url)
        self.assertIn("key=fake-gemini-key", url)
        self.assertIsNone(kwargs.get("max_size"))

        setup_msg = json.loads(str(ws.sent[0]))
        self.assertIn("setup", setup_msg)
        self.assertEqual(setup_msg["setup"]["generationConfig"]["responseModalities"], ["TEXT"])
        sys_text = setup_msg["setup"]["systemInstruction"]["parts"][0]["text"]
        for term in self.hotwords:
            self.assertIn(term, sys_text)
        self.assertIn("translate into zh", sys_text)

        outbound_json = [json.loads(str(m)) for m in ws.sent[1:]]
        self.assertTrue(
            any("mediaChunks" in (m.get("realtimeInput") or {}) for m in outbound_json)
        )
        self.assertTrue(
            any((m.get("realtimeInput") or {}).get("audioStreamEnd") is True for m in outbound_json)
        )

        self.assertEqual([e.kind for e in events], ["partial", "translation", "eot"])
        self.assertEqual(events[0].text, "Check Semaglutide")
        self.assertEqual(events[1].text, "请核对 Semaglutide 与 FHIR")

    def test_qwen_realtime_handshake_hotwords_and_event_parsing(self) -> None:
        adapter = QwenRealtimeAdapter()
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                asyncio.run(adapter.warmup(RunConfig()))

        server_msgs = [
            json.dumps(
                {
                    "header": {"event": "result-generated"},
                    "payload": {
                        "output": {
                            "sentence": {
                                "text": "check semaglutide",
                                "sentence_end": False,
                                "end_time": 120,
                            }
                        }
                    },
                }
            ),
            json.dumps(
                {
                    "header": {"event": "result-generated"},
                    "payload": {
                        "output": {
                            "sentence": {
                                "text": "Check Semaglutide in Snowflake",
                                "sentence_end": True,
                                "end_time": 200,
                            }
                        }
                    },
                }
            ),
            json.dumps({"header": {"event": "task-finished"}}),
        ]
        ws_mod, calls = _make_fake_websockets_module(lambda _u, _kw: server_msgs)

        async def _run() -> list[TranscriptEvent]:
            cfg = RunConfig(
                language="en",
                hotwords=self.hotwords,
                target_language="zh",
                extra={"vocabulary_id": "vocab-deck30"},
            )
            await adapter.warmup(cfg)
            from utterbench.runner.streamer import stream_pcm_bytes

            events: list[TranscriptEvent] = []
            async for ev in adapter.stream(
                stream_pcm_bytes(self.pcm, chunk_ms=100, realtime=False), cfg
            ):
                events.append(ev)
            await adapter.close()
            return events

        with (
            mock.patch.dict(os.environ, {"DASHSCOPE_API_KEY": "fake-dashscope-key"}, clear=False),
            mock.patch.dict(sys.modules, {"websockets": ws_mod}),
        ):
            events = asyncio.run(_run())

        self.assertEqual(len(calls), 1)
        _url, kwargs, ws = calls[0]
        self.assertEqual(
            kwargs["additional_headers"]["Authorization"], "Bearer fake-dashscope-key"
        )

        run_task = json.loads(str(ws.sent[0]))
        self.assertEqual(run_task["header"]["action"], "run-task")
        params = run_task["payload"]["parameters"]
        self.assertEqual(params["vocabulary_id"], "vocab-deck30")
        self.assertEqual(params["corpus"], {"text": ", ".join(self.hotwords)})
        self.assertTrue(params["translation_enabled"])
        self.assertEqual(params["translation_target_languages"], ["zh"])

        binary_chunks = [m for m in ws.sent[1:] if isinstance(m, bytes)]
        self.assertGreaterEqual(len(binary_chunks), 2)
        finish_msg = json.loads(str(ws.sent[-1]))
        self.assertEqual(finish_msg["header"]["action"], "finish-task")
        self.assertEqual(finish_msg["header"]["task_id"], run_task["header"]["task_id"])

        self.assertEqual([e.kind for e in events], ["partial", "final", "eot"])
        self.assertEqual(events[0].audio_cursor_ms, 120)
        self.assertEqual(events[1].text, "Check Semaglutide in Snowflake")
        self.assertEqual(events[2].audio_cursor_ms, 200)

    def test_fish_realtime_msgpack_handshake_events_and_phonetic_wrapper(self) -> None:
        adapter = FishRealtimeAdapter()
        self.assertFalse(adapter.capabilities.supports_hotwords)
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                asyncio.run(adapter.warmup(RunConfig()))

        msgpack_mod = _make_fake_msgpack_module()
        inbound_frames = [
            msgpack_mod.packb({"event": "draft", "text": "check sema glue tide"}),
            msgpack_mod.packb({"event": "transcript", "text": "Check sema glue tide in snow flake"}),
            msgpack_mod.packb({"event": "finish"}),
        ]
        ws_mod, calls = _make_fake_websockets_module(lambda _u, _kw: inbound_frames)

        async def _run() -> tuple[list[TranscriptEvent], list[TranscriptEvent]]:
            cfg = RunConfig(language="en", hotwords=self.hotwords)
            await adapter.warmup(cfg)
            from utterbench.runner.streamer import stream_pcm_bytes

            raw_events: list[TranscriptEvent] = []
            async for ev in adapter.stream(
                stream_pcm_bytes(self.pcm, chunk_ms=100, realtime=False), cfg
            ):
                raw_events.append(ev)

            wrapped = PhoneticBiasWrapperAdapter(adapter)
            self.assertEqual(wrapped.capabilities.mode, "hybrid")
            self.assertTrue(wrapped.capabilities.supports_hotwords)
            wrapped_events: list[TranscriptEvent] = []
            async for ev in wrapped.stream(
                stream_pcm_bytes(self.pcm, chunk_ms=100, realtime=False), cfg
            ):
                wrapped_events.append(ev)
            await wrapped.close()
            return raw_events, wrapped_events

        with (
            mock.patch.dict(os.environ, {"FISH_AUDIO_API_KEY": "fake-fish-key"}, clear=False),
            mock.patch.dict(sys.modules, {"websockets": ws_mod, "msgpack": msgpack_mod}),
        ):
            raw_events, wrapped_events = asyncio.run(_run())

        self.assertEqual(len(calls), 2)
        url, kwargs, ws = calls[0]
        self.assertEqual(url, "wss://api.fish.audio/v1/asr/realtime")
        self.assertEqual(kwargs["additional_headers"]["Authorization"], "Bearer fake-fish-key")
        self.assertEqual(kwargs["additional_headers"]["model"], "transcribe-stream-2")

        decoded_sent = [msgpack_mod.unpackb(m, raw=False) for m in ws.sent]
        self.assertEqual(
            decoded_sent[0],
            {"event": "start", "request": {"language": "en", "sample_rate": 16000}},
        )
        self.assertTrue(any(f.get("event") == "audio" and isinstance(f.get("audio"), bytes) for f in decoded_sent))
        self.assertEqual(decoded_sent[-1], {"event": "stop"})

        self.assertEqual([e.kind for e in raw_events], ["partial", "final", "eot"])
        self.assertEqual(raw_events[1].text, "Check sema glue tide in snow flake")
        self.assertEqual([e.kind for e in wrapped_events], ["partial", "final", "eot"])
        self.assertEqual(wrapped_events[1].text, "Check Semaglutide in Snowflake")

    def test_openrouter_realtime_proxy_transport_tagging_and_suite_scorecard(self) -> None:
        adapter = OpenRouterRealtimeAdapter()
        self.assertEqual(adapter.capabilities.transport, "openrouter-proxy")
        self.assertEqual(adapter.capabilities.mode, "cloud")

        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                asyncio.run(adapter.warmup(RunConfig()))

        def _server_messages(_url: str, _kw: dict[str, Any]) -> list[str | bytes]:
            return [
                json.dumps(
                    {
                        "type": "response.audio_transcript.delta",
                        "delta": "Check Semaglutide",
                    }
                ),
                json.dumps(
                    {
                        "type": "conversation.item.input_audio_transcription.completed",
                        "transcript": "Check Semaglutide and FHIR in Snowflake",
                    }
                ),
            ]

        ws_mod, calls = _make_fake_websockets_module(_server_messages)

        with (
            mock.patch.dict(
                os.environ, {"OPENROUTER_API_KEY": "fake-openrouter-key"}, clear=False
            ),
            mock.patch.dict(sys.modules, {"websockets": ws_mod}),
        ):
            cfg = RunConfig(language="en", hotwords=self.hotwords)
            trace = asyncio.run(run_single_stream(adapter, self.pcm, cfg, chunk_ms=100))

            self.assertEqual(trace.partials, ("Check Semaglutide",))
            self.assertEqual(trace.final_text, "Check Semaglutide and FHIR in Snowflake")
            self.assertIsNotNone(trace.ttft_ms)
            self.assertIsNotNone(trace.ttfs_ms)
            self.assertIsNotNone(trace.eot_ms)

            url, kwargs, ws = calls[0]
            self.assertEqual(
                url,
                "wss://openrouter.ai/api/alpha/realtime?model=elevenlabs/scribe-v2-realtime",
            )
            self.assertEqual(
                kwargs["additional_headers"]["Authorization"], "Bearer fake-openrouter-key"
            )
            session_update = json.loads(str(ws.sent[0]))
            self.assertEqual(session_update["type"], "session.update")
            for term in self.hotwords:
                self.assertIn(term, session_update["session"]["instructions"])
            outbound_types = [json.loads(str(m))["type"] for m in ws.sent[1:]]
            self.assertIn("input_audio_buffer.append", outbound_types)
            self.assertEqual(outbound_types[-1], "input_audio_buffer.commit")

            # Also verify scorecard emitted via run_adapter_suite preserves transparent proxy tag.
            suite_res = asyncio.run(
                run_adapter_suite(
                    adapters=[adapter],
                    cases=[
                        SuiteCaseSpec(
                            case_id="openrouter_smoke",
                            language="en",
                            reference_text="Check Semaglutide and FHIR in Snowflake",
                            pcm16le=self.pcm,
                            hotwords=self.hotwords,
                            target_terms=self.hotwords,
                        )
                    ],
                    pass_k=2,
                    max_load_avg_ratio=100.0,
                    network_region="us-east",
                )
            )
            sc = suite_res.scorecards["openrouter-realtime"]
            validate_scorecard(sc)
            self.assertEqual(sc["transport"], "openrouter-proxy")
            self.assertEqual(sc["mode"], "cloud")
            self.assertEqual(sc["hardware_profile"]["network_region"], "us-east")


class TestVendorStubs(unittest.TestCase):
    def test_all_three_vendor_stubs_advertise_pr_ready_and_fail_fast(self) -> None:
        expected_specs = [
            (
                "vendor-deepgram",
                DeepgramVendorStub,
                "DEEPGRAM_API_KEY",
                "wss://api.deepgram.com/v1/listen",
                "Authorization: Token",
                "keyterm",
                "speech_final",
            ),
            (
                "vendor-soniox",
                SonioxVendorStub,
                "SONIOX_API_KEY",
                "wss://stt-rt.soniox.com/transcribe-websocket",
                "Authorization: Bearer",
                "context.terms",
                "<end>",
            ),
            (
                "vendor-assemblyai",
                AssemblyAIVendorStub,
                "ASSEMBLYAI_API_KEY",
                "wss://streaming.assemblyai.com/v3/ws",
                "Authorization: <ASSEMBLYAI_API_KEY>",
                "keyterms_prompt",
                "end_of_turn",
            ),
        ]

        for adapter_id, cls, env_key, ws_url, auth_hint, hw_param, eot_hint in expected_specs:
            with self.subTest(adapter_id=adapter_id):
                stub = create_adapter(adapter_id)
                self.assertIsInstance(stub, cls)
                self.assertIsInstance(stub, StreamingAdapter)
                self.assertTrue(stub.capabilities.vendor_pr_ready)
                self.assertEqual(stub.capabilities.mode, "cloud")
                self.assertEqual(stub.capabilities.transport, "direct-ws")
                self.assertTrue(stub.capabilities.supports_hotwords)
                self.assertTrue(stub.capabilities.supports_eot)

                # Reference metadata + ~60-80 line docstring skeleton hints.
                self.assertEqual(stub.env_key, env_key)
                self.assertEqual(stub.ws_url, ws_url)
                self.assertIn(auth_hint, stub.auth_header)
                self.assertEqual(stub.hotword_param, hw_param)
                self.assertIn(eot_hint, stub.eot_field)

                doc = cls.__doc__ or ""
                self.assertGreaterEqual(len(doc.splitlines()), 55)
                self.assertIn(ws_url, doc)
                self.assertIn(auth_hint, doc)
                self.assertIn(hw_param, doc)
                self.assertIn(eot_hint, doc)
                self.assertIn("websockets.connect", doc)

                # Must fail fast on warmup() and stream().
                with self.assertRaises(NotImplementedError) as ctx:
                    asyncio.run(stub.warmup(RunConfig()))
                self.assertIn("Ready for Vendor PR", str(ctx.exception))
                self.assertIn(env_key, str(ctx.exception))

                async def _empty_chunks() -> AsyncIterator[AudioChunk]:
                    if False:
                        yield AudioChunk(seq=0, pcm16le=b"")

                async def _consume_stream() -> None:
                    async for _ in stub.stream(_empty_chunks(), RunConfig()):
                        pass

                with self.assertRaises(NotImplementedError):
                    asyncio.run(_consume_stream())

                self.assertIsNone(asyncio.run(stub.close()))


if __name__ == "__main__":
    unittest.main()
