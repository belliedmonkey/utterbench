# UtterBench Scorecard — `gemini-live+phonetic-deck30`

- **Run ID**: `2026-12-30-gemini-3.5-transcribe-live-phonetic`
- **Model**: `gemini-3.5-transcribe-live+utterbench-phonetic-v0.1`
- **Mode / Transport**: `hybrid` / `direct-ws`
- **License / Shipping**: `proprietary+Apache-2.0` (`proprietary-api`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `3283.65 ms` / P95 `5020.88 ms` / P99 `5778.16 ms` |
| Track 2 · Accuracy | MER `5.0%` · chrF++ `89.62` · Layer-1 Pass `96.0%` |
| Track 3 · Deck-30 Hotwords | Bare `56.0%` → Biased `75.0%` (`+19.0%`, ΔLat `+13.16ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `38.1%` · Edit Churn `1.42` |
| Track 5 · Hardware | Peak RSS `0.0 MB` · RTFx `3.66x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
