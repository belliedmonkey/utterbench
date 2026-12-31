# UtterBench

**The physics-grade open benchmark for real-time speech, streaming translation, dynamic 30-term hotword biasing, caption flicker, and on-device steady-state hardware.**

[![Live Leaderboard](https://img.shields.io/badge/Leaderboard-Live%20GitHub%20Pages-38bdf8)](https://belliedmonkey.github.io/utterbench/)
[![License](https://img.shields.io/badge/License-Apache--2.0-34d399)](./LICENSE)

<p align="center">
  <img src="./docs/media/utterbench-v0.1-preview.gif" alt="UtterBench 30-second split-screen M2 Pro benchmark preview" width="860" />
</p>
<p align="center">
  <em>30-second live Apple M2 Pro demo: bare vs. 5.5 ms phonetic hotword biasing &amp; 3s raw silence hallucination probe (<a href="./docs/media/utterbench-v0.1-demo-30s.mp4">1080p MP4 with audio</a> · reproduced by <code>scripts/render_demo_video.py</code>)</em>
</p>

Static WER leaderboards measure batch transcription on clean files. Real meetings and voice agents break on **tail latency**, **accented code-switching**, **unseen domain acronyms**, **flickering captions**, **non-speech hallucinations**, and **on-device memory/thermal limits**.

UtterBench is an **Apache-2.0**, zero-GPL evaluation harness and reproducible public leaderboard designed so any model lab, inference engine, or voice-agent team can plug in a new adapter in **5 minutes** and submit a verifiable scorecard PR.

---

## Live Benchmark Findings: 5 Local Apple M2 Pro Engines vs. 4 Cloud Streaming APIs

> **Interactive Pareto Leaderboard (22 verified scorecards)**: https://belliedmonkey.github.io/utterbench/
>
> All **9 real engines** (5 local on Apple M2 Pro 16 GB / macOS 27.0 + 4 live cloud WebSocket streams) were evaluated on the exact same pinned audio suites:
> - **Track 2 (Real Human Speech)**: 25 clips from `google/fleurs` (`CC-BY-4.0`: `en_us`, `cmn_hans_cn`, `ja_jp`)
> - **Track 3 (`Deck-30` Multi-Accent Hotwords)**: 10 technical/bilingual clips (`en_IN`, `en_GB`, `en_IE`, `en_AU`, `en_ZA`, `en_US`, `zh_CN`; 100 target domain terms + 200 distractor hotwords to catch false positives)
> - **Track 4 (Streaming Caption Flicker & EoT)**: Partial-to-final prefix rewrite rate, normalized edit churn, and eager End-of-Turn false cut-off rate across live WebSocket streams
> - **GSREval Non-Speech Gate**: 3 deterministic `CC0` probes (`silence_3s.wav`, `pink_noise_3s.wav`, `room_tone_clicks_3s.wav`)

| Engine (On-Device M2 Pro & Live Cloud WS) | Mode / Transport / License | FLEURS Human MER (EN / ZH / JA) | Deck-30 Bare | Deck-30 Native API (`ΔRecall`, `FP`) | Deck-30 + Phonetic (`ΔRecall`, `P95 ΔLat`, `FP`) | Speed / Streaming `TTFT P50` & Flicker | Non-Speech `GSREval HTR` |
|---|---|---:|---:|---|---|---|---|
| **Fish Audio `transcribe-stream-2`** | Cloud · `direct-ws` (MsgPack) · Proprietary | **4.63%** (`6.44 / 3.28 / 3.74`) | 57.0% | *No native API* | **80.0%** (`+23.0%`, `+13.59 ms`, `FP=0`) | `TTFT 857 ms` · Flicker `68.3%` (`churn 0.55`) · `EagerEoT FCR 50%` | **0.0% PASS** |
| **Gemini 3.5 Transcribe Live** | Cloud · `direct-ws` · Proprietary | 5.00% (`4.95 / 5.29 / 4.51`) | 56.0% | 56.0% (`+0.0%`, `FP=0`) | **75.0%** (`+19.0%`, `+13.16 ms`, `FP=0`) | `TTFT 1,037 ms` · Flicker `38.1%` (`churn 1.42`) | **0.0% PASS** |
| **Qwen3-ASR 1.7B-8bit (MLX)** | Local · `in-process` · Apache-2.0 | 5.05% (`7.13 / 3.50 / 4.00`) | 51.0% | — | **77.0%** (`+26.0%`, `+8.70 ms`, `FP=0`) | `17.58×` · `2,540.8 MB` | **100.0% FAIL** (`"Okay."`) |
| **ElevenLabs Scribe v2 Realtime** | Cloud · `openrouter-proxy` · Proprietary | 5.12% (`6.44 / 4.57 / 3.58`) | **58.0%** | *Rejected* (`update_keyterms` unsupported) | **83.0%** (`+25.0%`, `+14.03 ms`, `FP=0`) | `TTFT 647 ms` · Flicker `53.9%` (`churn 0.36`) | **0.0% PASS** |
| **Qwen3-ASR-Flash-Realtime** | Cloud · `direct-ws` · Proprietary | 5.58% (`8.12 / 3.50 / 4.65`) | 48.0% | **87.0%** (`+39.0%`, **⚠ `FP=21` echo!**) | **70.0%** (`+22.0%`, `+18.63 ms`, `FP=0`) | **`TTFT 498 ms`** · Flicker **`15.4%`** (`churn 0.17`) | **0.0% PASS** (`server_vad`) |
| **Whisper Large v3 Turbo Q5** | Local · `local-cli` · MIT | 6.51% (`7.75 / 7.02 / 2.98`) | 37.0% | 74.0% (`+37.0%`, `+47.7 ms`, `FP=0`) | **78.0%** (`+41.0%`, `+7.19 ms`, `FP=0`) | `7.80×` · `829.2 MB` | **100.0% FAIL** (`"you"`, `"..."`, `"."`) |
| **Parakeet TDT 0.6B v3 Q8** *(EN)* | Local · `local-cli` · CC-BY-4.0 | 7.60% (`en: 7.60`) | 35.7% | — | **71.4%** (`+35.7%`, `+7.45 ms`, `FP=0`) | `13.01×` · `741.5 MB` | **0.0% PASS** |
| **Qwen3-ASR 0.6B-4bit (MLX)** | Local · `in-process` · Apache-2.0 | 7.61% (`7.10 / 5.08 / 13.72`) | 32.0% | — | **71.0%** (`+39.0%`, `+9.04 ms`, `FP=0`) | **`41.57×`** · `878.8 MB` | **100.0% FAIL** (`"The."`) |
| **Apple SpeechAnalyzer** *(ANE)* | Local · `local-cli` · OS Native | 9.16% (`13.23 / 7.08 / 5.16`) | 14.0% | 14.0% (`+0.0%`, `FP=0`) | **62.0%** (`+48.0%`, `+6.75 ms`, `FP=1`) | `32.85×` · **`7.3 MB`** | **0.0% PASS** |

### Five Surprising Empirical Takeaways
1. **The Native Hotword Illusion (No-Ops vs. Catastrophic Prompt Regurgitation)**:
   - Both Apple's `AnalysisContext.contextualStrings` and Google's `gemini-3.5-transcribe-live` `systemInstruction` moved Deck-30 recall by **`+0.00%`** (`14% → 14%` and `56% → 56%`), ElevenLabs via OpenRouter rejected `update_keyterms`, and Fish Audio exposes no hotword list parameter.
   - Alibaba's `qwen3-asr-flash-realtime` `corpus.text` delivered a huge **`+39.0%`** recall jump (`48% → 87%`), **but suffered catastrophic prompt-echo hallucination (`FP = 21`, precision `80.6%`)**: on `fintech_trading_05`, it regurgitated **all 20 unspoken distractor terms from `corpus.text` verbatim** at the end of the transcript (`..., TWAP, Clearstream, SOFR, Basel III, EMIR, DORA, PSD2, OpenBanking, FedNow, CHIPS, Bloomberg BPIPE, Refinitiv, Murex, Calypso, Kdb+, Solace, DarkPool, OrderBook, RiskEngine, CME Globex.`).
   - By contrast, UtterBench's deterministic pure-CPU `PhoneticHotwordCorrector` lifted **all 9 local & cloud engines by `+19.0%` to `+48.0%` in `6.8–18.6 ms` P95 with `0` false positives on 8 of 9 engines**—taking ElevenLabs Scribe v2 Realtime to **`83.0%`**, Fish Audio `transcribe-stream-2` to **`80.0%`**, and beating Whisper's own `--prompt` (`78%` in `7.2 ms` vs. `74%` in `47.7 ms`).
2. **Real Cloud Streaming Flicker & Eager EoT Diverge Dramatically**: Across live WebSockets, `Qwen3-ASR-Flash-Realtime` had the fastest `TTFT P50` (`498 ms`) and lowest partial rewrite flicker (**`15.4%`**, `churn 0.17`); `Gemini 3.5 Transcribe Live` had **`38.1%`** flicker with heavy whole-clause rewrites (`churn 1.42`, `TTFT 1,037 ms`); `ElevenLabs Scribe v2 Realtime` (via OpenRouter proxy) had **`53.9%`** rewrite frequency (`churn 0.36`, `TTFT 647 ms`); and `Fish Audio transcribe-stream-2` had **`68.3%`** draft rewrite frequency (`churn 0.55`, driven by trailing-ellipsis interim drafts) plus a **`50.0%` False Cut-Off Rate on `eager_end_of_turn`** (`27` `turn_resumed` events out of `54` eager EoTs)—proving why voice agents must separate eager prefetch from committed barge-in.
3. **Every Cloud Provider Leads a Different Language & Trade-off**: `Fish Audio transcribe-stream-2` took **#1 overall human MER (`4.63%`) and #1 Mandarin (`3.28%`)**; `Gemini 3.5 Transcribe Live` led **English (`4.95%`)**; `ElevenLabs Scribe v2 Realtime` led **Japanese (`3.58%`)** and zero-FP jargon (`83.0%`); `Qwen3-ASR-Flash-Realtime` led **cloud TTFT (`498 ms`) and lowest caption flicker (`15.4%`)**.
4. **On-Device Accuracy Rivaled All 4 Clouds**: Local `Qwen3-ASR 1.7B-8bit (MLX)` hit **`5.05%` MER** across real human EN/ZH/JA speech—ahead of `ElevenLabs Scribe v2` (`5.12%`) and cloud `Qwen3-ASR-Flash-Realtime` (`5.58%`), and within `0.42%` of cloud #1 `Fish Audio` (`4.63%`), with zero network jitter.
5. **Every Local Autoregressive Decoder Hallucinated on 100% of Raw Non-Speech Probes**: Without an upstream VAD gate, Whisper Turbo emitted `"you"`, Qwen3-ASR 0.6B emitted `"The."`, and Qwen3-ASR 1.7B emitted `"Okay."` on digital silence. Meanwhile all **4 cloud streaming APIs** (with server VAD/gating), `Parakeet TDT v3`, and `Apple SpeechAnalyzer` stayed strictly at **`GSREval HTR = 0.0%`**.

---

## Five Physical Evaluation Tracks

| Track | What It Measures | Key Metrics |
|---|---|---|
| **Track 1 · Streaming Latency & EoT** | Wall-clock streaming responsiveness and turn-taking stability | `P50 / P95 / P99` TTFT, TTFS, TTFA, bimodal End-of-Turn latency vs. false cut-off rate |
| **Track 2 · Harsh Meetings & Code-Switching** | Real-world accented English (IN / JP / EU / CN) and spontaneous ZH-EN code-switching | Unicode NFC + locale-aware WER/MER, `chrF++` (never bare word-BLEU on morphologically rich languages), Layer-1 hard-defect veto |
| **Track 3 · Dynamic 30-Term Hotword Bias (`Deck-30`)** | Controlled A/B comparison: bare streaming vs. injecting 30 slide terms (+ phonetic fuzzy rerank) | `Term Recall`, `Term Precision`, `ΔTerm Accuracy (%)`, and `ΔLatency (ms)` |
| **Track 4 · Subtitle & Translation Flicker** | Partial-to-final rewrite churn that ruins live reading UX | `Flicker Rate`, `Normalized Edit Churn`, `Revision Count / Utterance` |
| **Track 5 · On-Device Steady-State Physics** | Real sustained hardware behavior on Apple Silicon (and extensible hardware probes) | Peak `phys_footprint` / RSS (MB), RTF / RTFx, thermal cooldown gate compliance |

---

## Quickstart (Zero-Dependency Core)

UtterBench's core CLI, metrics engine, schema/manifest verifier, and `Deck-30` phonetic hotword evaluator run on **Python 3.11+ standard library only** (zero transitive GPL/AGPL exposure).

```bash
# 1. Inspect available adapters (local, cloud, and Ready-for-Vendor-PR stubs)
PYTHONPATH=src python3 -m utterbench list-adapters

# 2. Verify all manifests, schemas, license hygiene, and bundled CC0 SHA-256 digests
PYTHONPATH=src python3 -m utterbench verify-manifests --repo-root .

# 3. Validate an adapter against the streaming protocol contract
PYTHONPATH=src python3 -m utterbench validate --adapter mock-streaming

# 4. Run the 10-case Deck-30 A/B hypothesis check (100 target terms + 200 distractors)
PYTHONPATH=src python3 -m utterbench deck30-ab \
  --cases datasets/deck30_mini/deck30_cases.json \
  --out /tmp/utterbench-deck30-ab

# 5. Run full unit tests + Zero-GPL license gate
python3 -W error -m unittest discover -s tests -v
```

For the optional [TinyASR local streaming adapter](docs/tinyasr.md), use the pinned WASM build and run the Changed-My-Mind sweep with `--engines tinyasr`.

### Reproducing Live Cloud Benchmarks
```bash
uv sync --extra cloud
cp .env.example .env
# Populate only the provider keys you already maintain (Gemini / DashScope / Fish Audio / OpenRouter)
python3 scripts/bench_cloud_providers.py --passk 3
```

---

## Corpus Licensing Hygiene

No restricted or non-commercial (`CC BY-NC`) audio binaries are committed to this repository. External corpora are referenced strictly via URL + SHA-256 manifests:
- **CC0 / Original**: `Deck-30` 10-scenario text suite & 3 deterministic `GSREval` non-speech WAV probes (`datasets/gsr_mini/`)
- **CC-BY-4.0**: `Google FLEURS`, `AMI Meeting Corpus`, `NOTSOFAR-1`
- **CC0**: `Mozilla Common Voice`, `VoxPopuli`
- **CC-BY-SA-4.0 (external manifest reference only)**: `CAiRE/ASCEND`, `Earnings-22`

---

## Stage-2 Audio Capture Interface

`schemas/audio_frame.schema.json` pins a forward-compatible PCM + monotonic-clock frame contract (`frame_seq`, `capture_monotonic_ns`, `clock_drift_ppm`, `aec_applied`, `transport_type`) so future standalone cross-platform audio capture layers (loopback capture without virtual cables, Bluetooth drift compensation, real-time AEC3) can stream directly into UtterBench with zero adapter changes.

---

## License & Transparency

Licensed under the **Apache License 2.0** (see [LICENSE](./LICENSE) and [NOTICE](./NOTICE)).

*Initiated by the team behind [SideEar](https://sideear.com) for reproducible model evaluation; all engines run identically pinned open manifests.*
