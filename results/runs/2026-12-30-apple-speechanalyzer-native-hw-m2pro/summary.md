# UtterBench Scorecard — `apple-speechanalyzer+native-hotwords`

- **Run ID**: `2026-12-30-apple-speechanalyzer-native-hw-m2pro`
- **Model**: `macOS-27-SpeechTranscriber+native-prompt-bias`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apple-OS-Framework` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `360.84 ms` / P95 `590.64 ms` / P99 `603.24 ms` |
| Track 2 · Accuracy | MER `9.16%` · chrF++ `81.66` · Layer-1 Pass `92.0%` |
| Track 3 · Deck-30 Hotwords | Bare `14.0%` → Biased `14.0%` (`+0.0%`, ΔLat `+0.0ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `2.38%` · Edit Churn `0.45` |
| Track 5 · Hardware | Peak RSS `7.34 MB` · RTFx `32.85x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
