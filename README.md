# UtterBench

**The physics-grade open benchmark for real-time speech, streaming translation, and voice agents.**

Static WER leaderboards measure batch transcription on clean files. Real meetings and voice agents break on **tail latency**, **accented code-switching**, **unseen domain acronyms**, **flickering captions**, and **on-device thermal throttling**.

UtterBench is an **Apache-2.0**, zero-GPL evaluation harness and reproducible public leaderboard designed so any model lab, inference engine, or voice-agent team can plug in a new adapter in **5 minutes** and submit a verifiable scorecard PR.

---

## Five Physical Evaluation Tracks

| Track | What It Measures | Key Metrics |
|---|---|---|
| **Track 1 · Streaming Latency & EoT** | Wall-clock streaming responsiveness and turn-taking stability | `P50 / P95 / P99` TTFT, TTFS, TTFA, bimodal End-of-Turn latency vs. false cut-off rate |
| **Track 2 · Harsh Meetings & Code-Switching** | Real-world accented English (IN / JP / EU / CN) and spontaneous ZH-EN code-switching | Unicode NFC + locale-aware WER/CER, `chrF++` (never bare word-BLEU on morphologically rich languages), Layer-1 hard-defect veto (entities, numbers, negation polarity, zero omission, zero hallucination) |
| **Track 3 · Dynamic 30-Term Hotword Bias (`Deck-30`)** | Controlled A/B comparison: bare streaming vs. injecting 30 slide terms (+ phonetic fuzzy rerank) | `Term Recall`, `Term Precision`, `ΔTerm Accuracy (%)`, and `ΔLatency (ms)` |
| **Track 4 · Subtitle & Translation Flicker** | Partial-to-final rewrite churn that ruins live reading UX | `Flicker Rate`, `Normalized Edit Churn`, `Revision Count / Utterance`, `Committed Lag` |
| **Track 5 · On-Device Steady-State Physics** | Real sustained hardware behavior on Apple Silicon (and extensible hardware probes) | Peak `phys_footprint` (MB), RTF / RTFx, thermal cooldown gate compliance, sustained power |

### Reproducibility & Non-Speech Gates
- **`Pass^5` interleaved rotation**: Official leaderboard entries run ≥5 interleaved repetitions and publish median + `[min–max]` + P50/P95/P99.
- **Non-speech `GSREval`**: Silence, keyboard clicks, room tone, and music slices must achieve `HTR = 0.0%` (zero hallucinated text).
- **Decoupled license labeling**: Every model—open or proprietary—can enter the leaderboard with explicit `license_tag` and `provenance` (`self-measured`, `vendor-submitted`, `reproduced-by-ci`). Non-commercial models are clearly flagged `benchmark-reference-only`.

---

## Quickstart (Zero-Dependency Core)

UtterBench's core CLI, metrics engine, schema validator, and `Deck-30` phonetic hotword evaluator run on **Python 3.11+ standard library only** (zero transitive GPL/AGPL exposure).

```bash
# 1. Inspect available adapters
PYTHONPATH=src python3 -m utterbench list-adapters

# 2. Validate an adapter against the streaming protocol contract
PYTHONPATH=src python3 -m utterbench validate --adapter mock-streaming

# 3. Run the Day-1 Deck-30 A/B dry-run (bare vs. 30-term phonetic hotword biasing)
PYTHONPATH=src python3 -m utterbench deck30-ab \
  --cases datasets/deck30_mini/deck30_cases.json \
  --out results/runs/dryrun-deck30-ab

# 4. Run full unit tests + zero-GPL license gate
python3 -m unittest discover -s tests -v
```

To enable live cloud streaming adapters (Google Gemini Live, QwenCloud DashScope Realtime, Fish Audio Realtime, OpenRouter Realtime):

```bash
uv sync --extra cloud
cp .env.example .env
# Populate only the provider keys you already maintain.
```

---

## Initial Benchmark Roster (Zero-New-Account Friendly)

- **On-Device (Apple Silicon)**: `Apple SpeechAnalyzer / SpeechTranscriber`, `Qwen3-ASR 0.6B (MLX)`, `Qwen3-ASR 1.7B (MLX)`, `NVIDIA Parakeet TDT v3 (0.6B)`, `Whisper Large v3 Turbo`
- **Cloud Real-Time Streaming**: `Gemini Live / Transcribe Live`, `Qwen3-ASR-Flash-Realtime`, `Paraformer-Realtime-v2 / Gummy-Realtime`, `Fish Audio transcribe-stream-2`, `ElevenLabs Scribe Realtime` (via OpenRouter, transparently tagged `transport: "openrouter-proxy"`)
- **Composable Hotword Pipeline**: Base local/cloud ASR + `Deck-30` lightweight phonetic reranker
- **Ready for Vendor PR**: `Deepgram Nova-3 / Flux`, `Soniox stt-rt-v6`, `AssemblyAI Streaming` (adapter stubs included—PRs welcome!)

---

## Corpus Licensing Hygiene

No restricted or non-commercial audio binaries are committed to this repository. External corpora are pinned strictly via URL + SHA-256 manifests:
- **CC0 / Original**: `Deck-30` technical slide-term benchmark & `GSREval` non-speech probes
- **CC-BY-4.0**: `AMI Meeting Corpus`, `NOTSOFAR-1`, `FLEURS`
- **CC0**: `Mozilla Common Voice` accented slices, `VoxPopuli`
- **CC-BY-SA-4.0 (external manifest reference only)**: `CAiRE/ASCEND` (spontaneous ZH-EN code-switching), `Earnings-22` (accented financial calls)

---

## Stage-2 Audio Capture Interface

`schemas/audio_frame.schema.json` defines a clean, forward-compatible PCM + monotonic-clock frame contract (`frame_seq`, `capture_monotonic_ns`, `clock_drift_ppm`, `aec_applied`, `transport_type`) so future standalone cross-platform audio capture layers (e.g., loopback capture without virtual cables, Bluetooth drift compensation, real-time AEC3) can stream directly into UtterBench without changing any adapter or metric.

---

## License & Transparency

Licensed under the **Apache License 2.0** (see [LICENSE](./LICENSE) and [NOTICE](./NOTICE)).

*Initiated by the team behind [SideEar](https://sideear.com) for reproducible model evaluation; all engines run identically pinned open manifests.*
