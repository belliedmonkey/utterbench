# Contributing an Adapter or Scorecard to UtterBench

We welcome model labs, inference runtime authors, and voice-agent engineers to submit new adapters and reproducible benchmark runs.

## Add a New Streaming Adapter in 5 Minutes

1. Create a module under `src/utterbench/adapters/<your_provider>.py` implementing the `StreamingAdapter` protocol from `src/utterbench/adapters/base.py`:
   - `id`: unique kebab-case identifier (e.g., `deepgram-nova3`)
   - `capabilities`: `AdapterCapabilities` (declare `mode`, `supports_partials`, `supports_hotwords`, `supports_eot`, `supports_translation`, `license_tag`, and `transport`)
   - `warmup(cfg)`: model load or handshake prep (excluded from streaming TTFT)
   - `stream(chunks, cfg)`: consume `AudioChunk` (`16 kHz mono PCM16LE`) and yield `TranscriptEvent` (`partial`, `final`, `eot`, `translation`) with monotonic timestamps
   - `close()`: release sockets/memory cleanly

2. Register your adapter under `[project.entry-points."utterbench.adapters"]` in `pyproject.toml`.

3. Validate protocol conformance and zero-GPL hygiene:
   ```bash
   PYTHONPATH=src python3 -m utterbench validate --adapter <your-adapter-id>
   python3 -m unittest discover -s tests -v
   ```

## Submitting Official Leaderboard Results

1. Run pinned manifests with `Pass^5` interleaved rotation and (for local engines) thermal cooldown enabled.
2. Place your generated `scorecard.json` and `summary.md` under `results/runs/YYYY-MM-DD-<adapter>-<hw>/`.
3. Every submission must include:
   - `provenance`: `"vendor-submitted"` or `"self-measured"`
   - `license_tag`: exact SPDX license or `"proprietary"` / `"non-commercial"`
   - `manifest_sha256` and `git_sha`
   - `hardware_profile` (CPU/RAM/OS) and `network_region` (for cloud APIs)
   - `non_speech_htr` (`GSREval`) result

## Licensing Rule (Hard Gate)

All code, dependencies, and test fixtures added to this repository MUST be compatible with **Apache-2.0** (Apache-2.0, MIT, BSD, CC0, or CC-BY-4.0). GPL/AGPL dependencies and `CC BY-NC` datasets are rejected by CI.
