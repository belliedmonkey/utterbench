# UtterBench Wave 2: Acoustic Degradation, Telephony Codec & Packet-Loss Results

- **Generated UTC**: `2026-12-31T13:20:17Z`
- **Conditions**: `Clean (-20 dBFS), 8kHz G.711 μ-law, Room Reverb (RT60 0.65s), Babble +10 dB, Babble +3 dB, Packet Loss 10%`
- **Total Runs**: `330` across `12` engines and `6` scenarios
- **Skipped / Errors**: `{}`

## 1. Aggregate Acoustic Resilience by Degradation Channel (Mean MER % across Evaluated Cases)

| Engine | Mode | Clean | 8k μ-law | Reverb | Babble +10dB | Babble +3dB | Loss 10% | Mean ΔMER (Degraded − Clean) | Robust/Mild @ +3dB |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `apple-speechanalyzer` | `local-streaming` | 4.7% | 6.8% | 7.8% | 7.8% | 40.2% | 6.8% | +9.2 pp | 2/6 |
| `deepgram-flux` | `cloud-ws` | 0.0% | 3.1% | 0.0% | 3.1% | 25.0% | 6.2% | +7.5 pp | 1/2 |
| `deepgram-nova-3` | `cloud-ws` | 7.9% | 11.7% | 9.2% | 12.6% | 24.2% | 12.6% | +6.2 pp | 1/4 |
| `fish-realtime` | `cloud-ws` | 9.5% | 5.0% | 11.0% | 5.0% | 8.8% | 8.1% | -1.9 pp | 3/4 |
| `gemini-live` | `cloud-ws` | 27.2% | 30.9% | 30.9% | 38.6% | 75.7% | 27.6% | +13.5 pp | 0/4 |
| `local-mlx-qwen3-0.6b` | `local-batch` | 2.3% | 4.4% | 5.4% | 6.5% | 10.4% | 3.3% | +3.7 pp | 4/6 |
| `local-mlx-qwen3-1.7b` | `local-batch` | 3.3% | 3.3% | 4.4% | 3.3% | 12.6% | 3.3% | +2.1 pp | 3/6 |
| `local-parakeet-tdt` | `local-batch` | 0.0% | 0.0% | 2.1% | 6.2% | 18.8% | 4.2% | +6.3 pp | 1/3 |
| `local-quickasr-cohere-2b` | `local-batch` | 3.9% | 3.9% | 4.7% | 4.4% | 5.8% | 3.9% | +0.6 pp | 5/6 |
| `local-whisper-turbo` | `local-batch` | 2.8% | 3.9% | 3.2% | 3.8% | 13.8% | 6.5% | +3.4 pp | 4/6 |
| `openrouter-scribe-v2` | `cloud-proxy-ws` | 3.4% | 3.4% | 5.3% | 5.3% | 42.4% | 5.6% | +9.0 pp | 0/4 |
| `qwen-realtime` | `cloud-ws` | 1.9% | 1.9% | 3.4% | 1.9% | 5.0% | 5.0% | +1.5 pp | 3/4 |
