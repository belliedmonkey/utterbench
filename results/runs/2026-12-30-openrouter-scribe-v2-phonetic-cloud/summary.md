# UtterBench Scorecard — `openrouter-realtime+phonetic-deck30`

- **Run ID**: `2026-12-30-openrouter-scribe-v2-phonetic`
- **Model**: `elevenlabs/scribe-v2-realtime+utterbench-phonetic-v0.1`
- **Mode / Transport**: `hybrid` / `openrouter-proxy`
- **License / Shipping**: `proprietary+Apache-2.0` (`proprietary-api`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `2170.95 ms` / P95 `3413.05 ms` / P99 `3892.65 ms` |
| Track 2 · Accuracy | MER `5.12%` · chrF++ `88.59` · Layer-1 Pass `88.0%` |
| Track 3 · Deck-30 Hotwords | Bare `58.0%` → Biased `83.0%` (`+25.0%`, ΔLat `+14.03ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `53.85%` · Edit Churn `0.36` |
| Track 5 · Hardware | Peak RSS `0.0 MB` · RTFx `5.47x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
