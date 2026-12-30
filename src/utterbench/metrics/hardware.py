"""Track 5 on-device hardware steady-state metrics (Apple Silicon & cross-platform)."""

from __future__ import annotations

import platform
import resource
import sys
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class HardwareSnapshot:
    os: str
    arch: str
    peak_rss_mb: float
    rtf: float
    rtfx: float
    cooldown_gate_sec: float
    thermal_state: str = "nominal"
    phys_footprint_mb: float | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def capture_process_memory_mb() -> float:
    """Return peak resident memory in MiB for the current process.

    Note: On macOS `ru_maxrss` is bytes; on Linux it is kilobytes.
    """
    maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return round(maxrss / (1024.0 * 1024.0), 2)
    return round(maxrss / 1024.0, 2)


def compute_rtf(processing_sec: float, audio_duration_sec: float) -> tuple[float, float]:
    """Return `(RTF, RTFx)` where lower RTF and higher RTFx are faster."""
    if audio_duration_sec <= 0:
        return 0.0, 0.0
    rtf = processing_sec / audio_duration_sec
    rtfx = (audio_duration_sec / processing_sec) if processing_sec > 0 else 0.0
    return round(rtf, 4), round(rtfx, 2)


def detect_hardware_profile(network_region: str = "local") -> dict[str, object]:
    """Collect minimal non-identifying hardware metadata for scorecard provenance."""
    return {
        "os": f"{platform.system()} {platform.release()}",
        "arch": platform.machine(),
        "chip": platform.processor() or platform.machine(),
        "network_region": network_region,
    }
