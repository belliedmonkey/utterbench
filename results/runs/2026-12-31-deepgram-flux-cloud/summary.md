# UtterBench Scorecard — `deepgram-flux`

- **Run ID**: `2026-12-31-deepgram-flux-bare`
- **Model**: `flux-general-en`
- **Mode / Transport**: `cloud` / `direct-ws`
- **License / Shipping**: `proprietary` (`proprietary-api`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `8217.86 ms` / P95 `13711.33 ms` / P99 `15511.23 ms` |
| Track 2 · Accuracy | MER `11.63%` · chrF++ `89.86` · Layer-1 Pass `100.0%` |
| Track 3 · Deck-30 Hotwords | Bare `27.14%` → Biased `27.14%` (`+0.0%`, ΔLat `+0.0ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `28.21%` · Edit Churn `0.45` |
| Track 5 · Hardware | Peak RSS `0.0 MB` · RTFx `1.2x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
