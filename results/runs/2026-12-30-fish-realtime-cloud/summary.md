# UtterBench Scorecard — `fish-realtime`

- **Run ID**: `2026-12-30-fish-transcribe-stream-2-bare`
- **Model**: `transcribe-stream-2`
- **Mode / Transport**: `cloud` / `direct-ws`
- **License / Shipping**: `proprietary` (`proprietary-api`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `3998.6 ms` / P95 `6254.63 ms` / P99 `7135.76 ms` |
| Track 2 · Accuracy | MER `4.63%` · chrF++ `86.13` · Layer-1 Pass `92.0%` |
| Track 3 · Deck-30 Hotwords | Bare `57.0%` → Biased `57.0%` (`+0.0%`, ΔLat `+0.0ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `68.25%` · Edit Churn `0.55` |
| Track 5 · Hardware | Peak RSS `0.0 MB` · RTFx `2.99x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
