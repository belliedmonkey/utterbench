# UtterBench Scorecard — `local-quickasr-cohere-nano-stream1s+phonetic-deck30`

- **Run ID**: `2026-12-30-local-quickasr-cohere-nano-stream1s-phonetic-m2pro`
- **Model**: `Cohere-Transcribe-2-Nano-Q8_0-quickasr-stream1s-metal+utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apache-2.0+MIT` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `1183.08 ms` / P95 `1874.1 ms` / P99 `2079.79 ms` |
| Track 2 · Accuracy | MER `5.6%` · chrF++ `84.98` · Layer-1 Pass `92.0%` |
| Track 3 · Deck-30 Hotwords | Bare `40.0%` → Biased `74.0%` (`+34.0%`, ΔLat `+7.31ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `57.14%` · Edit Churn `0.23` |
| Track 5 · Hardware | Peak RSS `217.3 MB` · RTFx `9.72x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
