# UtterBench Scorecard — `phonetic-deck30-corrector`

- **Run ID**: `dryrun-deck30-phonetic-ab`
- **Model**: `utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `in-process`
- **License / Shipping**: `Apache-2.0` (`commercial-eligible`)
- **Provenance**: `dry-run-simulation` · **Pass^k**: `5`
- **Manifest SHA-256**: `1a245c94888aeef8…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | Added Rerank P50 `4.71 ms` / P95 `21.65 ms` / P99 `21.74 ms` |
| Track 2 · Accuracy | MER `0.0%` · chrF++ `100.0` · Layer-1 Pass `100.0%` |
| Track 3 · Deck-30 Hotwords | Bare `14.81%` → Biased `100.0%` (`+85.19%`, ΔLat `+21.65ms`, Gate `True`) |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
