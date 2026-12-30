"""Hard compliance & isolation gate: zero GPL/AGPL deps, zero NC datasets, zero private path leaks."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

BANNED_LICENSE_PATTERNS = (
    re.compile(r"\bAGPL\b", re.IGNORECASE),
    re.compile(r"\bGPL-?2\b", re.IGNORECASE),
    re.compile(r"\bGPL-?3\b", re.IGNORECASE),
    re.compile(r"CC[- ]BY[- ]NC", re.IGNORECASE),
)

BANNED_LEAK_STRINGS = (
    "belliedmonkey-translator",
    "/Users/",
    "sk-ant-",
    "sk-or-v1-",
    "AIzaSy",
)


class TestLicenseAndIsolationGate(unittest.TestCase):
    def test_apache2_license_and_notice_exist(self) -> None:
        lic = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("Apache License", lic)
        self.assertIn("Version 2.0", lic)
        self.assertTrue((REPO_ROOT / "NOTICE").exists())

    def test_manifests_exclude_non_commercial_datasets(self) -> None:
        for manifest_path in (REPO_ROOT / "manifests").glob("*.json"):
            text = manifest_path.read_text(encoding="utf-8")
            data = json.loads(text)
            self.assertIn(data["redistribution_policy"], {"bundled-cc0", "external-manifest-only"})
            for pat in BANNED_LICENSE_PATTERNS:
                self.assertIsNone(
                    pat.search(data["license"]),
                    f"{manifest_path.name} carries banned license `{data['license']}`",
                )
            for src in data.get("upstream_sources", []):
                for pat in BANNED_LICENSE_PATTERNS:
                    self.assertIsNone(
                        pat.search(src["license"]),
                        f"Upstream source `{src['corpus']}` has banned license `{src['license']}`",
                    )

    def test_no_private_paths_or_cross_repo_leaks(self) -> None:
        gitignore_lines = {
            line.strip()
            for line in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        self.assertIn(".env", gitignore_lines, ".env must remain gitignored")

        ignored_dirs = {".git", "__pycache__", ".build", ".swiftpm", ".venv", "node_modules", "dist"}
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(REPO_ROOT)
            if any(part in ignored_dirs for part in rel.parts) or rel.parts[0] == "tests":
                continue
            if rel.name == ".env" or (rel.name.startswith(".env.") and rel.name != ".env.example"):
                continue
            if path.suffix in {".png", ".jpg", ".gif", ".wav", ".mp4"}:
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            for forbidden in BANNED_LEAK_STRINGS:
                self.assertFalse(
                    forbidden in content,
                    f"Forbidden leak string `{forbidden}` found in {rel}",
                )


if __name__ == "__main__":
    unittest.main()
