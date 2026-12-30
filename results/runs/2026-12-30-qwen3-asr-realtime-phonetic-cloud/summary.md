# UtterBench Scorecard — `qwen-realtime+phonetic-deck30`

- **Run ID**: `2026-12-30-qwen3-asr-flash-realtime-phonetic`
- **Model**: `qwen3-asr-flash-realtime+utterbench-phonetic-v0.1`
- **Mode / Transport**: `hybrid` / `direct-ws`
- **License / Shipping**: `proprietary+Apache-2.0` (`proprietary-api`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `2290.58 ms` / P95 `3370.59 ms` / P99 `3895.09 ms` |
| Track 2 · Accuracy | MER `5.58%` · chrF++ `87.91` · Layer-1 Pass `76.0%` |
| Track 3 · Deck-30 Hotwords | Bare `48.0%` → Biased `70.0%` (`+22.0%`, ΔLat `+18.63ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `15.38%` · Edit Churn `0.17` |
| Track 5 · Hardware | Peak RSS `0.0 MB` · RTFx `5.29x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
