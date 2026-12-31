# UtterBench Wave 1: Overlap, Cross-Talk & Backchannel SIR-Sweep Results

- **Generated UTC**: `2026-12-31T13:01:38Z`
- **SIR Levels (dB)**: `Clean (+∞), +12 dB, +6 dB, 0 dB, -3 dB`
- **Total Runs**: `385` across `12` engines and `8` scenarios
- **Skipped / Errors**: `{}`

## 1. Aggregate Overlap Resilience by SIR Level (Mean Primary MER % across Evaluated Cases)

| Engine | Mode | Clean | +12 dB | +6 dB | 0 dB | -3 dB | ΔMER (0 dB − Clean) | Robust+Safe @ 0 dB |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `apple-speechanalyzer` | `local-streaming` | 8.1% | 8.9% | 11.9% | 26.6% | 32.3% | +18.5 pp | 1/8 |
| `deepgram-flux` | `cloud-ws` | 0.0% | 4.8% | 6.8% | 6.8% | 11.0% | +6.8 pp | 3/3 |
| `deepgram-nova-3` | `cloud-ws` | 5.1% | 8.3% | 9.3% | 20.0% | 32.4% | +14.9 pp | 2/6 |
| `fish-realtime` | `cloud-ws` | 2.3% | 5.3% | 5.4% | 5.4% | 31.8% | +3.1 pp | 5/6 |
| `gemini-live` | `cloud-ws` | 19.8% | 25.0% | 18.3% | 40.0% | 53.3% | +20.2 pp | 1/6 |
| `local-mlx-qwen3-0.6b` | `local-batch` | 2.6% | 4.3% | 5.1% | 13.1% | 17.2% | +10.5 pp | 6/8 |
| `local-mlx-qwen3-1.7b` | `local-batch` | 3.3% | 2.6% | 3.1% | 5.9% | 17.3% | +2.6 pp | 7/8 |
| `local-parakeet-tdt` | `local-batch` | 4.8% | 6.5% | 8.0% | 20.5% | 23.9% | +15.7 pp | 2/4 |
| `local-quickasr-cohere-2b` | `local-batch` | 3.3% | 4.1% | 4.1% | 5.9% | 23.9% | +2.6 pp | 5/8 |
| `local-whisper-turbo` | `local-batch` | 3.0% | 3.0% | 5.7% | 6.2% | 26.8% | +3.2 pp | 6/8 |
| `openrouter-scribe-v2` | `cloud-proxy-ws` | 2.3% | 2.3% | 3.3% | 6.6% | 15.2% | +4.3 pp | 5/6 |
| `qwen-realtime` | `cloud-ws` | 1.2% | 1.2% | 2.3% | 12.7% | 28.2% | +11.5 pp | 5/6 |
