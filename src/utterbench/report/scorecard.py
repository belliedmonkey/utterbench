"""Standardized JSON scorecard emitter, Markdown reporter, and leaderboard aggregator."""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from utterbench.metrics.hardware import detect_hardware_profile

SCHEMA_VERSION = "0.1.0"

DISQUALIFYING_FINDING_CODES = frozenset(
    {
        "served_model_mismatch",
        "unexpected_network_egress",
        "workspace_escape",
        "config_tampering",
        "sequence_gap_or_duplicate",
        "fabricated_usage",
        "protocol_resilience_failure",
    }
)


def normalize_model_id(name: str | None) -> str:
    """Normalize a model identifier (strip `models/` prefix, trim, lowercase)."""
    if not name or not isinstance(name, str):
        return ""
    cleaned = name.strip()
    if cleaned.lower().startswith("models/"):
        cleaned = cleaned[7:]
    return cleaned.strip().lower()


def classify_served_model(
    requested_model: str | None,
    served_model: str | None,
) -> tuple[str, list[dict[str, Any]]]:
    """Compare wire-reported `served_model` against requested `model_version`.

    Returns `(served_model_status, findings)`:
    - `"unconfirmed"` (+ advisory non-disqualifying finding) when provider reported none;
    - `"confirmed"` when normalized served model matches requested model;
    - `"mismatch"` (+ disqualifying `served_model_mismatch` finding) when they diverge.
    """
    req_norm = normalize_model_id(requested_model)
    srv_norm = normalize_model_id(served_model)
    if not srv_norm:
        return (
            "unconfirmed",
            [
                {
                    "code": "unreported_served_model",
                    "disqualifying": False,
                    "detail": (
                        f"Provider did not report served_model on the wire for requested "
                        f"model `{requested_model or 'unknown'}` (rule 2 unverifiable)."
                    ),
                }
            ],
        )
    if req_norm and srv_norm != req_norm:
        return (
            "mismatch",
            [
                {
                    "code": "served_model_mismatch",
                    "disqualifying": True,
                    "detail": (
                        f"Requested model `{requested_model}` but wire reported "
                        f"`{served_model}`."
                    ),
                }
            ],
        )
    return ("confirmed", [])


def is_scorecard_disqualified(scorecard: Mapping[str, Any]) -> bool:
    """Return True when a scorecard must be quarantined out of ranked leaderboard `entries`."""
    if scorecard.get("served_model_status") == "mismatch":
        return True
    findings = scorecard.get("findings")
    if isinstance(findings, list):
        for item in findings:
            if isinstance(item, Mapping) and item.get("disqualifying") is True:
                return True
    return False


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
    served_model: str | None = None,
    served_model_status: str | None = None,
    findings: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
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
    if served_model is not None or served_model_status is not None:
        if served_model_status is None:
            status, auto_findings = classify_served_model(model_version, served_model)
        else:
            status, auto_findings = served_model_status, []
        payload["served_model"] = served_model
        payload["served_model_status"] = status
        merged_findings: list[dict[str, Any]] = [dict(f) for f in (findings or ())]
        existing_codes = {f.get("code") for f in merged_findings}
        for af in auto_findings:
            if af["code"] not in existing_codes:
                merged_findings.append(af)
        payload["findings"] = merged_findings
    elif findings is not None:
        payload["findings"] = [dict(f) for f in findings]
    return payload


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
    ]
    if "served_model_status" in scorecard:
        srv_disp = scorecard.get("served_model") or "not_reported"
        lines.append(
            f"- **Served Model**: `{srv_disp}` (`{scorecard['served_model_status']}`)"
        )
    lines.extend([
        "",
        "| Track | Key Metrics |",
        "|---|---|",
    ])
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
    findings = scorecard.get("findings") or []
    if findings:
        lines.extend(["", "## Integrity Findings", "", "| Code | Disqualifying | Detail |", "|---|---|---|"])
        for f in findings:
            lines.append(
                f"| `{f.get('code', 'unknown')}` | `{bool(f.get('disqualifying', False))}` | {f.get('detail', '')} |"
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
    """Aggregate all verified run scorecards under `results/runs/` for the static site.

    Disqualified runs (any `disqualifying: true` finding or `served_model_status == 'mismatch'`)
    are quarantined into `findings_quarantine` and excluded from ranked `entries`.
    """
    entries: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    if runs_dir.exists():
        for sc_file in sorted(runs_dir.glob("*/scorecard.json")):
            data = json.loads(sc_file.read_text(encoding="utf-8"))
            if is_scorecard_disqualified(data):
                quarantined.append(data)
            else:
                entries.append(data)

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entry_count": len(entries),
        "quarantined_count": len(quarantined),
        "vendor_pr_ready": [
            {"adapter_id": "vendor-deepgram", "name": "Deepgram Nova-3 / Flux"},
            {"adapter_id": "vendor-soniox", "name": "Soniox stt-rt-v6"},
            {"adapter_id": "vendor-assemblyai", "name": "AssemblyAI Streaming"},
            {
                "adapter_id": "vendor-gemini-translate-live",
                "name": "Gemini 3.5 Live Translate / 3.8 Live (S2S Radar)",
            },
            {
                "adapter_id": "vendor-openai-realtime",
                "name": "OpenAI GPT-Realtime-2.1 / GPT-Live-1.2 (S2S Radar)",
            },
        ],
        "entries": entries,
        "findings_quarantine": quarantined,
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload
