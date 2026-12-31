# UtterBench Scorecard — `local-quickasr-cohere-nano+phonetic-deck30`

- **Run ID**: `2026-12-30-local-quickasr-cohere-nano-phonetic-m2pro`
- **Model**: `Cohere-Transcribe-2-Nano-Q8_0-quickasr-metal+utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apache-2.0+MIT` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `611.86 ms` / P95 `663.85 ms` / P99 `713.68 ms` |
| Track 2 · Accuracy | MER `6.15%` · chrF++ `84.67` · Layer-1 Pass `88.0%` |
| Track 3 · Deck-30 Hotwords | Bare `42.0%` → Biased `78.0%` (`+36.0%`, ΔLat `+7.06ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `0.0%` · Edit Churn `0.0` |
| Track 5 · Hardware | Peak RSS `124.52 MB` · RTFx `20.57x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
