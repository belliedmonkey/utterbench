# UtterBench v0.1 — Launch Copy Drafts

> **HUMAN REVIEW ONLY — DO NOT AUTO-PUBLISH.**
> Replace every `[TBD: M2 Pro live Pass^5]` placeholder below with verified live audio measurements from `results/summary/leaderboard.json` before publishing to any external channel.
> Keep all outward numbers strictly provenance-labeled (`self-measured` / `dry-run-simulation` / `vendor-submitted`) and preserve the neutral SideEar transparency disclosure verbatim.

---

## Pre-Publish Checklist
- [ ] Run live Apple Silicon `Pass^5` benchmarks on M2 Pro (`Apple SpeechAnalyzer`, `Qwen3-ASR 0.6B/1.7B MLX`, `NVIDIA Parakeet TDT v3`, `Whisper Large v3 Turbo`).
- [ ] Run live Cloud Streaming `Pass^5` benchmarks (`Gemini Live`, `Qwen3-ASR-Flash-Realtime`, `Fish Audio transcribe-stream-2`, and OpenRouter-proxied engines explicitly labeled `transport: "openrouter-proxy"`).
- [ ] Verify every live scorecard passes `GSREval` non-speech `HTR = 0.0%` and has a pinned `manifest_sha256`.
- [ ] Replace all `[TBD: M2 Pro live Pass^5]` slots in the Show HN, X, and Reddit drafts below.
- [ ] Confirm GitHub Pages leaderboard URL is live and returning HTTP 200.

---

## 1. Show HN Draft

### Title (77 chars)
`Show HN: UtterBench – Open benchmark for streaming ASR, hotwords, and flicker`

### Body
Hi HN,

We open-sourced **UtterBench** (Apache-2.0, zero-GPL, Python 3.11+ stdlib core): a reproducible evaluation harness and static leaderboard for real-time speech recognition, streaming translation, and voice-agent pipelines.

Repo & interactive leaderboard: https://github.com/belliedmonkey/utterbench

### Why another speech benchmark?
Most public ASR leaderboards report batch WER on clean, mono-accented audio. When building real-time meeting transcription or voice agents, batch WER misses the failure modes users actually hit:

1. **Tail latency & bimodal End-of-Turn (Track 1)**: Median TTFT hides P95/P99 spikes and aggressive EoT detectors that cut speakers off mid-thought. We track P50/P95/P99 TTFT, TTFS, TTFA, and EoT latency paired with False Cut-Off Rate.
2. **Accented meetings & code-switching (Track 2)**: Clean English benchmarks hide Indian/Japanese/European/Chinese-accented meetings and spontaneous Mandarin-English code-switching. We normalize with **Unicode NFC + locale-aware case folding**, score code-switching with **MER** and **`chrF++`** (never bare word-BLEU on morphologically rich languages), and apply a binary **Layer-1 hard-defect veto** (missing numbers/entities, negation polarity flips, clause omission, hallucination bloat, or echo leaks fail outright instead of averaging into a rubric score).
3. **Dynamic 30-term slide hotword biasing — `Deck-30` (Track 3)**: Real engineering and biotech meetings are dense with acronyms and proper nouns (`eBPF`, `xDS`, `Semaglutide`, `FHIR`, `Qwen3-ASR`, `CoreAudio`) that aren't in general vocabularies. Track 3 runs a controlled A/B test: bare streaming vs. injecting 30 domain terms + lightweight phonetic fuzzy reranking, measuring `ΔTerm Recall`, false positives, and `ΔLatency (ms)` (hypothesis gate: `≥ +30%` recall gain at `≤ +80 ms` added P95 latency).
4. **Live caption flicker (Track 4)**: Streaming models that rewrite already-rendered prefixes every 300ms make live captions unreadable. We measure `Flicker Rate %` (prefix-rewriting partial transitions) and `Normalized Edit Churn` (erased chars / final length).
5. **On-device steady-state physics (Track 5)** + **`GSREval` non-speech gate**: Peak `phys_footprint` / RSS, RTFx, thermal cooldown gates across `Pass^5` interleaved runs, and silence/noise probes requiring `HTR = 0.0%` (zero hallucinated text on silence).

### Current measurements (honest status)
- **Already verified in-repo (`dry-run-simulation`, deterministic offline harness)**: The zero-dependency `Deck-30` phonetic reranker lifts term recall from `14.81% → 100.0%` (`+85.19%`), `0` false positives, and `+21.65 ms` P95 added rerank latency across the 3-case bilingual mini fixture (`datasets/deck30_mini/deck30_cases.json`).
- **Live audio `Pass^5` on Apple Silicon & Cloud APIs**:
  - `Apple SpeechAnalyzer / SpeechTranscriber` (local): `[TBD: M2 Pro live Pass^5 — TTFS P95 ms, MER %, Deck-30 Recall %, Peak phys_footprint MB, GSREval HTR %]`
  - `Qwen3-ASR 0.6B / 1.7B (MLX)` (local): `[TBD: M2 Pro live Pass^5]`
  - `NVIDIA Parakeet TDT v3 (0.6B)` (local): `[TBD: M2 Pro live Pass^5]`
  - `Whisper Large v3 Turbo` (local): `[TBD: M2 Pro live Pass^5]`
  - `Gemini Live` / `Qwen3-ASR-Flash-Realtime` / `Fish Audio transcribe-stream-2` (cloud `direct-ws`): `[TBD: M2 Pro live Pass^5]`
  - Proxied APIs (e.g. via OpenRouter) are transparently flagged `transport: "openrouter-proxy"`, and any non-commercial model can still be benchmarked and ranked with an explicit `benchmark-reference-only` tag.

### Reproducibility & 5-minute adapter PRs
The core harness has zero third-party dependencies (`dependencies = []` in `pyproject.toml`) and CI enforces a hard zero-GPL / zero-CC-BY-NC gate. No restricted audio binaries are committed; external corpora (`AMI`, `NOTSOFAR-1`, `FLEURS`, `Common Voice`, `VoxPopuli`, plus external reference manifests for `ASCEND` and `Earnings-22`) are pinned by URL + SHA-256.

You can run the harness and tests locally right now:

```bash
git clone https://github.com/belliedmonkey/utterbench && cd utterbench
PYTHONPATH=src python3 -m utterbench deck30-ab --cases datasets/deck30_mini/deck30_cases.json --out results/runs/local-deck30-ab
python3 -m unittest discover -s tests -v
```

Pre-wired adapter stubs exist for **Deepgram Nova-3 / Flux**, **Soniox stt-rt-v6**, and **AssemblyAI Streaming** (`src/utterbench/adapters/vendor_stubs.py`) — vendor engineers and local runtime authors (`mlx-audio`, `whisper.cpp`, `sherpa-onnx`) can wire up a `StreamingAdapter` and submit a verifiable scorecard PR in ~5 minutes per `CONTRIBUTING.md`.

Transparency note: *Initiated by the team behind SideEar (https://sideear.com) for reproducible model evaluation; all engines run identically pinned open manifests.*

Happy to hear critique on the flicker metric definition, EoT false cut-off scoring, or corpus slices we should add next.

---

## 2. X (Twitter) Thread Draft

> Voice & Jargon Gate: Plain, relatable user/builder language in the hook — zero dry acronym soup (`SF-WER`, `TTFA`, `phys_footprint`, `chrF++`) in Tweet 1.

### Tweet 1 (Hook)
Every speech AI model claims "98% accuracy" on clean studio audio.

Then you use it in a real meeting and it:
- butchers your company's acronyms
- lags awkwardly when someone stops talking
- flickers every half-second while you're trying to read
- invents fake sentences during silence

So we open-sourced **UtterBench** (Apache-2.0) to test how live speech models actually hold up. 🧵👇

### Tweet 2 (The 5 Real-World Tests)
Instead of one clean-audio accuracy number, UtterBench puts local and cloud speech engines through 5 real-world stress tests:

1. **Real-time speed & turn-taking** — tail delays and cutting people off mid-sentence
2. **Real accents & mid-sentence language switching** — Indian/JP/EU/CN English + Mandarin-English meetings
3. **Slide vocabulary (`Deck-30`)** — hand the model 30 words from your deck and see if it stops mangling your product names without slowing down
4. **Caption stability** — how often captions erase and rewrite words you already read
5. **Laptop endurance** — sustained memory, speed, and zero hallucinations during silence

### Tweet 3 (First Real Numbers + Video)
Here's what stood out when we tested local Apple Silicon models vs. live cloud APIs on the exact same pinned audio:

- Local on-device winner (speed + memory): `[TBD: M2 Pro live Pass^5]`
- Cloud real-time winner (accents + code-switching): `[TBD: M2 Pro live Pass^5]`
- Adding 30 slide terms + a tiny local phonetic reranker (verified in offline dry-run: `14.8% → 100%` term recall in `+21.7 ms`, zero false positives; live audio run: `[TBD: M2 Pro live Pass^5]`)

[Attach 30-second split-screen demo video — beat sheet below]

### Tweet 4 (Open Vendor & Community Callout)
No black boxes, no cherry-picked clips, and no hidden proxies:
- Every run publishes its exact manifest SHA-256, hardware profile, and 5-round repeatability.
- Proxied APIs get an explicit warning badge; non-commercial models can still rank with clear license tags.
- Pre-wired stubs are ready for @DeepgramAI, @SonioxAI, and @AssemblyAI — plug in an adapter and open a PR in 5 minutes.

### Tweet 5 (CTA + Transparency)
Try the zero-dependency harness in one command, inspect the interactive Pareto chart, or challenge the leaderboard with your own model:

Repo & leaderboard: https://github.com/belliedmonkey/utterbench

(Transparency: Initiated by the team behind SideEar — https://sideear.com — for reproducible model evaluation; every engine runs identically pinned open manifests.)

---

### 30-Second Split-Screen Video Beat Sheet (for Tweet 3 / X Media)

- **Format**: 16:9 (1920×1080, 60fps), crisp dark-mode terminal + live caption split screen, readable bold subtitles baked in for silent autoplay.
- **Audio**: Short real bilingual / technical meeting clip (CC0 `Deck-30` script spoken naturally with acronyms like `CoreAudio`, `Parakeet TDT`, `Envoy xDS`, `ClickHouse`, `eBPF`, followed by 2 seconds of room silence).

| Timestamp | Visual (Left vs. Right Split) | On-Screen Text Callout | Purpose / Viewer Takeaway |
|---|---|---|---|
| `0:00–0:04` | **Left**: "Bare Streaming ASR" label. **Right**: "Same Engine + Deck-30 Context" label. Audio waveform starts moving. | `Same live meeting audio. Two very different captions.` | Instant visual hook — zero jargon, clear A/B setup. |
| `0:04–0:13` | Speaker mentions dense acronyms (`CoreAudio`, `Parakeet TDT`, `Envoy xDS`, `ClickHouse`, `eBPF`). **Left** visibly flickers/rewrites and outputs mangled words (highlighted red). **Right** locks onto exact terms cleanly (highlighted green) with a live `+XX ms` latency counter. | Left: `Missed acronyms + constant rewrite flicker` · Right: `30 slide terms injected · +[TBD] ms` | Makes the unseen-vocabulary & flicker pain viscerally obvious in 9 seconds. |
| `0:13–0:19` | 2-second quiet pause (keyboard click / room tone). **Left** (or a known hallucinating baseline) emits phantom text (`"Thank you for watching..."` highlighted red). **Right** stays dead quiet (`GSREval HTR: 0.0%`). | `Silence test: 0% phantom captions` | Shows the silence-hallucination bug everyone has suffered in real meetings. |
| `0:19–0:26` | Quick transition to the interactive UtterBench dark-mode **Pareto Scatter Plot** (`Latency P95` vs. `Accuracy`), hovering a local Apple Silicon point vs. a cloud streaming point, then expanding a scorecard drawer. | `Local Apple Silicon vs. Cloud · 5 tracks · Pinned open manifests` | Proves this is a real, reproducible open benchmark, not a cherry-picked clip. |
| `0:26–0:30` | End card with crisp repo URL + `Apache-2.0 · Zero-GPL` badge + `Add your adapter in 5 min`. | `github.com/belliedmonkey/utterbench` | Clean CTA for builders and speech teams. |

---

## 3. Reddit `r/LocalLLaMA` Post Draft

### Title
`We open-sourced UtterBench (Apache-2.0) to benchmark Apple Silicon local ASR (SpeechAnalyzer, Qwen3-ASR MLX, Parakeet TDT v3, Whisper Turbo) vs. Cloud streaming on P95 latency, code-switching, 30-term hotwords, flicker, and steady-state memory`

### Body
Hey r/LocalLLaMA,

If you've tried running real-time meeting transcription or a local voice-agent loop on Apple Silicon, you've probably noticed that standard Hugging Face WER tables don't tell you what you actually need to know:

- Does the model stay fast on **P95/P99 streaming tail latency** once your laptop warms up after 5 consecutive runs, or does thermal throttling wreck RTF?
- How much real **`phys_footprint` / RSS** does it hold in unified memory alongside a local LLM?
- Does it keep up when someone switches between English and Mandarin mid-sentence, or speaks with an Indian/Japanese/European accent?
- Can you inject **30 domain terms from today's meeting slides** (`Semaglutide`, `eBPF`, `Parakeet TDT`, `Ray Serve`) locally without adding cloud latency?
- Does it emit phantom `"Thanks for watching"` hallucinations during silence?

We built and open-sourced **UtterBench** (Apache-2.0, zero-GPL, zero-dependency Python 3.11+ core) so local runtimes and cloud streaming APIs can be measured head-to-head on identically pinned open manifests:

**Repo & interactive Pareto leaderboard:** https://github.com/belliedmonkey/utterbench

### Apple Silicon On-Device vs. Cloud Streaming — Live `Pass^5` Snapshot
*(All local runs use `Pass^5` interleaved rotation with mandatory thermal cooldown gates and `GSREval` non-speech `HTR = 0.0%` checks.)*

| Engine / Adapter | Mode | License | Latency P95 (ms) | Track 2 MER / chrF++ | Deck-30 Recall (Bare → Biased) | Flicker Rate | Peak Mem (MB) / RTFx | GSREval HTR |
|---|---|---|---|---|---|---|---|---|
| `Apple SpeechAnalyzer` | local | Proprietary OS | `[TBD: M2 Pro live Pass^5]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` |
| `Qwen3-ASR 0.6B (MLX)` | local | Apache-2.0 | `[TBD: M2 Pro live Pass^5]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` |
| `Qwen3-ASR 1.7B (MLX)` | local | Apache-2.0 | `[TBD: M2 Pro live Pass^5]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` |
| `NVIDIA Parakeet TDT v3 (0.6B)` | local | CC-BY-4.0 | `[TBD: M2 Pro live Pass^5]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` |
| `Whisper Large v3 Turbo` | local | MIT | `[TBD: M2 Pro live Pass^5]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` | `[TBD]` |
| `Gemini Live` | cloud (`direct-ws`) | Proprietary | `[TBD: M2 Pro live Pass^5]` | `[TBD]` | `[TBD]` | `[TBD]` | N/A | `[TBD]` |
| `Qwen3-ASR-Flash-Realtime` | cloud (`direct-ws`) | Proprietary | `[TBD: M2 Pro live Pass^5]` | `[TBD]` | `[TBD]` | `[TBD]` | N/A | `[TBD]` |
| `Fish Audio transcribe-stream-2` | cloud (`direct-ws`) | Proprietary | `[TBD: M2 Pro live Pass^5]` | `[TBD]` | `[TBD]` | `[TBD]` | N/A | `[TBD]` |

### Key local-vs-cloud trade-offs we're tracking
1. **Local phonetic hotword reranking closes the acronym gap cheaply**: In the offline deterministic dry-run (`datasets/deck30_mini/deck30_cases.json`), our stdlib Apache-2.0 phonetic reranker recovers bare-ASR domain-term recall from `14.81% → 100.0%` (`+85.19%`) with `0` false positives and `+21.65 ms` P95 added latency. Live audio pairing with local MLX/CoreML models is tracked in the `[TBD: M2 Pro live Pass^5]` table above.
2. **Honest license & transport hygiene**: Non-commercial models (`benchmark-reference-only`) and OpenRouter-proxied cloud endpoints (`openrouter-proxy`) are explicitly badged instead of quietly mixed into direct benchmarks. No `CC BY-NC` datasets or GPL/AGPL dependencies are allowed in the harness (enforced by `tests/test_license_gate.py`).
3. **Zero-bloat reproducibility**: The core CLI, scoring metrics (Unicode NFC + locale-aware case folding, MER, `chrF++`, Layer-1 hard-defect veto, flicker churn, `Deck-30` A/B), and static leaderboard require zero npm build steps and zero third-party Python packages:

```bash
git clone https://github.com/belliedmonkey/utterbench && cd utterbench
PYTHONPATH=src python3 -m utterbench list-adapters
PYTHONPATH=src python3 -m utterbench deck30-ab --cases datasets/deck30_mini/deck30_cases.json --out results/runs/local-deck30-ab
python3 -m unittest discover -s tests -v
```

### Want to plug in your local engine or cloud provider?
If you maintain or tune `mlx-audio`, `whisper.cpp`, `sherpa-onnx`, `FluidAudio`, `faster-whisper`, or a cloud WebSocket API (stubs for Deepgram, Soniox, and AssemblyAI are already in `vendor_stubs.py`), implementing `StreamingAdapter` takes ~5 minutes (`CONTRIBUTING.md`). PRs with `Pass^5` scorecards on M1/M2/M3/M4 or CUDA GPUs are very welcome.

*Disclosure: Initiated by the team behind SideEar (https://sideear.com) for reproducible model evaluation; all engines run identically pinned open manifests.*
