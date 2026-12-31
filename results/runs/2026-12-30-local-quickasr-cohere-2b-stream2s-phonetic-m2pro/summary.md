# UtterBench Scorecard — `local-quickasr-cohere-2b-stream2s+phonetic-deck30`

- **Run ID**: `2026-12-30-local-quickasr-cohere-2b-stream2s-phonetic-m2pro`
- **Model**: `Cohere-Transcribe-2-2B-Q8_0-quickasr-stream2s-metal+utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apache-2.0+MIT` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `5885.2 ms` / P95 `10158.12 ms` / P99 `10987.34 ms` |
| Track 2 · Accuracy | MER `4.93%` · chrF++ `86.96` · Layer-1 Pass `88.0%` |
| Track 3 · Deck-30 Hotwords | Bare `44.0%` → Biased `81.0%` (`+37.0%`, ΔLat `+9.26ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `50.0%` · Edit Churn `0.18` |
| Track 5 · Hardware | Peak RSS `261.1 MB` · RTFx `1.99x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
