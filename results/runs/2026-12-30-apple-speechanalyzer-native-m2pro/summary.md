# UtterBench Scorecard — `apple-speechanalyzer`

- **Run ID**: `m2pro-apple-speechanalyzer-native-hotwords`
- **Model**: `macOS-27-SpeechTranscriber-native-contextualStrings`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apple-OS-Framework` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `5`
- **Manifest SHA-256**: `1a245c94888aeef8…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `591.7 ms` / P95 `661.22 ms` / P99 `674.97 ms` |
| Track 2 · Accuracy | MER `44.44%` · chrF++ `69.22` · Layer-1 Pass `0.0%` |
| Track 3 · Deck-30 Hotwords | Bare `33.33%` → Biased `33.33%` (`+0.0%`, ΔLat `+0.0ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `1.56%` · Edit Churn `0.87` |
| Track 5 · Hardware | Peak RSS `7.0 MB` · RTFx `20.5x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
