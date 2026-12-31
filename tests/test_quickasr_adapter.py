"""Unit tests for the MIT quickasr local adapter registration & Zero-GPL hygiene."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from utterbench.adapters.base import RunConfig
from utterbench.adapters.registry import create_adapter, discover_adapters


class TestQuickASRAdapter(unittest.TestCase):
    def test_quickasr_registered_and_commercial_eligible(self) -> None:
        adapters = discover_adapters()
        self.assertIn("local-quickasr", adapters)
        adapter = create_adapter("local-quickasr")
        self.assertEqual(adapter.id, "local-quickasr")
        self.assertEqual(adapter.capabilities.mode, "local")
        self.assertEqual(adapter.capabilities.transport, "local-stdio")
        self.assertEqual(adapter.capabilities.shipping_status, "commercial-eligible")
        self.assertNotIn("GPL", adapter.capabilities.license_tag.upper())

    def test_quickasr_fails_fast_when_env_unset(self) -> None:
        adapter = create_adapter("local-quickasr")
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("UTTERBENCH_QUICKASR_CMD", None)
            with self.assertRaises(RuntimeError):
                asyncio.run(adapter.warmup(RunConfig(language="en")))


if __name__ == "__main__":
    unittest.main()
