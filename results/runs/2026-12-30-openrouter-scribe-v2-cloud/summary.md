# UtterBench Scorecard — `openrouter-realtime`

- **Run ID**: `2026-12-30-openrouter-scribe-v2-bare`
- **Model**: `elevenlabs/scribe-v2-realtime`
- **Mode / Transport**: `cloud` / `openrouter-proxy`
- **License / Shipping**: `proprietary` (`proprietary-api`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `2161.12 ms` / P95 `3403.22 ms` / P99 `3882.82 ms` |
| Track 2 · Accuracy | MER `5.12%` · chrF++ `88.59` · Layer-1 Pass `88.0%` |
| Track 3 · Deck-30 Hotwords | Bare `58.0%` → Biased `58.0%` (`+0.0%`, ΔLat `+0.0ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `53.85%` · Edit Churn `0.36` |
| Track 5 · Hardware | Peak RSS `0.0 MB` · RTFx `5.47x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
