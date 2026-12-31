# UtterBench Scorecard — `local-quickasr-cohere-nano-stream1s`

- **Run ID**: `2026-12-30-local-quickasr-cohere-nano-stream1s-m2pro-bare`
- **Model**: `Cohere-Transcribe-2-Nano-Q8_0-quickasr-stream1s-metal`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apache-2.0+MIT` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `1177.3 ms` / P95 `1868.32 ms` / P99 `2074.01 ms` |
| Track 2 · Accuracy | MER `5.6%` · chrF++ `84.98` · Layer-1 Pass `92.0%` |
| Track 3 · Deck-30 Hotwords | Bare `40.0%` → Biased `40.0%` (`+0.0%`, ΔLat `+0.0ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `57.14%` · Edit Churn `0.23` |
| Track 5 · Hardware | Peak RSS `217.3 MB` · RTFx `9.72x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
