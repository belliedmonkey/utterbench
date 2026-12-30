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
1. `Show HN: UtterBench – Benchmarking 9 local & cloud streaming ASR engines on hotwords, caption flicker, EoT cut-offs, and silence hallucinations`
2. `Show HN: UtterBench – Why static WER leaderboards miss live meeting failure (Apache-2.0)`

### Body
Hi HN,

We built **UtterBench** (Apache-2.0, zero third-party runtime deps in core) because offline batch WER leaderboards kept misleading us when selecting speech engines for live meetings and voice agents.

Two systems can sit within 1–2% WER on clean read speech and behave completely differently in a real call when speakers switch between English and Mandarin, drop 30 unfamiliar slide acronyms, pause for 3 seconds of silence, or stream interim captions to a screen.

UtterBench measures five physical tracks through one reproducible CLI and a zero-backend static leaderboard (https://belliedmonkey.github.io/utterbench/):

1. **Track 1**: Streaming latency distribution (`P50 / P95 / P99` TTFT/TTFS) & bimodal End-of-Turn false cut-off rate (`FCR %`)
2. **Track 2**: Real human multilingual speech (`google/fleurs` CC-BY-4.0) + accented code-switching using Unicode NFC + locale-aware case folding, `chrF++`, and Layer-1 hard-defect veto gates
3. **Track 3 (`Deck-30`)**: Controlled A/B delta when injecting 30 domain slide terms (100 spoken target terms + **200 unspoken distractor terms** to catch false-positive prompt regurgitation)
4. **Track 4**: Partial-to-final caption flicker rate and normalized edit churn
5. **Track 5 + `GSREval`**: Peak on-device memory (`phys_footprint` / RSS), `RTFx`, and non-speech hallucination rate on deterministic CC0 silence, pink noise, and room-tone clicks

### First Measured Results: 5 On-Device M2 Pro Engines vs. 4 Live Cloud Streaming APIs

| Engine | Mode / Transport | FLEURS MER (EN/ZH/JA) | Deck-30 Bare | Native Hotword API | + Phonetic Rerank | Speed / TTFT & Flicker | Non-Speech `GSREval` |
|---|---|---:|---:|---|---|---|---|
| Fish Audio `transcribe-stream-2` | Cloud · `direct-ws` | **4.63%** (`3.28` ZH #1) | 57.0% | *None* | **80.0%** (`+23%`, `+13.6ms`, 0 FP) | `TTFT 857ms` · Flicker `68.3%` · `EagerEoT FCR 50%` | **0.0%** |
| Gemini 3.5 Transcribe Live | Cloud · `direct-ws` | 5.00% (`4.95` EN #1) | 56.0% | 56.0% (`+0%`, 0 FP) | **75.0%** (`+19%`, `+13.2ms`, 0 FP) | `TTFT 1,037ms` · Flicker `38.1%` (`churn 1.42`) | **0.0%** |
| Qwen3-ASR 1.7B-8bit (MLX) | Local · Apache-2.0 | 5.05% | 51.0% | — | **77.0%** (`+26%`, `+8.7ms`, 0 FP) | `17.58×` · `2,541 MB` | **100%** (`"Okay."`) |
| ElevenLabs Scribe v2 Realtime | Cloud · `openrouter-proxy` | 5.12% (`3.58` JA #1) | **58.0%** | *Unsupported* | **83.0%** (`+25%`, `+14.0ms`, 0 FP) | `TTFT 647ms` · Flicker `53.9%` (`churn 0.36`) | **0.0%** |
| Qwen3-ASR-Flash-Realtime | Cloud · `direct-ws` | 5.58% | 48.0% | **87.0%** (`+39%`, **21 FP echo!**) | **70.0%** (`+22%`, `+18.6ms`, 0 FP) | **`TTFT 498ms`** · Flicker **`15.4%`** (`churn 0.17`) | **0.0%** |
| Whisper Large v3 Turbo Q5 | Local · MIT | 6.51% | 37.0% | 74.0% (`+37%`, `+47.7ms`, 0 FP) | **78.0%** (`+41%`, `+7.2ms`, 0 FP) | `7.80×` · `829 MB` | **100%** (`"you"`) |
| Parakeet TDT 0.6B v3 Q8 (EN) | Local · CC-BY-4.0 | 7.60% (EN) | 35.7% | — | **71.4%** (`+35.7%`, `+7.5ms`, 0 FP) | `13.01×` · `742 MB` | **0.0%** |
| Qwen3-ASR 0.6B-4bit (MLX) | Local · Apache-2.0 | 7.61% | 32.0% | — | **71.0%** (`+39%`, `+9.0ms`, 0 FP) | **`41.57×`** · `879 MB` | **100%** (`"The."`) |
| Apple SpeechAnalyzer (ANE) | Local · OS Native | 9.16% | 14.0% | 14.0% (`+0%`, 0 FP) | **62.0%** (`+48%`, `+6.8ms`, 1 FP) | `32.85×` · **`7.3 MB`** | **0.0%** |

Five things surprised us right away:

- **Native hotword APIs either silently no-op OR catastrophically regurgitate the prompt**: Apple `contextualStrings` and Google Gemini Live `systemInstruction` both gave **`+0.00%`** lift on 100 technical terms. Alibaba's `qwen3-asr-flash-realtime` `corpus.text` gave a huge `+39%` recall jump (`48% → 87%`), **but on a financial call (`fintech_trading_05`) it literally dumped all 20 unspoken distractor terms from the prompt verbatim at the end of the transcript (`FP = 21`, precision `80.6%`)**. A deterministic sub-19ms CPU phonetic reranker lifted all 9 engines (`+19%` to `+48%`) with **`0` false positives on 8 of 9 engines**, taking ElevenLabs Scribe v2 to **`83.0%`** and Fish Audio to **`80.0%`** (0 FP).
- **Cloud streaming caption flicker & eager EoT vary by 4.4×**: `Qwen3-ASR-Flash-Realtime` had the lowest `TTFT P50` (`498 ms`) and lowest partial rewrite flicker (**`15.4%`**, `churn 0.17`); `Gemini 3.5 Transcribe Live` rewrote **38.1%** of live prefixes with heavy clause churn (`1.42`, `TTFT 1,037 ms`); `ElevenLabs Scribe v2` flickered on **53.9%** of updates (`churn 0.36`, `TTFT 647 ms`); and `Fish Audio transcribe-stream-2` won #1 overall MER (`4.63%`, #1 ZH `3.28%`) while hitting **68.3%** draft flicker and a **50.0% False Cut-Off Rate on `eager_end_of_turn`** (`27/54` resumed mid-utterance—a textbook reason never to bind TTS barge-in directly to eager EoT!).
- **On-device accuracy already beats half the cloud APIs**: Local `Qwen3-ASR 1.7B-8bit (MLX)` hit `5.05%` MER on real human EN/ZH/JA speech—ahead of `ElevenLabs Scribe v2` (`5.12%`) and cloud `Qwen3-ASR-Flash-Realtime` (`5.58%`), and within `0.42%` of cloud #1 `Fish Audio` (`4.63%`).
- **Post-ASR phonetic reranking beat Whisper's native `--prompt` at 1/6th the latency cost**: `--prompt` gave `+37.0%` (`37% → 74%`) at `+47.65 ms`, whereas the CPU phonetic pass gave `+41.0%` (`37% → 78%`, 0 FP) in `+7.19 ms`.
- **Every local autoregressive decoder hallucinated on 100% of raw non-speech probes** without an upstream VAD gate (`"you"`, `"The."`, `"Okay."`), while all 4 cloud streaming APIs, `Parakeet TDT`, and `Apple SpeechAnalyzer` stayed strictly at `0.0%`.

Caveat & transparency: Track 2 uses real human speech from `google/fleurs` (CC-BY-4.0); Track 3 (`Deck-30`) currently uses multi-accent synthesized speech across 7 English accents + Mandarin code-switching so the suite is 100% contamination-free and legally clean, and we are collecting volunteer CC0 human recordings next. Vendor-PR stubs for Deepgram, Soniox, and AssemblyAI are wired in the repo (`[PENDING LIVE CLOUD RUN]` for vendor-PR providers).

Disclosure: Initiated by the team behind SideEar for reproducible model evaluation; all engines run identically pinned open manifests. Happy to answer questions on methodology or take adapter PRs!

---

## 2. X (Twitter) Thread Draft (Plain Language · Zero Jargon Hook)

**Tweet 1 (Hook + 30-second split-screen video)**
We just benchmarked 9 speech-to-text engines (5 local on MacBook Pro + Fish Audio, Gemini Live, ElevenLabs Scribe v2, and Qwen3-ASR Realtime in the cloud) on a real technical meeting with 30 slide terms and 3 seconds of silence.

What broke was wild:
- Apple & Google's built-in hotword APIs improved jargon accuracy by **0.0%**
- Qwen3-ASR's cloud hotword prompt **spit out all 20 unspoken words from our prompt verbatim into a finance transcript**
- Live cloud captions flickered on **15% to 68%** of updates (and eager turn-detection false-cut **50%** of turns)
- Local Whisper & Qwen3 hallucinated `"you"` / `"Okay."` on pure silence

So we open-sourced the test rig (`UtterBench`, Apache-2.0) + live leaderboard:
https://belliedmonkey.github.io/utterbench/

**Tweet 2 (The sub-20ms fix that worked across all 9 engines with zero prompt leaks)**
When users run live captions during a technical call, they don't care about textbook WER — they care when "Semaglutide", "FHIR HL7", or "Qwen3-ASR" gets mangled, AND they can't afford an LLM hallucinating unspoken slide terms into a client call.

A tiny pure-CPU phonetic matcher + glued-word splitter on top of bare ASR:
- ElevenLabs Scribe v2 Realtime: `58% → 83%` (+25%, +14 ms, **0 false positives**)
- Fish Audio `transcribe-stream-2`: `57% → 80%` (+23%, +13.6 ms, 0 FP — also #1 overall accuracy at 4.63% MER!)
- Whisper Large v3 Turbo: `37% → 78%` (+41%, +7.2 ms — beats Whisper's own `--prompt`!)
- Qwen3-ASR 1.7B MLX: `51% → 77%` (+26%, +8.7 ms, 0 FP)
- Gemini 3.5 Transcribe Live: `56% → 75%` (+19%, +13 ms, 0 FP)
- Apple SpeechAnalyzer: `14% → 62%` (+48%, +6.8 ms)

**Tweet 3 (Cloud streaming flicker, eager turn cut-offs & the silence trap)**
Three hidden failure modes static WER never shows:
1) Live caption flicker: Qwen3-ASR Realtime rewrote `15%` of live previews (`498 ms` first-word), Gemini Live `38%` (`1,037 ms`), ElevenLabs Scribe v2 `54%` (`647 ms`), Fish Audio `68%` (`857 ms`).
2) Eager turn-taking cut-offs: Fish Audio's `eager_end_of_turn` fired `54` times and resumed mid-sentence `27` times (`50%` false cut-off rate if wired straight to TTS barge-in!).
3) Silence hallucinations: Never wire local Whisper or Qwen3 straight to a mic without VAD (`100%` hallucinations on 3s silence vs `0%` on Parakeet, Apple Speech, and all 4 cloud streams).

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
