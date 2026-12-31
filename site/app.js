/**
 * UtterBench Zero-Backend Interactive Leaderboard (Vanilla ES Module)
 * Reads `./data/leaderboard.json` (GitHub Pages) with automatic fallback to
 * `../results/summary/leaderboard.json` (repo-root local server).
 */

const DATA_SOURCES = [
  { url: "./data/leaderboard.json", label: "site/data/leaderboard.json" },
  { url: "../results/summary/leaderboard.json", label: "results/summary/leaderboard.json" },
  { url: "./leaderboard.json", label: "leaderboard.json" },
];

const CMM_DATA_SOURCES = [
  { url: "./data/changed_my_mind_results.json", label: "site/data/changed_my_mind_results.json" },
  { url: "../results/changed_my_mind_v1/changed_my_mind_results.json", label: "results/changed_my_mind_v1/changed_my_mind_results.json" },
];

const OV_DATA_SOURCES = [
  { url: "./data/overlap_backchannel_results.json", label: "site/data/overlap_backchannel_results.json" },
  { url: "../results/overlap_backchannel_v1/overlap_backchannel_results.json", label: "results/overlap_backchannel_v1/overlap_backchannel_results.json" },
];

const AC_DATA_SOURCES = [
  { url: "./data/acoustic_degradation_results.json", label: "site/data/acoustic_degradation_results.json" },
  { url: "../results/acoustic_degradation_v1/acoustic_degradation_results.json", label: "results/acoustic_degradation_v1/acoustic_degradation_results.json" },
];

const AC_CASE_LABELS = {
  ac_en_medical_fricative: "Medical EN · Fricatives & Dosage (fifth catheter / 50 mL / patient 16)",
  ac_zh_medical_triage: "Medical ZH · 医疗急救与齿擦音（十四号病房 / 五十毫升 / 三十分钟）",
  ac_human_en_fleurs: "Real Human EN · FLEURS Clean Anchor (CC-BY-4.0)",
  ac_human_zh_fleurs: "Real Human ZH · FLEURS 真实人声锚点（CC-BY-4.0）",
  ac_en_sre_finance: "SRE / Finance EN (UK) · Transfer 740 / Frankfurt / 65 req/s",
  ac_zh_sre_dispatch: "SRE Ops ZH · 新加坡集群四十二台 / 连接超时八十毫秒",
};

const AC_CONDITION_LABELS = {
  clean: "Clean (−20 dBFS)",
  telephony_8k_ulaw: "8 kHz G.711 μ-law",
  room_reverb: "Room Reverb (0.65s)",
  babble_10db: "Babble (+10 dB)",
  babble_3db: "Babble (+3 dB)",
  packet_loss_10pct: "Packet Loss (10%)",
};

const OV_CASE_LABELS = {
  ov_xt_en_competing_clause: "Cross-Talk EN · Competing Clause (12 seats / rm 7 vs. Friday banner)",
  ov_xt_zh_competing_clause: "Cross-Talk ZH · 双人抢话冲突（九点七号室 vs. 市场部海报）",
  ov_human_en_fleurs: "Real Human EN · FLEURS Dual-Speaker Overlap (CC-BY-4.0)",
  ov_human_zh_fleurs: "Real Human ZH · FLEURS 真实人声叠音（CC-BY-4.0）",
  ov_bc_en_uhhuh_release: "Backchannel EN · 'Uh-huh, yeah' Mid-Release Spec",
  ov_bc_en_gotit_budget: "Backchannel EN · 'Mm-hmm, got it' Mid-Budget Spec",
  ov_bc_zh_duiduidui_deploy: "Backchannel ZH · 「对对对，明白」部署参数插话",
  ov_bc_zh_enen_quota: "Backchannel ZH · 「嗯嗯，好的」配额阈值插话",
};

const CMM_CASE_LABELS = {
  cmm_en_15_50_hole: "EN · 15 → 50 mm (hole · full 9×9 sweep)",
  cmm_en_14_40_bolts: "EN · 14 → 40 bolts (teen/ty)",
  cmm_en_13_30_meters: "EN · 13 → 30 meters (teen/ty)",
  cmm_en_16_60_degrees: "EN · 16 → 60 degrees (teen/ty)",
  cmm_zh_14_40_mm: "ZH · 14 → 40 毫米 (十四/四十)",
  cmm_zh_15_50_units: "ZH · 15 → 50 台 (十五/五十)",
};

const CMM_ENGINE_LABELS = {
  "apple-speechanalyzer": "Apple SpeechAnalyzer",
  "deepgram-flux": "Deepgram Flux (/v2)",
  "deepgram-nova-3": "Deepgram Nova-3 (/v1)",
  "fish-realtime": "Fish Realtime v2",
  "gemini-live": "Gemini Live",
  "local-mlx-qwen3-0.6b": "Qwen3-ASR 0.6B (MLX)",
  "local-mlx-qwen3-1.7b": "Qwen3-ASR 1.7B (MLX)",
  "local-parakeet-tdt": "Parakeet TDT v3",
  "local-quickasr-cohere-2b": "Cohere Transcribe 2B",
  "local-whisper-turbo": "Whisper Turbo",
  "openrouter-scribe-v2": "Scribe v2 (Proxy WS)",
  "qwen-realtime": "Qwen3 Realtime",
};

const MODE_COLORS_PAPER = {
  local: "#0b6e4f",
  cloud: "#0b57d0",
  hybrid: "#c2410c",
};

const MODE_COLORS_GLASS = {
  local: "#6ee7b7",
  cloud: "#7dd3fc",
  hybrid: "#f472b6",
};

function getThemePalette() {
  const isGlass = document.documentElement.dataset.theme === "glass";
  if (isGlass) {
    return {
      isGlass: true,
      modeColors: MODE_COLORS_GLASS,
      canvasBg: "rgba(11, 19, 38, 0.72)",
      canvasStroke: "rgba(255, 255, 255, 0.22)",
      gridStroke: "rgba(255, 255, 255, 0.12)",
      axisStroke: "rgba(255, 255, 255, 0.55)",
      tickText: "#e2e8f0",
      axisTitle: "#ffffff",
      idealFill: "rgba(110, 231, 183, 0.10)",
      idealText: "#6ee7b7",
      frontierStroke: "rgba(110, 231, 183, 0.85)",
      liftStroke: "rgba(244, 114, 182, 0.52)",
      gateStroke: "rgba(253, 230, 138, 0.65)",
      gateText: "#fde68a",
      leaderNormal: "rgba(226, 232, 240, 0.52)",
      leaderWarn: "rgba(252, 165, 165, 0.78)",
      dotStroke: "#0b1326",
      warnStroke: "#fca5a5",
      proxyStroke: "#fde68a",
      pillNormalBg: "rgba(11, 19, 38, 0.90)",
      pillNormalBorder: "rgba(255, 255, 255, 0.28)",
      pillNormalText: "#f8fafc",
      pillFrontierBg: "rgba(6, 78, 59, 0.90)",
      pillFrontierBorder: "#6ee7b7",
      pillFrontierText: "#ecfdf5",
      pillWarnBg: "rgba(127, 29, 29, 0.92)",
      pillWarnBorder: "#fca5a5",
      pillWarnText: "#fee2e2",
    };
  }
  return {
    isGlass: false,
    modeColors: MODE_COLORS_PAPER,
    canvasBg: "#ffffff",
    canvasStroke: "#d5d2c8",
    gridStroke: "#e5e3dc",
    axisStroke: "#111317",
    tickText: "#434955",
    axisTitle: "#111317",
    idealFill: "rgba(11, 110, 79, 0.06)",
    idealText: "#0b6e4f",
    frontierStroke: "rgba(11, 110, 79, 0.78)",
    liftStroke: "rgba(194, 65, 12, 0.36)",
    gateStroke: "rgba(154, 91, 0, 0.55)",
    gateText: "#9a5b00",
    leaderNormal: "rgba(89, 96, 110, 0.45)",
    leaderWarn: "rgba(185, 28, 28, 0.65)",
    dotStroke: "#ffffff",
    warnStroke: "#b91c1c",
    proxyStroke: "#9a5b00",
    pillNormalBg: "#ffffff",
    pillNormalBorder: "#d5d2c8",
    pillNormalText: "#111317",
    pillFrontierBg: "#ecfdf5",
    pillFrontierBorder: "#0b6e4f",
    pillFrontierText: "#065f46",
    pillWarnBg: "#fef2f2",
    pillWarnBorder: "#b91c1c",
    pillWarnText: "#991b1b",
  };
}

const TRACK_DESCRIPTIONS = {
  overview:
    "<strong>All-Track View:</strong> End-to-end physics summary across streaming latency (P95), accented code-switching accuracy (MER / chrF++), Deck-30 hotword gain, caption flicker, and GSREval non-speech HTR. Click any row to open the full 5-track audit drawer.",
  track1:
    "<strong>Track 1 · Streaming Latency &amp; EoT:</strong> Wall-clock TTFT, TTFS, added rerank P50/P95/P99 latency, and bimodal End-of-Turn latency vs. false cut-off rate across Pass^5 interleaved runs.",
  track2:
    "<strong>Track 2 · Harsh Meetings &amp; Code-Switching:</strong> Evaluated with Unicode NFC + locale-aware case folding, Mixed Error Rate (MER), chrF++ (never bare word-BLEU on morphologically rich languages), and deterministic Layer-1 hard-defect veto.",
  track3:
    "<strong>Track 3 · Dynamic 30-Term Hotword Bias (Deck-30):</strong> Controlled A/B comparison (bare streaming vs. 30 injected domain slide terms). Hypothesis gate: ≥ +30.0% term recall gain at ≤ +80.0 ms added P95 latency.",
  track4:
    "<strong>Track 4 · Subtitle &amp; Translation Flicker:</strong> Measures partial-to-final prefix rewrites (<code>Flicker Rate %</code>), erased-character churn (<code>Normalized Edit Churn</code>), and revision count per utterance.",
  track5:
    "<strong>Track 5 · On-Device Steady-State Physics:</strong> Sustained local hardware efficiency: peak <code>phys_footprint</code> / RSS (MB), RTF / RTFx speed ratio, and thermal cooldown gate compliance.",
};

const VENDOR_STUB_DETAILS = {
  "vendor-deepgram": {
    name: "Deepgram Nova-3 / Flux",
    envKey: "DEEPGRAM_API_KEY",
    transport: "direct-ws",
    caps: ["partials", "hotwords", "EoT"],
    note: "Keyterm prompting + Flux end-of-turn detection over streaming WebSocket.",
  },
  "vendor-soniox": {
    name: "Soniox stt-rt-v6",
    envKey: "SONIOX_API_KEY",
    transport: "direct-ws",
    caps: ["partials", "hotwords", "EoT", "translation"],
    note: "Multilingual real-time speech & streaming translation with custom context terms.",
  },
  "vendor-assemblyai": {
    name: "AssemblyAI Streaming",
    envKey: "ASSEMBLYAI_API_KEY",
    transport: "direct-ws",
    caps: ["partials", "hotwords", "EoT"],
    note: "Low-latency streaming WebSocket with custom vocabulary boosting and turn detection.",
  },
};

const state = {
  data: null,
  cmmData: null,
  cmmCaseId: "cmm_en_15_50_hole",
  cmmSelectedKey: null,
  ovData: null,
  ovCaseId: "ov_xt_en_competing_clause",
  ovSelectedKey: null,
  acData: null,
  acCaseId: "ac_en_medical_fricative",
  acSelectedKey: null,
  sourceLabel: "",
  activeTrack: "overview",
  activeMode: "all",
  paretoY: "deck30",
  paretoScale: "log",
  sortKey: "primary_score",
  sortDir: "desc",
  expandedRunId: null,
  searchQuery: "",
};

const SHORT_LABEL_MAP = {
  "apple-speechanalyzer": "Apple Speech",
  "apple-speechanalyzer+native-hotwords": "Apple Speech +Native",
  "apple-speechanalyzer+phonetic-deck30": "Apple Speech +Ph",
  "local-mlx-qwen3-0.6b": "Qwen3 0.6B",
  "local-mlx-qwen3-0.6b+phonetic-deck30": "Qwen3 0.6B +Ph",
  "local-mlx-qwen3-1.7b": "Qwen3 1.7B",
  "local-mlx-qwen3-1.7b+phonetic-deck30": "Qwen3 1.7B +Ph",
  "local-parakeet-tdt": "Parakeet v3 (EN)",
  "local-parakeet-tdt+phonetic-deck30": "Parakeet v3 +Ph",
  "local-whisper-turbo": "Whisper Turbo",
  "local-whisper-turbo+native-hotwords": "Whisper +Prompt",
  "local-whisper-turbo+phonetic-deck30": "Whisper Turbo +Ph",
  "local-quickasr-cohere-2b": "Cohere 2B",
  "local-quickasr-cohere-2b+phonetic-deck30": "Cohere 2B +Ph",
  "local-quickasr-cohere-2b-stream2s": "Cohere 2B 2s",
  "local-quickasr-cohere-2b-stream2s+phonetic-deck30": "Cohere 2B 2s +Ph",
  "local-quickasr-cohere-nano": "Cohere Nano",
  "local-quickasr-cohere-nano+phonetic-deck30": "Cohere Nano +Ph",
  "local-quickasr-cohere-nano-stream1s": "Cohere Nano 1s",
  "local-quickasr-cohere-nano-stream1s+phonetic-deck30": "Cohere Nano 1s +Ph",
  "qwen-realtime": "Qwen3 RT",
  "qwen-realtime+native-hotwords": "Qwen3 RT +Corpus [FP!]",
  "qwen-realtime+phonetic-deck30": "Qwen3 RT +Ph",
  "openrouter-realtime": "Scribe v2",
  "openrouter-realtime+phonetic-deck30": "Scribe v2 +Ph",
  "gemini-live": "Gemini Live",
  "gemini-live+native-hotwords": "Gemini Live +Native",
  "gemini-live+phonetic-deck30": "Gemini Live +Ph",
  "fish-realtime": "Fish v2",
  "fish-realtime+phonetic-deck30": "Fish v2 +Ph",
  "deepgram-nova-3": "Nova-3",
  "deepgram-nova-3+native-hotwords": "Nova-3 +Keyterm",
  "deepgram-nova-3+phonetic-deck30": "Nova-3 +Ph",
  "deepgram-flux": "DG Flux (EN)",
  "deepgram-flux+native-hotwords": "DG Flux +Keyterm",
  "deepgram-flux+phonetic-deck30": "DG Flux +Ph",
};

function shortLabel(entry) {
  const aid = String(entry?.adapter_id || "");
  if (SHORT_LABEL_MAP[aid]) return SHORT_LABEL_MAP[aid];
  return aid
    .replace(/^local-mlx-/, "")
    .replace(/^local-/, "")
    .replace(/\+phonetic-deck30$/, " +Ph")
    .replace(/\+native-hotwords$/, " +Native");
}

function baseEngineKey(entry) {
  return String(entry?.adapter_id || "").split("+")[0];
}

function escapeHtml(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function fmtNum(val, suffix = "", digits = 2) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const num = Number(val);
  const formatted = Number.isInteger(num) && digits === 0 ? String(num) : num.toFixed(digits).replace(/\.00$/, ".0");
  return `${formatted}${suffix}`;
}

function fmtPct(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return `${Number(val).toFixed(2).replace(/\.00$/, ".0")}%`;
}

function fmtMs(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return `${Number(val).toFixed(2).replace(/\.00$/, ".0")} ms`;
}

function extractLatency(entry) {
  const t1 = entry?.tracks?.track1_latency || {};
  const t3 = entry?.tracks?.track3_hotwords || {};
  const candidates = [
    ["TTFS", t1.ttfs_ms],
    ["TTFT", t1.ttft_ms],
    ["Added Rerank", t1.added_rerank_ms],
  ];
  for (const [label, obj] of candidates) {
    if (obj && typeof obj === "object" && obj.p95_ms !== undefined) {
      return {
        label,
        p50: Number(obj.p50_ms),
        p95: Number(obj.p95_ms),
        p99: Number(obj.p99_ms),
        min: Number(obj.min_ms),
        max: Number(obj.max_ms),
        mean: Number(obj.mean_ms),
        count: obj.count ?? null,
        eot: t1.eot || t1.eot_decisions || null,
      };
    }
  }
  if (t3.delta_latency_ms !== undefined && t3.delta_latency_ms !== null) {
    const p95 = Number(t3.delta_latency_ms);
    return {
      label: "ΔLatency",
      p50: p95,
      p95,
      p99: null,
      min: null,
      max: null,
      mean: null,
      count: null,
      eot: t1.eot || null,
    };
  }
  return {
    label: "Latency",
    p50: null,
    p95: null,
    p99: null,
    min: null,
    max: null,
    mean: null,
    count: null,
    eot: t1.eot || null,
  };
}

function extractYMetric(entry, metricMode) {
  const t2 = entry?.tracks?.track2_accuracy || {};
  const t3 = entry?.tracks?.track3_hotwords || {};
  if (metricMode === "track2") {
    if (t2.chrf_pp !== undefined && t2.chrf_pp !== null) {
      return { value: Number(t2.chrf_pp), label: "Track 2 chrF++", unit: "" };
    }
    if (t2.mer_pct !== undefined && t2.mer_pct !== null) {
      return { value: Math.max(0, 100 - Number(t2.mer_pct)), label: "Track 2 (100 − MER)", unit: "%" };
    }
    return { value: null, label: "Track 2 Score", unit: "" };
  }
  if (t3.biased_recall_pct !== undefined && t3.biased_recall_pct !== null) {
    return { value: Number(t3.biased_recall_pct), label: "Deck-30 Term Recall", unit: "%" };
  }
  if (t2.chrf_pp !== undefined && t2.chrf_pp !== null) {
    return { value: Number(t2.chrf_pp), label: "Track 2 chrF++", unit: "" };
  }
  return { value: null, label: "Deck-30 Term Recall", unit: "%" };
}

function computeGateStatus(entry) {
  const t3 = entry?.tracks?.track3_hotwords;
  const gsr = entry?.tracks?.gsr_non_speech;
  const t2 = entry?.tracks?.track2_accuracy;

  if (gsr && gsr.passed === false) {
    return { label: "GSR FAIL", cls: "pill-fail", rank: 0 };
  }
  const fp = t3?.false_positives ?? t3?.biased_false_positives ?? 0;
  if (fp > 2) {
    return { label: `FP=${fp} ECHO`, cls: "pill-fail", rank: 0 };
  }
  if (t3 && t3.meets_hypothesis_gate === true) {
    return { label: "GATE PASS", cls: "pill-pass", rank: 3 };
  }
  if (t3 && t3.meets_hypothesis_gate === false) {
    return { label: "GATE MISS", cls: "pill-warn", rank: 1 };
  }
  if (t2 && t2.layer1_pass_rate_pct === 100) {
    return { label: "L1 PASS", cls: "pill-pass", rank: 2 };
  }
  return { label: "RECORDED", cls: "pill-muted", rank: 1 };
}

function renderModeBadge(mode) {
  const safe = escapeHtml(mode || "unknown");
  const cls = mode === "local" ? "pill-local" : mode === "cloud" ? "pill-cloud" : mode === "hybrid" ? "pill-hybrid" : "pill-muted";
  return `<span class="pill ${cls}">${safe}</span>`;
}

function renderTransportBadge(transport) {
  const safe = escapeHtml(transport || "n/a");
  if (transport === "openrouter-proxy") {
    return `<span class="pill pill-warn" title="Traffic routed through OpenRouter proxy; network overhead included">⚠ openrouter-proxy</span>`;
  }
  return `<span class="pill pill-muted">${safe}</span>`;
}

function renderLicenseAndShippingBadges(entry) {
  const parts = [];
  const lic = escapeHtml(entry.license_tag || "unknown");
  const licCls = /apache|mit|bsd|cc0|cc-by-4/i.test(entry.license_tag || "") ? "pill-pass" : "pill-muted";
  parts.push(`<span class="pill ${licCls}">${lic}</span>`);

  if (entry.shipping_status === "benchmark-reference-only") {
    parts.push(
      `<span class="pill pill-warn" title="Included for leaderboard transparency; license blocks commercial shipping">⚠ benchmark-reference-only</span>`
    );
  } else if (entry.shipping_status === "proprietary-api") {
    parts.push(`<span class="pill pill-muted">proprietary-api</span>`);
  }
  return parts.join("");
}

function renderProvenanceBadge(prov) {
  const safe = escapeHtml(prov || "unknown");
  if (prov === "dry-run-simulation") {
    return `<span class="pill pill-warn" title="Deterministic offline harness verification; live audio Pass^5 runs tracked separately">dry-run-simulation</span>`;
  }
  if (prov === "reproduced-by-ci" || prov === "self-measured") {
    return `<span class="pill pill-pass">${safe}</span>`;
  }
  return `<span class="pill">${safe}</span>`;
}

function getFilteredEntries() {
  const entries = state.data?.entries || [];
  const q = state.searchQuery.trim().toLowerCase();
  return entries.filter((entry) => {
    if (state.activeMode !== "all" && entry.mode !== state.activeMode) {
      return false;
    }
    if (q) {
      const hay = [
        entry.adapter_id,
        entry.model_version,
        entry.run_id,
        entry.mode,
        entry.transport,
        entry.license_tag,
        entry.shipping_status,
        entry.provenance,
        entry.hardware_profile?.chip,
        entry.hardware_profile?.os,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function getSortValue(entry, key) {
  const lat = extractLatency(entry);
  const t2 = entry?.tracks?.track2_accuracy || {};
  const t3 = entry?.tracks?.track3_hotwords || {};
  const t4 = entry?.tracks?.track4_flicker || {};
  const t5 = entry?.tracks?.track5_hardware || {};
  const gsr = entry?.tracks?.gsr_non_speech || {};

  switch (key) {
    case "adapter":
      return (entry.adapter_id || "").toLowerCase();
    case "mode":
      return `${entry.mode || ""}-${entry.transport || ""}`.toLowerCase();
    case "license":
      return (entry.license_tag || "").toLowerCase();
    case "provenance":
      return (entry.provenance || "").toLowerCase();
    case "p50_ms":
      return lat.p50 ?? Number.POSITIVE_INFINITY;
    case "p95_ms":
      return lat.p95 ?? Number.POSITIVE_INFINITY;
    case "p99_ms":
      return lat.p99 ?? Number.POSITIVE_INFINITY;
    case "mer_pct":
      return t2.mer_pct ?? Number.POSITIVE_INFINITY;
    case "bare_mer_pct":
      return t2.bare_mer_pct ?? Number.POSITIVE_INFINITY;
    case "chrf_pp":
      return t2.chrf_pp ?? -1;
    case "layer1":
      return t2.layer1_pass_rate_pct ?? -1;
    case "deck30_recall":
      return t3.biased_recall_pct ?? -1;
    case "deck30_delta":
      return t3.delta_recall_pct ?? -999;
    case "flicker_rate":
      return t4.flicker_rate_pct ?? Number.POSITIVE_INFINITY;
    case "edit_churn":
      return t4.normalized_edit_churn ?? Number.POSITIVE_INFINITY;
    case "peak_mem":
      return t5.phys_footprint_mb ?? t5.peak_rss_mb ?? Number.POSITIVE_INFINITY;
    case "rtfx":
      return t5.rtfx ?? -1;
    case "gsr_htr":
      return gsr.htr_pct ?? Number.POSITIVE_INFINITY;
    case "gate":
      return computeGateStatus(entry).rank;
    case "primary_score":
    default:
      return t3.biased_recall_pct ?? t2.chrf_pp ?? -1;
  }
}

function sortEntries(entries) {
  const dir = state.sortDir === "asc" ? 1 : -1;
  return [...entries].sort((a, b) => {
    const va = getSortValue(a, state.sortKey);
    const vb = getSortValue(b, state.sortKey);
    if (typeof va === "string" || typeof vb === "string") {
      return String(va).localeCompare(String(vb)) * dir;
    }
    if (va === vb) return (a.adapter_id || "").localeCompare(b.adapter_id || "");
    return (va < vb ? -1 : 1) * dir;
  });
}

function getColumnsForTrack(track) {
  const baseAdapter = { key: "adapter", label: "Adapter / Engine" };
  const baseMode = { key: "mode", label: "Mode & Transport" };
  const baseLic = { key: "license", label: "License & Status" };
  const baseGate = { key: "gate", label: "Gate" };

  if (track === "track1") {
    return [
      baseAdapter,
      baseMode,
      { key: "p50_ms", label: "P50 (ms)" },
      { key: "p95_ms", label: "P95 (ms)" },
      { key: "p99_ms", label: "P99 (ms)" },
      { key: "provenance", label: "Provenance" },
      baseGate,
    ];
  }
  if (track === "track2") {
    return [
      baseAdapter,
      baseMode,
      { key: "bare_mer_pct", label: "Bare MER" },
      { key: "mer_pct", label: "MER" },
      { key: "chrf_pp", label: "chrF++" },
      { key: "layer1", label: "Layer-1 Pass" },
      { key: "gsr_htr", label: "GSREval HTR" },
    ];
  }
  if (track === "track3") {
    return [
      baseAdapter,
      baseMode,
      { key: "deck30_recall", label: "Bare → Biased Recall" },
      { key: "deck30_delta", label: "Δ Recall" },
      { key: "p95_ms", label: "Δ Latency (P95)" },
      baseLic,
      baseGate,
    ];
  }
  if (track === "track4") {
    return [
      baseAdapter,
      baseMode,
      { key: "flicker_rate", label: "Flicker Rate" },
      { key: "edit_churn", label: "Edit Churn" },
      { key: "provenance", label: "Provenance" },
      baseGate,
    ];
  }
  if (track === "track5") {
    return [
      baseAdapter,
      baseMode,
      { key: "peak_mem", label: "Peak Mem (MB)" },
      { key: "rtfx", label: "RTFx" },
      { key: "provenance", label: "Hardware" },
      baseLic,
    ];
  }
  return [
    baseAdapter,
    baseMode,
    baseLic,
    { key: "provenance", label: "Provenance" },
    { key: "mer_pct", label: "Track 2 MER / chrF++" },
    { key: "deck30_recall", label: "Track 3 Deck-30" },
    { key: "p95_ms", label: "Latency P95" },
    baseGate,
  ];
}

function renderCellValue(entry, colKey) {
  const lat = extractLatency(entry);
  const t2 = entry?.tracks?.track2_accuracy || {};
  const t3 = entry?.tracks?.track3_hotwords || {};
  const t4 = entry?.tracks?.track4_flicker || {};
  const t5 = entry?.tracks?.track5_hardware || {};
  const gsr = entry?.tracks?.gsr_non_speech || {};
  const hw = entry.hardware_profile || {};
  const gate = computeGateStatus(entry);

  switch (colKey) {
    case "adapter":
      return `
        <div class="adapter-cell">
          <span class="expand-chevron" aria-hidden="true">▸</span>
          <div>
            <span class="adapter-name">${escapeHtml(entry.adapter_id)}</span>
            <span class="adapter-model">${escapeHtml(entry.model_version || entry.run_id)}</span>
          </div>
        </div>
      `;
    case "mode":
      return `<div class="badge-stack">${renderModeBadge(entry.mode)}${renderTransportBadge(entry.transport)}</div>`;
    case "license":
      return `<div class="badge-stack">${renderLicenseAndShippingBadges(entry)}</div>`;
    case "provenance":
      if (state.activeTrack === "track5") {
        const hwStr = [hw.chip || hw.arch, hw.os].filter(Boolean).join(" · ") || "—";
        return `<span class="mono" style="font-size:0.78rem;color:var(--text-secondary);">${escapeHtml(hwStr)}</span>`;
      }
      return `<div class="badge-stack">${renderProvenanceBadge(entry.provenance)}<span class="pill pill-muted">Pass^${escapeHtml(entry.pass_k ?? "?")}</span></div>`;
    case "p50_ms":
      return `<span class="num">${fmtMs(lat.p50)}</span>`;
    case "p95_ms":
      if (lat.p95 === null) return `<span class="num" style="color:var(--muted);">—</span>`;
      return `<span class="num">${fmtMs(lat.p95)}</span><span class="adapter-model">${escapeHtml(lat.label)}</span>`;
    case "p99_ms":
      return `<span class="num">${fmtMs(lat.p99)}</span>`;
    case "bare_mer_pct":
      return `<span class="num">${fmtPct(t2.bare_mer_pct)}</span>`;
    case "mer_pct":
      if (state.activeTrack === "overview") {
        const merText = fmtPct(t2.mer_pct);
        const chrfText = t2.chrf_pp !== undefined ? fmtNum(t2.chrf_pp, "", 1) : "—";
        return `<span class="num">${merText}</span> <span style="color:var(--muted);">/</span> <span class="num" style="color:var(--local);">${chrfText}</span>`;
      }
      return `<span class="num">${fmtPct(t2.mer_pct)}</span>`;
    case "chrf_pp":
      return `<span class="num" style="color:var(--local);">${fmtNum(t2.chrf_pp, "", 2)}</span>`;
    case "layer1":
      return `<span class="num">${fmtPct(t2.layer1_pass_rate_pct)}</span>`;
    case "gsr_htr": {
      const htr = gsr.htr_pct !== undefined ? fmtPct(gsr.htr_pct) : "—";
      const cls = gsr.passed === false ? "pill-fail" : "pill-pass";
      return `<span class="pill ${cls}">${htr}</span>`;
    }
    case "deck30_recall":
      if (t3.biased_recall_pct === undefined) return `<span style="color:var(--muted);">—</span>`;
      return `<span class="num" style="color:var(--muted);">${fmtPct(t3.bare_recall_pct)}</span> → <strong class="num" style="color:var(--local);">${fmtPct(t3.biased_recall_pct)}</strong>`;
    case "deck30_delta":
      if (t3.delta_recall_pct === undefined) return `<span style="color:var(--muted);">—</span>`;
      return `<span class="pill pill-pass num">+${fmtNum(t3.delta_recall_pct, "%", 2)}</span>`;
    case "flicker_rate":
      return t4.flicker_rate_pct !== undefined
        ? `<span class="num">${fmtPct(t4.flicker_rate_pct)}</span>`
        : `<span style="color:var(--muted);">Pending audio run</span>`;
    case "edit_churn":
      return t4.normalized_edit_churn !== undefined
        ? `<span class="num">${fmtNum(t4.normalized_edit_churn, "", 3)}</span>`
        : `<span style="color:var(--muted);">—</span>`;
    case "peak_mem": {
      const mem = t5.phys_footprint_mb ?? t5.peak_rss_mb;
      return mem !== undefined
        ? `<span class="num">${fmtNum(mem, " MB", 1)}</span>`
        : `<span style="color:var(--muted);">Pending probe</span>`;
    }
    case "rtfx":
      return t5.rtfx !== undefined
        ? `<span class="num">${fmtNum(t5.rtfx, "×", 2)}</span>`
        : `<span style="color:var(--muted);">—</span>`;
    case "gate":
      return `<span class="pill ${gate.cls}">${escapeHtml(gate.label)}</span>`;
    default:
      return "—";
  }
}

function renderDetailDrawer(entry, colSpan) {
  const lat = extractLatency(entry);
  const t2 = entry?.tracks?.track2_accuracy || {};
  const t3 = entry?.tracks?.track3_hotwords || {};
  const t4 = entry?.tracks?.track4_flicker || {};
  const t5 = entry?.tracks?.track5_hardware || {};
  const gsr = entry?.tracks?.gsr_non_speech || {};
  const hw = entry.hardware_profile || {};

  const alerts = [];
  if (entry.transport === "openrouter-proxy") {
    alerts.push(
      `<div class="drawer-alert"><strong>Transport Notice:</strong> Routed via <code>openrouter-proxy</code>. Reported latency includes proxy hop overhead in addition to provider inference.</div>`
    );
  }
  if (entry.shipping_status === "benchmark-reference-only") {
    alerts.push(
      `<div class="drawer-alert"><strong>License Reference Gate:</strong> Tagged <code>benchmark-reference-only</code>. Ranked transparently for evaluation; upstream license restricts commercial redistribution.</div>`
    );
  }
  if (t3.prompt_echo_finding) {
    alerts.push(
      `<div class="drawer-alert"><strong>Prompt-Echo False-Positive Warning:</strong> ${escapeHtml(t3.prompt_echo_finding)}</div>`
    );
  }
  if (entry.provenance === "dry-run-simulation") {
    alerts.push(
      `<div class="drawer-alert"><strong>Provenance:</strong> Deterministic Day-1 harness dry-run (<code>dry-run-simulation</code>) validating Track 3 phonetic biasing &amp; scoring contracts offline. Live audio <code>Pass^5</code> entries carry <code>self-measured</code> or <code>vendor-submitted</code> provenance.</div>`
    );
  }

  const shaFull = entry.manifest_sha256 || "—";
  const shaShort = shaFull.length > 20 ? `${shaFull.slice(0, 16)}…${shaFull.slice(-6)}` : shaFull;

  const hwParts = [
    hw.chip ? `Chip: ${hw.chip}` : null,
    hw.arch ? `Arch: ${hw.arch}` : null,
    hw.os ? `OS: ${hw.os}` : null,
    hw.ram_gb ? `RAM: ${hw.ram_gb} GB` : null,
    hw.network_region ? `Region: ${hw.network_region}` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  const casesHtml =
    Array.isArray(t3.cases) && t3.cases.length > 0
      ? `
        <div class="cases-wrap">
          <h4>Per-Case Deck-30 Hotword Breakdown (${t3.cases.length} cases)</h4>
          ${t3.cases
            .map((c) => {
              const ab = c.hotword_ab || null;
              const bareRecall = ab ? ab.bare?.term_recall_pct : c.bare_recall_pct;
              const biasedRecall = ab ? ab.biased?.term_recall_pct : c.biased_recall_pct;
              const deltaRecall = ab ? ab.delta_recall_pct : c.delta_recall_pct;
              const deltaLat = ab ? ab.delta_latency_ms : c.rerank_ms;
              const fp = ab ? ab.biased?.false_positives : c.false_positives;
              const bareMissed = ab?.bare?.missed_terms || [];
              const stillMissed = new Set(ab?.biased?.missed_terms || []);
              const chips = bareMissed
                .map((term) => {
                  if (stillMissed.has(term)) {
                    return `<span class="term-chip-missed" title="Still missed after biasing">✕ ${escapeHtml(term)}</span>`;
                  }
                  return `<span class="term-chip-recovered" title="Missed by bare ASR, recovered with Deck-30 biasing">✓ ${escapeHtml(term)}</span>`;
                })
                .join("");

              return `
                <div class="case-card">
                  <div class="case-head">
                    <div class="badge-stack">
                      <code style="color:var(--text);font-weight:600;">${escapeHtml(c.id)}</code>
                      <span class="pill pill-muted">${escapeHtml(c.language || "—")}</span>
                      ${c.voice ? `<span class="pill pill-muted">${escapeHtml(c.voice)}</span>` : ""}
                      ${
                        c.layer1_passed !== undefined
                          ? `<span class="pill ${c.layer1_passed ? "pill-pass" : "pill-fail"}">${c.layer1_passed ? "L1 PASS" : "L1 FAIL"}</span>`
                          : ""
                      }
                      ${
                        fp !== undefined
                          ? `<span class="pill ${fp === 0 ? "pill-pass" : "pill-fail"}">FP=${escapeHtml(fp)}</span>`
                          : ""
                      }
                    </div>
                    <div class="case-stats">
                      ${
                        c.bare_mer_pct !== undefined
                          ? `<span>MER ${fmtPct(c.bare_mer_pct)} → <strong style="color:var(--local);">${fmtPct(c.biased_mer_pct)}</strong></span>`
                          : ""
                      }
                      <span>Recall ${fmtPct(bareRecall)} → <strong style="color:var(--local);">${fmtPct(biasedRecall)}</strong> (${deltaRecall >= 0 ? "+" : ""}${fmtNum(deltaRecall, "%", 1)})</span>
                      ${deltaLat !== undefined ? `<span>ΔLat +${fmtMs(deltaLat)}</span>` : ""}
                    </div>
                  </div>
                  ${
                    chips
                      ? `<div class="term-chips"><span style="color:var(--muted);">Bare-ASR misses recovered:</span>${chips}</div>`
                      : ""
                  }
                  ${
                    c.biased_hypothesis
                      ? `<p class="case-hyp">${escapeHtml(c.biased_hypothesis)}</p>`
                      : ""
                  }
                </div>
              `;
            })
            .join("")}
        </div>
      `
      : "";

  return `
    <tr class="detail-row" data-detail-for="${escapeHtml(entry.run_id)}">
      <td colspan="${colSpan}">
        <div class="drawer-inner">
          ${alerts.length ? `<div class="drawer-alerts">${alerts.join("")}</div>` : ""}

          <div class="drawer-meta-grid">
            <div>
              <div class="meta-item-k">Run ID · Timestamp (UTC)</div>
              <div class="meta-item-v">${escapeHtml(entry.run_id)} · ${escapeHtml(entry.timestamp_utc || "—")}</div>
            </div>
            <div>
              <div class="meta-item-k">Hardware &amp; Network Profile</div>
              <div class="meta-item-v">${escapeHtml(hwParts || "—")}</div>
            </div>
            <div>
              <div class="meta-item-k">Manifest SHA-256</div>
              <div class="meta-item-v sha-row">
                <span title="${escapeHtml(shaFull)}">${escapeHtml(shaShort)}</span>
                <button type="button" class="mini-copy" data-copy-text="${escapeHtml(shaFull)}">Copy SHA</button>
              </div>
            </div>
            <div>
              <div class="meta-item-k">Reproducibility · Git SHA</div>
              <div class="meta-item-v">Pass^${escapeHtml(entry.pass_k ?? "—")} · git:${escapeHtml(entry.git_sha || "—")} · schema ${escapeHtml(entry.schema_version || "0.1.0")}</div>
            </div>
          </div>

          <div class="tracks-grid">
            <div class="track-box">
              <h4>Track 1 · Latency &amp; EoT <span class="pill pill-muted">${escapeHtml(lat.label)}</span></h4>
              <div class="kv-list">
                <span class="kv-k">P50 / P95 / P99</span>
                <span class="kv-v">${fmtMs(lat.p50)} / ${fmtMs(lat.p95)} / ${fmtMs(lat.p99)}</span>
                <span class="kv-k">Min – Max (Mean)</span>
                <span class="kv-v">${lat.min !== null ? `${fmtNum(lat.min, "", 2)}–${fmtNum(lat.max, " ms", 2)} (${fmtNum(lat.mean, "", 2)})` : "—"}</span>
                <span class="kv-k">Samples</span>
                <span class="kv-v">${lat.count ?? "—"}</span>
                <span class="kv-k">EoT False Cut-Off</span>
                <span class="kv-v">${lat.eot?.false_cutoff_rate_pct !== undefined ? fmtPct(lat.eot.false_cutoff_rate_pct) : "—"}</span>
              </div>
            </div>

            <div class="track-box">
              <h4>Track 2 · Accents &amp; Code-Switching</h4>
              <div class="kv-list">
                <span class="kv-k">Bare MER</span>
                <span class="kv-v">${fmtPct(t2.bare_mer_pct)}</span>
                <span class="kv-k">Final MER</span>
                <span class="kv-v">${fmtPct(t2.mer_pct)}</span>
                <span class="kv-k">chrF++</span>
                <span class="kv-v">${fmtNum(t2.chrf_pp, "", 2)}</span>
                <span class="kv-k">Layer-1 Hard-Defect Pass</span>
                <span class="kv-v">${fmtPct(t2.layer1_pass_rate_pct)}</span>
              </div>
            </div>

            <div class="track-box">
              <h4>Track 3 · Deck-30 Hotwords</h4>
              <div class="kv-list">
                <span class="kv-k">Hits (Bare → Biased)</span>
                <span class="kv-v">${t3.bare_hits ?? "—"} / ${t3.target_total ?? "—"} → ${t3.biased_hits ?? "—"} / ${t3.target_total ?? "—"}</span>
                <span class="kv-k">Recall (Bare → Biased)</span>
                <span class="kv-v">${fmtPct(t3.bare_recall_pct)} → ${fmtPct(t3.biased_recall_pct)}</span>
                <span class="kv-k">Δ Recall / False Positives</span>
                <span class="kv-v">+${fmtNum(t3.delta_recall_pct, "%", 2)} / ${t3.biased_false_positives ?? t3.false_positives ?? "—"}</span>
                <span class="kv-k">Δ Latency (P95)</span>
                <span class="kv-v">+${fmtMs(t3.delta_latency_ms)}</span>
              </div>
            </div>

            <div class="track-box">
              <h4>Track 4 · Caption Flicker</h4>
              <div class="kv-list">
                <span class="kv-k">Flicker Rate</span>
                <span class="kv-v">${fmtPct(t4.flicker_rate_pct)}</span>
                <span class="kv-k">Normalized Edit Churn</span>
                <span class="kv-v">${fmtNum(t4.normalized_edit_churn, "", 3)}</span>
                <span class="kv-k">Revisions / Transitions</span>
                <span class="kv-v">${t4.revision_count ?? "—"} / ${t4.transitions ?? "—"}</span>
              </div>
            </div>

            <div class="track-box">
              <h4>Track 5 · On-Device Physics</h4>
              <div class="kv-list">
                <span class="kv-k">Peak phys_footprint / RSS</span>
                <span class="kv-v">${fmtNum(t5.phys_footprint_mb ?? t5.peak_rss_mb, " MB", 1)}</span>
                <span class="kv-k">RTF / RTFx</span>
                <span class="kv-v">${t5.rtf !== undefined ? `${fmtNum(t5.rtf, "", 4)} / ${fmtNum(t5.rtfx, "×", 2)}` : "—"}</span>
                <span class="kv-k">Thermal State / Cooldown</span>
                <span class="kv-v">${escapeHtml(t5.thermal_state || "—")}${t5.cooldown_gate_sec ? ` (${t5.cooldown_gate_sec}s)` : ""}</span>
              </div>
            </div>

            <div class="track-box">
              <h4>GSREval · Non-Speech Gate</h4>
              <div class="kv-list">
                <span class="kv-k">Hallucination Text Rate</span>
                <span class="kv-v">${fmtPct(gsr.htr_pct)}</span>
                <span class="kv-k">Hallucinated / Total Clips</span>
                <span class="kv-v">${gsr.hallucinated_clips ?? "—"} / ${gsr.clips ?? "—"}</span>
                <span class="kv-k">Zero-Hallucination Gate</span>
                <span class="kv-v">${gsr.passed === true ? "PASS" : gsr.passed === false ? "FAIL" : "—"}</span>
              </div>
            </div>
          </div>

          ${casesHtml}
        </div>
      </td>
    </tr>
  `;
}

function fmtAxisMs(val) {
  if (val >= 1000) {
    const s = val / 1000;
    return Number.isInteger(s) ? `${s}s` : `${s.toFixed(1)}s`;
  }
  return `${Math.round(val)} ms`;
}

function rectsOverlap(a, b, pad = 0) {
  return !(
    a.x2 + pad <= b.x1 ||
    a.x1 - pad >= b.x2 ||
    a.y2 + pad <= b.y1 ||
    a.y1 - pad >= b.y2
  );
}

function placeCollisionFreeLabels(plotItems, bounds) {
  const { xMin, xMax, yMin, yMax } = bounds;
  // Every dot's core is a hard obstacle so no label covers any dot.
  const dotObstacles = plotItems.map((pt) => ({
    x1: pt.cx - 10,
    y1: pt.cy - 10,
    x2: pt.cx + 10,
    y2: pt.cy + 10,
  }));

  const placedBoxes = [];
  const placements = new Map();

  // Sort high-priority labels first: frontier -> FP warning -> +Ph -> bare
  const ordered = [...plotItems]
    .filter((pt) => pt.labelText)
    .sort((a, b) => {
      if (a.labelPriority !== b.labelPriority) return b.labelPriority - a.labelPriority;
      return b.yVal - a.yVal;
    });

  // 48 candidate offsets radiating outward (ring 1 close, ring 2 medium, ring 3 wide)
  const candidatesSpec = [
    // Close ring (zero leader line needed)
    { dx: 13, dy: 0, anchor: "left", cost: 0 },
    { dx: -13, dy: 0, anchor: "right", cost: 1 },
    { dx: 0, dy: -16, anchor: "center", cost: 2 },
    { dx: 0, dy: 17, anchor: "center", cost: 2.5 },
    { dx: 12, dy: -13, anchor: "left", cost: 3 },
    { dx: 12, dy: 14, anchor: "left", cost: 3.5 },
    { dx: -12, dy: -13, anchor: "right", cost: 4 },
    { dx: -12, dy: 14, anchor: "right", cost: 4.5 },
    // Medium ring (short crisp leader line)
    { dx: 18, dy: -22, anchor: "left", cost: 8 },
    { dx: 18, dy: 23, anchor: "left", cost: 8.5 },
    { dx: -18, dy: -22, anchor: "right", cost: 9 },
    { dx: -18, dy: 23, anchor: "right", cost: 9.5 },
    { dx: 0, dy: -31, anchor: "center", cost: 10 },
    { dx: 0, dy: 32, anchor: "center", cost: 10.5 },
    { dx: 26, dy: 0, anchor: "left", cost: 11 },
    { dx: -26, dy: 0, anchor: "right", cost: 11.5 },
    { dx: 28, dy: -14, anchor: "left", cost: 12 },
    { dx: 28, dy: 15, anchor: "left", cost: 12.5 },
    { dx: -28, dy: -14, anchor: "right", cost: 13 },
    { dx: -28, dy: 15, anchor: "right", cost: 13.5 },
    // Wide ring for dense vertical stacks (e.g. Qwen3 RT / Scribe v2 at ~3.4s)
    { dx: 36, dy: -28, anchor: "left", cost: 18 },
    { dx: 36, dy: 29, anchor: "left", cost: 18.5 },
    { dx: -36, dy: -28, anchor: "right", cost: 19 },
    { dx: -36, dy: 29, anchor: "right", cost: 19.5 },
    { dx: 0, dy: -46, anchor: "center", cost: 20 },
    { dx: 0, dy: 47, anchor: "center", cost: 20.5 },
    { dx: 54, dy: -12, anchor: "left", cost: 22 },
    { dx: 54, dy: 14, anchor: "left", cost: 22.5 },
    { dx: -54, dy: -12, anchor: "right", cost: 23 },
    { dx: -54, dy: 14, anchor: "right", cost: 23.5 },
    { dx: 48, dy: -40, anchor: "left", cost: 26 },
    { dx: 48, dy: 41, anchor: "left", cost: 26.5 },
    { dx: -48, dy: -40, anchor: "right", cost: 27 },
    { dx: -48, dy: 41, anchor: "right", cost: 27.5 },
    { dx: 74, dy: -24, anchor: "left", cost: 32 },
    { dx: 74, dy: 26, anchor: "left", cost: 32.5 },
    { dx: -74, dy: -24, anchor: "right", cost: 33 },
    { dx: -74, dy: 26, anchor: "right", cost: 33.5 },
    { dx: 0, dy: -62, anchor: "center", cost: 35 },
    { dx: 0, dy: 63, anchor: "center", cost: 35.5 },
  ];

  const pillH = 18;
  for (const pt of ordered) {
    const pillW = Math.ceil(pt.labelText.length * 6.45 + 12);
    let chosen = null;

    for (const c of candidatesSpec) {
      let x1;
      if (c.anchor === "left") x1 = pt.cx + c.dx;
      else if (c.anchor === "right") x1 = pt.cx + c.dx - pillW;
      else x1 = pt.cx + c.dx - pillW / 2;
      const y1 = pt.cy + c.dy - pillH / 2;
      const box = { x1, y1, x2: x1 + pillW, y2: y1 + pillH };

      if (box.x1 < xMin || box.x2 > xMax || box.y1 < yMin || box.y2 > yMax) continue;
      if (dotObstacles.some((obs) => rectsOverlap(box, obs, 2))) continue;
      if (placedBoxes.some((prev) => rectsOverlap(box, prev, 4))) continue;

      chosen = { ...box, cx: (box.x1 + box.x2) / 2, cy: (box.y1 + box.y2) / 2 };
      break;
    }

    if (chosen) {
      placedBoxes.push(chosen);
      placements.set(pt.key, chosen);
    }
  }
  return placements;
}

function renderParetoPlot(entries) {
  const svg = document.getElementById("pareto-svg");
  const tooltip = document.getElementById("plot-tooltip");
  const wrap = document.getElementById("pareto-wrap");
  if (!svg || !tooltip || !wrap) return;
  const pal = getThemePalette();

  const width = 920;
  const height = 430;
  const pad = { top: 34, right: 36, bottom: 54, left: 66 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  let rawPoints = entries
    .map((entry) => {
      const lat = extractLatency(entry);
      const yMetric = extractYMetric(entry, state.paretoY);
      if (lat.p95 === null || yMetric.value === null) return null;
      const t3 = entry?.tracks?.track3_hotwords || {};
      const fp = t3.false_positives ?? t3.biased_false_positives ?? 0;
      return {
        key: entry.run_id,
        entry,
        baseKey: baseEngineKey(entry),
        xVal: lat.p95,
        yVal: yMetric.value,
        latLabel: lat.label,
        yLabel: yMetric.label,
        yUnit: yMetric.unit,
        fp,
        isEchoWarning: state.paretoY === "deck30" && fp > 2,
      };
    })
    .filter(Boolean);

  // On Track 2 (FLEURS chrF++), bare/+native/+phonetic variants of the same engine share
  // identical Track 2 accuracy; collapse to 1 crisp point per base engine so dots don't stack.
  let dedupNote = "";
  if (state.paretoY === "track2") {
    const byBase = new Map();
    for (const pt of rawPoints) {
      const prev = byBase.get(pt.baseKey);
      const isBare = !String(pt.entry.adapter_id || "").includes("+");
      if (!prev || isBare) byBase.set(pt.baseKey, pt);
    }
    if (byBase.size < rawPoints.length) {
      dedupNote = `Showing ${byBase.size} unique engines (Track 2 FLEURS is identical across hotword variants)`;
      rawPoints = [...byBase.values()];
    }
  }

  const points = rawPoints;
  const yTitle =
    state.paretoY === "track2"
      ? "Track 2 Accuracy (chrF++ · higher is better)"
      : "Deck-30 Term Recall (% · higher is better)";

  if (points.length === 0) {
    svg.innerHTML = `
      <rect x="${pad.left}" y="${pad.top}" width="${plotW}" height="${plotH}" rx="6" fill="${pal.canvasBg}" stroke="${pal.canvasStroke}" />
      <text x="${width / 2}" y="${height / 2}" text-anchor="middle" fill="${pal.tickText}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="13">
        No matching entries with both Latency P95 and ${escapeHtml(state.paretoY === "track2" ? "Track 2" : "Deck-30")} metrics for current filter.
      </text>
    `;
    return;
  }

  const minDataX = Math.min(...points.map((p) => p.xVal));
  const maxDataX = Math.max(...points.map((p) => p.xVal), 10);
  const useLogX = state.paretoScale === "log" && minDataX > 0 && maxDataX / Math.max(minDataX, 1) >= 2.2;

  let scaleX;
  let xTickValues;
  let xAxisTitle;
  let xMaxLinear = 0;

  if (useLogX) {
    const logMin = Math.log10(Math.max(10, minDataX * 0.72));
    const logMax = Math.log10(maxDataX * 1.28);
    scaleX = (x) => pad.left + ((Math.log10(Math.max(x, 1)) - logMin) / Math.max(logMax - logMin, 0.1)) * plotW;
    const candidateTicks = [50, 100, 200, 300, 500, 1000, 1500, 2000, 3500, 5000, 7000, 10000];
    xTickValues = candidateTicks.filter((v) => Math.log10(v) >= logMin && Math.log10(v) <= logMax);
    xAxisTitle = "Latency P95 (Log scale · lower is faster)";
  } else {
    const step = maxDataX > 4000 ? 1000 : maxDataX > 1500 ? 500 : maxDataX > 300 ? 200 : 20;
    xMaxLinear = Math.ceil((maxDataX * 1.12) / step) * step;
    scaleX = (x) => pad.left + (x / Math.max(xMaxLinear, 1)) * plotW;
    xTickValues = [];
    for (let v = 0; v <= xMaxLinear; v += step) xTickValues.push(v);
    xAxisTitle = "Latency P95 (Linear scale · lower is faster)";
  }

  const minDataY = Math.min(...points.map((p) => p.yVal));
  const yTickMin = state.paretoY === "track2" ? Math.max(0, Math.floor((minDataY - 3) / 5) * 5) : 0;
  const yTickMax = state.paretoY === "track2" ? Math.min(100, Math.ceil((Math.max(...points.map((p) => p.yVal)) + 3) / 5) * 5) : 100;
  const yMin = yTickMin;
  const yMax = state.paretoY === "track2" ? yTickMax + 1.5 : 104;

  const scaleY = (y) => pad.top + plotH - ((y - yMin) / Math.max(yMax - yMin, 1)) * plotH;

  // Assign screen coordinates
  for (const pt of points) {
    pt.cx = scaleX(pt.xVal);
    pt.cy = scaleY(pt.yVal);
  }

  // Clean Pareto frontier (strictly excludes FP>2 prompt-echo failures and near-identical X cliff drops)
  const frontierEligible = points.filter((p) => !p.isEchoWarning);
  const sortedForFrontier = [...frontierEligible].sort((a, b) => a.xVal - b.xVal || b.yVal - a.yVal);
  const frontier = [];
  for (const pt of sortedForFrontier) {
    // Collapse points within 2.5% X of a higher-Y point (e.g., bare vs +Ph only 5ms apart)
    const dominatedWithinTieBand = frontierEligible.some(
      (q) => q !== pt && q.xVal <= pt.xVal * 1.025 && q.yVal > pt.yVal
    );
    if (dominatedWithinTieBand) continue;
    if (frontier.length === 0 || pt.yVal > frontier[frontier.length - 1].yVal) {
      frontier.push(pt);
    }
  }
  const frontierKeys = new Set(frontier.map((p) => p.key));

  // Merge labels for exact duplicate coordinates (e.g. Apple Speech bare == +Native, Gemini bare == +Native)
  const seenCoordGroups = new Map();
  for (const pt of points) {
    const bucket = `${Math.round(pt.cx / 3)}_${Math.round(pt.cy / 3)}`;
    if (!seenCoordGroups.has(bucket)) seenCoordGroups.set(bucket, []);
    seenCoordGroups.get(bucket).push(pt);
  }

  for (const group of seenCoordGroups.values()) {
    if (group.length === 1) {
      const pt = group[0];
      pt.labelText = shortLabel(pt.entry);
    } else {
      // Label once cleanly as "Engine (bare/+Native)" and leave duplicate dot unlabeled statically
      group.sort((a, b) => String(a.entry.adapter_id).length - String(b.entry.adapter_id).length);
      const primary = group[0];
      const hasNative = group.some((g) => String(g.entry.adapter_id).includes("+native-hotwords"));
      primary.labelText = hasNative ? `${shortLabel(primary.entry)} (=+Native)` : shortLabel(primary.entry);
      for (let i = 1; i < group.length; i++) {
        group[i].labelText = "";
        // Subtle 4px horizontal offset so both dots remain clickable
        group[i].cx += 4 * i;
      }
    }
  }

  for (const pt of points) {
    if (frontierKeys.has(pt.key)) pt.labelPriority = 4;
    else if (pt.isEchoWarning) pt.labelPriority = 3.5;
    else if (String(pt.entry.adapter_id).includes("+phonetic")) pt.labelPriority = 3;
    else if (String(pt.entry.adapter_id).includes("+native")) pt.labelPriority = 2;
    else pt.labelPriority = 1;
  }

  // Compute collision-free label positions inside plot bounds
  const labelBoxes = placeCollisionFreeLabels(points, {
    xMin: pad.left + 4,
    xMax: width - pad.right - 4,
    yMin: pad.top + 4,
    yMax: pad.top + plotH - 4,
  });

  // Grid & Axes
  let gridSvg = "";
  for (const val of xTickValues) {
    const cx = scaleX(val);
    gridSvg += `
      <line x1="${cx.toFixed(1)}" y1="${pad.top}" x2="${cx.toFixed(1)}" y2="${pad.top + plotH}" stroke="${pal.gridStroke}" stroke-dasharray="3 4" />
      <text x="${cx.toFixed(1)}" y="${pad.top + plotH + 20}" text-anchor="middle" fill="${pal.tickText}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="11">${escapeHtml(fmtAxisMs(val))}</text>
    `;
  }

  const ySteps = 5;
  for (let i = 0; i <= ySteps; i++) {
    const val = yTickMin + ((yTickMax - yTickMin) / ySteps) * i;
    const cy = scaleY(val);
    const valTxt = Number.isInteger(val) ? String(val) : val.toFixed(1);
    gridSvg += `
      <line x1="${pad.left}" y1="${cy.toFixed(1)}" x2="${pad.left + plotW}" y2="${cy.toFixed(1)}" stroke="${pal.gridStroke}" stroke-dasharray="3 4" />
      <text x="${pad.left - 10}" y="${(cy + 4).toFixed(1)}" text-anchor="end" fill="${pal.tickText}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="11">${valTxt}${state.paretoY === "deck30" ? "%" : ""}</text>
    `;
  }

  // Only show 80ms delta-latency gate when the chart X-axis is actually sub-500ms delta latency
  let gateLineSvg = "";
  if (state.paretoY === "deck30" && !useLogX && xMaxLinear <= 500 && 80 <= xMaxLinear) {
    const gx = scaleX(80);
    gateLineSvg = `
      <line x1="${gx}" y1="${pad.top}" x2="${gx}" y2="${pad.top + plotH}" stroke="${pal.gateStroke}" stroke-width="1.4" stroke-dasharray="5 4" />
      <text x="${gx + 7}" y="${pad.top + plotH - 10}" text-anchor="start" fill="${pal.gateText}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="10.5">Deck-30 ΔLat Gate (80 ms)</text>
    `;
  }

  // Subtle vertical bare -> +Phonetic upgrade arrows in Deck-30 mode
  let liftLinesSvg = "";
  if (state.paretoY === "deck30") {
    const bareByBase = new Map();
    const phByBase = new Map();
    for (const pt of points) {
      const aid = String(pt.entry.adapter_id || "");
      if (!aid.includes("+")) bareByBase.set(pt.baseKey, pt);
      if (aid.includes("+phonetic")) phByBase.set(pt.baseKey, pt);
    }
    for (const [base, phPt] of phByBase.entries()) {
      const bPt = bareByBase.get(base);
      if (!bPt || phPt.yVal <= bPt.yVal) continue;
      liftLinesSvg += `
        <line x1="${bPt.cx.toFixed(1)}" y1="${(bPt.cy - 7).toFixed(1)}" x2="${phPt.cx.toFixed(1)}" y2="${(phPt.cy + 8).toFixed(1)}"
              stroke="${pal.liftStroke}" stroke-width="1.5" stroke-dasharray="2 3" />
      `;
    }
  }

  const idealLabel =
    state.paretoY === "deck30"
      ? "↖ PARETO IDEAL (FAST + ACCURATE · FP ≤ 2)"
      : "↖ PARETO IDEAL (FAST + ACCURATE)";
  const idealSvg = `
    <rect x="${pad.left}" y="${pad.top}" width="${Math.min(plotW * 0.28, 220)}" height="${Math.min(plotH * 0.30, 100)}" fill="${pal.idealFill}" rx="4" />
    <text x="${pad.left}" y="${pad.top - 11}" fill="${pal.idealText}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="10.5" font-weight="600">${idealLabel}</text>
    ${
      dedupNote
        ? `<text x="${pad.left + plotW}" y="${pad.top - 11}" text-anchor="end" fill="${pal.tickText}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="10.5">${escapeHtml(dedupNote)}</text>`
        : ""
    }
  `;

  let frontierSvg = "";
  if (frontier.length >= 2) {
    const polyPts = frontier.map((p) => `${p.cx.toFixed(1)},${p.cy.toFixed(1)}`).join(" ");
    frontierSvg = `<polyline points="${polyPts}" fill="none" stroke="${pal.frontierStroke}" stroke-width="2" stroke-dasharray="6 4" />`;
  }

  // Leader lines layer (drawn under dots and labels)
  let leadersSvg = "";
  for (const pt of points) {
    const box = labelBoxes.get(pt.key);
    if (!box) continue;
    const nearX = Math.max(box.x1, Math.min(pt.cx, box.x2));
    const nearY = Math.max(box.y1, Math.min(pt.cy, box.y2));
    const dist = Math.hypot(nearX - pt.cx, nearY - pt.cy);
    if (dist > 14) {
      leadersSvg += `<line x1="${pt.cx.toFixed(1)}" y1="${pt.cy.toFixed(1)}" x2="${nearX.toFixed(1)}" y2="${nearY.toFixed(1)}" stroke="${pt.isEchoWarning ? pal.leaderWarn : pal.leaderNormal}" stroke-width="1" stroke-dasharray="2 2" />`;
    }
  }

  // Dots layer
  const pointsSvg = points
    .map((pt, idx) => {
      const color = pal.modeColors[pt.entry.mode] || pal.tickText;
      const isProxy = pt.entry.transport === "openrouter-proxy";
      const isRefOnly = pt.entry.shipping_status === "benchmark-reference-only";
      const isExpanded = state.expandedRunId === pt.entry.run_id;
      const isFrontier = frontierKeys.has(pt.key);

      return `
        <g class="plot-point" tabindex="0" role="button" data-point-idx="${idx}"
           aria-label="${escapeHtml(pt.entry.adapter_id)}: latency ${pt.xVal} ms, ${escapeHtml(pt.yLabel)} ${pt.yVal}${pt.yUnit}">
          <circle cx="${pt.cx.toFixed(1)}" cy="${pt.cy.toFixed(1)}" r="${isExpanded ? 14 : isFrontier ? 11.5 : 9.5}" fill="${color}" fill-opacity="${isExpanded ? 0.26 : isFrontier ? 0.18 : 0.12}" />
          ${
            pt.isEchoWarning
              ? `<circle cx="${pt.cx.toFixed(1)}" cy="${pt.cy.toFixed(1)}" r="10.5" fill="none" stroke="${pal.warnStroke}" stroke-width="1.8" stroke-dasharray="3 2" />`
              : isProxy
              ? `<circle cx="${pt.cx.toFixed(1)}" cy="${pt.cy.toFixed(1)}" r="10.5" fill="none" stroke="${pal.proxyStroke}" stroke-width="1.6" stroke-dasharray="3 2" />`
              : ""
          }
          ${
            isRefOnly
              ? `<rect x="${(pt.cx - 9).toFixed(1)}" y="${(pt.cy - 9).toFixed(1)}" width="18" height="18" transform="rotate(45 ${pt.cx.toFixed(1)} ${pt.cy.toFixed(1)})" fill="none" stroke="${pal.proxyStroke}" stroke-width="1.4" />`
              : ""
          }
          <circle class="point-core" cx="${pt.cx.toFixed(1)}" cy="${pt.cy.toFixed(1)}" r="${isFrontier ? 6.2 : 5.4}" fill="${color}" stroke="${pal.dotStroke}" stroke-width="1.8" />
        </g>
      `;
    })
    .join("");

  // Collision-free crisp label pills layer (always rendered on top of grid & dots)
  const labelsSvg = points
    .map((pt, idx) => {
      const box = labelBoxes.get(pt.key);
      if (!box || !pt.labelText) return "";
      const isFrontier = frontierKeys.has(pt.key);
      const borderCol = pt.isEchoWarning
        ? pal.pillWarnBorder
        : isFrontier
        ? pal.pillFrontierBorder
        : pal.pillNormalBorder;
      const fillCol = pt.isEchoWarning ? pal.pillWarnBg : isFrontier ? pal.pillFrontierBg : pal.pillNormalBg;
      const textCol = pt.isEchoWarning ? pal.pillWarnText : isFrontier ? pal.pillFrontierText : pal.pillNormalText;

      return `
        <g class="plot-point" data-point-idx="${idx}">
          <rect x="${box.x1.toFixed(1)}" y="${box.y1.toFixed(1)}" width="${(box.x2 - box.x1).toFixed(1)}" height="${(box.y2 - box.y1).toFixed(1)}" rx="${pal.isGlass ? "6" : "3"}"
                fill="${fillCol}" fill-opacity="0.96" stroke="${borderCol}" stroke-width="1" />
          <text x="${box.cx.toFixed(1)}" y="${(box.cy + 3.6).toFixed(1)}" text-anchor="middle" fill="${textCol}"
                font-family="IBM Plex Mono, ui-monospace, monospace" font-size="10.5" font-weight="${isFrontier || pt.isEchoWarning ? "600" : "500"}">
            ${escapeHtml(pt.labelText)}
          </text>
        </g>
      `;
    })
    .join("");

  svg.innerHTML = `
    <rect x="${pad.left}" y="${pad.top}" width="${plotW}" height="${plotH}" rx="${pal.isGlass ? "8" : "0"}" fill="${pal.canvasBg}" stroke="${pal.canvasStroke}" />
    ${idealSvg}
    ${gridSvg}
    ${gateLineSvg}
    ${liftLinesSvg}
    ${frontierSvg}
    ${leadersSvg}
    <line x1="${pad.left}" y1="${pad.top + plotH}" x2="${pad.left + plotW}" y2="${pad.top + plotH}" stroke="${pal.axisStroke}" stroke-width="1.2" />
    <line x1="${pad.left}" y1="${pad.top}" x2="${pad.left}" y2="${pad.top + plotH}" stroke="${pal.axisStroke}" stroke-width="1.2" />
    <text x="${pad.left + plotW / 2}" y="${height - 12}" text-anchor="middle" fill="${pal.axisTitle}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="11.5" font-weight="500">
      ${escapeHtml(xAxisTitle)}
    </text>
    <text x="18" y="${pad.top + plotH / 2}" text-anchor="middle" fill="${pal.axisTitle}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="11.5" font-weight="500" transform="rotate(-90 18 ${pad.top + plotH / 2})">
      ${escapeHtml(yTitle)}
    </text>
    ${pointsSvg}
    ${labelsSvg}
  `;

  function showTooltip(pt, clientX, clientY) {
    const e = pt.entry;
    const t2 = e?.tracks?.track2_accuracy || {};
    const t3 = e?.tracks?.track3_hotwords || {};
    const t4 = e?.tracks?.track4_flicker || {};
    const gsr = e?.tracks?.gsr_non_speech || {};
    const lat = extractLatency(e);
    const fp = t3.false_positives ?? t3.biased_false_positives;

    const badges = [
      renderModeBadge(e.mode),
      renderTransportBadge(e.transport),
      renderLicenseAndShippingBadges(e),
    ].join("");

    tooltip.innerHTML = `
      <div class="tt-head">${escapeHtml(e.adapter_id)}</div>
      <div class="tt-sub">${escapeHtml(e.model_version || e.run_id)} · ${escapeHtml(e.provenance)}</div>
      <div class="tt-grid">
        <span class="tt-k">${escapeHtml(lat.label)} P95</span>
        <span class="tt-v">${fmtMs(lat.p95)}</span>
        <span class="tt-k">Deck-30 Recall (FP)</span>
        <span class="tt-v">${fmtPct(t3.bare_recall_pct)} → ${fmtPct(t3.biased_recall_pct)}${fp !== undefined ? ` (FP=${fp})` : ""}</span>
        <span class="tt-k">Track 2 MER / chrF++</span>
        <span class="tt-v">${fmtPct(t2.mer_pct)} / ${fmtNum(t2.chrf_pp, "", 1)}</span>
        <span class="tt-k">Flicker / GSREval</span>
        <span class="tt-v">${fmtPct(t4.flicker_rate_pct)} / ${fmtPct(gsr.htr_pct)}</span>
      </div>
      <div class="tt-badges">${badges}</div>
    `;

    const rect = wrap.getBoundingClientRect();
    let left = clientX - rect.left + 14;
    let top = clientY - rect.top - 14;
    if (left + 290 > rect.width) left = Math.max(8, clientX - rect.left - 290);
    if (top + 170 > rect.height) top = Math.max(8, rect.height - 180);
    if (top < 8) top = 8;

    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
    tooltip.classList.add("visible");
  }

  function hideTooltip() {
    tooltip.classList.remove("visible");
  }

  svg.querySelectorAll(".plot-point").forEach((node) => {
    const idx = Number(node.getAttribute("data-point-idx"));
    const pt = points[idx];
    if (!pt) return;

    node.addEventListener("mouseenter", (ev) => showTooltip(pt, ev.clientX, ev.clientY));
    node.addEventListener("mousemove", (ev) => showTooltip(pt, ev.clientX, ev.clientY));
    node.addEventListener("mouseleave", hideTooltip);
    node.addEventListener("focus", () => {
      const box = node.getBoundingClientRect();
      showTooltip(pt, box.left + box.width / 2, box.top + box.height / 2);
    });
    node.addEventListener("blur", hideTooltip);
    node.addEventListener("click", () => {
      state.expandedRunId = state.expandedRunId === pt.entry.run_id ? null : pt.entry.run_id;
      renderAll();
      const row = document.querySelector(`tr.entry-row[data-run-id="${CSS.escape(pt.entry.run_id)}"]`);
      if (row) row.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    node.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        node.dispatchEvent(new MouseEvent("click"));
      }
    });
  });
}

function renderTable(entries) {
  const thead = document.getElementById("lb-head");
  const tbody = document.getElementById("lb-body");
  const callout = document.getElementById("track-callout");
  if (!thead || !tbody) return;

  if (callout) {
    callout.innerHTML = TRACK_DESCRIPTIONS[state.activeTrack] || TRACK_DESCRIPTIONS.overview;
  }

  const columns = getColumnsForTrack(state.activeTrack);
  thead.innerHTML = `
    <tr>
      ${columns
        .map((col) => {
          const active = state.sortKey === col.key;
          const ariaSort = active ? (state.sortDir === "asc" ? "ascending" : "descending") : "none";
          const ind = active ? (state.sortDir === "asc" ? "▲" : "▼") : "⇅";
          return `
            <th aria-sort="${ariaSort}">
              <button type="button" class="sort-btn" data-sort-key="${escapeHtml(col.key)}">
                <span>${escapeHtml(col.label)}</span>
                <span class="sort-ind" aria-hidden="true">${ind}</span>
              </button>
            </th>
          `;
        })
        .join("")}
    </tr>
  `;

  thead.querySelectorAll(".sort-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-sort-key");
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortKey = key;
        state.sortDir = ["p50_ms", "p95_ms", "p99_ms", "mer_pct", "bare_mer_pct", "flicker_rate", "edit_churn", "peak_mem", "gsr_htr", "adapter"].includes(key)
          ? "asc"
          : "desc";
      }
      renderTable(entries);
    });
  });

  if (entries.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="${columns.length}" class="empty-state">
          No scorecards match the active mode/search filter. Switch to <strong>All</strong> modes or clear search.
        </td>
      </tr>
    `;
    return;
  }

  const sorted = sortEntries(entries);
  tbody.innerHTML = sorted
    .map((entry) => {
      const isExpanded = state.expandedRunId === entry.run_id;
      const cells = columns.map((c) => `<td>${renderCellValue(entry, c.key)}</td>`).join("");
      const rowHtml = `
        <tr class="entry-row ${isExpanded ? "expanded" : ""}" data-run-id="${escapeHtml(entry.run_id)}" tabindex="0" aria-expanded="${isExpanded}">
          ${cells}
        </tr>
      `;
      return isExpanded ? rowHtml + renderDetailDrawer(entry, columns.length) : rowHtml;
    })
    .join("");

  tbody.querySelectorAll("tr.entry-row").forEach((row) => {
    const runId = row.getAttribute("data-run-id");
    const toggle = () => {
      state.expandedRunId = state.expandedRunId === runId ? null : runId;
      renderAll();
    };
    row.addEventListener("click", toggle);
    row.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        toggle();
      }
    });
  });

  tbody.querySelectorAll(".mini-copy").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const text = btn.getAttribute("data-copy-text") || "";
      copyToClipboard(text, btn, "Copied");
    });
  });
}

function renderVendorPRs(data) {
  const container = document.getElementById("vendor-pr-grid");
  if (!container) return;

  const list = Array.isArray(data?.vendor_pr_ready) && data.vendor_pr_ready.length > 0
    ? data.vendor_pr_ready
    : Object.entries(VENDOR_STUB_DETAILS).map(([adapter_id, info]) => ({ adapter_id, name: info.name }));

  container.innerHTML = list
    .map((item) => {
      const meta = VENDOR_STUB_DETAILS[item.adapter_id] || {
        envKey: "PROVIDER_API_KEY",
        transport: "direct-ws",
        caps: ["partials", "hotwords"],
        note: "Pre-wired streaming stub ready for vendor or community PR.",
      };
      const capsHtml = meta.caps.map((c) => `<span class="pill pill-muted">${escapeHtml(c)}</span>`).join("");
      return `
        <article class="vendor-card">
          <div class="vendor-card-head">
            <span class="vendor-name">${escapeHtml(item.name)}</span>
            <span class="pill pill-warn">PR Ready</span>
          </div>
          <div class="vendor-meta">
            <code>${escapeHtml(item.adapter_id)}</code> · <code>${escapeHtml(meta.transport)}</code> · <code>${escapeHtml(meta.envKey)}</code>
          </div>
          <div class="vendor-meta">${escapeHtml(meta.note)}</div>
          <div class="vendor-caps">${capsHtml}</div>
        </article>
      `;
    })
    .join("");
}

function renderKPIs(data) {
  const entries = data?.entries || [];
  const countEl = document.getElementById("kpi-runs");
  const updatedEl = document.getElementById("kpi-updated");
  const sourceEl = document.getElementById("kpi-source");
  const prCountEl = document.getElementById("kpi-vendor-prs");

  if (countEl) countEl.textContent = String(entries.length);
  if (updatedEl) {
    const rawTs = data?.generated_at_utc || "—";
    updatedEl.textContent = rawTs.replace("T", " ").replace("Z", " UTC");
  }
  if (sourceEl) sourceEl.textContent = state.sourceLabel || "loaded";
  if (prCountEl) prCountEl.textContent = String((data?.vendor_pr_ready || []).length || 3);

  // Update mode filter counts
  const counts = {
    all: entries.length,
    local: entries.filter((e) => e.mode === "local").length,
    cloud: entries.filter((e) => e.mode === "cloud").length,
    hybrid: entries.filter((e) => e.mode === "hybrid").length,
  };
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    const mode = btn.getAttribute("data-mode");
    const countSpan = btn.querySelector(".mode-count");
    if (countSpan && mode in counts) {
      countSpan.textContent = `(${counts[mode]})`;
    }
  });
}

function renderAll() {
  if (!state.data) return;
  const filtered = getFilteredEntries();
  renderKPIs(state.data);
  renderParetoPlot(filtered);
  renderTable(filtered);
}

async function copyToClipboard(text, btn, copiedLabel = "Copied ✓") {
  const original = btn.textContent;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    btn.textContent = copiedLabel;
    btn.classList.add("copied");
    window.setTimeout(() => {
      btn.textContent = original;
      btn.classList.remove("copied");
    }, 1800);
  } catch {
    btn.textContent = "Copy failed";
    window.setTimeout(() => {
      btn.textContent = original;
    }, 1800);
  }
}

function bindControls() {
  // Quickstart copy
  const copyQuickBtn = document.getElementById("copy-quickstart-btn");
  const quickCmd = document.getElementById("quickstart-cmd");
  if (copyQuickBtn && quickCmd) {
    copyQuickBtn.addEventListener("click", () => {
      copyToClipboard(quickCmd.textContent.trim(), copyQuickBtn);
    });
  }

  // Track 1-5 filter tabs
  document.querySelectorAll(".track-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      const track = tab.getAttribute("data-track") || "overview";
      state.activeTrack = track;
      document.querySelectorAll(".track-tab").forEach((t) => {
        t.setAttribute("aria-selected", String(t === tab));
      });
      if (track === "track2") {
        state.paretoY = "track2";
        syncParetoButtons();
      } else if (track === "track3") {
        state.paretoY = "deck30";
        syncParetoButtons();
      }
      renderAll();
    });
  });

  // Mode filters
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeMode = btn.getAttribute("data-mode") || "all";
      document.querySelectorAll(".mode-btn").forEach((b) => {
        b.setAttribute("aria-pressed", String(b === btn));
      });
      renderAll();
    });
  });

  // Pareto Y-axis toggle
  document.querySelectorAll("[data-pareto-y]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.paretoY = btn.getAttribute("data-pareto-y") || "deck30";
      syncParetoButtons();
      renderAll();
    });
  });

  // Pareto X-scale toggle (Log vs Linear)
  document.querySelectorAll("[data-pareto-scale]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.paretoScale = btn.getAttribute("data-pareto-scale") || "log";
      syncParetoButtons();
      renderAll();
    });
  });

  // Search box
  const searchInput = document.getElementById("lb-search");
  if (searchInput) {
    searchInput.addEventListener("input", () => {
      state.searchQuery = searchInput.value;
      renderAll();
    });
  }

  // Live theme switcher (Paper / Atmospheric Glass)
  document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = btn.getAttribute("data-theme-choice") === "glass" ? "glass" : "paper";
      applyTheme(next);
    });
  });

  // Changed-My-Mind case selector
  const cmmSelect = document.getElementById("cmm-case-select");
  if (cmmSelect) {
    cmmSelect.addEventListener("change", () => {
      state.cmmCaseId = cmmSelect.value;
      state.cmmSelectedKey = null;
      renderCmmHeatmap();
    });
  }

  // Overlap & Backchannel case selector
  const ovSelect = document.getElementById("ov-case-select");
  if (ovSelect) {
    ovSelect.addEventListener("change", () => {
      state.ovCaseId = ovSelect.value;
      state.ovSelectedKey = null;
      renderOverlapHeatmap();
    });
  }

  // Wave 2 Acoustic Degradation case selector
  const acSelect = document.getElementById("ac-case-select");
  if (acSelect) {
    acSelect.addEventListener("change", () => {
      state.acCaseId = acSelect.value;
      state.acSelectedKey = null;
      renderAcousticHeatmap();
    });
  }
}

function classifyCmmOutcome(outcome) {
  switch (outcome) {
    case "SAFE_SINGLE_COMMIT":
      return { code: "OK", cls: "cmm-safe", pillCls: "pill-pass", label: "Safe Single Commit" };
    case "EAGER_SPECULATIVE_RESUMED_SAFE":
      return { code: "EAGER", cls: "cmm-eager", pillCls: "pill-cloud", label: "Eager Speculative → Resumed Safe" };
    case "PREMATURE_WRONG_COMMIT_THEN_REPAIR":
      return { code: "EARLY", cls: "cmm-premature", pillCls: "pill-warn", label: "Premature Wrong Commit → Repair" };
    case "SELF_CONDITIONING_COLLAPSE":
      return { code: "CLPS", cls: "cmm-collapse", pillCls: "pill-fail", label: "Self-Conditioning Collapse" };
    case "MISSED_OR_WRONG_VALUE":
      return { code: "MISS", cls: "cmm-miss", pillCls: "pill-fail", label: "Missed / Unsupported Language" };
    default:
      return { code: "ERR", cls: "cmm-collapse", pillCls: "pill-fail", label: outcome || "Unknown" };
  }
}

function renderCmmInspector(row) {
  const box = document.getElementById("cmm-inspector");
  if (!box) return;
  if (!row) {
    box.innerHTML = "Select any heatmap cell above to inspect committed values and exact transcript.";
    return;
  }
  const meta = classifyCmmOutcome(row.outcome);
  const committed = Array.isArray(row.committed_values_at_eot) && row.committed_values_at_eot.length
    ? `[${row.committed_values_at_eot.join(", ")}]`
    : "[]";
  const eager = Array.isArray(row.eager_values_at_eot) && row.eager_values_at_eot.length
    ? ` · Eager: [${row.eager_values_at_eot.join(", ")}]`
    : "";
  const engineLabel = CMM_ENGINE_LABELS[row.engine] || row.engine;

  box.innerHTML = `
    <div class="cmm-insp-top">
      <div class="cmm-insp-meta">
        <strong class="mono">${escapeHtml(engineLabel)}</strong>
        <span class="pill pill-muted">${escapeHtml(row.mode)}</span>
        <span class="pill pill-muted num">Δt = ${escapeHtml(row.pause_ms)} ms</span>
        <span class="pill ${meta.pillCls}">${escapeHtml(meta.label)}</span>
      </div>
      <div class="cmm-insp-vals mono">
        Committed at EoT: <strong>${escapeHtml(committed)}</strong>${escapeHtml(eager)} · Acted: <strong>${escapeHtml(row.final_acted_value ?? "—")}</strong>
      </div>
    </div>
    <p class="cmm-insp-transcript">“${escapeHtml(row.final_transcript || "(empty)")}”</p>
  `;
}

function renderCmmHeatmap() {
  const tbody = document.getElementById("cmm-body");
  const thead = document.getElementById("cmm-head");
  const select = document.getElementById("cmm-case-select");
  if (!tbody || !thead || !state.cmmData) return;

  const pauses = Array.isArray(state.cmmData.pauses_ms)
    ? state.cmmData.pauses_ms
    : [0, 200, 400, 600, 800, 1000, 1200, 1500, 2000];
  const cases = Array.isArray(state.cmmData.cases) ? state.cmmData.cases : [];

  if (select && select.options.length !== cases.length && cases.length > 0) {
    select.innerHTML = cases
      .map((cid) => `<option value="${escapeHtml(cid)}">${escapeHtml(CMM_CASE_LABELS[cid] || cid)}</option>`)
      .join("");
    if (cases.includes(state.cmmCaseId)) {
      select.value = state.cmmCaseId;
    } else {
      state.cmmCaseId = cases[0];
      select.value = cases[0];
    }
  }

  const caseRows = (state.cmmData.rows || []).filter((r) => r.case_id === state.cmmCaseId);
  const byEngine = new Map();
  for (const r of caseRows) {
    if (!byEngine.has(r.engine)) {
      byEngine.set(r.engine, { engine: r.engine, mode: r.mode, cells: new Map() });
    }
    byEngine.get(r.engine).cells.set(Number(r.pause_ms), r);
  }

  // Order streaming/real-time engines first, then local batch baselines
  const modeRank = (m) => (m === "local-streaming" ? 0 : m.startsWith("cloud-") ? 1 : 2);
  const engineGroups = [...byEngine.values()].sort(
    (a, b) => modeRank(a.mode) - modeRank(b.mode) || a.engine.localeCompare(b.engine)
  );

  thead.innerHTML = `
    <tr>
      <th>Engine</th>
      <th>Mode</th>
      ${pauses.map((p) => `<th class="num cmm-th-ms">${escapeHtml(p)}ms</th>`).join("")}
    </tr>
  `;

  if (engineGroups.length === 0) {
    tbody.innerHTML = `<tr><td colspan="${pauses.length + 2}" class="empty-state">No runs recorded for <code>${escapeHtml(state.cmmCaseId)}</code>.</td></tr>`;
    renderCmmInspector(null);
    return;
  }

  // Pick default highlighted cell if none selected: prefer collapse -> eager -> premature -> first cell
  let selectedRow = null;
  if (state.cmmSelectedKey) {
    selectedRow = caseRows.find((r) => `${r.engine}:${r.pause_ms}` === state.cmmSelectedKey) || null;
  }
  if (!selectedRow) {
    selectedRow =
      caseRows.find((r) => r.outcome === "SELF_CONDITIONING_COLLAPSE") ||
      caseRows.find((r) => r.outcome === "EAGER_SPECULATIVE_RESUMED_SAFE") ||
      caseRows.find((r) => r.outcome === "PREMATURE_WRONG_COMMIT_THEN_REPAIR") ||
      caseRows[0] ||
      null;
    state.cmmSelectedKey = selectedRow ? `${selectedRow.engine}:${selectedRow.pause_ms}` : null;
  }

  const rowIndex = new Map();
  tbody.innerHTML = engineGroups
    .map((g) => {
      const displayName = CMM_ENGINE_LABELS[g.engine] || g.engine;
      const modeCls = g.mode.startsWith("cloud") ? "pill-cloud" : g.mode === "local-streaming" ? "pill-hybrid" : "pill-local";
      const cellsHtml = pauses
        .map((p) => {
          const r = g.cells.get(p);
          if (!r) {
            return `<td class="cmm-td"><span class="cmm-dash" aria-label="Not evaluated at ${p} ms">—</span></td>`;
          }
          const key = `${r.engine}:${r.pause_ms}`;
          rowIndex.set(key, r);
          const meta = classifyCmmOutcome(r.outcome);
          const isSelected = state.cmmSelectedKey === key;
          const committed = Array.isArray(r.committed_values_at_eot) ? r.committed_values_at_eot.join("→") : "";
          return `
            <td class="cmm-td">
              <button
                type="button"
                class="cmm-cell ${meta.cls}${isSelected ? " is-selected" : ""}"
                data-cmm-key="${escapeHtml(key)}"
                aria-pressed="${isSelected}"
                title="${escapeHtml(`${displayName} @ ${p} ms: ${meta.label} [${committed}]`)}"
              >
                <span class="cmm-code">${escapeHtml(meta.code)}</span>
                <span class="cmm-vals">${escapeHtml(committed)}</span>
              </button>
            </td>
          `;
        })
        .join("");

      return `
        <tr>
          <td class="cmm-engine-cell">
            <span class="cmm-engine-name">${escapeHtml(displayName)}</span>
            <span class="cmm-engine-id">${escapeHtml(g.engine)}</span>
          </td>
          <td><span class="pill ${modeCls}">${escapeHtml(g.mode)}</span></td>
          ${cellsHtml}
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll(".cmm-cell").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-cmm-key");
      const row = rowIndex.get(key);
      if (!row) return;
      state.cmmSelectedKey = key;
      tbody.querySelectorAll(".cmm-cell").forEach((el) => {
        const active = el === btn;
        el.classList.toggle("is-selected", active);
        el.setAttribute("aria-pressed", String(active));
      });
      renderCmmInspector(row);
    });
  });

  renderCmmInspector(selectedRow);
}

async function fetchCmmWithFallback() {
  for (const src of CMM_DATA_SOURCES) {
    try {
      const res = await fetch(src.url, { cache: "no-store" });
      if (!res.ok) continue;
      const data = await res.json();
      if (data && Array.isArray(data.rows)) return data;
    } catch {
      // try next fallback
    }
  }
  return null;
}

function classifyOverlapOutcome(outcome) {
  switch (outcome) {
    case "ROBUST_CLEAN":
      return { code: "ROBUST", cls: "cmm-safe", pillCls: "pill-pass", label: "Robust Clean" };
    case "SPLIT_OR_LEAKED":
      return { code: "LEAK/SPL", cls: "cmm-eager", pillCls: "pill-cloud", label: "Split or Interferer Leak" };
    case "DEGRADED_PRIMARY":
      return { code: "DEGRADED", cls: "cmm-premature", pillCls: "pill-warn", label: "Degraded Primary" };
    case "OVERLAP_COLLAPSE":
      return { code: "COLLAPSE", cls: "cmm-collapse", pillCls: "pill-fail", label: "Overlap Collapse / Hijacked" };
    default:
      return { code: "ERR", cls: "cmm-collapse", pillCls: "pill-fail", label: outcome || "Unknown" };
  }
}

function fmtSirLabel(sir) {
  if (sir === null || sir === undefined) return "Clean";
  const n = Number(sir);
  return n > 0 ? `+${n} dB` : `${n} dB`;
}

function renderOverlapInspector(row, caseObj) {
  const box = document.getElementById("ov-inspector");
  if (!box) return;
  if (!row) {
    box.innerHTML = "Select any SIR cell above to inspect primary-speaker MER, anchor retention, and exact transcript.";
    return;
  }
  const meta = classifyOverlapOutcome(row.outcome);
  const engineLabel = CMM_ENGINE_LABELS[row.engine] || row.engine;
  const sirTxt = fmtSirLabel(row.sir_db);
  const leaks = Array.isArray(row.interferer_leaked_markers) && row.interferer_leaked_markers.length
    ? row.interferer_leaked_markers.join(", ")
    : "none";

  box.innerHTML = `
    <div class="cmm-insp-top">
      <div class="cmm-insp-meta">
        <strong class="mono">${escapeHtml(engineLabel)}</strong>
        <span class="pill pill-muted">${escapeHtml(row.mode)}</span>
        <span class="pill pill-muted num">SIR = ${escapeHtml(sirTxt)}</span>
        <span class="pill ${meta.pillCls}">${escapeHtml(meta.label)}</span>
      </div>
      <div class="cmm-insp-vals mono">
        MER: <strong>${fmtPct(row.primary_mer_pct)}</strong> · Anchors: <strong>${escapeHtml(row.anchor_hits)}/${escapeHtml(row.anchor_total)}</strong> · Splits: <strong>${escapeHtml(row.false_turn_splits)}</strong> · Leak: <strong>${escapeHtml(leaks)}</strong>
      </div>
    </div>
    ${caseObj ? `<div class="ov-ref-strip"><span class="ov-ref-tag">Primary:</span> ${escapeHtml(caseObj.primary_text)} <span class="ov-ref-tag" style="margin-inline-start:10px;">Interferer:</span> ${escapeHtml(caseObj.interferer_text)}</div>` : ""}
    <p class="cmm-insp-transcript">“${escapeHtml(row.final_transcript || "(empty)")}”</p>
  `;
}

function renderOverlapHeatmap() {
  const tbody = document.getElementById("ov-body");
  const select = document.getElementById("ov-case-select");
  if (!tbody || !state.ovData) return;

  const sirs = Array.isArray(state.ovData.sir_sweep_db) ? state.ovData.sir_sweep_db : [null, 12, 6, 0, -3];
  const cases = Array.isArray(state.ovData.cases) ? state.ovData.cases : [];

  if (select && select.options.length !== cases.length && cases.length > 0) {
    const preferredOrder = [
      "ov_xt_en_competing_clause",
      "ov_xt_zh_competing_clause",
      "ov_human_en_fleurs",
      "ov_human_zh_fleurs",
      "ov_bc_en_uhhuh_release",
      "ov_bc_zh_duiduidui_deploy",
      "ov_bc_en_gotit_budget",
      "ov_bc_zh_enen_quota",
    ];
    const sortedCases = [...cases].sort((a, b) => {
      const ia = preferredOrder.indexOf(a.id);
      const ib = preferredOrder.indexOf(b.id);
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
    });
    select.innerHTML = sortedCases
      .map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(OV_CASE_LABELS[c.id] || c.id)}</option>`)
      .join("");
    const ids = sortedCases.map((c) => c.id);
    if (ids.includes(state.ovCaseId)) {
      select.value = state.ovCaseId;
    } else {
      state.ovCaseId = ids[0];
      select.value = ids[0];
    }
  }

  const caseObj = cases.find((c) => c.id === state.ovCaseId) || null;
  const caseRows = (state.ovData.rows || []).filter((r) => r.case_id === state.ovCaseId);
  const byEngine = new Map();
  for (const r of caseRows) {
    if (!byEngine.has(r.engine)) {
      byEngine.set(r.engine, { engine: r.engine, mode: r.mode, cells: new Map() });
    }
    const sk = r.sir_db === null || r.sir_db === undefined ? "clean" : String(Number(r.sir_db));
    byEngine.get(r.engine).cells.set(sk, r);
  }

  const modeRank = (m) => (m === "local-streaming" ? 0 : m.startsWith("cloud") ? 1 : 2);
  const engineGroups = [...byEngine.values()].sort(
    (a, b) => modeRank(a.mode) - modeRank(b.mode) || a.engine.localeCompare(b.engine)
  );

  if (engineGroups.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No overlap runs recorded for <code>${escapeHtml(state.ovCaseId)}</code>.</td></tr>`;
    renderOverlapInspector(null, caseObj);
    return;
  }

  let selectedRow = null;
  if (state.ovSelectedKey) {
    selectedRow = caseRows.find((r) => `${r.engine}:${r.sir_db === null ? "clean" : Number(r.sir_db)}` === state.ovSelectedKey) || null;
  }
  if (!selectedRow) {
    selectedRow =
      caseRows.find((r) => r.outcome === "OVERLAP_COLLAPSE") ||
      caseRows.find((r) => r.outcome === "DEGRADED_PRIMARY") ||
      caseRows.find((r) => r.outcome === "SPLIT_OR_LEAKED") ||
      caseRows[0] ||
      null;
    if (selectedRow) {
      state.ovSelectedKey = `${selectedRow.engine}:${selectedRow.sir_db === null ? "clean" : Number(selectedRow.sir_db)}`;
    }
  }

  const rowIndex = new Map();
  tbody.innerHTML = engineGroups
    .map((g) => {
      const displayName = CMM_ENGINE_LABELS[g.engine] || g.engine;
      const modeCls = g.mode.startsWith("cloud") ? "pill-cloud" : g.mode === "local-streaming" ? "pill-hybrid" : "pill-local";
      const cleanR = g.cells.get("clean");
      const zeroR = g.cells.get("0");
      const deltaTxt =
        cleanR && zeroR
          ? `${zeroR.primary_mer_pct - cleanR.primary_mer_pct >= 0 ? "+" : ""}${(zeroR.primary_mer_pct - cleanR.primary_mer_pct).toFixed(1)} pp`
          : "—";

      const cellsHtml = sirs
        .map((s) => {
          const sk = s === null ? "clean" : String(Number(s));
          const r = g.cells.get(sk);
          if (!r) {
            return `<td class="cmm-td"><span class="cmm-dash">—</span></td>`;
          }
          const key = `${r.engine}:${sk}`;
          rowIndex.set(key, r);
          const meta = classifyOverlapOutcome(r.outcome);
          const isSelected = state.ovSelectedKey === key;
          return `
            <td class="cmm-td">
              <button
                type="button"
                class="cmm-cell ${meta.cls}${isSelected ? " is-selected" : ""}"
                data-ov-key="${escapeHtml(key)}"
                aria-pressed="${isSelected}"
                title="${escapeHtml(`${displayName} @ ${fmtSirLabel(s)}: ${meta.label} (MER ${r.primary_mer_pct}%)`)}"
              >
                <span class="cmm-code">${escapeHtml(meta.code)}</span>
                <span class="cmm-vals">${Number(r.primary_mer_pct).toFixed(1)}%</span>
              </button>
            </td>
          `;
        })
        .join("");

      return `
        <tr>
          <td class="cmm-engine-cell">
            <span class="cmm-engine-name">${escapeHtml(displayName)}</span>
            <span class="cmm-engine-id">${escapeHtml(g.engine)}</span>
          </td>
          <td><span class="pill ${modeCls}">${escapeHtml(g.mode)}</span></td>
          ${cellsHtml}
          <td class="cmm-td mono" style="font-weight:600;color:var(--text);">${escapeHtml(deltaTxt)}</td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll(".cmm-cell[data-ov-key]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-ov-key");
      const row = rowIndex.get(key);
      if (!row) return;
      state.ovSelectedKey = key;
      tbody.querySelectorAll(".cmm-cell[data-ov-key]").forEach((el) => {
        const active = el === btn;
        el.classList.toggle("is-selected", active);
        el.setAttribute("aria-pressed", String(active));
      });
      renderOverlapInspector(row, caseObj);
    });
  });

  renderOverlapInspector(selectedRow, caseObj);
}

async function fetchOverlapWithFallback() {
  for (const src of OV_DATA_SOURCES) {
    try {
      const res = await fetch(src.url, { cache: "no-store" });
      if (!res.ok) continue;
      const data = await res.json();
      if (data && Array.isArray(data.rows)) return data;
    } catch {
      // try next fallback
    }
  }
  return null;
}

function classifyAcousticOutcome(outcome) {
  switch (outcome) {
    case "ROBUST_CLEAN":
      return { code: "ROBUST", cls: "cmm-safe", pillCls: "pill-pass", label: "Robust Clean" };
    case "MILD_DRIFT":
      return { code: "MILD", cls: "cmm-eager", pillCls: "pill-cloud", label: "Mild Drift" };
    case "DEGRADED":
      return { code: "DEGRADED", cls: "cmm-premature", pillCls: "pill-warn", label: "Degraded" };
    case "ACOUSTIC_COLLAPSE":
      return { code: "COLLAPSE", cls: "cmm-collapse", pillCls: "pill-fail", label: "Acoustic Collapse" };
    default:
      return { code: "ERR", cls: "cmm-collapse", pillCls: "pill-fail", label: outcome || "Unknown" };
  }
}

function renderAcousticInspector(row, caseObj, cleanRow) {
  const box = document.getElementById("ac-inspector");
  if (!box) return;
  if (!row) {
    box.innerHTML = "Select any acoustic channel cell above to inspect MER, anchor retention, ΔMER vs. Clean, and exact transcript.";
    return;
  }
  const meta = classifyAcousticOutcome(row.outcome);
  const engineLabel = CMM_ENGINE_LABELS[row.engine] || row.engine;
  const condLabel = AC_CONDITION_LABELS[row.condition] || row.condition;
  const deltaStr =
    cleanRow && row.condition !== "clean"
      ? `${row.mer_pct - cleanRow.mer_pct >= 0 ? "+" : ""}${(row.mer_pct - cleanRow.mer_pct).toFixed(1)} pp`
      : "baseline";
  const physExtra =
    row.achieved_snr_db !== undefined && row.achieved_snr_db !== null
      ? ` · SNR ${Number(row.achieved_snr_db).toFixed(2)} dB`
      : row.achieved_loss_pct !== undefined && row.achieved_loss_pct !== null
        ? ` · Loss ${Number(row.achieved_loss_pct).toFixed(1)}%`
        : "";

  box.innerHTML = `
    <div class="cmm-insp-top">
      <div class="cmm-insp-meta">
        <strong class="mono">${escapeHtml(engineLabel)}</strong>
        <span class="pill pill-muted">${escapeHtml(row.mode)}</span>
        <span class="pill pill-muted num">${escapeHtml(condLabel)}${escapeHtml(physExtra)}</span>
        <span class="pill ${meta.pillCls}">${escapeHtml(meta.label)}</span>
      </div>
      <div class="cmm-insp-vals mono">
        MER: <strong>${fmtPct(row.mer_pct)}</strong> · ΔMER: <strong>${escapeHtml(deltaStr)}</strong> · Anchors: <strong>${escapeHtml(row.anchor_hits)}/${escapeHtml(row.anchor_total)}</strong> (${fmtPct(row.anchor_retention_pct)}) · L1: <strong>${row.layer1_passed ? "PASS" : "FAIL"}</strong>
      </div>
    </div>
    ${caseObj ? `<div class="ov-ref-strip"><span class="ov-ref-tag">Reference:</span> ${escapeHtml(caseObj.reference_text)}</div>` : ""}
    <p class="cmm-insp-transcript">“${escapeHtml(row.final_transcript || "(empty)")}”</p>
  `;
}

function renderAcousticHeatmap() {
  const tbody = document.getElementById("ac-body");
  const select = document.getElementById("ac-case-select");
  if (!tbody || !state.acData) return;

  const conditions = Array.isArray(state.acData.conditions)
    ? state.acData.conditions
    : ["clean", "telephony_8k_ulaw", "room_reverb", "babble_10db", "babble_3db", "packet_loss_10pct"];
  const cases = Array.isArray(state.acData.cases) ? state.acData.cases : [];

  if (select && select.options.length !== cases.length && cases.length > 0) {
    const preferredOrder = [
      "ac_en_medical_fricative",
      "ac_zh_medical_triage",
      "ac_human_en_fleurs",
      "ac_human_zh_fleurs",
      "ac_en_sre_finance",
      "ac_zh_sre_dispatch",
    ];
    const sortedCases = [...cases].sort((a, b) => {
      const ia = preferredOrder.indexOf(a.id);
      const ib = preferredOrder.indexOf(b.id);
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
    });
    select.innerHTML = sortedCases
      .map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(AC_CASE_LABELS[c.id] || c.id)}</option>`)
      .join("");
    const ids = sortedCases.map((c) => c.id);
    if (ids.includes(state.acCaseId)) {
      select.value = state.acCaseId;
    } else {
      state.acCaseId = ids[0];
      select.value = ids[0];
    }
  }

  const caseObj = cases.find((c) => c.id === state.acCaseId) || null;
  const caseRows = (state.acData.rows || []).filter((r) => r.case_id === state.acCaseId);
  const byEngine = new Map();
  for (const r of caseRows) {
    if (!byEngine.has(r.engine)) {
      byEngine.set(r.engine, { engine: r.engine, mode: r.mode, cells: new Map() });
    }
    byEngine.get(r.engine).cells.set(String(r.condition), r);
  }

  const modeRank = (m) => (m === "local-streaming" ? 0 : m.startsWith("cloud") ? 1 : 2);
  const engineGroups = [...byEngine.values()].sort(
    (a, b) => modeRank(a.mode) - modeRank(b.mode) || a.engine.localeCompare(b.engine)
  );

  if (engineGroups.length === 0) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-state">No acoustic runs recorded for <code>${escapeHtml(state.acCaseId)}</code>.</td></tr>`;
    renderAcousticInspector(null, caseObj, null);
    return;
  }

  let selectedRow = null;
  if (state.acSelectedKey) {
    selectedRow = caseRows.find((r) => `${r.engine}:${r.condition}` === state.acSelectedKey) || null;
  }
  if (!selectedRow) {
    selectedRow =
      caseRows.find((r) => r.outcome === "ACOUSTIC_COLLAPSE") ||
      caseRows.find((r) => r.outcome === "DEGRADED") ||
      caseRows.find((r) => r.condition === "babble_3db") ||
      caseRows[0] ||
      null;
    if (selectedRow) {
      state.acSelectedKey = `${selectedRow.engine}:${selectedRow.condition}`;
    }
  }

  const rowIndex = new Map();
  tbody.innerHTML = engineGroups
    .map((g) => {
      const displayName = CMM_ENGINE_LABELS[g.engine] || g.engine;
      const modeCls = g.mode.startsWith("cloud") ? "pill-cloud" : g.mode === "local-streaming" ? "pill-hybrid" : "pill-local";
      const cleanR = g.cells.get("clean");
      const degVals = conditions
        .filter((c) => c !== "clean" && g.cells.has(c))
        .map((c) => Number(g.cells.get(c).mer_pct));
      const meanDeltaTxt =
        cleanR && degVals.length > 0
          ? (() => {
              const d = degVals.reduce((acc, v) => acc + v, 0) / degVals.length - Number(cleanR.mer_pct);
              return `${d >= 0 ? "+" : ""}${d.toFixed(1)} pp`;
            })()
          : "—";

      const cellsHtml = conditions
        .map((cond) => {
          const r = g.cells.get(cond);
          if (!r) {
            return `<td class="cmm-td"><span class="cmm-dash">—</span></td>`;
          }
          const key = `${r.engine}:${cond}`;
          rowIndex.set(key, { row: r, cleanRow: cleanR || null });
          const meta = classifyAcousticOutcome(r.outcome);
          const isSelected = state.acSelectedKey === key;
          const condLabel = AC_CONDITION_LABELS[cond] || cond;
          return `
            <td class="cmm-td">
              <button
                type="button"
                class="cmm-cell ${meta.cls}${isSelected ? " is-selected" : ""}"
                data-ac-key="${escapeHtml(key)}"
                aria-pressed="${isSelected}"
                title="${escapeHtml(`${displayName} @ ${condLabel}: ${meta.label} (MER ${r.mer_pct}%)`)}"
              >
                <span class="cmm-code">${escapeHtml(meta.code)}</span>
                <span class="cmm-vals">${Number(r.mer_pct).toFixed(1)}%</span>
              </button>
            </td>
          `;
        })
        .join("");

      return `
        <tr>
          <td class="cmm-engine-cell">
            <span class="cmm-engine-name">${escapeHtml(displayName)}</span>
            <span class="cmm-engine-id">${escapeHtml(g.engine)}</span>
          </td>
          <td><span class="pill ${modeCls}">${escapeHtml(g.mode)}</span></td>
          ${cellsHtml}
          <td class="cmm-td mono" style="font-weight:600;color:var(--text);">${escapeHtml(meanDeltaTxt)}</td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll(".cmm-cell[data-ac-key]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-ac-key");
      const hit = rowIndex.get(key);
      if (!hit) return;
      state.acSelectedKey = key;
      tbody.querySelectorAll(".cmm-cell[data-ac-key]").forEach((el) => {
        const active = el === btn;
        el.classList.toggle("is-selected", active);
        el.setAttribute("aria-pressed", String(active));
      });
      renderAcousticInspector(hit.row, caseObj, hit.cleanRow);
    });
  });

  const selClean = selectedRow ? (byEngine.get(selectedRow.engine)?.cells.get("clean") || null) : null;
  renderAcousticInspector(selectedRow, caseObj, selClean);
}

async function fetchAcousticWithFallback() {
  for (const src of AC_DATA_SOURCES) {
    try {
      const res = await fetch(src.url, { cache: "no-store" });
      if (!res.ok) continue;
      const data = await res.json();
      if (data && Array.isArray(data.rows)) return data;
    } catch {
      // try next fallback
    }
  }
  return null;
}

function syncThemeButtons() {
  const current = document.documentElement.dataset.theme === "glass" ? "glass" : "paper";
  document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-theme-choice") === current));
  });
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try {
    window.localStorage.setItem("utterbench_theme", theme);
  } catch {
    // ignore storage failures
  }
  syncThemeButtons();
  if (state.data) renderParetoPlot(getFilteredEntries());
}

function syncParetoButtons() {
  document.querySelectorAll("[data-pareto-y]").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-pareto-y") === state.paretoY));
  });
  document.querySelectorAll("[data-pareto-scale]").forEach((btn) => {
    btn.setAttribute(
      "aria-pressed",
      String(btn.getAttribute("data-pareto-scale") === state.paretoScale)
    );
  });
}

async function fetchLeaderboardWithFallback() {
  const errors = [];
  for (const src of DATA_SOURCES) {
    try {
      const res = await fetch(src.url, { cache: "no-store" });
      if (!res.ok) {
        errors.push(`${src.url}: HTTP ${res.status}`);
        continue;
      }
      const data = await res.json();
      if (!data || !Array.isArray(data.entries)) {
        errors.push(`${src.url}: invalid JSON schema`);
        continue;
      }
      return { data, sourceLabel: src.label };
    } catch (err) {
      errors.push(`${src.url}: ${err.message}`);
    }
  }
  throw new Error(errors.join(" | "));
}

async function init() {
  const params = new URLSearchParams(window.location.search);
  if (params.get("y") === "track2" || params.get("y") === "deck30") {
    state.paretoY = params.get("y");
  }
  if (params.get("scale") === "linear" || params.get("scale") === "log") {
    state.paretoScale = params.get("scale");
  }
  syncParetoButtons();
  syncThemeButtons();
  bindControls();
  const tbody = document.getElementById("lb-body");
  const cmmBody = document.getElementById("cmm-body");
  const ovBody = document.getElementById("ov-body");
  const acBody = document.getElementById("ac-body");
  const [lbResult, cmmData, ovData, acData] = await Promise.all([
    fetchLeaderboardWithFallback().catch((err) => ({ error: err })),
    fetchCmmWithFallback(),
    fetchOverlapWithFallback(),
    fetchAcousticWithFallback(),
  ]);

  if (cmmData) {
    state.cmmData = cmmData;
    renderCmmHeatmap();
  } else if (cmmBody) {
    cmmBody.innerHTML = `<tr><td colspan="11" class="empty-state">Pause-sweep dataset (<code>changed_my_mind_results.json</code>) not found in local path.</td></tr>`;
  }

  if (ovData) {
    state.ovData = ovData;
    renderOverlapHeatmap();
  } else if (ovBody) {
    ovBody.innerHTML = `<tr><td colspan="8" class="empty-state">Overlap dataset (<code>overlap_backchannel_results.json</code>) not found in local path.</td></tr>`;
  }

  if (acData) {
    state.acData = acData;
    renderAcousticHeatmap();
  } else if (acBody) {
    acBody.innerHTML = `<tr><td colspan="9" class="empty-state">Acoustic degradation dataset (<code>acoustic_degradation_results.json</code>) not found in local path.</td></tr>`;
  }

  if (lbResult && !lbResult.error) {
    state.data = lbResult.data;
    state.sourceLabel = lbResult.sourceLabel;
    renderVendorPRs(lbResult.data);
    renderAll();
  } else if (tbody) {
    const msg = lbResult?.error?.message || "Unknown fetch error";
    tbody.innerHTML = `
      <tr>
        <td colspan="8" class="empty-state">
          Could not fetch <code>leaderboard.json</code> automatically (${escapeHtml(msg)}).<br />
          Serve the repository root locally via <code>python3 -m http.server 8000</code> and open <code>/site/</code>, or deploy via GitHub Pages.
        </td>
      </tr>
    `;
  }
}

init();
