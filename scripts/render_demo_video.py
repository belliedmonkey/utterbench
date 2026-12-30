#!/usr/bin/env python3
"""Render the 30-second 1080p split-screen UtterBench v0.1 demo video with real synchronized audio.

Audio timeline (30.0s total, 16 kHz mono -> AAC 48 kHz):
  0.0s -  2.6s : clean silence lead-in (hook title card)
  2.6s - 17.0s : real Indian-accented Deck-30 biotech clip (biotech_accent_02.wav, 13.88s + 0.5s breath)
 17.0s - 23.6s : real bundled CC0 digital silence probe (datasets/gsr_mini/silence_3s.wav)
 23.6s - 30.0s : clean silence outro (live Apple M2 Pro 5-engine Pareto & CTA)

All transcripts and metrics shown on screen come verbatim from verified M2 Pro runs.
"""

from __future__ import annotations

import argparse
import math
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]

W, H = 1920, 1080
FPS = 30
TOTAL_SEC = 30.0
TOTAL_FRAMES = int(TOTAL_SEC * FPS)

# Palette matching site/styles.css
BG = (11, 14, 20)
PANEL = (19, 24, 35)
PANEL_ALT = (24, 31, 46)
BORDER = (37, 46, 63)
TEXT = (230, 237, 247)
MUTED = (144, 160, 183)
ACCENT = (56, 189, 248)
GOOD = (52, 211, 153)
GOOD_BG = (16, 52, 42)
BAD = (248, 113, 113)
BAD_BG = (66, 22, 28)
WARN = (251, 191, 36)
WARN_BG = (61, 46, 16)


def load_font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont:
    candidates = (
        ["/System/Library/Fonts/SFNSMono.ttf", "/System/Library/Fonts/Menlo.ttc"]
        if mono
        else ["/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc"]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


FONT_TITLE = load_font(62)
FONT_H2 = load_font(38)
FONT_H3 = load_font(27)
FONT_BODY = load_font(24)
FONT_MONO_LG = load_font(26, mono=True)
FONT_MONO = load_font(22, mono=True)
FONT_MONO_SM = load_font(18, mono=True)


def load_wav_envelope(wav_path: Path, bins: int = 200) -> tuple[list[float], float]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)
    samples = struct.unpack(f"<{nframes}h", raw)
    dur = nframes / float(sr)
    step = max(len(samples) // bins, 1)
    env: list[float] = []
    for i in range(0, len(samples), step):
        chunk = samples[i : i + step]
        if not chunk:
            continue
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk)) / 32768.0
        env.append(min(rms * 4.5, 1.0))
    return env[:bins], dur


def draw_rounded_box(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int, int, int],
    fill: tuple[int, int, int],
    outline: tuple[int, int, int] = BORDER,
    radius: int = 18,
    width: int = 2,
) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def measure_pill(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return (bbox[2] - bbox[0]) + 28, (bbox[3] - bbox[1]) + 14


def draw_pill(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    fg: tuple[int, int, int],
    bg: tuple[int, int, int],
    outline: tuple[int, int, int],
    font: ImageFont.FreeTypeFont = FONT_MONO_SM,
) -> int:
    pw, ph = measure_pill(draw, text, font)
    draw.rounded_rectangle((x, y, x + pw, y + ph), radius=10, fill=bg, outline=outline, width=2)
    draw.text((x + 14, y + 5), text, fill=fg, font=font)
    return x + pw


def draw_highlighted_tokens(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    max_w: int,
    tokens: list[tuple[str, str]],
    visible_count: int,
    font: ImageFont.FreeTypeFont = FONT_MONO_LG,
    line_h: int = 60,
) -> None:
    x, y = x0, y0
    for idx, (tok, kind) in enumerate(tokens):
        if idx >= visible_count:
            break
        bbox = draw.textbbox((0, 0), tok, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        pad = 10 if kind != "plain" else 0
        total_w = tw + pad * 2
        if x + total_w > x0 + max_w and x > x0:
            x = x0
            y += line_h
        if kind == "bad":
            draw.rounded_rectangle(
                (x - 2, y - 5, x + tw + pad * 2 - 2, y + th + 11),
                radius=8,
                fill=BAD_BG,
                outline=BAD,
                width=2,
            )
            draw.text((x + pad - 2, y), tok, fill=BAD, font=font)
        elif kind == "good":
            draw.rounded_rectangle(
                (x - 2, y - 5, x + tw + pad * 2 - 2, y + th + 11),
                radius=8,
                fill=GOOD_BG,
                outline=GOOD,
                width=2,
            )
            draw.text((x + pad - 2, y), tok, fill=GOOD, font=font)
        else:
            draw.text((x, y), tok, fill=TEXT, font=font)
        x += total_w + 12


def draw_header(draw: ImageDraw.ImageDraw, t: float, section_label: str) -> None:
    draw.text((64, 34), "UtterBench", fill=TEXT, font=FONT_H2)
    x = draw_pill(draw, 290, 40, "Apache-2.0 · Zero-GPL", ACCENT, PANEL, BORDER)
    draw_pill(draw, x + 14, 40, "Apple M2 Pro · macOS 27.0", MUTED, PANEL, BORDER)
    pw, _ = measure_pill(draw, section_label, FONT_MONO_SM)
    draw_pill(draw, W - 180 - pw, 40, section_label, WARN, WARN_BG, WARN)
    draw.text((W - 154, 43), f"{t:04.1f}s", fill=MUTED, font=FONT_MONO)
    draw.line((64, 96, W - 64, 96), fill=BORDER, width=2)


def draw_waveform(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    w: int,
    h: int,
    env: list[float],
    progress: float,
    label: str,
    color: tuple[int, int, int] = ACCENT,
) -> None:
    draw_rounded_box(draw, (x, y, x + w, y + h), fill=PANEL, outline=BORDER, radius=12)
    draw.text((x + 20, y + 12), label, fill=MUTED, font=FONT_MONO_SM)
    wave_top = y + 42
    wave_h = h - 54
    mid_y = wave_top + wave_h // 2
    n = len(env)
    bar_w = max((w - 40) / max(n, 1), 2.0)
    played_idx = int(progress * n)
    for i, amp in enumerate(env):
        bx = int(x + 20 + i * bar_w)
        bh = max(int(amp * (wave_h * 0.45)), 2)
        c = color if i <= played_idx else (52, 65, 86)
        draw.rectangle((bx, mid_y - bh, bx + max(int(bar_w) - 2, 1), mid_y + bh), fill=c)


# Verbatim real Apple M2 Pro transcripts for Indian-accented biotech_accent_02.wav (10 target terms)
LEFT_TOKENS = [
    ("Before", "plain"), ("finalizing", "plain"), ("the", "plain"), ("phase 2", "plain"),
    ("semaglue died", "bad"), ("and", "plain"), ("tersepatide", "bad"), ("cohort", "plain"),
    ("in", "plain"), ("EMEA,", "good"), ("please", "plain"), ("reconcile", "plain"),
    ("the", "plain"), ("FHIRHL 7", "bad"), ("telemetry", "plain"), ("in", "plain"),
    ("snowflake", "good"), ("and", "plain"), ("trigger", "plain"), ("the", "plain"),
    ("pie Torch,", "bad"), ("FSDP", "good"), ("checkpoint", "plain"), ("via", "plain"),
    ("reserve", "bad"), ("on", "plain"), ("Q1 needs.", "bad"),
]
RIGHT_TOKENS = [
    ("Before", "plain"), ("finalizing", "plain"), ("the", "plain"), ("phase 2", "plain"),
    ("Semaglutide", "good"), ("and", "plain"), ("Tirzepatide", "good"), ("cohort", "plain"),
    ("in", "plain"), ("EMEA,", "good"), ("please", "plain"), ("reconcile", "plain"),
    ("the", "plain"), ("FHIR HL7", "good"), ("telemetry", "plain"), ("in", "plain"),
    ("Snowflake", "good"), ("and", "plain"), ("trigger", "plain"), ("the", "plain"),
    ("PyTorch,", "good"), ("FSDP", "good"), ("checkpoint", "plain"), ("via", "plain"),
    ("Ray Serve", "good"), ("on", "plain"), ("Q1 needs.", "bad"),
]


def render_frame(frame_idx: int, biotech_env: list[float], biotech_dur: float) -> Image.Image:
    t = frame_idx / float(FPS)
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)

    # Progress bar along bottom edge
    draw.rectangle((0, H - 6, int((t / TOTAL_SEC) * W), H), fill=ACCENT)

    # ---------------- Scene 1: 0.0s - 2.6s Hook Card ----------------
    if t < 2.6:
        top_pill = "OPEN BENCHMARK · REAL APPLE M2 PRO MEASUREMENTS"
        pw, _ = measure_pill(draw, top_pill, FONT_MONO_SM)
        draw_pill(draw, (W - pw) // 2, 210, top_pill, ACCENT, PANEL, ACCENT)

        lines = [
            "Same MacBook Pro.",
            "30 Slide Terms. 3 Seconds of Silence.",
        ]
        y = 304
        for ln in lines:
            bbox = draw.textbbox((0, 0), ln, font=FONT_TITLE)
            draw.text(((W - (bbox[2] - bbox[0])) // 2, y), ln, fill=TEXT, font=FONT_TITLE)
            y += 88
        sub = 'Watch 5 "solved" local ASR models face accented jargon & raw silence.'
        bbox = draw.textbbox((0, 0), sub, font=FONT_H2)
        draw.text(((W - (bbox[2] - bbox[0])) // 2, 534), sub, fill=MUTED, font=FONT_H2)

        tags = [
            "Apple SpeechAnalyzer",
            "Parakeet TDT v3",
            "Whisper v3 Turbo",
            "Qwen3-ASR 0.6B MLX",
            "Qwen3-ASR 1.7B MLX",
        ]
        gap = 18
        total_tags_w = sum(measure_pill(draw, tg, FONT_MONO_SM)[0] for tg in tags) + gap * (len(tags) - 1)
        tx = (W - total_tags_w) // 2
        for tg in tags:
            tx = draw_pill(draw, tx, 660, tg, TEXT, PANEL, BORDER, FONT_MONO_SM) + gap

        foot = "github.com/belliedmonkey/utterbench  ·  belliedmonkey.github.io/utterbench"
        bbox = draw.textbbox((0, 0), foot, font=FONT_MONO)
        draw.text(((W - (bbox[2] - bbox[0])) // 2, 920), foot, fill=ACCENT, font=FONT_MONO)
        return img

    # ---------------- Scene 2: 2.6s - 17.0s Real Audio Split-Screen ----------------
    if t < 17.0:
        draw_header(draw, t, "TRACK 3 · DECK-30 HOTWORDS")
        local_t = t - 2.6
        prog = min(max(local_t / max(biotech_dur, 1.0), 0.0), 1.0)
        vis_l = min(len(LEFT_TOKENS), max(1, int(prog * (len(LEFT_TOKENS) + 1))))
        vis_r = min(len(RIGHT_TOKENS), max(1, int(prog * (len(RIGHT_TOKENS) + 1))))

        hits_l = sum(1 for _tok, k in LEFT_TOKENS[:vis_l] if k == "good")
        hits_r = sum(
            (2 if tok == "FHIR HL7" else 1)
            for tok, k in RIGHT_TOKENS[:vis_r]
            if k == "good"
        )

        draw.text(
            (64, 114),
            "Live 16 kHz Indian-Accented Clip (10 Target Domain Terms + 20 Distractors = 30 Hotwords)",
            fill=MUTED,
            font=FONT_BODY,
        )

        # Left Panel
        draw_rounded_box(draw, (64, 162, 936, 822), fill=PANEL, outline=BAD, radius=18)
        draw.text((96, 186), "Apple SpeechAnalyzer (Bare / Native Hotwords)", fill=TEXT, font=FONT_H3)
        x_end = draw_pill(draw, 96, 232, "Native contextualStrings: +0.0%", BAD, BAD_BG, BAD)
        draw_pill(draw, x_end + 18, 232, f"Hits: {hits_l} / 10", BAD, BAD_BG, BAD)
        draw.line((96, 288, 904, 288), fill=BORDER, width=2)
        draw_highlighted_tokens(draw, 96, 316, 790, LEFT_TOKENS, vis_l, line_h=60)
        draw.text(
            (96, 766),
            "10-case Deck-30 aggregate: 14.0% → 14.0% (+0.00%)",
            fill=BAD,
            font=FONT_MONO_SM,
        )

        # Right Panel
        draw_rounded_box(draw, (984, 162, 1856, 822), fill=PANEL, outline=GOOD, radius=18)
        draw.text((1016, 186), "+ UtterBench Phonetic Rerank (CPU, Apache-2.0)", fill=TEXT, font=FONT_H3)
        x_end_r = draw_pill(draw, 1016, 232, "+5.5 ms CPU · 0 False Positives", GOOD, GOOD_BG, GOOD)
        draw_pill(draw, x_end_r + 18, 232, f"Hits: {hits_r} / 10", GOOD, GOOD_BG, GOOD)
        draw.line((1016, 288, 1824, 288), fill=BORDER, width=2)
        draw_highlighted_tokens(draw, 1016, 316, 790, RIGHT_TOKENS, vis_r, line_h=60)
        draw.text(
            (1016, 766),
            "10-case Deck-30 aggregate: 14.0% → 62.0% (+48.0% · +6.75 ms)",
            fill=GOOD,
            font=FONT_MONO_SM,
        )

        # Clean synchronized waveform strip with non-overlapping title header
        draw_waveform(
            draw,
            64,
            850,
            W - 128,
            162,
            biotech_env,
            prog,
            label="LIVE AUDIO INPUT · 16 kHz PCM16LE (en_IN accent)",
            color=ACCENT,
        )
        return img

    # ---------------- Scene 3: 17.0s - 23.6s Raw Silence Hallucination Trap ----------------
    if t < 23.6:
        draw_header(draw, t, "GSREVAL · 3s PURE DIGITAL SILENCE")
        local_t = t - 17.0

        draw.text(
            (64, 118),
            "Feed 3.0s of pure digital silence (0.0 dBFS, no upstream VAD) to all 5 local engines:",
            fill=TEXT,
            font=FONT_H3,
        )

        draw_rounded_box(draw, (64, 174, W - 64, 260), fill=PANEL, outline=BORDER, radius=12)
        draw.text(
            (90, 188),
            "datasets/gsr_mini/silence_3s.wav  (all-zero PCM16LE · SHA-256 verified)",
            fill=MUTED,
            font=FONT_MONO_SM,
        )
        scan_x = int(90 + min(local_t / 3.0, 1.0) * (W - 180))
        draw.line((90, 234, W - 90, 234), fill=(52, 65, 86), width=4)
        draw.line((90, 234, scan_x, 234), fill=ACCENT, width=4)

        rows = [
            ("Whisper Large v3 Turbo Q5", "MIT · Metal", 'HALLUCINATION:  "you"', "100% HTR · FAIL", False, 0.9),
            ("Qwen3-ASR 0.6B-4bit (MLX)", "Apache-2.0 · MLX", 'HALLUCINATION:  "The."', "100% HTR · FAIL", False, 1.4),
            ("Qwen3-ASR 1.7B-8bit (MLX)", "Apache-2.0 · MLX", 'HALLUCINATION:  "Okay."', "100% HTR · FAIL", False, 1.9),
            ("Parakeet TDT 0.6B v3 Q8", "CC-BY-4.0 · Metal", '""  (empty — zero hallucination)', "0.0% HTR · PASS", True, 2.4),
            ("Apple SpeechAnalyzer", "macOS 27 · ANE · 7.3 MB", '""  (empty — zero hallucination)', "0.0% HTR · PASS", True, 2.8),
        ]

        ry = 296
        for name, sub, out_txt, badge, passed, reveal_at in rows:
            shown = local_t >= reveal_at
            border_c = (GOOD if passed else BAD) if shown else BORDER
            draw_rounded_box(draw, (64, ry, W - 64, ry + 114), fill=PANEL, outline=border_c, radius=14)
            draw.text((96, ry + 20), name, fill=TEXT, font=FONT_H3)
            draw.text((96, ry + 62), sub, fill=MUTED, font=FONT_MONO_SM)
            if shown:
                fg = GOOD if passed else BAD
                bg = GOOD_BG if passed else BAD_BG
                draw.text((620, ry + 38), out_txt, fill=fg, font=FONT_MONO_LG)
                bw, _ = measure_pill(draw, badge, FONT_MONO_SM)
                draw_pill(draw, W - 96 - bw, ry + 36, badge, fg, bg, fg, FONT_MONO_SM)
            else:
                draw.text((620, ry + 40), "listening to digital silence...", fill=MUTED, font=FONT_MONO)
            ry += 132

        draw.text(
            (64, 980),
            "Takeaway: Never wire an autoregressive ASR straight to a mic without a hard VAD gate.",
            fill=WARN,
            font=FONT_BODY,
        )
        return img

    # ---------------- Scene 4: 23.6s - 30.0s M2 Pro 5-Engine Pareto & CTA ----------------
    draw_header(draw, t, "APPLE M2 PRO · FULL MATRIX")
    draw.text(
        (64, 118),
        "5 On-Device Engines on Apple M2 Pro (FLEURS Human Speech + 10-Case Deck-30 + GSREval)",
        fill=TEXT,
        font=FONT_H3,
    )

    # Left: Real results table
    draw_rounded_box(draw, (64, 174, 1168, 822), fill=PANEL, outline=BORDER, radius=16)
    headers = [("Engine", 90), ("FLEURS MER", 455), ("Deck-30 +Phonetic", 645), ("RTFx", 910), ("GSR", 1030)]
    for htxt, hx in headers:
        draw.text((hx, 200), htxt, fill=MUTED, font=FONT_MONO_SM)
    draw.line((86, 240, 1144, 240), fill=BORDER, width=2)

    table_rows = [
        ("Qwen3-ASR 1.7B MLX", "5.05%", "51% → 77% (+26%)", "17.6×", "FAIL", False),
        ("Whisper v3 Turbo Q5", "6.51%", "37% → 78% (+41%)", "7.8×", "FAIL", False),
        ("Parakeet TDT v3 (EN)", "7.60%", "36% → 71% (+36%)", "13.0×", "PASS", True),
        ("Qwen3-ASR 0.6B MLX", "7.61%", "32% → 71% (+39%)", "41.6×", "FAIL", False),
        ("Apple SpeechAnalyzer", "9.16%", "14% → 62% (+48%)", "32.9×", "PASS", True),
    ]
    ty = 272
    for eng, mer, d30, rtfx, gsr_lbl, gsr_ok in table_rows:
        draw.text((90, ty + 8), eng, fill=TEXT, font=FONT_MONO)
        draw.text((455, ty + 8), mer, fill=ACCENT, font=FONT_MONO)
        draw.text((645, ty + 8), d30, fill=GOOD, font=FONT_MONO)
        draw.text((910, ty + 8), rtfx, fill=TEXT, font=FONT_MONO)
        draw_pill(
            draw,
            1030,
            ty + 2,
            gsr_lbl,
            GOOD if gsr_ok else BAD,
            GOOD_BG if gsr_ok else BAD_BG,
            GOOD if gsr_ok else BAD,
        )
        ty += 104

    # Right: Collision-free Pareto Scatter Plot (RTFx vs Deck-30 Recall %)
    px0, py0, px1, py1 = 1200, 174, 1856, 822
    draw_rounded_box(draw, (px0, py0, px1, py1), fill=PANEL, outline=BORDER, radius=16)
    draw.text((px0 + 28, py0 + 22), "Speed (RTFx) vs Deck-30 Recall", fill=TEXT, font=FONT_H3)

    gx0, gy0, gx1, gy1 = px0 + 80, py0 + 96, px1 - 42, py1 - 88
    # Light grid lines
    for y_tick in (60, 70, 80):
        gy = int(gy1 - ((y_tick - 54.0) / 30.0) * (gy1 - gy0))
        draw.line((gx0, gy, gx1, gy), fill=(30, 38, 54), width=1)
        draw.text((px0 + 24, gy - 10), f"{y_tick}%", fill=MUTED, font=FONT_MONO_SM)
    for x_tick in (10, 20, 30, 40):
        gx = int(gx0 + (x_tick / 46.0) * (gx1 - gx0))
        draw.line((gx, gy0, gx, gy1), fill=(30, 38, 54), width=1)
        draw.text((gx - 18, gy1 + 10), f"{x_tick}x", fill=MUTED, font=FONT_MONO_SM)

    draw.line((gx0, gy1, gx1, gy1), fill=MUTED, width=2)
    draw.line((gx0, gy0, gx0, gy1), fill=MUTED, width=2)
    draw.text((gx0 + 135, gy1 + 42), "Throughput (RTFx, higher →)", fill=MUTED, font=FONT_MONO_SM)

    # Explicit collision-free label offsets (dx, dy) per engine
    pts = [
        ("Whisper Turbo (78%)", 7.80, 78.0, WARN, 16, -42),
        ("Qwen3 1.7B (77%)", 17.58, 77.0, WARN, 18, 12),
        ("Parakeet v3 (71%)", 13.01, 71.4, GOOD, 18, 10),
        ("Qwen3 0.6B (71%)", 41.57, 71.0, ACCENT, -210, -40),
        ("Apple Speech (62%)", 32.85, 62.0, GOOD, -215, 16),
    ]
    for label, x_val, y_val, col, dx, dy in pts:
        cx = int(gx0 + (x_val / 46.0) * (gx1 - gx0))
        cy = int(gy1 - ((y_val - 54.0) / 30.0) * (gy1 - gy0))
        lx, ly = cx + dx, cy + dy
        # Subtle leader line to center of point
        draw.line((cx, cy, lx + (180 if dx < 0 else 0), ly + 10), fill=(72, 86, 110), width=1)
        draw.ellipse((cx - 11, cy - 11, cx + 11, cy + 11), fill=col, outline=TEXT, width=2)
        draw.text((lx, ly), label, fill=TEXT, font=FONT_MONO_SM)

    # Bottom CTA bar
    draw_rounded_box(draw, (64, 860, W - 64, 1004), fill=PANEL_ALT, outline=ACCENT, radius=16)
    draw.text(
        (100, 888),
        "Live Interactive Leaderboard:  https://belliedmonkey.github.io/utterbench/",
        fill=ACCENT,
        font=FONT_H3,
    )
    draw.text(
        (100, 942),
        "Open Source (Apache-2.0 · 5-Min Adapter PRs):  https://github.com/belliedmonkey/utterbench",
        fill=TEXT,
        font=FONT_MONO,
    )
    return img


def build_audio_track(biotech_wav: Path, silence_wav: Path, out_wav: Path) -> None:
    sr = 16000
    total_samples = int(TOTAL_SEC * sr)
    buf = bytearray(total_samples * 2)

    def overlay(src: Path, start_sec: float, max_sec: float) -> None:
        with wave.open(str(src), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        max_bytes = int(max_sec * sr) * 2
        piece = raw[:max_bytes]
        offset = int(start_sec * sr) * 2
        end = min(offset + len(piece), len(buf))
        buf[offset:end] = piece[: end - offset]

    overlay(biotech_wav, 2.6, 14.0)
    overlay(silence_wav, 17.0, 3.0)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(buf))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--biotech-wav",
        type=Path,
        default=Path("/tmp/utterbench-bench-data/deck30/biotech_accent_02.wav"),
    )
    ap.add_argument(
        "--silence-wav",
        type=Path,
        default=REPO_ROOT / "datasets/gsr_mini/silence_3s.wav",
    )
    ap.add_argument(
        "--out-mp4",
        type=Path,
        default=REPO_ROOT / "docs/media/utterbench-v0.1-demo-30s.mp4",
    )
    ap.add_argument(
        "--out-gif",
        type=Path,
        default=REPO_ROOT / "docs/media/utterbench-v0.1-preview.gif",
    )
    args = ap.parse_args()

    biotech_env, biotech_dur = load_wav_envelope(args.biotech_wav, bins=200)
    args.out_mp4.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="utterbench-vid-") as tmp:
        tmp_dir = Path(tmp)
        audio_wav = tmp_dir / "track_30s.wav"
        build_audio_track(args.biotech_wav, args.silence_wav, audio_wav)

        ffmpeg_cmd = [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{W}x{H}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-i",
            str(audio_wav),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-shortest",
            "-movflags",
            "+faststart",
            str(args.out_mp4),
        ]
        proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None
        for idx in range(TOTAL_FRAMES):
            frame = render_frame(idx, biotech_env, biotech_dur)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg exited with {rc}")

        palette = tmp_dir / "palette.png"
        vf_base = "fps=6,scale=960:-1:flags=lanczos"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(args.out_mp4), "-vf", f"{vf_base},palettegen=max_colors=128", str(palette)],
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(args.out_mp4),
                "-i",
                str(palette),
                "-lavfi",
                f"{vf_base} [x]; [x][1:v] paletteuse=dither=bayer:bayer_scale=3",
                str(args.out_gif),
            ],
            check=True,
        )

    print(f"Rendered MP4: {args.out_mp4} ({args.out_mp4.stat().st_size / 1024:.1f} KiB)")
    print(f"Rendered GIF: {args.out_gif} ({args.out_gif.stat().st_size / 1024:.1f} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
