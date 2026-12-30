# UtterBench Scorecard — `apple-speechanalyzer+phonetic-deck30`

- **Run ID**: `2026-12-30-apple-speechanalyzer-phonetic-m2pro`
- **Model**: `macOS-27-SpeechTranscriber+utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apple-OS-Framework+Apache-2.0` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `365.72 ms` / P95 `595.52 ms` / P99 `608.12 ms` |
| Track 2 · Accuracy | MER `9.16%` · chrF++ `81.66` · Layer-1 Pass `92.0%` |
| Track 3 · Deck-30 Hotwords | Bare `14.0%` → Biased `62.0%` (`+48.0%`, ΔLat `+6.75ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `2.38%` · Edit Churn `0.45` |
| Track 5 · Hardware | Peak RSS `7.34 MB` · RTFx `32.85x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
