"""Dataset probe generators and schema/manifest integrity verifiers."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "DEFAULT_SEED": ("utterbench.datasets.gsr_generator", "DEFAULT_SEED"),
    "GsrProbeArtifact": ("utterbench.datasets.gsr_generator", "GsrProbeArtifact"),
    "build_gsr_manifest": ("utterbench.datasets.gsr_generator", "build_gsr_manifest"),
    "generate_gsr_probes": ("utterbench.datasets.gsr_generator", "generate_gsr_probes"),
    "VerificationReport": ("utterbench.datasets.manifest_verifier", "VerificationReport"),
    "has_banned_license": ("utterbench.datasets.manifest_verifier", "has_banned_license"),
    "validate_against_schema": (
        "utterbench.datasets.manifest_verifier",
        "validate_against_schema",
    ),
    "verify_repository": ("utterbench.datasets.manifest_verifier", "verify_repository"),
}

__all__ = sorted(_LAZY_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    mod = import_module(module_name)
    return getattr(mod, attr_name)
