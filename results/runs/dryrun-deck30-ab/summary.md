# UtterBench Scorecard — `phonetic-deck30-corrector`

- **Run ID**: `dryrun-deck30-phonetic-ab`
- **Model**: `utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `in-process`
- **License / Shipping**: `Apache-2.0` (`commercial-eligible`)
- **Provenance**: `dry-run-simulation` · **Pass^k**: `5`
- **Manifest SHA-256**: `4860dc43e9e3d3d1…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | Added Rerank P50 `23.09 ms` / P95 `29.8 ms` / P99 `30.45 ms` |
| Track 2 · Accuracy | MER `0.0%` · chrF++ `100.0` · Layer-1 Pass `100.0%` |
| Track 3 · Deck-30 Hotwords | Bare `7.0%` → Biased `100.0%` (`+93.0%`, ΔLat `+29.8ms`, Gate `True`) |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
