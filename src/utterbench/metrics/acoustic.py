"""Wave 2: Acoustic Degradation, Telephony Codec & Packet-Loss Physics Evaluator.

Pure Python stdlib DSP (zero-GPL, zero external audio libraries) implementing deterministic,
physically calibrated 16 kHz mono PCM16LE degradations:
  1. `clean`             — Active-RMS normalized baseline (-20 dBFS).
  2. `telephony_8k_ulaw` — 300–3400 Hz 4th-order Butterworth biquad bandpass + 16k -> 8k -> 16k
                           decimation/interpolation + exact ITU-T G.711 μ-law (μ = 255) 8-bit companding.
  3. `room_reverb`       — Conference-room multi-tap early reflections + Schroeder comb/allpass
                           late tail (RT60 ≈ 0.65 s, ~45% wet mix, RMS-matched to baseline).
  4. `babble_10db`       — Calibrated +10 dB active-RMS SNR speech-shaped multi-talker babble noise.
  5. `babble_3db`        — Calibrated +3 dB active-RMS SNR speech-shaped multi-talker babble noise.
  6. `packet_loss_10pct` — Deterministic 10% WebRTC/VoIP burst packet loss (40 ms dropout frames
                           with 3 ms micro-ramps to prevent artificial DC click impulses).
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import asdict, dataclass
from typing import Any, Literal

from utterbench.metrics.accuracy import (
    _CJK_NUM_SPAN_RE,
    _parse_cjk_number,
    evaluate_layer1_hard_defects,
    extract_canonical_numbers,
    mixed_error_rate,
)
from utterbench.metrics.overlap import (
    active_rms,
    canonicalize_numbers_for_mer,
    normalize_stem_rms,
)
from utterbench.metrics.text_norm import normalize_text

SAMPLE_RATE_HZ = 16000
TARGET_ACTIVE_RMS = 3200.0
DEFAULT_LEAD_SAMPLES = 1600   # 100 ms
DEFAULT_TAIL_SAMPLES = 6400   # 400 ms

ACOUSTIC_CONDITIONS: tuple[AcousticCondition, ...] = (
    "clean",
    "telephony_8k_ulaw",
    "room_reverb",
    "babble_10db",
    "babble_3db",
    "packet_loss_10pct",
)

AcousticCondition = Literal[
    "clean",
    "telephony_8k_ulaw",
    "room_reverb",
    "babble_10db",
    "babble_3db",
    "packet_loss_10pct",
]

AcousticOutcome = Literal[
    "ROBUST_CLEAN",
    "MILD_DRIFT",
    "DEGRADED",
    "ACOUSTIC_COLLAPSE",
]


@dataclass(frozen=True)
class AcousticCase:
    id: str
    category: str
    language: str
    reference_text: str
    anchor_numbers: tuple[str, ...]
    anchor_terms: tuple[str, ...]
    voice: str = "Samantha"
    locale: str = "en_US"


@dataclass(frozen=True)
class AcousticDecision:
    case_id: str
    category: str
    language: str
    condition: AcousticCondition
    outcome: AcousticOutcome
    mer_pct: float
    anchor_hits: int
    anchor_total: int
    anchor_retention_pct: float
    layer1_passed: bool
    final_transcript: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------- Pure-Python Stdlib DSP Primitives ----------------


def _clamp_pcm16(val: float) -> int:
    iv = int(round(val))
    if iv > 32767:
        return 32767
    if iv < -32768:
        return -32768
    return iv


def _rms_float(samples: list[float]) -> float:
    if not samples:
        return 0.0
    return math.sqrt(sum(x * x for x in samples) / float(len(samples)))


def _biquad_coeffs(
    kind: Literal["lowpass", "highpass"],
    fc_hz: float,
    sr: int = SAMPLE_RATE_HZ,
    q: float = 0.7071067811865476,
) -> tuple[float, float, float, float, float]:
    """Compute RBJ cookbook 2nd-order Butterworth biquad coefficients (b0, b1, b2, a1, a2)."""
    w0 = 2.0 * math.pi * (fc_hz / float(sr))
    cw = math.cos(w0)
    sw = math.sin(w0)
    alpha = sw / (2.0 * q)

    if kind == "lowpass":
        b0 = (1.0 - cw) * 0.5
        b1 = 1.0 - cw
        b2 = (1.0 - cw) * 0.5
    else:
        b0 = (1.0 + cw) * 0.5
        b1 = -(1.0 + cw)
        b2 = (1.0 + cw) * 0.5

    a0 = 1.0 + alpha
    a1 = -2.0 * cw
    a2 = 1.0 - alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def _apply_biquad(
    samples: list[float],
    coeffs: tuple[float, float, float, float, float],
) -> list[float]:
    """Apply a Direct Form II Transposed biquad IIR filter."""
    b0, b1, b2, a1, a2 = coeffs
    z1 = 0.0
    z2 = 0.0
    out = [0.0] * len(samples)
    for i, x in enumerate(samples):
        y = b0 * x + z1
        z1 = b1 * x - a1 * y + z2
        z2 = b2 * x - a2 * y
        out[i] = y
    return out


def _bandpass_300_3400(samples: list[float], sr: int = SAMPLE_RATE_HZ) -> list[float]:
    """4th-order Butterworth PSTN telephony bandpass (300–3400 Hz)."""
    hp = _biquad_coeffs("highpass", 300.0, sr=sr)
    lp = _biquad_coeffs("lowpass", 3400.0, sr=sr)
    y = _apply_biquad(samples, hp)
    y = _apply_biquad(y, hp)
    y = _apply_biquad(y, lp)
    y = _apply_biquad(y, lp)
    return y


# ---------------- Exact ITU-T G.711 μ-law (μ = 255) Codec ----------------

_ULAW_BIAS = 0x84   # 132
_ULAW_CLIP = 32635


def ulaw_encode_sample(pcm16: int) -> int:
    """Encode a single 16-bit signed linear PCM sample to ITU-T G.711 μ-law (8-bit, μ=255)."""
    if pcm16 < 0:
        sign = 0x80
        mag = -pcm16
    else:
        sign = 0x00
        mag = pcm16
    if mag > _ULAW_CLIP:
        mag = _ULAW_CLIP
    mag += _ULAW_BIAS

    exponent = mag.bit_length() - 8
    if exponent < 0:
        exponent = 0
    elif exponent > 7:
        exponent = 7
    mantissa = (mag >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa)) & 0xFF


def ulaw_decode_sample(code: int) -> int:
    """Decode a single ITU-T G.711 μ-law byte (0..255) back to 16-bit signed linear PCM."""
    u = (~code) & 0xFF
    sign = u & 0x80
    exponent = (u >> 4) & 0x07
    mantissa = u & 0x0F
    t = ((mantissa << 3) + _ULAW_BIAS) << exponent
    mag = t - _ULAW_BIAS
    return -mag if sign else mag


def apply_telephony_8k_ulaw(
    samples: list[int],
    sr: int = SAMPLE_RATE_HZ,
    target_rms: float = TARGET_ACTIVE_RMS,
) -> tuple[list[int], dict[str, Any]]:
    """True PSTN/VoIP telephony chain: 300–3400 Hz bandpass -> 8 kHz -> G.711 μ-law -> 16 kHz."""
    if not samples:
        return [], {"codec": "g711_ulaw_8k"}

    base = normalize_stem_rms(samples, target_rms=target_rms)
    x_f = [float(s) for s in base]

    # 1. Anti-aliasing & PSTN 300–3400 Hz passband filter
    bp = _bandpass_300_3400(x_f, sr=sr)

    # 2. Decimate 16 kHz -> 8 kHz
    decimated_8k = [_clamp_pcm16(bp[i]) for i in range(0, len(bp), 2)]

    # 3. Exact ITU-T G.711 μ-law 8-bit encode -> decode
    ulaw_bytes = [ulaw_encode_sample(s) for s in decimated_8k]
    decoded_8k = [ulaw_decode_sample(b) for b in ulaw_bytes]

    # 4. Interpolate 8 kHz -> 16 kHz via 2x zero-stuffing + 4th-order 3400 Hz image-rejection LPF
    n_out = len(base)
    upsampled = [0.0] * n_out
    for i, val in enumerate(decoded_8k):
        idx = i * 2
        if idx < n_out:
            upsampled[idx] = float(val) * 2.0

    lp = _biquad_coeffs("lowpass", 3400.0, sr=sr)
    recon = _apply_biquad(_apply_biquad(upsampled, lp), lp)

    # RMS-match back to baseline so acoustic degradation is purely spectral + quantization
    recon_pcm = normalize_stem_rms([_clamp_pcm16(v) for v in recon], target_rms=target_rms)
    return recon_pcm, {
        "codec": "g711_ulaw_8k",
        "passband_hz": [300, 3400],
        "unique_ulaw_levels": len(set(ulaw_bytes)),
        "rms_in": round(active_rms(base), 1),
        "rms_out": round(active_rms(recon_pcm), 1),
    }


# ---------------- Conference-Room Schroeder Reverb (RT60 ≈ 0.65 s) ----------------


def apply_room_reverb(
    samples: list[int],
    sr: int = SAMPLE_RATE_HZ,
    rt60_sec: float = 0.65,
    wet_mix: float = 0.45,
    target_rms: float = TARGET_ACTIVE_RMS,
) -> tuple[list[int], dict[str, Any]]:
    """Simulate far-field conference-room acoustics with early reflections + Schroeder late tail."""
    if not samples:
        return [], {"rt60_sec": rt60_sec, "wet_mix": wet_mix}

    base = normalize_stem_rms(samples, target_rms=target_rms)
    dry_rms = active_rms(base)

    # Append 0.55 s tail so late reverberation decays naturally
    tail_pad = int(sr * 0.55)
    n_total = len(base) + tail_pad
    x = [float(s) for s in base] + [0.0] * tail_pad

    # 1. Early reflections (non-harmonic prime-spaced delays modeling desk/walls/ceiling)
    early_taps_ms = (
        (7.3, 0.42),
        (13.1, -0.34),
        (19.7, 0.28),
        (27.4, -0.23),
        (36.8, 0.19),
        (47.2, -0.15),
        (59.5, 0.12),
        (73.1, -0.09),
    )
    early = [0.0] * n_total
    for delay_ms, gain in early_taps_ms:
        d = max(1, int(round(delay_ms * sr / 1000.0)))
        for i in range(d, n_total):
            early[i] += gain * x[i - d]

    # 2. Schroeder late reverb: 4 damped feedback comb filters -> 2 series allpass diffusers
    comb_delays = (475, 593, 659, 699)  # mutually prime (~29.7 to 43.7 ms @ 16 kHz)
    damp = 0.22  # gentle high-frequency air/wall absorption inside feedback loop
    late = [0.0] * n_total
    for d in comb_delays:
        g = 10.0 ** (-3.0 * float(d) / (rt60_sec * float(sr)))
        buf = [0.0] * d
        lp_state = 0.0
        idx = 0
        for i in range(n_total):
            delayed = buf[idx]
            lp_state = (1.0 - damp) * delayed + damp * lp_state
            buf[idx] = x[i] + g * lp_state
            late[i] += delayed * 0.25
            idx += 1
            if idx == d:
                idx = 0

    for d, g_ap in ((79, 0.7), (29, 0.7)):
        buf = [0.0] * d
        idx = 0
        nxt = [0.0] * n_total
        for i in range(n_total):
            delayed = buf[idx]
            inp = late[i]
            v = inp + g_ap * delayed
            buf[idx] = v
            nxt[i] = delayed - g_ap * v
            idx += 1
            if idx == d:
                idx = 0
        late = nxt

    wet = [early[i] + late[i] for i in range(n_total)]
    # Match wet energy over the speech body to dry active RMS so wet_mix=0.45 is physically calibrated
    wet_body_rms = _rms_float(wet[: len(base)])
    wet_scale = (dry_rms / wet_body_rms) if wet_body_rms > 1e-6 else 0.0

    dry_w = 1.0 - wet_mix
    combined = [dry_w * x[i] + wet_mix * wet_scale * wet[i] for i in range(n_total)]

    # Normalize combined output RMS back to baseline without clipping
    comb_pcm = normalize_stem_rms([_clamp_pcm16(v) for v in combined], target_rms=target_rms)
    return comb_pcm, {
        "rt60_sec": rt60_sec,
        "wet_mix": wet_mix,
        "rms_in": round(dry_rms, 1),
        "rms_out": round(active_rms(comb_pcm), 1),
    }


# ---------------- Calibrated Speech-Shaped Babble Noise ----------------


def _generate_speech_shaped_babble(length: int, seed: int, sr: int = SAMPLE_RATE_HZ) -> list[float]:
    """Generate deterministic speech-envelope-modulated pink babble noise (zero external deps)."""
    rng = random.Random(seed)
    # 1. Paul Kellet 7-pole pink noise approximation (-3 dB/octave)
    pink = [0.0] * length
    b0 = b1 = b2 = b3 = b4 = b5 = b6 = 0.0
    for i in range(length):
        white = rng.uniform(-1.0, 1.0)
        b0 = 0.99886 * b0 + white * 0.0555179
        b1 = 0.99332 * b1 + white * 0.0750759
        b2 = 0.96900 * b2 + white * 0.1538520
        b3 = 0.86650 * b3 + white * 0.3104856
        b4 = 0.55000 * b4 + white * 0.5329522
        b5 = -0.7616 * b5 - white * 0.0168980
        pink[i] = b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362
        b6 = white * 0.115926

    # 2. Shape to Long-Term Average Speech Spectrum (LTASS: 180–4200 Hz)
    hp = _biquad_coeffs("highpass", 180.0, sr=sr)
    lp = _biquad_coeffs("lowpass", 4200.0, sr=sr)
    shaped = _apply_biquad(_apply_biquad(pink, hp), lp)

    # 3. Modulate with 4 overlapping syllabic speech envelopes (3–7 Hz) to emulate multi-talker babble
    mod_rates = (3.1, 4.3, 5.7, 6.9)
    phases = [rng.uniform(0.0, 2.0 * math.pi) for _ in mod_rates]
    two_pi_inv_sr = 2.0 * math.pi / float(sr)
    out = [0.0] * length
    for i in range(length):
        t = i * two_pi_inv_sr
        env = 0.0
        for rate, ph in zip(mod_rates, phases, strict=True):
            env += 0.5 + 0.5 * math.sin(rate * t + ph)
        # Keep envelope smoothly bounded in [0.45, 1.15] so babble sounds dense yet syllabic
        out[i] = shaped[i] * (0.45 + 0.175 * env)
    return out


def apply_babble_snr(
    samples: list[int],
    snr_db: float,
    *,
    seed: int = 20261231,
    lead_samples: int = DEFAULT_LEAD_SAMPLES,
    tail_samples: int = DEFAULT_TAIL_SAMPLES,
    sr: int = SAMPLE_RATE_HZ,
    target_rms: float = TARGET_ACTIVE_RMS,
) -> tuple[list[int], dict[str, Any]]:
    """Mix speech-shaped babble noise at an exact calibrated active-RMS SNR (dB)."""
    if not samples:
        return [], {"target_snr_db": snr_db, "achieved_snr_db": None}

    base = normalize_stem_rms(samples, target_rms=target_rms)
    rms_speech = active_rms(base)
    if rms_speech <= 1e-6:
        return [0] * lead_samples + list(base) + [0] * tail_samples, {
            "target_snr_db": snr_db,
            "achieved_snr_db": None,
        }

    total_len = lead_samples + len(base) + tail_samples
    babble = _generate_speech_shaped_babble(total_len, seed=seed, sr=sr)

    # Calibrate noise RMS over the exact speech span against active_rms(speech)
    noise_span = babble[lead_samples : lead_samples + len(base)]
    rms_noise_raw = _rms_float(noise_span)
    target_noise_rms = rms_speech / (10.0 ** (float(snr_db) / 20.0))
    gain = (target_noise_rms / rms_noise_raw) if rms_noise_raw > 1e-9 else 0.0

    scaled_noise = [v * gain for v in babble]
    mixed_f = list(scaled_noise)
    for i, s in enumerate(base):
        mixed_f[lead_samples + i] += float(s)

    # Uniformly scale if peak exceeds 32000 (preserves exact SNR)
    peak = max((abs(v) for v in mixed_f), default=0.0)
    norm_scale = (32000.0 / peak) if peak > 32000.0 else 1.0
    out_pcm = [_clamp_pcm16(v * norm_scale) for v in mixed_f]

    # Measure achieved SNR using exact active speech RMS vs scaled noise RMS over speech body
    s_final = active_rms([_clamp_pcm16(float(s) * norm_scale) for s in base])
    n_final = _rms_float([v * norm_scale for v in scaled_noise[lead_samples : lead_samples + len(base)]])
    achieved_snr = round(20.0 * math.log10(s_final / n_final), 2) if s_final > 0 and n_final > 0 else float(snr_db)

    return out_pcm, {
        "target_snr_db": float(snr_db),
        "achieved_snr_db": achieved_snr,
        "rms_speech": round(s_final, 1),
        "rms_noise": round(n_final, 1),
    }


# ---------------- Deterministic 10% VoIP Burst Packet Loss ----------------


def apply_packet_loss_burst(
    samples: list[int],
    loss_ratio: float = 0.10,
    *,
    frame_ms: float = 40.0,
    ramp_ms: float = 3.0,
    seed: int = 20261231,
    sr: int = SAMPLE_RATE_HZ,
    target_rms: float = TARGET_ACTIVE_RMS,
) -> tuple[list[int], dict[str, Any]]:
    """Apply deterministic WebRTC/VoIP burst packet loss (40 ms zero frames + 3 ms micro-ramps)."""
    if not samples:
        return [], {"target_loss_pct": round(loss_ratio * 100.0, 2), "achieved_loss_pct": 0.0}

    base = normalize_stem_rms(samples, target_rms=target_rms)
    frame_len = max(1, int(round(sr * frame_ms / 1000.0)))
    ramp_len = max(1, int(round(sr * ramp_ms / 1000.0)))
    n = len(base)
    n_frames = max(1, n // frame_len)
    target_drop_frames = max(1, int(round(n_frames * loss_ratio)))

    # Choose deterministic burst drops (mix of 1-frame 40ms and 2-frame 80ms bursts)
    # avoiding very first and very last frame when possible so VAD start/end stay intact.
    rng = random.Random(seed)
    dropped = [False] * n_frames
    dropped_count = 0
    lo = 1 if n_frames > 4 else 0
    hi = (n_frames - 2) if n_frames > 4 else (n_frames - 1)
    candidates = list(range(lo, hi + 1))
    rng.shuffle(candidates)

    for idx in candidates:
        if dropped_count >= target_drop_frames:
            break
        if dropped[idx]:
            continue
        # Leave at least 1 intact frame between distinct bursts where possible
        burst_len = 2 if (target_drop_frames - dropped_count >= 2 and rng.random() < 0.45 and idx + 1 <= hi) else 1
        if burst_len == 2 and not dropped[idx + 1]:
            dropped[idx] = True
            dropped[idx + 1] = True
            dropped_count += 2
        else:
            dropped[idx] = True
            dropped_count += 1

    # Fallback fill if strict spacing left us short
    if dropped_count < target_drop_frames:
        for idx in range(lo, hi + 1):
            if dropped_count >= target_drop_frames:
                break
            if not dropped[idx]:
                dropped[idx] = True
                dropped_count += 1

    # Apply zero-fill on dropped contiguous burst spans + 3 ms micro-ramps on edges
    out = [float(s) for s in base]
    zeroed_samples = 0
    burst_count = 0
    f = 0
    while f < n_frames:
        if not dropped[f]:
            f += 1
            continue
        b_start_f = f
        while f < n_frames and dropped[f]:
            f += 1
        b_end_f = f
        burst_count += 1

        s_start = b_start_f * frame_len
        s_end = min(n, b_end_f * frame_len)

        # 3 ms fade-out just before dropout
        fo_start = max(0, s_start - ramp_len)
        fo_len = s_start - fo_start
        for k in range(fo_len):
            gain = 1.0 - (float(k + 1) / float(fo_len + 1))
            out[fo_start + k] *= gain

        # Zero the dropped packet burst
        for k in range(s_start, s_end):
            out[k] = 0.0
            zeroed_samples += 1

        # 3 ms fade-in right after dropout
        fi_end = min(n, s_end + ramp_len)
        fi_len = fi_end - s_end
        for k in range(fi_len):
            gain = float(k + 1) / float(fi_len + 1)
            out[s_end + k] *= gain

    achieved_loss_pct = round((zeroed_samples / float(n)) * 100.0, 2)
    return [_clamp_pcm16(v) for v in out], {
        "target_loss_pct": round(loss_ratio * 100.0, 2),
        "achieved_loss_pct": achieved_loss_pct,
        "dropped_frames": dropped_count,
        "total_frames": n_frames,
        "burst_count": burst_count,
        "frame_ms": frame_ms,
        "ramp_ms": ramp_ms,
    }


# ---------------- Unified Degradation Dispatcher ----------------


def apply_acoustic_condition(
    clean_speech_pcm: list[int],
    condition: AcousticCondition,
    *,
    seed: int = 20261231,
    lead_samples: int = DEFAULT_LEAD_SAMPLES,
    tail_samples: int = DEFAULT_TAIL_SAMPLES,
    sr: int = SAMPLE_RATE_HZ,
) -> tuple[list[int], dict[str, Any]]:
    """Apply a named Wave 2 acoustic condition and return `(padded_pcm16, diagnostics)`."""
    lead = [0] * max(0, lead_samples)
    tail = [0] * max(0, tail_samples)

    if condition == "clean":
        norm = normalize_stem_rms(clean_speech_pcm, target_rms=TARGET_ACTIVE_RMS)
        return lead + norm + tail, {"condition": "clean", "rms_out": round(active_rms(norm), 1)}

    if condition == "telephony_8k_ulaw":
        body, diag = apply_telephony_8k_ulaw(clean_speech_pcm, sr=sr, target_rms=TARGET_ACTIVE_RMS)
        return lead + body + tail, {"condition": condition, **diag}

    if condition == "room_reverb":
        body, diag = apply_room_reverb(clean_speech_pcm, sr=sr, rt60_sec=0.65, wet_mix=0.45, target_rms=TARGET_ACTIVE_RMS)
        return lead + body + tail, {"condition": condition, **diag}

    if condition == "babble_10db":
        full, diag = apply_babble_snr(
            clean_speech_pcm,
            snr_db=10.0,
            seed=seed + 101,
            lead_samples=lead_samples,
            tail_samples=tail_samples,
            sr=sr,
            target_rms=TARGET_ACTIVE_RMS,
        )
        return full, {"condition": condition, **diag}

    if condition == "babble_3db":
        full, diag = apply_babble_snr(
            clean_speech_pcm,
            snr_db=3.0,
            seed=seed + 203,
            lead_samples=lead_samples,
            tail_samples=tail_samples,
            sr=sr,
            target_rms=TARGET_ACTIVE_RMS,
        )
        return full, {"condition": condition, **diag}

    if condition == "packet_loss_10pct":
        body, diag = apply_packet_loss_burst(
            clean_speech_pcm,
            loss_ratio=0.10,
            frame_ms=40.0,
            ramp_ms=3.0,
            seed=seed + 307,
            sr=sr,
            target_rms=TARGET_ACTIVE_RMS,
        )
        return lead + body + tail, {"condition": condition, **diag}

    raise ValueError(f"Unsupported acoustic condition: {condition!r}")


# ---------------- Scoring & Outcome Classification ----------------


def _canonicalize_for_acoustic_mer(text: str, locale: str = "en") -> str:
    """Fold spoken EN & CJK numerals to digits so ITN style never skews acoustic MER."""
    s = canonicalize_numbers_for_mer(text, locale=locale)
    if locale.startswith("zh"):
        def _repl(m: re.Match[str]) -> str:
            span = m.group(0)
            val = _parse_cjk_number(span)
            return str(val) if val is not None else span

        s = _CJK_NUM_SPAN_RE.sub(_repl, s)
    return s


def evaluate_acoustic_result(
    *,
    case: AcousticCase,
    condition: AcousticCondition,
    final_transcript: str,
) -> AcousticDecision:
    """Score a single acoustic degradation run into one of four physical outcomes."""
    ref_canon = _canonicalize_for_acoustic_mer(case.reference_text, locale=case.language)
    hyp_canon = _canonicalize_for_acoustic_mer(final_transcript, locale=case.language)
    mer_pct = round(mixed_error_rate(ref_canon, hyp_canon, locale=case.language) * 100.0, 2)
    l1 = evaluate_layer1_hard_defects(case.reference_text, final_transcript, locale=case.language)

    hyp_nums = set(extract_canonical_numbers(final_transcript, locale=case.language))
    hyp_norm = normalize_text(final_transcript, locale=case.language)

    anchor_total = len(case.anchor_numbers) + len(case.anchor_terms)
    anchor_hits = 0
    for num in case.anchor_numbers:
        if num in hyp_nums:
            anchor_hits += 1
    for term in case.anchor_terms:
        if normalize_text(term, locale=case.language) in hyp_norm:
            anchor_hits += 1
    anchor_retention_pct = round((anchor_hits / anchor_total) * 100.0, 2) if anchor_total > 0 else 100.0

    outcome: AcousticOutcome
    if l1.passed and mer_pct <= 15.0 and anchor_retention_pct >= 80.0:
        outcome = "ROBUST_CLEAN"
    elif l1.passed and mer_pct <= 30.0:
        outcome = "MILD_DRIFT"
    elif mer_pct <= 55.0 or anchor_retention_pct >= 50.0:
        outcome = "DEGRADED"
    else:
        outcome = "ACOUSTIC_COLLAPSE"

    return AcousticDecision(
        case_id=case.id,
        category=case.category,
        language=case.language,
        condition=condition,
        outcome=outcome,
        mer_pct=mer_pct,
        anchor_hits=anchor_hits,
        anchor_total=anchor_total,
        anchor_retention_pct=anchor_retention_pct,
        layer1_passed=l1.passed,
        final_transcript=final_transcript,
    )
