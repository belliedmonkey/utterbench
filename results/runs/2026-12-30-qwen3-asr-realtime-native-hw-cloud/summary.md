# UtterBench Scorecard — `qwen-realtime+native-hotwords`

- **Run ID**: `2026-12-30-qwen3-asr-flash-realtime-native-hw`
- **Model**: `qwen3-asr-flash-realtime+corpus`
- **Mode / Transport**: `cloud` / `direct-ws`
- **License / Shipping**: `proprietary` (`proprietary-api`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `2282.52 ms` / P95 `3362.53 ms` / P99 `3887.03 ms` |
| Track 2 · Accuracy | MER `5.58%` · chrF++ `87.91` · Layer-1 Pass `76.0%` |
| Track 3 · Deck-30 Hotwords | Bare `48.0%` → Biased `87.0%` (`+39.0%`, ΔLat `+0.0ms`, `FP=21` prompt echo, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `15.38%` · Edit Churn `0.17` |
| Track 5 · Hardware | Peak RSS `0.0 MB` · RTFx `5.29x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
