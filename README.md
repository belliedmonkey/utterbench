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

## Live Apple Silicon Findings (Apple M2 Pro · 16 GB · macOS 27.0)

> **Interactive Pareto Leaderboard**: https://belliedmonkey.github.io/utterbench/
>
> All 5 on-device engines below were evaluated on the exact same pinned audio suites:
> - **Track 2 (Real Human Speech)**: 25 clips from `google/fleurs` (`CC-BY-4.0`: `en_us`, `cmn_hans_cn`, `ja_jp`)
> - **Track 3 (`Deck-30` Multi-Accent Hotwords)**: 10 technical/bilingual clips (`en_IN`, `en_GB`, `en_IE`, `en_AU`, `en_ZA`, `en_US`, `zh_CN`; 100 target domain terms + 200 distractor hotwords)
> - **GSREval Non-Speech Gate**: 3 deterministic `CC0` probes (`silence_3s.wav`, `pink_noise_3s.wav`, `room_tone_clicks_3s.wav`) with **no external VAD**

| Engine (On-Device M2 Pro & Cloud WS) | Mode / License | FLEURS Human MER (EN / ZH / JA) | Deck-30 Bare Recall | Deck-30 + Phonetic Rerank (`ΔRecall`, `P95 ΔLat`, `FP`) | Speed (`RTFx`) / TTFT | Peak Memory | Non-Speech `GSREval HTR` |
|---|---|---:|---:|---|---:|---:|---|
| **Gemini 3.5 Transcribe Live** *(Cloud WS)* | Cloud · Proprietary | **5.00%** (`4.95 / 5.29 / 4.51`) | **56.0%** | **75.0%** (`+19.0%`, `+13.16 ms`, `FP=0`) | TTFT `1,037 ms` · Flicker `38.1%` | Cloud | **0.0% PASS** |
| **Qwen3-ASR 1.7B-8bit (MLX)** | Local · Apache-2.0 | 5.05% (`7.13 / 3.50 / 4.00`) | 51.0% | **77.0%** (`+26.0%`, `+8.70 ms`, `FP=0`) | 17.58× | 2,540.8 MB | **100.0% FAIL** (`"Okay."`) |
| **Whisper Large v3 Turbo Q5** | Local · MIT | 6.51% (`7.75 / 7.02 / 2.98`) | 37.0% | **78.0%** (`+41.0%`, `+7.19 ms`, `FP=0`) | 7.80× | 829.2 MB | **100.0% FAIL** (`"you"`, `"..."`, `"."`) |
| **Parakeet TDT 0.6B v3 Q8** *(EN)* | Local · CC-BY-4.0 | 7.60% (`en: 7.60`) | 35.7% | **71.4%** (`+35.7%`, `+7.45 ms`, `FP=0`) | 13.01× | 741.5 MB | **0.0% PASS** |
| **Qwen3-ASR 0.6B-4bit (MLX)** | Local · Apache-2.0 | 7.61% (`7.10 / 5.08 / 13.72`) | 32.0% | **71.0%** (`+39.0%`, `+9.04 ms`, `FP=0`) | **41.57×** | 878.8 MB | **100.0% FAIL** (`"The."`) |
| **Apple SpeechAnalyzer** *(ANE)* | Local · OS Native | 9.16% (`13.23 / 7.08 / 5.16`) | 14.0% | **62.0%** (`+48.0%`, `+6.75 ms`, `FP=1`) | 32.85× | **7.3 MB** | **0.0% PASS** |

### Four Surprising Empirical Takeaways
1. **Both Apple's `AnalysisContext.contextualStrings` and Google's `gemini-3.5-transcribe-live` `systemInstruction` moved Deck-30 recall by `+0.00%`** (`14.0% → 14.0%` and `56.0% → 56.0%` across 100 terms), whereas UtterBench's pure-CPU phonetic reranker + glued-term splitter lifted all 6 local & cloud engines by **`+19.0%` to `+48.0%`** in **`6.8–13.2 ms` P95**.
2. **Post-ASR phonetic biasing beat Whisper's native `--prompt` while adding 6.6× less latency**: Whisper `--prompt` lifted recall `+37.0%` (`37.0% → 74.0%`) at `+47.65 ms` extra latency, while UtterBench's pure-CPU phonetic layer achieved **`+41.0%` (`37.0% → 78.0%`, `0` false positives on 200 distractors) in `+7.19 ms`**.
3. **Cloud streaming caption flicker is real**: `Gemini 3.5 Transcribe Live` led human EN/ZH/JA accuracy (`5.00%` MER, beating local `Qwen3-ASR 1.7B` by `0.05%`) with `0.0%` silence hallucination, yet **38.1% of its live interim updates rewrote previously shown prefixes** (`normalized edit churn = 1.42`, `TTFT P50 = 1,037 ms`).
4. **Every local autoregressive decoder hallucinated on 100% of raw non-speech probes**: without an upstream VAD gate, Whisper Turbo emitted `"you"` on digital silence, Qwen3-ASR 0.6B emitted `"The."`, and Qwen3-ASR 1.7B emitted `"Okay."`. By contrast, `Gemini 3.5 Transcribe Live`, `Parakeet TDT v3`, and `Apple SpeechAnalyzer` stayed cleanly at **`GSREval HTR = 0.0%`**.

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
