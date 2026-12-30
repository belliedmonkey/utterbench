"""Standardized JSON scorecard emitter, Markdown reporter, and leaderboard aggregator."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from utterbench.metrics.hardware import detect_hardware_profile

SCHEMA_VERSION = "0.1.0"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def current_git_sha(cwd: Path | None = None) -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return res.stdout.strip() or "uncommitted"
    except (subprocess.SubprocessError, OSError):
        return "uncommitted"


def build_scorecard(
    *,
    run_id: str,
    adapter_id: str,
    model_version: str,
    mode: str,
    transport: str,
    license_tag: str,
    shipping_status: str,
    provenance: str,
    pass_k: int,
    manifest_sha256: str,
    tracks: dict[str, Any],
    network_region: str = "local",
    repo_root: Path | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "adapter_id": adapter_id,
        "model_version": model_version,
        "mode": mode,
        "transport": transport,
        "license_tag": license_tag,
        "shipping_status": shipping_status,
        "provenance": provenance,
        "pass_k": pass_k,
        "git_sha": current_git_sha(repo_root),
        "manifest_sha256": manifest_sha256,
        "hardware_profile": detect_hardware_profile(network_region=network_region),
        "tracks": tracks,
    }


def render_scorecard_markdown(scorecard: dict[str, Any]) -> str:
    t = scorecard.get("tracks", {})
    t1 = t.get("track1_latency", {})
    t2 = t.get("track2_accuracy", {})
    t3 = t.get("track3_hotwords", {})
    t4 = t.get("track4_flicker", {})
    t5 = t.get("track5_hardware", {})
    gsr = t.get("gsr_non_speech", {})

    lines = [
        f"# UtterBench Scorecard — `{scorecard['adapter_id']}`",
        "",
        f"- **Run ID**: `{scorecard['run_id']}`",
        f"- **Model**: `{scorecard.get('model_version', 'n/a')}`",
        f"- **Mode / Transport**: `{scorecard['mode']}` / `{scorecard['transport']}`",
        f"- **License / Shipping**: `{scorecard['license_tag']}` (`{scorecard.get('shipping_status', 'n/a')}`)",
        f"- **Provenance**: `{scorecard['provenance']}` · **Pass^k**: `{scorecard['pass_k']}`",
        f"- **Manifest SHA-256**: `{scorecard['manifest_sha256'][:16]}…`",
        "",
        "| Track | Key Metrics |",
        "|---|---|",
    ]
    if t1:
        if "ttfs_ms" in t1:
            ttfs = t1["ttfs_ms"]
            lines.append(
                f"| Track 1 · Latency | TTFS P50 `{ttfs.get('p50_ms', '—')} ms` / P95 `{ttfs.get('p95_ms', '—')} ms` / P99 `{ttfs.get('p99_ms', '—')} ms` |"
            )
        elif "added_rerank_ms" in t1:
            rerank = t1["added_rerank_ms"]
            lines.append(
                f"| Track 1 · Latency | Added Rerank P50 `{rerank.get('p50_ms', '—')} ms` / P95 `{rerank.get('p95_ms', '—')} ms` / P99 `{rerank.get('p99_ms', '—')} ms` |"
            )
    if t2:
        lines.append(
            f"| Track 2 · Accuracy | MER `{t2.get('mer_pct', 'n/a')}%` · chrF++ `{t2.get('chrf_pp', 'n/a')}` · Layer-1 Pass `{t2.get('layer1_pass_rate_pct', 'n/a')}%` |"
        )
    if t3:
        lines.append(
            f"| Track 3 · Deck-30 Hotwords | Bare `{t3.get('bare_recall_pct', 'n/a')}%` → Biased `{t3.get('biased_recall_pct', 'n/a')}%` (`+{t3.get('delta_recall_pct', 'n/a')}%`, ΔLat `+{t3.get('delta_latency_ms', 'n/a')}ms`, Gate `{t3.get('meets_hypothesis_gate')}`) |"
        )
    if t4:
        lines.append(
            f"| Track 4 · Flicker | Flicker Rate `{t4.get('flicker_rate_pct', 'n/a')}%` · Edit Churn `{t4.get('normalized_edit_churn', 'n/a')}` |"
        )
    if t5:
        lines.append(
            f"| Track 5 · Hardware | Peak RSS `{t5.get('peak_rss_mb', 'n/a')} MB` · RTFx `{t5.get('rtfx', 'n/a')}x` |"
        )
    if gsr:
        lines.append(
            f"| GSREval · Non-Speech | HTR `{gsr.get('htr_pct', 'n/a')}%` (Passed: `{gsr.get('passed')}`) |"
        )
    lines.append("")
    return "\n".join(lines)


def write_scorecard_bundle(scorecard: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "scorecard.json"
    md_path = out_dir / "summary.md"
    json_path.write_text(json.dumps(scorecard, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_scorecard_markdown(scorecard), encoding="utf-8")
    return json_path, md_path


def aggregate_leaderboard(runs_dir: Path, out_json: Path) -> dict[str, Any]:
    """Aggregate all verified run scorecards under `results/runs/` for the static site."""
    entries: list[dict[str, Any]] = []
    if runs_dir.exists():
        for sc_file in sorted(runs_dir.glob("*/scorecard.json")):
            data = json.loads(sc_file.read_text(encoding="utf-8"))
            entries.append(data)

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entry_count": len(entries),
        "vendor_pr_ready": [
            {"adapter_id": "vendor-deepgram", "name": "Deepgram Nova-3 / Flux"},
            {"adapter_id": "vendor-soniox", "name": "Soniox stt-rt-v6"},
            {"adapter_id": "vendor-assemblyai", "name": "AssemblyAI Streaming"},
        ],
        "entries": entries,
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload
