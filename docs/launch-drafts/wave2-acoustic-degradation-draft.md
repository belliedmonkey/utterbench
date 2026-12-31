<!--
  HUMAN REVIEW ONLY — DO NOT AUTO-POST.
  Grounded strictly in verified runs from:
    - results/acoustic_degradation_v1/summary.md & acoustic_degradation_results.json
    - results/overlap_backchannel_v1/summary.md & overlap_backchannel_results.json
-->

> **HUMAN REVIEW ONLY — DO NOT AUTO-POST**
>
> This draft bundle is staged exclusively for founder review and manual approval before posting.

# UtterBench Wave 2 — Acoustic Degradation (8kHz Telephony, Reverb, Babble Noise & Packet Loss) Launch Drafts

- **Live Interactive Matrix**: https://belliedmonkey.github.io/utterbench/#acoustic-section
- **Repository (Apache-2.0)**: https://github.com/belliedmonkey/utterbench
- **Scope**: 12 local & cloud ASR engines × 6 pure-stdlib calibrated DSP channels (`Clean`, `8kHz G.711 μ-law`, `Room Reverb RT60≈0.65s`, `Babble +10 dB`, `Babble +3 dB`, `10% 40ms Packet Loss`) = **330 live runs, 0 errors**.

### Recommended Visual Attachment
- **12-Engine Wave 2 Acoustic Degradation Heatmap** (`#acoustic-section`, showing `Cohere 2B` `0.0%` across all 6 medical channels vs. `Apple Speech` `81.3%` & `Gemini Live` `100.0%` at `+3 dB` babble).

---

## Draft 1 — English X Thread (6 Tweets, Every Tweet ≤ 280 Chars Verified)

### Tweet 1 (Hook — The Wave 1 → Wave 2 Reversal)
Plot twist in our 12-engine ASR physics benchmark (Wave 2, 330 runs):

The cloud model that won -3 dB human overlap in Wave 1 (Scribe v2: 11.2% MER) just collapsed to 42.4% MER under +3 dB babble noise.

Meanwhile local Cohere 2B went 0.0% on all 6 medical channels. Thread:

### Tweet 2 (The Real Acoustic Cliff)
1/ We tested 6 pure-DSP channels across 12 engines: Clean, 8kHz G.711 μ-law telephony, room reverb (RT60≈0.65s), +10/+3 dB speech-shaped babble, and 10% WebRTC packet loss.

Modern models shrug off 8kHz PSTN (0–3.9%) & 10% loss (3.3–6.8%).
+3 dB babble is 5–10x harsher.

### Tweet 3 (The Scribe v2 Reversal Quote)
2/ Same real human FLEURS clip ("Twentieth century research has shown that there are two pools of genetic variation: hidden and expressed.") at +3 dB babble:

Scribe v2 (87.5% MER): "Please send three results on what they are to be exposed to genetic variation. Wouldn't express."

### Tweet 4 (Safety-Critical Medical Swaps: 50→15 mL & Room 14→84)
3/ Safety-critical digits silently flip under +3 dB babble:
• EN ("50 mL"): Apple Speech, Whisper Turbo, Qwen3 1.7B, Qwen3 RT & Scribe v2 ALL heard "15 mL". Gemini Live returned "".
• ZH ("把十四号病房"): Nova-3, Gemini, Whisper Turbo & Scribe v2 ALL heard "84号病房".

### Tweet 5 (The Wave 2 Leaders & Overall Table)
4/ Mean MER @ +3 dB babble (and Mean ΔMER across all 5 degradations):
• Local Cohere 2B (Apache-2.0): 5.8% (+0.6 pp) — 0.0% on all 6 medical channels!
• Qwen3 RT: 5.0% (+1.5 pp)
• Fish v2: 8.8%
• Flux: 25.0% | Nova-3: 24.2%
• Apple: 40.2% | Scribe v2: 42.4% | Gemini: 75.7%

### Tweet 6 (Repro Link & Disclosure)
5/ Multi-talker overlap ≠ background babble. Never pick an ASR from one clean WER number.

Live 12-engine matrix & Apache-2.0 code:
https://belliedmonkey.github.io/utterbench/#acoustic-section

Initiated by the team behind SideEar for reproducible model evaluation; all engines run identically pinned open manifests.

---

## Draft 2 — Chinese X / 小红书 / 即刻 Technical Breakdown Post

### 标题备选
1. **反转太狠了！12 个语音模型声学退化大考（330 次实测）：上次叠音封神的 Scribe v2，一进 +3 dB 背景噪声直接崩到 42.4%**
2. **8kHz 电话窄带、混响、10% 丢包都不怕？真正把语音模型干翻的是 +3 dB 咖啡馆底噪：「50 毫升」听成「15 毫升」，「把十四号病房」听成「84 号病房」**

### 正文
刚发完 Wave 1（双人叠音压测），我们顺手把 **Wave 2：声学物理退化赛道（`acoustic-degradation-v1`）** 也全量跑完了——纯 Python 标准库零 GPL 实现了 6 档真实物理信道：
1. `Clean`（-20 dBFS 基准）
2. `8kHz G.711 μ-law` 电话窄带（300–3400 Hz 带通 + 8-bit 压扩）
3. `会议室混响`（`RT60 ≈ 0.65s` 远场回声）
4. `+10 dB` / `+3 dB` 语音包络背景噪（模拟咖啡馆 / 开放办公区）
5. `10%` 突发丢包（模拟弱网 WebRTC 40 ms 丢帧）

同样 12 个本地 + 云端引擎、330 次零报错实测，结果出现了**最出人意料的「能力大反转」**：

#### 一、Wave 1 vs. Wave 2 大反转：抗叠音和抗底噪完全是两码事
- **ElevenLabs Scribe v2**：在 Wave 1 真实人声 `-3 dB` 双人叠音里拿了全场第一（`11.2%` MER）；但一进 `+3 dB` 连续语音底噪，直接崩到 **`42.4%` MER（0/4 通过）**。同一条真实人声英文句 *"Twentieth century research has shown that there are two pools of genetic variation..."*，直接幻觉成了：
  > `"Please send three results on what they are to be exposed to genetic variation. Wouldn't express."`（`87.5%` MER）
- **本地开源黑马 `Cohere Transcribe 2B`（Apache-2.0）**：在全部 6 种声学退化下平均仅退化 **`+0.6 pp`**（`+3 dB` 底噪平均 MER 仅 **`5.8%`**），医疗擦音用例 6 档信道全部 **`0.0%` MER** 零出错！
- **云端抗噪第一 `Qwen3-ASR Realtime`**：平均仅退化 **`+1.5 pp`**，`+3 dB` 底噪 MER 仅 **`5.0%`**。

#### 二、真正致命的不是 8kHz 电话，而是 `+3 dB` 底噪下的高危数字静默翻转
几乎所有主流引擎都轻松扛住了 `8kHz G.711 μ-law`（`0.0%–3.9%`）和 `10% 丢包`（`3.3%–6.8%`），但一到 `+3 dB` 背景噪，**关键数字直接静默翻转**：
- **英文医疗剂量**：原话 *"Flush the fifth catheter with **50 milliliters** of saline before shifting patient 16 to suite 3."*
  - **Apple SpeechAnalyzer** 直接崩成乱码（`81.2%` MER）：`"Gosh, look, it happened in the 15 milliliters of sailing the fall shift in patient 16 to speed three."`
  - **Whisper Turbo、Qwen3 1.7B、Qwen3 RT、Scribe v2** 集体把 **`50 mL` 听成了 `15 mL`**；**Gemini Live** 直接静音返回空串 `""`！
  - 只有 **本地 Cohere 2B（`0.0%`）** 与 **Deepgram Flux / Nova-3** 保住了 `50`。
- **中文医疗分诊**：原话 *「**把十四号病房**的输液流速调到每小时五十毫升，并在三十分钟后复查体温。」*
  - **Whisper Turbo、Deepgram Nova-3、Gemini Live、Scribe v2** 集体把 **「把十四号」连读听成了「84 号病房」**（`14 → 84`）！
  - **本地 Cohere 2B、Qwen3 0.6B/1.7B、Qwen3 RT、Fish v2** 全部 **`0.0%` MER** 完美保住「十四号」。

#### 三、12 引擎核心成绩单（330 次实测）

| 引擎 | Clean | 8k μ-law | Reverb | +10 dB | **+3 dB** | 10% Loss | 平均 ΔMER |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Cohere 2B** *(Local Apache-2.0)* | 3.9% | 3.9% | 4.7% | 4.4% | **5.8%** | 3.9% | **+0.6 pp** |
| **Qwen3 Realtime** *(Cloud)* | 1.9% | 1.9% | 3.4% | 1.9% | **5.0%** | 5.0% | **+1.5 pp** |
| **Qwen3-ASR 1.7B** *(Local)* | 3.3% | 3.3% | 4.4% | 3.3% | 12.6% | 3.3% | +2.1 pp |
| **Whisper Turbo** *(Local)* | 2.8% | 3.9% | 3.2% | 3.8% | 13.8% | 6.5% | +3.4 pp |
| **Fish Realtime v2** *(Cloud)* | 9.5% | 5.0% | 11.0% | 5.0% | **8.8%** | 8.1% | -1.9 pp |
| **Deepgram Nova-3** *(Cloud)* | 7.9% | 11.7% | 9.2% | 12.6% | 24.2% | 12.6% | +6.2 pp |
| **Deepgram Flux** *(Cloud EN)* | 0.0% | 3.1% | **0.0%** | 3.1% | 25.0% | 6.2% | +7.5 pp |
| **ElevenLabs Scribe v2** *(Cloud)* | 3.4% | 3.4% | 5.3% | 5.3% | **42.4%** | 5.6% | +9.0 pp |
| **Apple SpeechAnalyzer** *(Local)* | 4.7% | 6.8% | 7.8% | 7.8% | **40.2%** | 6.8% | +9.2 pp |
| **Gemini Live** *(Cloud)* | 27.2% | 30.9% | 30.9% | 38.6% | **75.7%** | 27.6% | +13.5 pp |

完整交互热力图（点任意格子可直接看原话与模型实测转写）已上线：
- 在线榜单：https://belliedmonkey.github.io/utterbench/#acoustic-section
- Apache-2.0 仓库：https://github.com/belliedmonkey/utterbench

*说明：Initiated by the team behind SideEar for reproducible model evaluation; all engines run identically pinned open manifests.*

---

## Draft 3 — Hacker News / `r/LocalLLaMA` Short Engineering Addendum

- **Title**: `UtterBench Wave 2: 8kHz G.711 μ-law & 10% packet loss barely hurt modern ASR — +3 dB speech-shaped babble flips the leaderboard (330 runs across 12 engines)`
- **Core takeaway**: Multi-talker separation (Wave 1) and steady-state speech-envelope noise rejection (Wave 2) are orthogonal axes. `ElevenLabs Scribe v2` led Wave 1 real-human `-3 dB` overlap (`11.2%` MER) yet collapsed to `42.4%` MER (`0/4`) under `+3 dB` babble; meanwhile local Apache-2.0 **`Cohere Transcribe 2B`** (`+0.6 pp` mean ΔMER, `5.8%` @ `+3 dB` babble) and cloud **`Qwen3-ASR Realtime`** (`+1.5 pp`, `5.0%` @ `+3 dB`) held rock-solid. All 6 DSP transforms live in zero-dependency pure Python stdlib (`src/utterbench/metrics/acoustic.py`).
- **Disclosure**: Initiated by the team behind SideEar for reproducible model evaluation; all engines run identically pinned open manifests.
