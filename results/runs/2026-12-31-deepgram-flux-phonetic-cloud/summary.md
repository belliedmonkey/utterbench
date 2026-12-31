# UtterBench Scorecard — `deepgram-flux+phonetic-deck30`

- **Run ID**: `2026-12-31-deepgram-flux-phonetic`
- **Model**: `flux-general-en+utterbench-phonetic-v0.1`
- **Mode / Transport**: `hybrid` / `direct-ws`
- **License / Shipping**: `proprietary+Apache-2.0` (`proprietary-api`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `8224.25 ms` / P95 `13717.72 ms` / P99 `15517.62 ms` |
| Track 2 · Accuracy | MER `11.63%` · chrF++ `89.86` · Layer-1 Pass `100.0%` |
| Track 3 · Deck-30 Hotwords | Bare `27.14%` → Biased `68.57%` (`+41.43%`, ΔLat `+11.6ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `28.21%` · Edit Churn `0.45` |
| Track 5 · Hardware | Peak RSS `0.0 MB` · RTFx `1.2x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
