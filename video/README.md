# UtterBench Remotion Video Studio (`video/`)

Code-driven, parameterized SNS promo video templates for UtterBench (isolated from the zero-dependency Python benchmark core).

## Compositions

| Composition ID | Aspect | Theme | Target Channel |
|---|---|---|---|
| `UtterBenchShortCN9x16` | `1080×1920` (9:16) | Atmospheric Glass | 小红书 / 抖音 / 视频号 |
| `UtterBenchPromoCN16x9` | `1920×1080` (16:9) | Acoustic Monograph | B站 / YouTube / X 中文 |
| `UtterBenchShort9x16` | `1080×1920` (9:16) | Atmospheric Glass | Shorts / Reels / TikTok |
| `UtterBenchPromo16x9` | `1920×1080` (16:9) | Acoustic Monograph | X / YouTube / GitHub |

## Usage

```bash
cd video
npm install

# Launch interactive Remotion Studio preview
npm run dev

# Batch-render Chinese 9:16 + 16:9 MP4s into video/out/
npm run render:cn

# Render custom copy from any JSON props file
npx remotion render UtterBenchShortCN9x16 out/custom.mp4 --props=./props/cn-xhs-9x16.json --is-production=false
```
