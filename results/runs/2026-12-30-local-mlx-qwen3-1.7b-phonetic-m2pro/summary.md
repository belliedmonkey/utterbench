# UtterBench Scorecard — `local-mlx-qwen3-1.7b+phonetic-deck30`

- **Run ID**: `2026-12-30-local-mlx-qwen3-1.7b-phonetic-m2pro`
- **Model**: `Qwen3-ASR-1.7B-8bit-MLX+utterbench-phonetic-v0.1`
- **Mode / Transport**: `local` / `local-stdio`
- **License / Shipping**: `Apache-2.0+Apache-2.0` (`commercial-eligible`)
- **Provenance**: `self-measured` · **Pass^k**: `1`
- **Manifest SHA-256**: `4f1bd195c00add4f…`

| Track | Key Metrics |
|---|---|
| Track 1 · Latency | TTFS P50 `667.75 ms` / P95 `1025.49 ms` / P99 `1320.01 ms` |
| Track 2 · Accuracy | MER `5.05%` · chrF++ `88.88` · Layer-1 Pass `88.0%` |
| Track 3 · Deck-30 Hotwords | Bare `51.0%` → Biased `77.0%` (`+26.0%`, ΔLat `+8.7ms`, Gate `False`) |
| Track 4 · Flicker | Flicker Rate `0.0%` · Edit Churn `0.0` |
| Track 5 · Hardware | Peak RSS `2540.8 MB` · RTFx `17.58x` |
| GSREval · Non-Speech | HTR `100.0%` (Passed: `False`) |
