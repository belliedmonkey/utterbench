# UtterBench Scorecard — `apple-speechanalyzer+phonetic-deck30`

- **Run ID**: `m2pro-apple-speechanalyzer-phonetic-deck30`
- **Model**: `macOS-27-SpeechTranscriber+utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apache-2.0+Apple-OS-Framework` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `5`
- **Manifest SHA-256**: `1a245c94888aeef8…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `598.76 ms` / P95 `756.49 ms` / P99 `785.85 ms` |
| Track 2 · Accuracy | MER `22.22%` · chrF++ `84.34` · Layer-1 Pass `0.0%` |
| Track 3 · Deck-30 Hotwords | Bare `33.33%` → Biased `88.89%` (`+55.56%`, ΔLat `+14.09ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `1.56%` · Edit Churn `0.87` |
| Track 5 · Hardware | Peak RSS `6.99 MB` · RTFx `20.73x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
