# UtterBench Scorecard — `local-parakeet-tdt+phonetic-deck30`

- **Run ID**: `2026-12-30-local-parakeet-tdt-phonetic-m2pro`
- **Model**: `nvidia-parakeet-tdt-0.6b-v3-q8_0-metal+utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `CC-BY-4.0+Apache-2.0` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `7032b85a90f1e4fb…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `700.97 ms` / P95 `1436.31 ms` / P99 `1493.82 ms` |
| Track 2 · Accuracy | MER `7.6%` · chrF++ `90.63` · Layer-1 Pass `100.0%` |
| Track 3 · Deck-30 Hotwords | Bare `35.71%` → Biased `71.43%` (`+35.72%`, ΔLat `+7.45ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `0.0%` · Edit Churn `0.0` |
| Track 5 · Hardware | Peak RSS `741.49 MB` · RTFx `13.01x` |
| GSREval · Non-Speech | HTR `0.0%` (Passed: `True`) |
