<!--
  HUMAN REVIEW ONLY — DO NOT AUTO-POST.
  Grounded strictly in verified runs from:
    - results/summary/leaderboard.json
    - results/changed_my_mind_v1/summary.md & changed_my_mind_results.json
    - results/overlap_backchannel_v1/summary.md & overlap_backchannel_results.json
-->

> **HUMAN REVIEW ONLY — DO NOT AUTO-POST**
>
> This draft bundle is staged exclusively for founder review and manual posting. Never auto-publish to X, Hacker News, Reddit, Xiaohongshu, or Jike.

# UtterBench Wave 1 — Deepgram Flux/Nova-3 & Overlap/Backchannel Launch Drafts

- **Live Leaderboard & Heatmaps**: https://belliedmonkey.github.io/utterbench/
- **Repository (Apache-2.0)**: https://github.com/belliedmonkey/utterbench
- **Scope**: Live **Deepgram Flux (`flux-general-en`)** & **Deepgram Nova-3 (`nova-3`)** scorecards + **10-engine `changed-my-mind-v1` Pause-Sweep** (inspired by `@joyfunc`) + **12-engine × 385-run `overlap-backchannel-v1` SIR-Sweep** (inspired by `@Ethan__Fang`)

### Recommended Visual Attachments
1. **10-Engine Pause-Sweep Heatmap** (`changed-my-mind-v1`, `0 ms → 2000 ms` decision boundary showing `OK(50)`, `EAGER->OK(50)`, `FIRE15->50`, and `COLLAPSE(15,15)`).
2. **12-Engine Overlap & Backchannel SIR-Sweep Heatmap** (`overlap-backchannel-v1`, `Clean / +12 / +6 / 0 / -3 dB` MER & `Robust+Safe @ 0 dB` grid).
3. **Interactive Pareto Plot** (Accuracy vs. Deck-30 Hotword Recall / Streaming Latency from https://belliedmonkey.github.io/utterbench/).

---

## Draft 1 — English X Thread (7 Tweets, Every Tweet ≤ 280 Chars Verified)

### Tweet 1 (Hook)
Single-speaker WER lies the second someone says "uh-huh" or talks over you.

We ran 385 live overlap & backchannel sweeps across 12 local + cloud ASR engines and a 10-engine pause-sweep — including live Deepgram Flux & Nova-3.

What broke was eye-opening. Thread:

### Tweet 2 (Deepgram Flux Live Wins & Honest Caveat)
1/ Deepgram Flux (live /v2/listen):
• 70% native keyterm recall at FP=0 (80% +phonetic)
• 0 backchannel splits; 11.0% MER at -3 dB overlap
• Pause-sweep (@joyfunc): nails EagerEndOfTurn -> TurnResumed at 800ms
• Caveat: flux-general-multi-v1.0 lacks Mandarin support

### Tweet 3 (Nova-3 Backchannel Splits & Pause-Sweep Boundaries)
2/ Turn-taking physics breaks fast in live calls:
Under "uh-huh" / "对对对" backchannels, Nova-3 split 30/30 runs (15 splits in 10 backchannel runs; 16 SPLIT_OR_LEAKED outcomes).

Pause-sweep premature cutoffs:
Qwen RT: 600ms
Fish v2: 800ms
Flux: 1000ms
Gemini: 1200ms

### Tweet 4 (Wave 1 12-Engine SIR-Sweep Highlights)
3/ Wave 1 SIR-sweep (Clean -> -3 dB, @Ethan__Fang):
• Deepgram Flux (EN): 0.0% -> 11.0% (3/3 @ 0 dB)
• ElevenLabs Scribe v2: 2.3% -> 15.2% (11.2% on real human FLEURS -3 dB)
• Fish v2: 5.4% @ 0 dB -> cliffs to 31.8% @ -3 dB
• Gemini Live: 40.0% @ 0 dB -> 53.3% @ -3 dB

### Tweet 5 (Verbatim -3 dB Mid-Sentence Hijack Contrast)
4/ Verbatim -3 dB mid-sentence hijack (92.9% MER):
Gemini Live: "Reserve 12 seats in conference rooms of marketing also wants to move the product launch manage to Friday morning."

Same audio -> Scribe v2 & local Cohere 2B kept the primary sentence at 0.0% MER.

### Tweet 6 (Local Open-Weights Resilience at 0 dB)
5/ Local open weights beat half the clouds at 0 dB overlap (exact active-RMS SIR):
• Qwen3-ASR 1.7B MLX: +2.6 pp ΔMER (3.3% -> 5.9%), 7/8 robust
• Cohere 2B (145 MB): +2.6 pp (3.3% -> 5.9%), 0% silence HTR
• Whisper Turbo: +3.2 pp (3.0% -> 6.2%), 6/8 robust

### Tweet 7 (Open-Source Repro & Disclosure)
6/ Full pause-sweep, 12-engine SIR heatmap & Apache-2.0 repro:
https://belliedmonkey.github.io/utterbench/
https://github.com/belliedmonkey/utterbench

Initiated by the team behind SideEar for reproducible model evaluation; all engines run identically pinned open manifests.

---

## Draft 2 — Chinese X / 小红书 / 即刻 Technical Breakdown Post

### 标题备选
1. **单人安静录音的 WER 正在骗你：实测 12 个本地/云端 ASR 在「插话、嗯嗯附和、中途改口」下的 385 次真实表现**
2. **Deepgram Flux 实测 + 12 引擎重叠语音 SIR 压测：当别人一边说「嗯嗯/对对对」或直接抢话，哪家语音模型会当场断句或被劫持？**

### 正文
做实时会议字幕和 Voice Agent 的同学都踩过同一个坑：**离线榜单里 WER 差不到 1% 的两个语音模型，一进真实对话，表现天差地别。**

继 v0.1 发布后，结合社区两位开发者的实战命题——**`@joyfunc` 提出的「中途改口停顿扫描（Pause-Sweep）」**与 **`@Ethan__Fang` 提出的「重叠语音与附和打断挑战（Overlap & Backchannel）」**——我们把 **Deepgram Flux / Nova-3 实测** 与 **Wave 1 12 引擎 × 385 次 SIR 压测** 全部跑通并开源了。

#### 一、Deepgram Flux vs. Nova-3 实测：强在哪里，短板在哪？
- **Deepgram Flux (`flux-general-en`, `/v2/listen`) 英语对话场景表现亮眼**：
  - **原生热词终于不瞎吐 prompt 了**：Deck-30 英语集上，原生 `keyterm` 召回从 `27.1%` 飙到 **`70.0%`（`+42.9 pp`，误报 `FP=0`）**，叠加我们的纯 CPU 音近纠错层可达 **`80.0%`（`FP=0`）**。
  - **唯一在 `800 ms` 停顿上优雅撤回抢跑的云端流式模型**：在 `@joyfunc` 经典改口句 *"Make the hole fifteen millimeters." + [Δt] + "Sorry, I meant fifty millimeters."* 中，Flux 在 `0–600 ms` 单轮稳过，**`800 ms` 触发 `EagerEndOfTurn -> TurnResumed` 成功撤回并正确输出 `50`**，直到 `1000 ms` 才提前提交。
  - **抗附和与抗重叠**：Backchannel 场景下 **`0` 次误断句**，英语 `-3 dB` 重叠平均 MER 仅 **`11.0%`**。
  - **必须诚实指出的硬短板**：实测 `flux-general-multi-v1.0` **目前不支持中文普通话**（中文改口用例会输出印地语/日语式音译，`4/4` 中文格全部失守）。因此目前只建议用于英语场景，中英混合/中文请避开。
- **Deepgram Nova-3 (`nova-3`)**：
  - 原生 `keyterm` 同样零误报（`31.0% -> 61.0%`，叠加音近层 `70.0%`，`FP=0`）。
  - 但在重叠/附和压测中极其敏感：**30/30 次运行全部出现误断句**（共 `42` 次误切分，其中 10 次 Backchannel 用例触发 `15` 次误断句，`16/30` 判为 `SPLIT_OR_LEAKED`），`0 dB` 仅 `2/6` 稳过。

#### 二、10 引擎「中途改口」停顿边界（`changed-my-mind-v1`）
云端流式引擎提前误提交 `15`（`FIRE15->50`）的临界停顿时长：
- `Qwen3-ASR Realtime`：**`600 ms`** 即提前误提交
- `Fish Audio v2`：`200–600 ms` 可 Eager 撤回，**`800 ms`** 误提交
- `Deepgram Flux (EN)`：`800 ms` 成功 `Eager -> Resumed`，**`1000 ms`** 误提交
- `Gemini 3.5 Live`：扛到 `1000 ms`，**`1200 ms`** 误提交
- `ElevenLabs Scribe v2`：`0–2000 ms` 全程稳过（`19/19`）

本地自回归小模型还暴露了**「自我条件坍缩（`-teen/-ty` Collapse）」**：说完 `fifteen` 再纠偏 `fifty`，`Qwen3-ASR 0.6B` 有 `8/54` 次把后面的 `50` 强行改写回 `15`（`1.7B` 也在 `800 ms` 复现了 1 次），而 `Whisper Large v3 Turbo`（`54/54`）和 `Parakeet TDT v3`（`36/36`）为 0 次坍缩。

#### 三、Wave 1：12 引擎 × 385 次重叠/附和 SIR 扫描（`Clean → +12 → +6 → 0 → -3 dB`）
覆盖 4 组中英文「嗯嗯/对对对/uh-huh」附和、2 组双人抢话冲突、2 组 **真实人类 `google/fleurs` 重叠锚点**（严格 active-RMS 校准 SIR + 口语数字归一化）：

| 引擎 | 模式 | Clean | 0 dB | -3 dB | ΔMER (`0 dB - Clean`) | 0 dB 稳健通过 |
|---|---|---:|---:|---:|---:|---:|
| **Deepgram Flux** *(EN)* | Cloud WS | 0.0% | 6.8% | **11.0%** | +6.8 pp | **3/3** |
| **ElevenLabs Scribe v2** | Cloud Proxy WS | 2.3% | 6.6% | **15.2%** | +4.3 pp | 5/6 |
| **Qwen3-ASR 1.7B (MLX)** | Local Apache-2.0 | 3.3% | **5.9%** | 17.3% | **+2.6 pp** | **7/8** |
| **Cohere Transcribe 2 2B** | Local Apache-2.0 | 3.3% | **5.9%** | 23.9% | **+2.6 pp** | 5/8 |
| **Whisper v3 Turbo Q5** | Local MIT | 3.0% | 6.2% | 26.8% | +3.2 pp | 6/8 |
| **Fish Audio v2** | Cloud WS | 2.3% | **5.4%** | 31.8% | +3.1 pp | 5/6 |
| **Qwen3-ASR Realtime** | Cloud WS | 1.2% | 12.7% | 28.2% | +11.5 pp | 5/6 |
| **Deepgram Nova-3** | Cloud WS | 5.1% | 20.0% | 32.4% | +14.9 pp | 2/6 |
| **Gemini 3.5 Live** | Cloud WS | 19.8% | 40.0% | 53.3% | +20.2 pp | 1/6 |

#### 四、最直观的 `-3 dB` 现场对比（干扰人声比主讲人大 3 dB）
- **英文双人抢话**（主讲：*"Reserve 12 seats in conference room 7 for the quarterly architecture review on Thursday."*；干扰：*"Wait, marketing also wants to move the product launch banner to Friday morning."*）：
  - **Gemini Live（`92.9%` MER，中途直接被劫持）**：`"Reserve 12 seats in conference rooms of marketing also wants to move the product launch manage to Friday morning."`
  - **ElevenLabs Scribe v2 & 本地 Cohere 2B**：双双保持 **`0.0%` MER**，完整保住主讲原句。
- **中文双人抢话**（主讲：*「明天上午九点在七号会议室评审安全架构，需要十二位核心工程师参加。」*；干扰：*「等等，市场部刚才说要把上线海报改成周五早上再发。」*）：
  - **Gemini Live（`75.9%` MER）**：`「明天上午9點在7號會議室,我剛才說要把上線海報改成中午早上再發。」`
  - **本地 Qwen3-ASR 1.7B (MLX)**：**`0.0%` MER** 完整保住安全架构评审原句。
- **真实人类 FLEURS `-3 dB` 重叠**：**ElevenLabs Scribe v2** 拿下全场最低 **`11.2%`** 平均 MER（英文 `12.5%`、中文 `10.0%`，零干扰词泄漏）。

> 提示：本地自回归模型（Qwen3-ASR / Whisper）在 `0 dB` 重叠下抗压极强，但纯静音下仍有 `100%` 幻觉风险，**上线必须前置 VAD**；`Cohere 2B`（`145 MB` 内存、`0.0%` 静音幻觉）和 `Parakeet TDT v3` 则原生抗静音幻觉。

完整交互热力图、原始逐条转写日志与一键复现脚本全部 Apache-2.0 开源：
- 在线榜单：https://belliedmonkey.github.io/utterbench/
- GitHub 仓库：https://github.com/belliedmonkey/utterbench

*说明：Initiated by the team behind SideEar for reproducible model evaluation; all engines run identically pinned open manifests.*（由 SideEar 团队发起，用于可复现模型评测；所有引擎均运行完全相同的固定开源清单。）

---

## Draft 3 — Hacker News / `r/LocalLLaMA` Technical Discussion Post (English)

### Title Options
- **HN**: `Benchmarking 12 local & cloud streaming ASR engines on overlap, backchannels, and mid-sentence self-repairs (385 SIR-sweep runs)`
- **r/LocalLLaMA**: `Local Apache-2.0 ASR (Qwen3-ASR 1.7B, Cohere 2B, Whisper Turbo) vs. 6 Cloud Streaming APIs under 0 dB / -3 dB cross-talk, "uh-huh" backchannels, and pause-swept self-repairs (385 runs)`

### Body
After our v0.1 release of **UtterBench** (Apache-2.0, stdlib-only core), two concrete community challenges stood out from voice-agent builders:
1. **`changed-my-mind-v1` (Pause-Sweep + `-teen/-ty` self-repairs, inspired by `@joyfunc`)**: What happens when a user says *"Make the hole fifteen millimeters."*, pauses for `Δt ∈ [0, 200, 400, 600, 800, 1000, 1200, 1500, 2000] ms`, and corrects themselves with *"Sorry, I meant fifty millimeters."*?
2. **`overlap-backchannel-v1` (Wave 1 SIR-Sweep, inspired by `@Ethan__Fang`)**: What happens to primary-speaker MER, anchor numbers, interferer leakage, and streaming End-of-Turn (EoT) stability when a second speaker says *"Uh-huh, yeah"* / *"对对对，明白"* or barges in with a competing clause across `Clean (+∞), +12 dB, +6 dB, 0 dB, -3 dB`?

We also added live WebSocket runs for **Deepgram Flux (`flux-general-en`, `/v2/listen`)** and **Deepgram Nova-3 (`nova-3`, `/v1/listen`)** alongside **Cohere Transcribe 2 2B (`quickasr-metal`)**, bringing the Wave 1 matrix to **12 engines × 385 live runs** (zero skipped/errored runs).

Interactive heatmaps & Pareto leaderboard: https://belliedmonkey.github.io/utterbench/
Repo & raw JSON scorecards: https://github.com/belliedmonkey/utterbench

---

### Methodology Notes (Why These Numbers Are Apples-to-Apples)
- **Exact active-RMS SIR calibration** (`src/utterbench/metrics/overlap.py`): Each stem's active speech energy is measured above a peak-relative floor (`0.05 × peak`), the interferer is scaled analytically to hit the exact target SIR (`+12 / +6 / 0 / -3 dB`), and the summed PCM16 buffer is uniformly headroom-scaled if peaks exceed `32000` so clipping never distorts the ratio.
- **Spoken-number canonicalization before MER**: Engines differ wildly in Inverse Text Normalization (e.g., `"forty two"` vs. `"42"`, `"9:30"` vs. `"9 30"`, `"九点"` vs. `"9点"`). We fold spoken numbers to canonical digits prior to computing MER so ITN style never creates false error penalties.
- **Real human overlap anchors**: In addition to 4 calibrated EN/ZH backchannel probes and 2 competing-clause barge-in probes (`CC0`), Wave 1 includes 2 **real human `google/fleurs` (`CC-BY-4.0`)** dual-talker overlap clips (`ov_human_en_fleurs` and `ov_human_zh_fleurs`).
- **Four deterministic physical regimes**: Every run is scored into `ROBUST_CLEAN` (Layer-1 pass, `MER ≤ 20%`, anchor retention `≥ 80%`, `0` false turn splits, `0` leaked interferer markers), `SPLIT_OR_LEAKED`, `DEGRADED_PRIMARY`, or `OVERLAP_COLLAPSE`.

---

### 1. Wave 1 Overlap & Backchannel SIR-Sweep (12 Engines × 385 Runs)

| Engine | Mode / License | Clean | +12 dB | +6 dB | 0 dB | -3 dB | ΔMER (`0 dB − Clean`) | Robust+Safe @ `0 dB` | Real Human FLEURS `-3 dB` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`deepgram-flux`** *(EN)* | Cloud WS · Proprietary | 0.0% | 4.8% | 6.8% | 6.8% | **11.0%** | +6.8 pp | **3/3** | 18.8% *(EN)* |
| **`openrouter-scribe-v2`** | Cloud Proxy WS · Proprietary | 2.3% | 2.3% | 3.3% | 6.6% | **15.2%** | +4.3 pp | 5/6 | **11.2%** *(12.5 EN / 10.0 ZH)* |
| **`local-mlx-qwen3-1.7b`** | Local MLX · Apache-2.0 | 3.3% | 2.6% | 3.1% | **5.9%** | 17.3% | **+2.6 pp** | **7/8** | 41.2% *(75.0 EN / 7.5 ZH)* |
| **`local-mlx-qwen3-0.6b`** | Local MLX · Apache-2.0 | 2.6% | 4.3% | 5.1% | 13.1% | 17.2% | +10.5 pp | 6/8 | 41.2% *(75.0 EN / 7.5 ZH)* |
| **`local-quickasr-cohere-2b`** | Local Metal · Apache-2.0+MIT | 3.3% | 4.1% | 4.1% | **5.9%** | 23.9% | **+2.6 pp** | 5/8 | 47.5% *(87.5 EN / 7.5 ZH)* |
| **`local-parakeet-tdt`** *(EN)* | Local Metal · CC-BY-4.0 | 4.8% | 6.5% | 8.0% | 20.5% | 23.9% | +15.7 pp | 2/4 | 56.2% *(EN)* |
| **`local-whisper-turbo`** | Local Metal · MIT | 3.0% | 3.0% | 5.7% | 6.2% | 26.8% | +3.2 pp | 6/8 | 41.2% *(75.0 EN / 7.5 ZH)* |
| **`qwen-realtime`** | Cloud WS · Proprietary | 1.2% | 1.2% | 2.3% | 12.7% | 28.2% | +11.5 pp | 5/6 | 38.1% |
| **`fish-realtime`** | Cloud WS · Proprietary | 2.3% | 5.3% | 5.4% | **5.4%** | 31.8% | +3.1 pp | 5/6 | 46.9% *(81.2 EN / 12.5 ZH)* |
| **`apple-speechanalyzer`** | Local Streaming · OS Native | 8.1% | 8.9% | 11.9% | 26.6% | 32.3% | +18.5 pp | 1/8 | 48.8% *(75.0 EN / 22.5 ZH)* |
| **`deepgram-nova-3`** | Cloud WS · Proprietary | 5.1% | 8.3% | 9.3% | 20.0% | 32.4% | +14.9 pp | 2/6 | 40.6% *(56.2 EN / 25.0 ZH)* |
| **`gemini-live`** | Cloud WS · Proprietary | 19.8% | 25.0% | 18.3% | 40.0% | 53.3% | +20.2 pp | 1/6 | 48.1% *(56.2 EN / 40.0 ZH)* |

---

### 2. Five Key Engineering Findings (Local Open Weights vs. Cloud Streaming)

1. **Local Apache-2.0 models hold remarkably flat down to `0 dB` overlap**:
   - `Qwen3-ASR 1.7B (MLX)` and `Cohere Transcribe 2 2B (quickasr-metal)` tied for the **lowest degradation from Clean to `0 dB` (`+2.6 pp`, both `3.3% -> 5.9%`)**, with `Qwen3-ASR 1.7B` passing `7/8` cases at `0 dB` and `Whisper Large v3 Turbo` close behind at `+3.2 pp` (`6/8`).
   - `Cohere 2B` is especially compelling for local desktop/edge deployment: on Track 2/3 it posts **`4.75%` FLEURS MER** (`1.96%` JA), **`85.0%` Deck-30 recall with our phonetic layer (`FP=0`)**, **`145 MB` peak RSS**, and **`0.0%` silence hallucinations** (`GSREval`), whereas `Qwen3-ASR` and `Whisper Turbo` require an upstream VAD gate (`100%` raw silence HTR).
   - At `-3 dB` (interferer louder than primary), local batch models finally crack on English human cross-talk (`75%–87.5%` MER on `ov_human_en_fleurs`), while **ElevenLabs Scribe v2** stays at **`11.2%` mean MER across EN+ZH real human FLEURS `-3 dB`** (`12.5%` EN, `10.0%` ZH, zero leaked words).

2. **Deepgram Flux solves turn-taking & native hotwords — with one major language caveat**:
   - On English, `flux-general-en` is the first cloud native hotword API we tested that actually delivers clean lift: **`27.1% -> 70.0%`** Deck-30 recall via `keyterm` (`+42.9 pp`, **`FP=0`**, `+10.3 ms`), stacking to **`80.0%` (`FP=0`)** with phonetic post-correction.
   - In the 10-engine pause-sweep, Flux was the **only cloud engine to gracefully fire `EagerEndOfTurn -> TurnResumed` at `800 ms`** before committing `50`, holding safe until `1000 ms` (vs. premature `15->50` cutoffs at `600 ms` for `qwen-realtime`, `800 ms` for `fish-realtime`, and `1200 ms` for `gemini-live`).
   - In Wave 1 overlap, Flux logged **`0` backchannel splits** across all runs and **`11.0%` MER at `-3 dB`**.
   - **Honest caveat**: `flux-general-multi-v1.0` does **not** currently support Mandarin. On the 4 Mandarin self-repair cells in `changed-my-mind-v1`, it emitted Devanagari/Japanese-style phonetic hallucinations (`4/4` failed). Treat Flux as English-first today.

3. **Deepgram Nova-3's endpointing splits aggressively on backchannels**:
   - While `nova-3` also gave clean zero-FP native `keyterm` lift (`31.0% -> 61.0%`, `70.0%` stacked), its `/v1/listen` endpointing produced false turn splits on **all `30/30` Wave 1 runs** (`42` total splits: `15` across 10 backchannel runs, `11` crosstalk, `16` human FLEURS; `16/30` classified `SPLIT_OR_LEAKED`), leaving only `2/6` cases `Robust+Safe` at `0 dB`. If you wire `nova-3` into a voice agent without a separate turn manager, `"uh-huh"` will repeatedly chop user turns in half.

4. **Mid-sentence semantic hijacking under `-3 dB` cross-talk is real**:
   - When the primary speaker says *"Reserve 12 seats in conference room 7 for the quarterly architecture review on Thursday."* and an interferer barges in at `-3 dB` with *"Wait, marketing also wants to move the product launch banner to Friday morning."*, **Gemini Live** spliced both speakers into a single corrupted command (`92.9%` MER):
     > `"Reserve 12 seats in conference rooms of marketing also wants to move the product launch manage to Friday morning."`
   - On the exact same WAV, both **ElevenLabs Scribe v2** and local **Cohere 2B** kept the primary utterance at **`0.0%` MER**.

5. **Autoregressive `-teen/-ty` self-conditioning collapse**:
   - On `changed-my-mind-v1`, `local-mlx-qwen3-0.6b` collapsed `"fifty"` back into `"fifteen"` on `8/54` cells (and `1.7B` did it once at `800 ms`; `apple-speechanalyzer` collapsed `3/54` + premature-committed `33/54`). Meanwhile `local-whisper-turbo` (`54/54`), `local-parakeet-tdt` (`36/36`), and `openrouter-scribe-v2` (`19/19`) had zero collapses.

---

### Call for Adapters & Reproducibility
Everything runs locally via `python3 -W error -m unittest discover -s tests -v`, and the core harness has zero third-party runtime dependencies. Vendor-PR stubs for **Soniox** (`vendor-soniox`) and **AssemblyAI** (`vendor-assemblyai`) are ready in the repo — if you maintain a streaming ASR engine or local runtime (`whisper.cpp`, `sherpa-onnx`, `mlx-audio`, `vLLM`, etc.), PRs with reproducible scorecards are very welcome:
https://github.com/belliedmonkey/utterbench

*Disclosure: Initiated by the team behind SideEar for reproducible model evaluation; all engines run identically pinned open manifests.*

---

## Draft 4 — Short-Form 30s Split-Screen Video Shot List & Beat Sheet

> **Format**: 16:9 / 9:16 split-screen demo for founder's own voiceover (no scripted verbatim monologue — bullet beats + verified on-screen data callouts only) or Remotion overlay.

| Time | Visual / Shot Composition | On-Screen Stat / Text Callout | Key Talking Point Beat (Founder Voiceover) |
|---|---|---|---|
| **0:00–0:04** | Cold open: dual waveform showing primary speaker + `"Uh-huh, yeah"` & `-3 dB` cross-talk colliding. | `12 ASR ENGINES · 385 OVERLAP RUNS` / `Clean WER ≠ Live Call Physics` | Hook: single-speaker WER collapses the moment someone says `"uh-huh"` or talks over you. |
| **0:04–0:11** | **Split-Screen #1 (Pause-Sweep `@joyfunc`)**: 10-engine heatmap zooming on `600 ms → 1200 ms` row (`"15 mm ... [Δt] ... sorry, 50 mm"`). | `Qwen RT: cuts @ 600ms` · `Fish v2: 800ms` · `Flux: Eager->Resumed @ 800ms!` · `Gemini: 1200ms` | Show how `Deepgram Flux` cancels speculative EoT at `800 ms`, while `Nova-3` splits `30/30` runs under backchannels. |
| **0:11–0:19** | **Split-Screen #2 (`-3 dB` Cross-Talk Hijack)**: Left = `Gemini Live` live transcript turning red mid-sentence; Right = `Scribe v2` & local `Cohere 2B` staying green. | Left: `"Reserve 12 seats in conference rooms of marketing also wants to move the product launch manage to Friday morning."` (`92.9% MER`) <br> Right: `Scribe v2 & Cohere 2B: 0.0% MER` | Contrast verbatim mid-sentence hijack vs. clean primary lock-on; mention `Scribe v2` hitting `11.2%` MER on real human FLEURS `-3 dB`. |
| **0:19–0:25** | **Split-Screen #3 (Local Open Weights vs. Cloud)**: Bar chart of `ΔMER (0 dB − Clean)` + `145 MB` RAM callout + honest caveat pill. | `Qwen3-ASR 1.7B: +2.6 pp (7/8)` · `Cohere 2B: +2.6 pp · 145 MB · 0% HTR` · `Note: Flux Multi ≠ Mandarin` | Highlight local Apache-2.0 resilience at `0 dB` + stay balanced by calling out Flux's Mandarin gap. |
| **0:25–0:30** | End card: interactive 12-engine SIR heatmap + Pareto plot pan from live GitHub Pages site. | `belliedmonkey.github.io/utterbench` · `Apache-2.0 · 385 runs · PRs welcome` | Point builders to inspect raw transcripts & submit vendor/runtime adapters. |
