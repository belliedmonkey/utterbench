# UtterBench Scorecard — `local-mlx-qwen3-0.6b+phonetic-deck30`

- **Run ID**: `2026-12-30-local-mlx-qwen3-0.6b-phonetic-m2pro`
- **Model**: `Qwen3-ASR-0.6B-4bit-MLX+utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apache-2.0+Apache-2.0` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `288.93 ms` / P95 `496.73 ms` / P99 `535.0 ms` |
| Track 2 · Accuracy | MER `7.61%` · chrF++ `84.87` · Layer-1 Pass `88.0%` |
| Track 3 · Deck-30 Hotwords | Bare `32.0%` → Biased `71.0%` (`+39.0%`, ΔLat `+9.04ms`, Gate `True`) |
| Track 4 · Flicker | Flicker Rate `0.0%` · Edit Churn `0.0` |
| Track 5 · Hardware | Peak RSS `878.75 MB` · RTFx `41.57x` |
| GSREval · Non-Speech | HTR `100.0%` (Passed: `False`) |
