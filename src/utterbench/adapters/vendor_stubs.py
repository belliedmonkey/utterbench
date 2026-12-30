"""Ready-for-Vendor-PR adapter stubs for Deepgram, Soniox, and AssemblyAI."""

from __future__ import annotations

from collections.abc import AsyncIterator

from utterbench.adapters.base import (
    AdapterCapabilities,
    AudioChunk,
    RunConfig,
    TranscriptEvent,
)


class _VendorPRStub:
    id: str
    vendor_name: str
    env_key: str
    capabilities: AdapterCapabilities

    async def warmup(self, cfg: RunConfig) -> None:
        raise NotImplementedError(
            f"{self.vendor_name} adapter is marked `Ready for Vendor PR`. "
            f"Implement WebSocket streaming using `{self.env_key}` and submit a PR "
            "per CONTRIBUTING.md."
        )

    async def stream(
        self, chunks: AsyncIterator[AudioChunk], cfg: RunConfig
    ) -> AsyncIterator[TranscriptEvent]:
        await self.warmup(cfg)
        if False:  # pragma: no cover - keeps method an async generator
            yield TranscriptEvent("final", "", 0, 0)

    async def close(self) -> None:
        return None


class DeepgramVendorStub(_VendorPRStub):
    id = "vendor-deepgram"
    vendor_name = "Deepgram (Nova-3 / Flux)"
    env_key = "DEEPGRAM_API_KEY"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        license_tag="proprietary",
        shipping_status="proprietary-api",
        vendor_pr_ready=True,
    )


class SonioxVendorStub(_VendorPRStub):
    id = "vendor-soniox"
    vendor_name = "Soniox (stt-rt-v6)"
    env_key = "SONIOX_API_KEY"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        supports_translation=True,
        license_tag="proprietary",
        shipping_status="proprietary-api",
        vendor_pr_ready=True,
    )


class AssemblyAIVendorStub(_VendorPRStub):
    id = "vendor-assemblyai"
    vendor_name = "AssemblyAI (Streaming Realtime)"
    env_key = "ASSEMBLYAI_API_KEY"
    capabilities = AdapterCapabilities(
        mode="cloud",
        transport="direct-ws",
        supports_partials=True,
        supports_hotwords=True,
        supports_eot=True,
        license_tag="proprietary",
        shipping_status="proprietary-api",
        vendor_pr_ready=True,
    )
