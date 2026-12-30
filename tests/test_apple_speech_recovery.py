"""Regression tests for real Apple M2 Pro SpeechAnalyzer transcripts & glued-term recovery."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utterbench.adapters.post_corrector import PhoneticHotwordCorrector
from utterbench.metrics.hotwords import compute_hotword_metrics


class TestAppleSpeechRealTranscriptRecovery(unittest.TestCase):
    def test_real_m2pro_glued_and_coarticulated_terms(self) -> None:
        hotwords = [
            "Semaglutide", "Tirzepatide", "EMEA", "FHIR", "HL7",
            "Snowflake", "PyTorch", "FSDP", "Ray Serve", "Kubernetes",
            "Grafana", "Prometheus", "DuckDB", "Parquet", "Iceberg",
            "gRPC", "Protobuf", "OAuth2", "PKCE", "HIPAA",
            "SOC2", "ISO-27001", "ONNX", "TensorRT", "vLLM",
            "SGLang", "DeepSeek", "Soniox", "Deepgram", "AssemblyAI",
        ]
        targets = hotwords[:9]
        # Exact verbatim transcript captured from macOS 27 SpeechTranscriber on Apple M2 Pro:
        bare = (
            "Before finalizing the phase 2, semiglutide intersepetide cohort in EMEA, "
            "please reconcile the FHIRHL 7 telemetry and snowflake can trigger the pie Torch "
            "FSDP checkpoint via eraser."
        )
        m_bare = compute_hotword_metrics(bare, targets, all_hotwords=hotwords)
        res = PhoneticHotwordCorrector(hotwords).correct(bare)
        m_biased = compute_hotword_metrics(res.corrected_text, targets, all_hotwords=hotwords)

        self.assertEqual(m_bare.target_hits, 3)
        self.assertEqual(m_biased.target_hits, 8)
        self.assertEqual(m_biased.false_positives, 0)
        self.assertGreaterEqual(m_biased.term_recall_pct - m_bare.term_recall_pct, 50.0)
        self.assertLessEqual(res.elapsed_ms, 80.0)
        self.assertIn("FHIR HL7", res.corrected_text)
        self.assertIn("Semaglutide", res.corrected_text)
        self.assertIn("Tirzepatide", res.corrected_text)
        self.assertIn("PyTorch", res.corrected_text)


if __name__ == "__main__":
    unittest.main()
