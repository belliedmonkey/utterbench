# UtterBench Scorecard — `local-quickasr-cohere-2b+phonetic-deck30`

- **Run ID**: `2026-12-30-local-quickasr-cohere-2b-phonetic-m2pro`
- **Model**: `Cohere-Transcribe-2-2B-Q8_0-quickasr-metal+utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apache-2.0+MIT` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `3019.76 ms` / P95 `5329.78 ms` / P99 `9476.6 ms` |
| Track 2 · Accuracy | MER `4.75%` · chrF++ `86.89` · Layer-1 Pass `88.0%` |
| Track 3 · Deck-30 Hotwords | Bare `50.0%` → Biased `85.0%` (`+35.0%`, ΔLat `+7.52ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `0.0%` · Edit Churn `0.0` |
| Track 5 · Hardware | Peak RSS `144.96 MB` · RTFx `3.54x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
