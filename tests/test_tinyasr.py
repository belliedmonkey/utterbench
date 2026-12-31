"""No model or Node installation is required for the adapter contract tests."""

from __future__ import annotations

import asyncio
import base64
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock

from utterbench.adapters.base import AudioChunk, RunConfig
from utterbench.adapters.registry import create_adapter
from utterbench.adapters.tinyasr import TinyASRAdapter, _Transcript
from utterbench.runner.streamer import run_single_stream


def words(*values: str) -> list[dict]:
    return [{"text": word, "join": word in (".", ",")} for word in values]


class TinyASRTest(unittest.IsolatedAsyncioTestCase):
    def test_registry_and_partial_revisions(self) -> None:
        adapter = create_adapter("local-tinyasr")
        self.assertIsInstance(adapter, TinyASRAdapter)
        self.assertFalse(adapter.capabilities.supports_eot)
        state = _Transcript()
        events = list(
            state.update(
                [
                    {"type": "partial", "open": words("Make"), "tail": words("it", "50")},
                    {"type": "partial", "open": words("Make", "it"), "tail": words("15")},
                    {"type": "eou", "at": 0.24, "p": 0.92},
                ],
                260,
            )
        )
        self.assertEqual([x.kind for x in events], ["partial", "partial", "meta"])
        self.assertEqual([x.text for x in events[:2]], ["Make it 50", "Make it 15"])
        self.assertEqual(events[2].audio_cursor_ms, 260)
        self.assertEqual(events[2].confidence, 0.92)
        self.assertEqual(state.committed, [])

    async def test_commit_is_counted_once_and_replace_is_not_an_extra_turn(self) -> None:
        adapter = TinyASRAdapter()
        send = AsyncMock(
            side_effect=[
                [],
                [{"type": "commit", "words": words("15", ".")}],
                [{"type": "partial", "open": words("Sorry"), "tail": words("50")}],
                [
                    {"type": "commit", "words": words("Sorry", "50", ".")},
                    {"type": "replace", "words": words("15", ",", "sorry", "50", ".")},
                ],
                [],
                [],
                [],
            ]
        )
        adapter._send = send
        adapter._proc = object()
        adapter._model = ("en-ru-uk.tzf", "en")
        cfg = RunConfig()
        pcm = b"\xff\x7f\x00\x80" * 161  # 20 ms, followed by a short last chunk
        trace = await run_single_stream(adapter, pcm, cfg, chunk_ms=20)
        self.assertEqual(trace.partials, ("15. Sorry 50",))
        self.assertEqual(trace.final_text, "15. Sorry 50.")
        self.assertEqual(adapter.formatted_text, "15, sorry 50.")
        self.assertEqual([e["text"] for e in trace.turn_events], ["15.", "Sorry 50."])
        self.assertEqual([e["kind"] for e in trace.turn_events], ["final", "final"])
        self.assertEqual(
            [c.args[0] for c in send.await_args_list],
            [
                b"start",
                base64.b64encode(pcm[:640]),
                base64.b64encode(pcm[640:]),
                b"finish",
            ],
        )
        trace2 = await run_single_stream(adapter, bytes(320), cfg)
        self.assertEqual(trace2.final_text, "")
        self.assertEqual(adapter.formatted_text, "")

    async def test_artifacts_language_and_lifecycle(self) -> None:
        with TemporaryDirectory() as root:
            adapter = TinyASRAdapter(Path(root))
            with self.assertRaisesRegex(FileNotFoundError, "tinyasr.wasm"):
                await adapter.warmup(RunConfig(language="en"))
            with self.assertRaisesRegex(ValueError, "Unsupported"):
                await adapter.warmup(RunConfig(language="de"))
            with self.assertRaisesRegex(RuntimeError, "warmup"):
                await run_single_stream(adapter, b"", RunConfig())
            await adapter.close()
            await adapter.close()

    async def test_bad_input_closes_worker(self) -> None:
        async def invalid(chunk: AudioChunk):
            yield chunk

        for chunk in (
            AudioChunk(seq=0, pcm16le=b"X"),
            AudioChunk(seq=0, pcm16le=bytes(20), sample_rate_hz=8000),
            AudioChunk(seq=0, pcm16le=bytes(20), channels=2),
        ):
            adapter = TinyASRAdapter()
            adapter._proc = object()
            adapter._model = ("zh.tzf", "zh-Hans")
            adapter._send = AsyncMock(return_value=[])
            adapter.close = AsyncMock()
            with self.assertRaisesRegex(ValueError, "mono"):
                async for _ in adapter.stream(invalid(chunk), RunConfig(language="zh")):
                    self.fail("Unexpected audio event")
            adapter.close.assert_awaited_once()
            self.assertFalse(adapter._active)

    async def test_cancelled_stream_closes_and_releases_worker(self) -> None:
        async def chunks():
            yield AudioChunk(seq=0, pcm16le=bytes(640))
            raise asyncio.CancelledError

        adapter = TinyASRAdapter()
        adapter._proc = object()
        adapter._model = ("en-ru-uk.tzf", "en")
        adapter._send = AsyncMock(return_value=[])
        adapter.close = AsyncMock()
        with self.assertRaises(asyncio.CancelledError):
            async for _ in adapter.stream(chunks(), RunConfig()):
                self.fail("Unexpected event")
        adapter.close.assert_awaited_once()
        self.assertFalse(adapter._active)
        self.assertEqual(adapter.formatted_text, "")
