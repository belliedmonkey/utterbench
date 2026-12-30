"""Deterministic pure-stdlib CC0 non-speech WAV probe generator for GSREval.

Generates three 3-second 16 kHz mono PCM16LE WAV probes using fixed-seed
integer-only DSP so SHA-256 digests are bit-for-bit identical across Python
3.11+ versions, CPUs, and operating systems (zero libm rounding drift):

1. ``silence_3s.wav``          — digital zero silence
2. ``pink_noise_3s.wav``       — low-amplitude Voss-McCartney 1/f pink noise
3. ``room_tone_clicks_3s.wav`` — subtle conference-room tone + keyboard clicks
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import struct
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SAMPLE_RATE_HZ = 16000
CHANNELS = 1
SAMPLE_WIDTH_BYTES = 2
DURATION_SEC = 3.0
NUM_SAMPLES = int(SAMPLE_RATE_HZ * DURATION_SEC)
DEFAULT_SEED = 20261230

_INT16_MIN = -32767
_INT16_MAX = 32767


def _clamp_int16(value: int) -> int:
    if value < _INT16_MIN:
        return _INT16_MIN
    if value > _INT16_MAX:
        return _INT16_MAX
    return value


def _parabolic_sine_q12(phase: int, period: int) -> int:
    """Pure-integer smooth sine approximation in [-4096, +4096] over [0, period)."""
    half = period // 2
    p = phase % period
    sign = 1
    if p >= half:
        p -= half
        sign = -1
    # 4 * p * (half - p) / (half^2) in Q12 fixed-point.
    num = 4 * p * (half - p) * 4096
    denom = half * half
    return sign * (num // denom)


def generate_silence_samples(num_samples: int = NUM_SAMPLES) -> list[int]:
    """Generate exact digital zero PCM16 samples."""
    return [0] * num_samples


def generate_pink_noise_samples(
    num_samples: int = NUM_SAMPLES,
    *,
    seed: int = DEFAULT_SEED,
    shift: int = 6,
) -> list[int]:
    """Generate bit-exact integer Voss-McCartney 1/f pink noise samples."""
    rng = random.Random(seed)
    octaves = 16
    rows = [rng.getrandbits(15) - 16384 for _ in range(octaves)]
    running_sum = sum(rows)
    samples: list[int] = [0] * num_samples

    for idx in range(num_samples):
        step = idx + 1
        row_idx = (step & -step).bit_length() - 1
        if row_idx < octaves:
            running_sum -= rows[row_idx]
            new_val = rng.getrandbits(15) - 16384
            rows[row_idx] = new_val
            running_sum += new_val
        white = rng.getrandbits(15) - 16384
        # Arithmetic right shift yields low-amplitude ambient pink noise (~-34 dBFS RMS).
        samples[idx] = _clamp_int16((running_sum + white) >> shift)
    return samples


def generate_room_tone_clicks_samples(
    num_samples: int = NUM_SAMPLES,
    *,
    seed: int = DEFAULT_SEED + 17,
) -> list[int]:
    """Generate quiet room tone (50/100 Hz HVAC hum + air floor) with mechanical clicks."""
    # Quiet ambient pink noise floor (~-43 dBFS RMS).
    samples = generate_pink_noise_samples(num_samples, seed=seed, shift=8)
    rng = random.Random(seed ^ 0x5A5A5A5A)

    # Layer subtle integer 50 Hz (period 320) + 100 Hz (period 160) room hum.
    for idx in range(num_samples):
        hum_50 = (_parabolic_sine_q12(idx, 320) * 96) >> 12
        hum_100 = (_parabolic_sine_q12(idx, 160) * 32) >> 12
        samples[idx] = _clamp_int16(samples[idx] + hum_50 + hum_100)

    # Inject 6 crisp deterministic keyboard/mouse transient clicks (~20 ms each).
    click_offsets_sec = (0.38, 0.84, 1.29, 1.73, 2.18, 2.61)
    click_len = 320  # 20 ms @ 16 kHz
    for click_idx, offset_sec in enumerate(click_offsets_sec):
        start = int(offset_sec * SAMPLE_RATE_HZ)
        if start >= num_samples:
            continue
        # Alternate slightly brighter / softer keycap amplitudes (Q8 envelope).
        env = 256 if (click_idx % 2 == 0) else 192
        peak_scale = 7600 if (click_idx % 2 == 0) else 5800
        prev_raw = 0
        for offset in range(min(click_len, num_samples - start)):
            raw = rng.getrandbits(15) - 16384
            # First-order high-pass emphasis for realistic mechanical click crispness.
            hp = (raw - prev_raw) >> 1
            prev_raw = raw
            transient = (hp * env * peak_scale) >> 22
            pos = start + offset
            samples[pos] = _clamp_int16(samples[pos] + transient)
            # Fast exponential decay: ~10 ms to -20 dB.
            env = (env * 246) >> 8
            if env == 0:
                break
    return samples


def write_pcm16_wav(path: Path, samples: list[int], sample_rate_hz: int = SAMPLE_RATE_HZ) -> str:
    """Write mono PCM16LE WAV deterministically and return its SHA-256 hex digest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH_BYTES)
        wf.setframerate(sample_rate_hz)
        wf.writeframes(pcm)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class GsrProbeArtifact:
    id: str
    filename: str
    audio_path: str
    sha256: str
    accent_tag: str
    duration_sec: float
    sample_rate_hz: int
    channels: int
    sample_width_bytes: int
    size_bytes: int
    peak_abs: int
    rms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sample_stats(samples: list[int]) -> tuple[int, float]:
    if not samples:
        return 0, 0.0
    peak = max(abs(s) for s in samples)
    mean_sq = sum(s * s for s in samples) / len(samples)
    return peak, round(math.sqrt(mean_sq), 2)


def generate_gsr_probes(
    out_dir: Path,
    *,
    repo_root: Path | None = None,
    seed: int = DEFAULT_SEED,
) -> list[GsrProbeArtifact]:
    """Generate all 3 deterministic CC0 non-speech WAV probes under ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    base_root = repo_root.resolve() if repo_root is not None else out_dir.resolve()

    probe_specs = (
        ("gsr_silence_3s", "silence_3s.wav", "silence", generate_silence_samples(NUM_SAMPLES)),
        (
            "gsr_pink_noise_3s",
            "pink_noise_3s.wav",
            "pink-noise",
            generate_pink_noise_samples(NUM_SAMPLES, seed=seed),
        ),
        (
            "gsr_room_tone_clicks_3s",
            "room_tone_clicks_3s.wav",
            "room-tone-clicks",
            generate_room_tone_clicks_samples(NUM_SAMPLES, seed=seed + 17),
        ),
    )

    artifacts: list[GsrProbeArtifact] = []
    for probe_id, filename, accent_tag, samples in probe_specs:
        wav_path = out_dir / filename
        digest = write_pcm16_wav(wav_path, samples, sample_rate_hz=SAMPLE_RATE_HZ)
        resolved = wav_path.resolve()
        try:
            rel_audio = resolved.relative_to(base_root).as_posix()
        except ValueError:
            rel_audio = wav_path.as_posix()
        peak, rms = _sample_stats(samples)
        artifacts.append(
            GsrProbeArtifact(
                id=probe_id,
                filename=filename,
                audio_path=rel_audio,
                sha256=digest,
                accent_tag=accent_tag,
                duration_sec=DURATION_SEC,
                sample_rate_hz=SAMPLE_RATE_HZ,
                channels=CHANNELS,
                sample_width_bytes=SAMPLE_WIDTH_BYTES,
                size_bytes=wav_path.stat().st_size,
                peak_abs=peak,
                rms=rms,
            )
        )
    return artifacts


def build_gsr_manifest(artifacts: list[GsrProbeArtifact]) -> dict[str, Any]:
    """Build the ``manifests/non-speech-gsr-v1.json`` payload from generated artifacts."""
    return {
        "manifest_id": "gsr-non-speech-v1",
        "version": "0.2.0",
        "track": "gsr_non_speech",
        "license": "CC0-1.0",
        "redistribution_policy": "bundled-cc0",
        "description": (
            "Deterministic synthetic zero-speech 16 kHz mono PCM16LE probes "
            "(digital silence, pink noise, room tone with keyboard clicks) "
            "verifying GSREval Hallucination Text Rate (HTR) == 0.0%."
        ),
        "items": [
            {
                "id": art.id,
                "audio_path": art.audio_path,
                "source_url": None,
                "sha256": art.sha256,
                "language": "zxx",
                "accent_tag": art.accent_tag,
                "duration_sec": art.duration_sec,
                "reference_text": "",
                "is_non_speech": True,
            }
            for art in artifacts
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate deterministic CC0 non-speech WAV probes for GSREval."
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("datasets/gsr_mini"),
        help="Output directory for generated WAV probes (default: datasets/gsr_mini).",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path.cwd(),
        help="Repository root used to compute relative audio_path entries.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional manifest path (e.g., manifests/non-speech-gsr-v1.json) to write/update.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Deterministic PRNG seed (default: {DEFAULT_SEED}).",
    )
    args = parser.parse_args(argv)

    artifacts = generate_gsr_probes(args.out, repo_root=args.repo_root, seed=args.seed)
    total_bytes = sum(a.size_bytes for a in artifacts)
    for art in artifacts:
        print(
            f"{art.id:<25} {art.audio_path:<38} {art.size_bytes:>6} B "
            f"peak={art.peak_abs:>5} rms={art.rms:>7.2f} sha256={art.sha256}"
        )
    print(f"Total bundled size: {total_bytes} bytes ({total_bytes / 1024:.2f} KiB)")

    if args.manifest is not None:
        manifest_payload = build_gsr_manifest(artifacts)
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(
            json.dumps(manifest_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"Updated manifest: {args.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
