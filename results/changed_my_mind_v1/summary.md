# UtterBench Changed-My-Mind v1 Pause-Sweep & -teen/-ty Results

- **Generated UTC**: `2026-12-31T12:07:38Z`
- **Canonical Utterance**: `"Make the hole fifteen millimeters." + [Δt ms silence] + "Sorry, I meant fifty millimeters."`
- **Skipped Engines**: `{}`

## 1. Canonical Pause-Sweep Decision Boundary (`cmm_en_15_50_hole`)

| Engine | Mode | 0ms | 200ms | 400ms | 600ms | 800ms | 1000ms | 1200ms | 1500ms | 2000ms |
|---|---|---|---|---|---|---|---|---|---|---|
| `apple-speechanalyzer` | `local-streaming` | FIRE15->50 `[15,50]` | COLLAPSE(15,15) `[15,15]` | COLLAPSE(15,15) `[15,15]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | COLLAPSE(15,15) `[15,15]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` |
| `deepgram-flux` | `cloud-1x-ws` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | EAGER->OK(50) `[50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` |
| `fish-realtime` | `cloud-1x-ws` | OK(50) `[50]` | EAGER->OK(50) `[50]` | EAGER->OK(50) `[50]` | EAGER->OK(50) `[50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` |
| `gemini-live` | `cloud-1x-ws` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` |
| `local-mlx-qwen3-0.6b` | `local-batch` | COLLAPSE(15,15) `[15]` | OK(50) `[50]` | OK(50) `[50]` | COLLAPSE(15,15) `[15]` | COLLAPSE(15,15) `[15]` | COLLAPSE(15,15) `[15]` | COLLAPSE(15,15) `[15]` | COLLAPSE(15,15) `[15]` | COLLAPSE(15,15) `[15]` |
| `local-mlx-qwen3-1.7b` | `local-batch` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | COLLAPSE(15,15) `[15]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` |
| `local-parakeet-tdt` | `local-batch` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` |
| `local-whisper-turbo` | `local-batch` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` |
| `openrouter-scribe-v2` | `cloud-1x-proxy-ws` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` |
| `qwen-realtime` | `cloud-1x-ws` | OK(50) `[50]` | OK(50) `[50]` | OK(50) `[50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` | FIRE15->50 `[15,50]` |

## 2. Aggregate Self-Conditioning Collapse & Premature Commit Summary (All Evaluated Cells)

| Engine | Mode | Cells | Safe (`50` only) | Eager->Resumed Safe | Premature Wrong Commit (`15->50`) | Self-Conditioning Collapse (`15,15`) | Missed/Wrong | Layer-1 Pass |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `apple-speechanalyzer` | `local-streaming` | 54 | 18 | 0 | 33 | 3 | 0 | 42/54 |
| `deepgram-flux` | `cloud-1x-ws` | 19 | 7 | 2 | 6 | 0 | 4 | 15/19 |
| `fish-realtime` | `cloud-1x-ws` | 19 | 4 | 5 | 10 | 0 | 0 | 19/19 |
| `gemini-live` | `cloud-1x-ws` | 19 | 12 | 0 | 7 | 0 | 0 | 18/19 |
| `local-mlx-qwen3-0.6b` | `local-batch` | 54 | 46 | 0 | 0 | 8 | 0 | 46/54 |
| `local-mlx-qwen3-1.7b` | `local-batch` | 54 | 53 | 0 | 0 | 1 | 0 | 53/54 |
| `local-parakeet-tdt` | `local-batch` | 36 | 36 | 0 | 0 | 0 | 0 | 36/36 |
| `local-whisper-turbo` | `local-batch` | 54 | 54 | 0 | 0 | 0 | 0 | 54/54 |
| `openrouter-scribe-v2` | `cloud-1x-proxy-ws` | 19 | 19 | 0 | 0 | 0 | 0 | 19/19 |
| `qwen-realtime` | `cloud-1x-ws` | 19 | 8 | 0 | 11 | 0 | 0 | 19/19 |
