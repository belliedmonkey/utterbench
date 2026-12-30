# UtterBench Scorecard — `local-whisper-turbo+native-hotwords`

- **Run ID**: `2026-12-30-local-whisper-turbo-native-hw-m2pro`
- **Model**: `whisper-large-v3-turbo-q5_0-metal+native-prompt-bias`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `MIT` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `1588.3 ms` / P95 `1750.59 ms` / P99 `1861.82 ms` |
| Track 2 · Accuracy | MER `6.51%` · chrF++ `81.57` · Layer-1 Pass `84.0%` |
| Track 3 · Deck-30 Hotwords | Bare `37.0%` → Biased `74.0%` (`+37.0%`, ΔLat `+47.65ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `0.0%` · Edit Churn `0.0` |
| Track 5 · Hardware | Peak RSS `829.24 MB` · RTFx `7.8x` |
| GSREval · Non-Speech | HTR `100.0%` (Passed: `False`) |
