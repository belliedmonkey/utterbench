<!--
  HUMAN REVIEW ONLY — DO NOT AUTO-PUBLISH.
  Every number below is directly measured on Apple M2 Pro (16 GB, macOS 27.0)
  from verified scorecards under results/runs/2026-12-30-*.
  Cloud streaming API rows remain explicitly marked [PENDING LIVE CLOUD RUN]
  until live provider keys are executed locally via scripts/bench_cloud_providers.py.
-->

# UtterBench v0.1 — Launch Copy Drafts (Human Review Required)

- **Repository**: https://github.com/belliedmonkey/utterbench
- **Live Leaderboard**: https://belliedmonkey.github.io/utterbench/
- **License**: Apache-2.0 (Zero-GPL, zero external runtime dependencies in core harness)

---

## 1. Show HN Draft

### Title Options
1. `Show HN: UtterBench – Benchmarking 5 on-device ASR engines on hotwords, silence hallucinations, and M2 Pro memory`
2. `Show HN: UtterBench – Why static WER leaderboards miss live meeting failure (Apache-2.0)`

### Body
Hi HN,

We built **UtterBench** (Apache-2.0, zero third-party runtime deps in core) because offline batch WER leaderboards kept misleading us when selecting speech engines for live meetings and voice agents.

Two systems can sit within 1–2% WER on clean read speech and behave completely differently in a real call when speakers switch between English and Mandarin, drop 30 unfamiliar slide acronyms, pause for 3 seconds of silence, or run locally on a laptop for an hour.

UtterBench measures five physical tracks through one reproducible CLI and a zero-backend static leaderboard (https://belliedmonkey.github.io/utterbench/):

1. **Track 1**: Streaming latency distribution (`P50 / P95 / P99` TTFT/TTFS/EoT)
2. **Track 2**: Real human multilingual speech (`google/fleurs` CC-BY-4.0) + accented code-switching using Unicode NFC + locale-aware case folding, `chrF++`, and Layer-1 hard-defect veto gates
3. **Track 3 (`Deck-30`)**: Controlled A/B delta when injecting 30 domain slide terms (100 target terms + 200 distractor terms to catch false positives)
4. **Track 4**: Partial-to-final caption flicker rate and normalized edit churn
5. **Track 5 + `GSREval`**: Peak on-device memory (`phys_footprint` / RSS), `RTFx`, and non-speech hallucination rate on deterministic CC0 silence, pink noise, and room-tone clicks

### First Measured Results: 5 On-Device M2 Pro Engines vs. Google Gemini 3.5 Transcribe Live (Cloud WS)

| Engine | Mode / License | FLEURS Human MER (EN/ZH/JA) | Deck-30 Bare | Deck-30 + Phonetic Rerank | Speed / Latency | Peak Mem | Non-Speech `GSREval HTR` |
|---|---|---:|---:|---|---:|---:|---|
| Gemini 3.5 Transcribe Live | Cloud · Proprietary | **5.00%** | **56.0%** | **75.0%** (`+19.0%`, `+13.16 ms`, 0 FP) | TTFT `1,037 ms` · Flicker `38.1%` | Cloud | **0.0%** |
| Qwen3-ASR 1.7B-8bit (MLX) | Local · Apache-2.0 | 5.05% | 51.0% | **77.0%** (`+26.0%`, `+8.70 ms`, 0 FP) | 17.58× | 2,541 MB | **100%** (`"Okay."`) |
| Whisper Large v3 Turbo Q5 | Local · MIT | 6.51% | 37.0% | **78.0%** (`+41.0%`, `+7.19 ms`, 0 FP) | 7.80× | 829 MB | **100%** (`"you"`, `"..."`, `"."`) |
| Parakeet TDT 0.6B v3 Q8 (EN) | Local · CC-BY-4.0 | 7.60% (EN) | 35.7% | **71.4%** (`+35.7%`, `+7.45 ms`, 0 FP) | 13.01× | 742 MB | **0.0%** |
| Qwen3-ASR 0.6B-4bit (MLX) | Local · Apache-2.0 | 7.61% | 32.0% | **71.0%** (`+39.0%`, `+9.04 ms`, 0 FP) | **41.57×** | 879 MB | **100%** (`"The."`) |
| Apple SpeechAnalyzer (ANE) | Local · OS Native | 9.16% | 14.0% | **62.0%** (`+48.0%`, `+6.75 ms`, 1 FP) | 32.85× | **7.3 MB** | **0.0%** |

Four things surprised us right away:

- **Both Apple's `AnalysisContext.contextualStrings` and Google `gemini-3.5-transcribe-live` `systemInstruction` gave `+0.00%` lift on `Deck-30`** (`14.0% → 14.0%` and `56.0% → 56.0%` across 100 technical terms), while a pure-CPU phonetic + glued-term splitter lifted all 6 local and cloud engines by `+19.0%` to `+48.0%` in `6.8–13.2 ms` P95.
- **Cloud streaming caption flicker**: `Gemini 3.5 Transcribe Live` took #1 in real human multilingual accuracy (`5.00%` MER, barely ahead of local `Qwen3-ASR 1.7B` at `5.05%`) and hit `0.0%` silence hallucination, yet **38.1% of its live interim updates rewrote previously displayed prefixes** (`edit churn = 1.42`, `TTFT P50 = 1,037 ms`).
- **Post-ASR phonetic reranking beat Whisper's native `--prompt` at 1/6th the latency cost**: `--prompt` gave `+37.0%` (`37.0% → 74.0%`) at `+47.65 ms`, whereas the CPU phonetic pass gave `+41.0%` (`37.0% → 78.0%`, 0 false positives across 200 distractors) in `+7.19 ms`.
- **Every local autoregressive decoder hallucinated on 100% of raw non-speech probes** when run without an upstream VAD gate (`"you"` on digital silence for Whisper Turbo; `"The."` for Qwen3-ASR 0.6B; `"Okay."` for Qwen3-ASR 1.7B), while `Gemini 3.5 Transcribe Live`, `Parakeet TDT`, and `Apple SpeechAnalyzer` stayed strictly at `0.0%`.

Caveat & transparency: Track 2 uses real human speech from `google/fleurs` (CC-BY-4.0); Track 3 (`Deck-30`) currently uses multi-accent synthesized speech across 7 English accents + Mandarin code-switching so the suite is 100% contamination-free and legally clean, and we are collecting volunteer CC0 human recordings next. Additional cloud streaming adapters (QwenCloud, Fish Audio, OpenRouter) plus vendor-PR stubs for Deepgram, Soniox, and AssemblyAI are wired in the repo (`[PENDING LIVE CLOUD RUN]` for remaining providers).

Disclosure: Initiated by the team behind SideEar for reproducible model evaluation; all engines run identically pinned open manifests. Happy to answer questions on methodology or take adapter PRs!

---

## 2. X (Twitter) Thread Draft (Plain Language · Zero Jargon Hook)

**Tweet 1 (Hook + 30-second split-screen video)**
Every speech-to-text leaderboard told us these 5 local models were "nearly solved."

Then we fed them a real meeting full of unfamiliar product names and 3 seconds of silence on a MacBook Pro.

- Whisper hallucinated `"you"` on pure silence
- Qwen3-ASR hallucinated `"Okay."` and `"The."` on silence
- Apple's built-in hotword API improved jargon accuracy by exactly **0.0%**

So we open-sourced the test rig (`UtterBench`, Apache-2.0) + live leaderboard:
https://belliedmonkey.github.io/utterbench/

**Tweet 2 (The 10ms fix that actually moved the needle)**
If you run live captions or a voice agent during a technical meeting, your users don't care about textbook WER — they care when "Semaglutide", "FHIR HL7", or "Qwen3-ASR" gets mangled into gibberish.

Adding a tiny sub-10ms CPU phonetic matcher + glued-word splitter on top of bare ASR:
- Apple SpeechAnalyzer: `14% → 62%` (+48%, +6.8 ms)
- Parakeet TDT v3: `36% → 71%` (+36%, +7.5 ms, 0 false positives)
- Whisper Large v3 Turbo: `37% → 78%` (+41%, +7.2 ms — faster & more accurate than Whisper's own `--prompt`!)
- Qwen3-ASR 0.6B MLX: `32% → 71%` (+39%, +9.0 ms, **41.6× real-time!**)

**Tweet 3 (The silence hallucination trap)**
Never wire an autoregressive ASR model straight to a microphone without a hard VAD gate.

On 3 seconds of pure digital silence, pink noise, and room clicks:
- Apple SpeechAnalyzer: **0% hallucinations** (and only **7.3 MB** app memory!)
- Parakeet TDT v3: **0% hallucinations**
- Whisper Turbo / Qwen3-ASR 0.6B / 1.7B: **100% hallucinations** without VAD

**Tweet 4 (Open call for vendor PRs)**
UtterBench is Apache-2.0 with a 5-minute Python adapter interface and zero external core deps.

Adapter stubs for Deepgram, Soniox, and AssemblyAI are ready in the repo — come run your engine on the same pinned manifests and open a PR:
https://github.com/belliedmonkey/utterbench

### 30-Second Split-Screen Video Beat Sheet (Record Before Posting)
- **0–3s**: Title card: *"Same MacBook Pro. 30 slide terms. 3 seconds of silence. Watch 5 'top' ASR models live."*
- **3–15s**: Split screen playing one dense technical/biotech clip (`Semaglutide`, `Tirzepatide`, `FHIR HL7`, `PyTorch FSDP`) — Left: bare `Apple SpeechAnalyzer` outputting `semiglutide intersepetide ... FHIRHL 7 ... pie Torch` (`3/9 hits`); Right: same audio + UtterBench phonetic layer (`8/9 hits`, `+7ms` counter).
- **15–23s**: Cut to 3-second pure silence waveform — live terminal outputs side by side showing Whisper printing `"you"`, Qwen3-ASR printing `"Okay."` / `"The."`, while Parakeet & Apple Speech stay empty (`0.0% HTR`).
- **23–30s**: Full-screen Pareto plot from https://belliedmonkey.github.io/utterbench/ + `github.com/belliedmonkey/utterbench · Apache-2.0`.

---

## 3. Reddit `r/LocalLLaMA` Draft

**Title**: `I benchmarked 5 local ASR engines on Apple M2 Pro (Qwen3-ASR 0.6B/1.7B MLX, Parakeet TDT v3, Whisper v3 Turbo, Apple SpeechAnalyzer) — here are the real numbers on FLEURS, 30-term jargon, memory, and silence hallucinations`

**Body**:
Open-sourced the harness (**UtterBench**, Apache-2.0, stdlib-only core) and interactive static leaderboard (https://belliedmonkey.github.io/utterbench/) after getting burned by offline WER tables.

Highlights on an Apple M2 Pro (16 GB, macOS 27.0):
- **Best overall multilingual accuracy**: `Qwen3-ASR 1.7B-8bit (MLX)` hit **5.05% MER** across EN/ZH/JA FLEURS (3.50% ZH, 4.00% JA) and **51% bare jargon recall**, at 17.6× real-time and 2.54 GB peak RAM.
- **Fastest multilingual throughput**: `Qwen3-ASR 0.6B-4bit (MLX)` ran at **41.57× real-time** in 879 MB RAM, jumping from 32% → 71% jargon recall with a +9ms phonetic rerank pass.
- **Best English zero-hallucination open weights**: `Parakeet TDT 0.6B v3 Q8` (Metal, CC-BY-4.0) hit 7.60% EN MER, 13.0× real-time, 742 MB RAM, and **0.0% silence hallucinations**.
- **Lightest footprint**: `Apple SpeechAnalyzer` used **7.3 MB** in-process memory at 32.9× real-time with 0.0% silence hallucinations — though Apple's own `contextualStrings` hotword API gave **+0.00%** lift on 100 technical terms until paired with a 7ms CPU phonetic layer (+48%).
- **Biggest production footgun**: Without an upstream VAD gate, Whisper v3 Turbo, Qwen3-ASR 0.6B, and Qwen3-ASR 1.7B all hallucinated on 100% of raw silence/noise clips (`"you"`, `"The."`, `"Okay."`).

Repo (Apache-2.0, scripts included to reproduce on your own Mac): https://github.com/belliedmonkey/utterbench
