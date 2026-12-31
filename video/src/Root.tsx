import React from "react";
import { Composition, Folder } from "remotion";
import { UtterBenchVideo } from "./UtterBenchVideo";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Folder name="CN-Social">
        <Composition
          id="UtterBenchShortCN9x16"
          component={UtterBenchVideo}
          durationInFrames={270}
          fps={30}
          width={1080}
          height={1920}
          defaultProps={{
            theme: "glass",
            kicker: "UTTERBENCH · 开源实时语音物理评测",
            headline: "静态 WER 测不出真实会议怎么崩。",
            subline: "9 大本地与云端引擎同场实测：尾延迟、Deck-30 专业热词、字幕闪烁与 M2 Pro 硬件极限。",
            scene2Title: "Deck-30 专业热词实测提升",
            scene2Subtitle: "纯 CPU 音素重排：6.8–14 ms P95 · 0 提示词复读幻觉",
            liftBars: [
              { engine: "ElevenLabs Scribe v2", bare: 58, boosted: 83, delta: "+25%", accent: "#38bdf8" },
              { engine: "Fish Audio v2", bare: 57, boosted: 80, delta: "+23%", accent: "#60a5fa" },
              { engine: "Whisper Turbo Q5", bare: 37, boosted: 78, delta: "+41%", accent: "#34d399" },
              { engine: "Apple Speech (ANE)", bare: 14, boosted: 62, delta: "+48%", accent: "#f472b6" },
            ],
            scene3Title: "苹果端侧模型，正面逼近云端第一。",
            compareCards: [
              {
                label: "云端第一 · Fish Audio v2",
                value: "4.63%",
                detail: "中英日真人语料综合 MER · 实测榜单 #1",
                tone: "primary",
              },
              {
                label: "本地 M2 Pro · Qwen3-ASR 1.7B",
                value: "5.05%",
                detail: "17.6× 实时倍率 · 零网络抖动 · Apache-2.0",
                tone: "local",
              },
            ],
            ctaUrl: "belliedmonkey.github.io/utterbench",
          }}
        />
        <Composition
          id="UtterBenchPromoCN16x9"
          component={UtterBenchVideo}
          durationInFrames={270}
          fps={30}
          width={1920}
          height={1080}
          defaultProps={{
            theme: "monograph",
            kicker: "UTTERBENCH · APACHE-2.0 开源实时语音物理基准",
            headline: "静态 WER 掩盖了实时语音崩溃点。",
            subline: "5 大物理赛道实测 9 款本地与云端流式引擎：尾延迟、多口音混说、Deck-30 热词与字幕闪烁。",
            scene2Title: "Deck-30 专业热词命中率实测跃升",
            scene2Subtitle: "纯 CPU 音素重排：+19% 至 +48% 召回提升 · 6.8–14 ms P95 · 0 误触发",
            liftBars: [
              { engine: "ElevenLabs Scribe v2", bare: 58, boosted: 83, delta: "+25%", accent: "#0b57d0" },
              { engine: "Fish Audio v2", bare: 57, boosted: 80, delta: "+23%", accent: "#0b57d0" },
              { engine: "Whisper Turbo Q5", bare: 37, boosted: 78, delta: "+41%", accent: "#0b6e4f" },
              { engine: "Apple Speech (ANE)", bare: 14, boosted: 62, delta: "+48%", accent: "#0b6e4f" },
            ],
            scene3Title: "M2 Pro 端侧实测，正面逼近云端第一。",
            compareCards: [
              {
                label: "云端第一 · Fish Audio v2",
                value: "4.63%",
                detail: "FLEURS 中英日真人语料 MER · 云端榜首",
                tone: "primary",
              },
              {
                label: "本地 M2 Pro · Qwen3-ASR 1.7B",
                value: "5.05%",
                detail: "17.6× 实时速度 · 离线零网络抖动",
                tone: "local",
              },
            ],
            ctaUrl: "开源可复现榜单：belliedmonkey.github.io/utterbench",
          }}
        />
      </Folder>

      <Folder name="EN-Social">
        <Composition
          id="UtterBenchShort9x16"
          component={UtterBenchVideo}
          durationInFrames={270}
          fps={30}
          width={1080}
          height={1920}
          defaultProps={{
            theme: "glass",
            kicker: "UTTERBENCH · APACHE-2.0",
            headline: "Static WER hides real-time failures.",
            subline: "9 live speech engines tested on tail latency, Deck-30 hotwords, flicker, and M2 Pro physics.",
            scene2Title: "Deck-30 Hotword Lift",
            scene2Subtitle: "Pure-CPU phonetic reranking: 6.8–14 ms P95 · Zero prompt echo",
            liftBars: [
              { engine: "ElevenLabs Scribe v2", bare: 58, boosted: 83, delta: "+25%", accent: "#38bdf8" },
              { engine: "Fish Audio v2", bare: 57, boosted: 80, delta: "+23%", accent: "#60a5fa" },
              { engine: "Whisper Turbo Q5", bare: 37, boosted: 78, delta: "+41%", accent: "#34d399" },
              { engine: "Apple Speech (ANE)", bare: 14, boosted: 62, delta: "+48%", accent: "#f472b6" },
            ],
            scene3Title: "On-device rivals cloud #1.",
            compareCards: [
              {
                label: "Cloud #1 · Fish Audio v2",
                value: "4.63%",
                detail: "Human Speech MER · EN / ZH / JA",
                tone: "primary",
              },
              {
                label: "Local M2 Pro · Qwen3-ASR 1.7B",
                value: "5.05%",
                detail: "17.6× RTFx · Zero network jitter",
                tone: "local",
              },
            ],
            ctaUrl: "belliedmonkey.github.io/utterbench",
          }}
        />
        <Composition
          id="UtterBenchPromo16x9"
          component={UtterBenchVideo}
          durationInFrames={270}
          fps={30}
          width={1920}
          height={1080}
          defaultProps={{
            theme: "monograph",
            kicker: "UTTERBENCH · APACHE-2.0",
            headline: "Static WER hides how speech breaks.",
            subline: "9 real local & cloud engines benchmarked on latency, Deck-30 hotwords, and caption flicker.",
            scene2Title: "Deck-30 Hotword Lift",
            scene2Subtitle: "Pure-CPU phonetic reranking: 6.8–14 ms P95 · Zero prompt echo",
            liftBars: [
              { engine: "ElevenLabs Scribe v2", bare: 58, boosted: 83, delta: "+25%", accent: "#0b57d0" },
              { engine: "Fish Audio v2", bare: 57, boosted: 80, delta: "+23%", accent: "#0b57d0" },
              { engine: "Whisper Turbo Q5", bare: 37, boosted: 78, delta: "+41%", accent: "#0b6e4f" },
              { engine: "Apple Speech (ANE)", bare: 14, boosted: 62, delta: "+48%", accent: "#0b6e4f" },
            ],
            scene3Title: "On-device rivals cloud #1.",
            compareCards: [
              {
                label: "Cloud #1 · Fish Audio v2",
                value: "4.63%",
                detail: "Human Speech MER · EN / ZH / JA",
                tone: "primary",
              },
              {
                label: "Local M2 Pro · Qwen3-ASR 1.7B",
                value: "5.05%",
                detail: "17.6× RTFx · Zero network jitter",
                tone: "local",
              },
            ],
            ctaUrl: "belliedmonkey.github.io/utterbench",
          }}
        />
      </Folder>
    </>
  );
};
