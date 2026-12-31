"""Verification tests for the static leaderboard site, llms.txt, Pages workflow, and launch drafts."""

from __future__ import annotations

import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = REPO_ROOT / "site"
INDEX_HTML = SITE_DIR / "index.html"
APP_JS = SITE_DIR / "app.js"
STYLES_CSS = SITE_DIR / "styles.css"
LLMS_TXT = SITE_DIR / "llms.txt"
PAGES_YML = REPO_ROOT / ".github" / "workflows" / "pages.yml"
LAUNCH_DRAFT = REPO_ROOT / "docs" / "launch-drafts" / "launch-v0.1.md"

EXPECTED_DISCLOSURE = (
    "Initiated by the team behind SideEar for reproducible model evaluation; "
    "all engines run identically pinned open manifests."
)


class _ScriptAndTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in_ldjson = False
        self._ldjson_buf: list[str] = []
        self.ldjson_blocks: list[str] = []
        self.links: list[str] = []
        self._text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "script" and attr_map.get("type") == "application/ld+json":
            self._in_ldjson = True
            self._ldjson_buf = []
        if tag == "a" and attr_map.get("href"):
            self.links.append(attr_map["href"] or "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in_ldjson:
            self._in_ldjson = False
            self.ldjson_blocks.append("".join(self._ldjson_buf).strip())

    def handle_data(self, data: str) -> None:
        if self._in_ldjson:
            self._ldjson_buf.append(data)
        else:
            self._text_parts.append(data)

    @property
    def visible_text(self) -> str:
        return re.sub(r"\s+", " ", "".join(self._text_parts)).strip()


class TestSiteAndPages(unittest.TestCase):
    def test_index_html_json_ld_dataset_is_valid(self) -> None:
        self.assertTrue(INDEX_HTML.exists(), "site/index.html must exist")
        html = INDEX_HTML.read_text(encoding="utf-8")
        parser = _ScriptAndTextParser()
        parser.feed(html)

        self.assertGreaterEqual(len(parser.ldjson_blocks), 1, "Missing application/ld+json block")
        payload = json.loads(parser.ldjson_blocks[0])
        self.assertEqual(payload.get("@context"), "https://schema.org")
        self.assertEqual(payload.get("@type"), "Dataset")
        self.assertEqual(payload.get("url"), "https://github.com/belliedmonkey/utterbench")
        self.assertIn("LICENSE-2.0", payload.get("license", ""))

    def test_index_html_links_and_verbatim_sideear_disclosure(self) -> None:
        html = INDEX_HTML.read_text(encoding="utf-8")
        parser = _ScriptAndTextParser()
        parser.feed(html)

        self.assertTrue(
            any("https://github.com/belliedmonkey/utterbench" in href for href in parser.links),
            "site/index.html must link to https://github.com/belliedmonkey/utterbench",
        )
        self.assertTrue(
            any("CONTRIBUTING.md" in href for href in parser.links),
            "site/index.html must link to CONTRIBUTING.md",
        )
        self.assertTrue(
            any(href == "https://sideear.com" for href in parser.links),
            "site/index.html must link cleanly to https://sideear.com",
        )
        self.assertIn(
            EXPECTED_DISCLOSURE,
            parser.visible_text,
            "site/index.html must preserve the approved SideEar transparency disclosure verbatim",
        )

    def test_index_html_interactive_features_and_vendor_prs(self) -> None:
        html = INDEX_HTML.read_text(encoding="utf-8")
        for required_snippet in (
            "Apache-2.0 · Zero-GPL",
            "Pass^5 Interleaved",
            "Unicode NFC + Locale Fold",
            "GSREval HTR = 0.0%",
            "pareto-svg",
            "Deepgram Nova-3 / Flux",
            "Soniox stt-rt-v6",
            "AssemblyAI Streaming",
            'type="module"',
        ):
            self.assertIn(required_snippet, html)

        self.assertTrue(APP_JS.exists(), "site/app.js must exist")
        self.assertTrue(STYLES_CSS.exists(), "site/styles.css must exist")
        js_src = APP_JS.read_text(encoding="utf-8")
        self.assertIn("./data/leaderboard.json", js_src)
        self.assertIn("../results/summary/leaderboard.json", js_src)
        self.assertIn("./data/changed_my_mind_results.json", js_src)
        self.assertIn("../results/changed_my_mind_v1/changed_my_mind_results.json", js_src)
        self.assertIn("./data/overlap_backchannel_results.json", js_src)
        self.assertIn("../results/overlap_backchannel_v1/overlap_backchannel_results.json", js_src)
        self.assertIn("./data/acoustic_degradation_results.json", js_src)
        self.assertIn("../results/acoustic_degradation_v1/acoustic_degradation_results.json", js_src)
        self.assertIn("openrouter-proxy", js_src)
        self.assertIn("benchmark-reference-only", js_src)
        self.assertIn('id="cmm-section"', html)
        self.assertIn('id="overlap-section"', html)
        self.assertIn('id="acoustic-section"', html)
        self.assertIn('href="#acoustic-section"', html)

    def test_llms_txt_exists_and_is_geo_ready(self) -> None:
        self.assertTrue(LLMS_TXT.exists(), "site/llms.txt must exist")
        txt = LLMS_TXT.read_text(encoding="utf-8")
        self.assertIn("https://github.com/belliedmonkey/utterbench", txt)
        self.assertIn("Deck-30", txt)
        self.assertIn("chrF++", txt)
        self.assertIn("GSREval", txt)
        self.assertIn("https://sideear.com", txt)

    def test_github_pages_workflow_exists_and_assembles_leaderboard(self) -> None:
        self.assertTrue(PAGES_YML.exists(), ".github/workflows/pages.yml must exist")
        yml = PAGES_YML.read_text(encoding="utf-8")
        self.assertIn("branches: [main]", yml)
        self.assertIn("results/summary/leaderboard.json", yml)
        self.assertIn("site/data/leaderboard.json", yml)
        self.assertIn("results/changed_my_mind_v1/changed_my_mind_results.json", yml)
        self.assertIn("site/data/changed_my_mind_results.json", yml)
        self.assertIn("results/overlap_backchannel_v1/overlap_backchannel_results.json", yml)
        self.assertIn("site/data/overlap_backchannel_results.json", yml)
        self.assertIn("results/acoustic_degradation_v1/acoustic_degradation_results.json", yml)
        self.assertIn("site/data/acoustic_degradation_results.json", yml)
        self.assertIn("actions/upload-pages-artifact", yml)
        self.assertIn("actions/deploy-pages", yml)
        self.assertIn("ubuntu-latest", yml)

    def test_launch_drafts_exist_with_review_guardrails(self) -> None:
        self.assertTrue(LAUNCH_DRAFT.exists(), "docs/launch-drafts/launch-v0.1.md must exist")
        doc = LAUNCH_DRAFT.read_text(encoding="utf-8")
        self.assertIn("HUMAN REVIEW ONLY", doc)
        self.assertIn("Show HN", doc)
        self.assertIn("r/LocalLLaMA", doc)
        self.assertIn("30-Second Split-Screen Video Beat Sheet", doc)
        self.assertIn("Apple M2 Pro", doc)
        self.assertIn("[PENDING LIVE CLOUD RUN]", doc)


if __name__ == "__main__":
    unittest.main()
