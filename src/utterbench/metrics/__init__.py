"""Evaluation metrics across UtterBench Tracks 1-5."""

from utterbench.metrics.accuracy import (
    Layer1DefectReport,
    chrf_plus_plus,
    evaluate_gsr_non_speech,
    evaluate_layer1_hard_defects,
    mixed_error_rate,
    word_error_rate,
)
from utterbench.metrics.acoustic import (
    ACOUSTIC_CONDITIONS,
    AcousticCase,
    AcousticDecision,
    apply_acoustic_condition,
    evaluate_acoustic_result,
)
from utterbench.metrics.flicker import FlickerMetrics, compute_flicker_metrics
from utterbench.metrics.hardware import HardwareSnapshot, capture_process_memory_mb, compute_rtf
from utterbench.metrics.hotwords import (
    HotwordABDelta,
    HotwordMetrics,
    compare_hotword_ab,
    compute_hotword_metrics,
)
from utterbench.metrics.latency import LatencySummary, summarize_latencies
from utterbench.metrics.protocol_resilience import (
    DEFAULT_GRACE_WINDOW_MS,
    DEFAULT_MAX_BUFFERED_AUDIO_MS,
    R09IntegrityReport,
    R11DropResumeReport,
    ReconnectDecision,
    TwoTokenResumeLedger,
    UndeliveredAccounting,
    evaluate_r09_stream_integrity,
    run_r11_drop_resume_probe,
)
from utterbench.metrics.text_norm import locale_fold, normalize_text, tokenize_mixed

__all__ = [
    "DEFAULT_GRACE_WINDOW_MS",
    "DEFAULT_MAX_BUFFERED_AUDIO_MS",
    "FlickerMetrics",
    "HardwareSnapshot",
    "HotwordABDelta",
    "HotwordMetrics",
    "LatencySummary",
    "Layer1DefectReport",
    "R09IntegrityReport",
    "R11DropResumeReport",
    "ReconnectDecision",
    "TwoTokenResumeLedger",
    "UndeliveredAccounting",
    "capture_process_memory_mb",
    "chrf_plus_plus",
    "compare_hotword_ab",
    "compute_flicker_metrics",
    "compute_hotword_metrics",
    "compute_rtf",
    "evaluate_gsr_non_speech",
    "evaluate_layer1_hard_defects",
    "evaluate_r09_stream_integrity",
    "locale_fold",
    "mixed_error_rate",
    "normalize_text",
    "run_r11_drop_resume_probe",
    "summarize_latencies",
    "tokenize_mixed",
    "word_error_rate",
]
