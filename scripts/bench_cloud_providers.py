#!/usr/bin/env python3
"""Run live cloud streaming adapters (Gemini Live, QwenCloud, Fish Audio, OpenRouter).

Loads API keys strictly from local `.env` (gitignored) or process environment;
never logs or writes secrets to scorecards. Skips providers whose API key is unset.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from utterbench.adapters.registry import create_adapter
from utterbench.runner.suite_runner import SuiteCaseSpec, run_adapter_suite

PROVIDER_ENV = {
    "gemini-live": "GEMINI_API_KEY",
    "qwen-realtime": "DASHSCOPE_API_KEY",
    "fish-realtime": "FISH_AUDIO_API_KEY",
    "openrouter-realtime": "OPENROUTER_API_KEY",
}


def _load_dotenv_if_present(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and not os.environ.get(k):
            os.environ[k] = v


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", type=Path, default=REPO_ROOT / ".env")
    ap.add_argument("--deck30-index", type=Path, default=Path("/tmp/utterbench-bench-data/deck30/deck30_audio_index.json"))
    ap.add_argument("--out-root", type=Path, default=REPO_ROOT / "results/runs")
    ap.add_argument("--passk", type=int, default=3)
    ap.add_argument("--realtime", action="store_true")
    args = ap.parse_args()

    _load_dotenv_if_present(args.env_file)
    active = [aid for aid, env_key in PROVIDER_ENV.items() if os.environ.get(env_key)]
    missing = [f"{aid} ({env_key})" for aid, env_key in PROVIDER_ENV.items() if not os.environ.get(env_key)]
    if missing:
        print("Skipping unconfigured cloud adapters:", ", ".join(missing))
    if not active:
        print(f"No cloud API keys found in environment or {args.env_file}. Populate `.env` and re-run.")
        return 0

    items = json.loads(args.deck30_index.read_text(encoding="utf-8"))
    cases = [
        SuiteCaseSpec(
            case_id=it["id"],
            reference_text=it["reference_text"],
            language=it["language"],
            audio_path=Path(it["wav_path"]),
            hotwords=tuple(it["hotwords"]),
            target_terms=tuple(it["target_terms"]),
        )
        for it in items
    ]
    for gsr_wav in sorted((REPO_ROOT / "datasets/gsr_mini").glob("*.wav")):
        cases.append(
            SuiteCaseSpec(
                case_id=gsr_wav.stem,
                reference_text="",
                language="zxx",
                audio_path=gsr_wav,
                is_non_speech=True,
            )
        )

    adapters = [create_adapter(aid) for aid in active]
    res = asyncio.run(
        run_adapter_suite(
            adapters=adapters,
            cases=cases,
            out_dir=args.out_root,
            run_id="live-cloud-deck30",
            pass_k=args.passk,
            cooldown_sec=0.5,
            realtime=args.realtime,
            wrap_phonetic_ab=True,
            provenance="self-measured",
            repo_root=REPO_ROOT,
        )
    )
    print(f"Completed live cloud suite for {len(res.scorecards)} adapter(s) -> {args.out_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
