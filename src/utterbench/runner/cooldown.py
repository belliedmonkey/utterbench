"""Thermal steady-state cooldown gate & Pass^k interleaved rotation scheduler."""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class CooldownReport:
    waited_sec: float
    load_avg_1m: float | None
    passed_gate: bool


async def wait_thermal_cooldown(
    cooldown_sec: float = 0.0,
    max_load_avg_ratio: float = 0.85,
) -> CooldownReport:
    """Enforce deterministic cooldown between on-device Pass^k runs (Track 5).

    Clean-room implementation: waits the requested stabilization interval and
    records 1-minute OS load average relative to CPU count so thermal/CPU
    contention is transparent in every scorecard.
    """
    waited = 0.0
    if cooldown_sec > 0:
        await asyncio.sleep(cooldown_sec)
        waited = cooldown_sec

    load_1m: float | None = None
    passed = True
    try:
        load_1m = round(os.getloadavg()[0], 2)
        cpus = max(os.cpu_count() or 1, 1)
        passed = (load_1m / cpus) <= max_load_avg_ratio
    except (OSError, AttributeError):
        load_1m = None
    return CooldownReport(waited_sec=waited, load_avg_1m=load_1m, passed_gate=passed)


def build_interleaved_schedule(adapter_ids: list[str], pass_k: int = 5) -> list[tuple[int, str]]:
    """Build a rotation-balanced `Pass^k` schedule to cancel thermal/network drift."""
    if pass_k < 1 or not adapter_ids:
        return []
    schedule: list[tuple[int, str]] = []
    n = len(adapter_ids)
    for rep in range(pass_k):
        offset = rep % n
        rotated = adapter_ids[offset:] + adapter_ids[:offset]
        for aid in rotated:
            schedule.append((rep + 1, aid))
    return schedule
