# UtterBench Scorecard — `deepgram-nova-3`

- **Run ID**: `2026-12-31-deepgram-nova-3-bare`
- **Model**: `nova-3`
- **Mode / Transport**: `cloud` / `direct-ws`
- **License / Shipping**: `proprietary` (`proprietary-api`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `9463.26 ms` / P95 `15205.6 ms` / P99 `17493.24 ms` |
| Track 2 · Accuracy | MER `13.0%` · chrF++ `78.93` · Layer-1 Pass `96.0%` |
| Track 3 · Deck-30 Hotwords | Bare `31.0%` → Biased `31.0%` (`+0.0%`, ΔLat `+0.0ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `30.0%` · Edit Churn `0.1` |
| Track 5 · Hardware | Peak RSS `0.0 MB` · RTFx `1.26x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
