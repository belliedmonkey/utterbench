---
version: alpha
name: UtterBench Acoustic Instrumentation
description: Swiss precision laboratory design system for real-time speech, streaming latency, hotword biasing, and on-device hardware benchmarks.
colors:
  background: "#F4F3EE"
  surface: "#FFFFFF"
  surface-subtle: "#EAE8E0"
  surface-inset: "#F9F8F5"
  border: "#D5D2C8"
  border-strong: "#ABA698"
  on-surface: "#111317"
  on-surface-variant: "#434955"
  muted: "#59606E"
  primary: "#0B57D0"
  on-primary: "#FFFFFF"
  local: "#0B6E4F"
  cloud: "#0B57D0"
  hybrid: "#C2410C"
  warn: "#9A5B00"
  danger: "#B91C1C"
typography:
  display-masthead:
    fontFamily: IBM Plex Sans
    fontSize: 48px
    fontWeight: 700
    lineHeight: 1.06
    letterSpacing: -0.035em
  heading-md:
    fontFamily: IBM Plex Sans
    fontSize: 20px
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: -0.015em
  body-md:
    fontFamily: IBM Plex Sans
    fontSize: 15px
    fontWeight: 400
    lineHeight: 1.55
  label-sm:
    fontFamily: IBM Plex Mono
    fontSize: 13px
    fontWeight: 500
    lineHeight: 1.35
rounded:
  none: 0px
  sm: 4px
  md: 8px
  lg: 10px
spacing:
  unit: 8px
  xs: 4px
  sm: 8px
  md: 16px
  lg: 24px
  xl: 40px
  gutter: 16px
  margin: 24px
motion:
  state-change:
    duration: 160ms
    delay: 0ms
    timingFunction: cubic-bezier(0.22, 1, 0.36, 1)
  surface-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.22, 1, 0.36, 1)
components:
  button-primary:
    backgroundColor: "{colors.on-surface}"
    textColor: "{colors.surface}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.sm}"
    height: 40px
    padding: 0 16px
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.on-surface}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.sm}"
    height: 40px
    padding: 0 14px
  data-panel:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.on-surface}"
    rounded: "{rounded.md}"
    padding: 20px
---

# Design System: UtterBench Acoustic Instrumentation

## Overview

UtterBench is an open, reproducible physics-grade benchmark for real-time speech recognition, streaming translation, and voice agents. Its interface draws from Swiss scientific monographs, Dieter Rams acoustic instruments, and calibrated oscilloscope test sheets rather than generic dark-mode SaaS dashboards.

The page opens immediately into live instrumentation: a sharp architectural masthead, compact specification strip, one-line copyable CLI bar, and the interactive Latency vs. Accuracy Pareto plot visible above the fold on desktop. Clarity, scannable numeric alignment, and zero decorative clutter carry the entire experience.

## Colors

The palette pairs cool-neutral mineral paper with high-contrast carbon ink and three calibrated signal colors that remain WCAG AA compliant (4.5:1 or higher) on both paper and white data surfaces.

- **Lab Alabaster (`#F4F3EE`):** Primary page canvas providing calm architectural separation without warm beige drift or dark-slate glare.
- **Calibration White (`#FFFFFF`):** Data panels, Pareto plot canvas, and table surfaces.
- **Acoustic Linen (`#EAE8E0`):** Table header bands, active segmented controls, and subtle structural framing.
- **Carbon Instrument Ink (`#111317`):** Primary headlines, table values, and chart axes (17:1 contrast on white).
- **Graphite Slate (`#434955`) & Vernier Gray (`#59606E`):** Supporting prose and secondary labels (5.7:1+ contrast everywhere).
- **Anechoic Forest (`#0B6E4F`):** On-device local engines, passing gates, and Pareto frontier line.
- **Oscilloscope Cobalt (`#0B57D0`):** Cloud streaming engines, links, and keyboard focus rings.
- **Calibration Vermilion (`#C2410C`):** Hybrid phonetic-rerank engines and upgrade vectors.
- **Amber Gauge (`#9A5B00`) & Clip Red (`#B91C1C`):** Proxy/reference notices and hallucination or prompt-echo failures.

## Typography

Strictly two font families across the entire site: **IBM Plex Sans** for architectural headlines and prose, and **IBM Plex Mono** with `tabular-nums` for benchmark metrics, commands, SHA-256 digests, and axis ticks.

- **Body scale discipline:** Exactly three body sizes below the masthead (`20px` section headings, `15px` prose and table cells, `13px` compact technical labels and metadata). Never place text smaller than `13px` above the fold.
- **Sentence case:** Use sentence case for navigation, tabs, buttons, and table headers rather than tracked-out all-caps micro-labels.

## Layout

- **Max width:** `1240px` centered container with `24px` desktop margins and `16px` mobile margins.
- **Immediate data priority:** Keep masthead, spec bar, and quickstart strip compact so the Pareto Frontier plot appears in the opening desktop viewport.
- **Responsive table region:** Keyboard-scrollable (`tabindex="0"`) with sticky column headers, sticky first adapter column on wider viewports, and CSS scroll-driven affordance hints when horizontal overflow exists.

## Elevation & Depth

Depth is expressed strictly through tonal plane shifts (`#F4F3EE` canvas to `#FFFFFF` instrument panels) and crisp `1px` architectural borders (`#D5D2C8`). Heavy drop shadows and neon glows are omitted; only floating tooltips use a restrained elevation shadow.

## Shapes

Sharp, engineered radii: `4px` for controls and status cells, `8px` for panels and chart frames. No decorative pill badges around non-interactive metadata.

## Motion & Micro-interaction

Transitions are brisk (`160ms cubic-bezier(0.22, 1, 0.36, 1)`) and animate only explicit properties (`color`, `background-color`, `border-color`, `opacity`, `transform`). Never use `transition: all`, and disable transitions and smooth scrolling under `@media (prefers-reduced-motion: reduce)`.

## Voice & Content Strategy

- **Tone:** Direct, empirical, reproducible. Lead with measured failure modes and verified numbers rather than marketing adjectives.
- **Punctuation:** Avoid em-dashes in UI copy; use colons, periods, or middots cleanly.
- **Transparency:** Preserve the verbatim SideEar disclosure in the footer and explicit license/provenance tags on every scorecard row.

## Components

- **Topbar:** Single compact line (`UtterBench` wordmark + anchor links + GitHub link), no version pill stamps.
- **Specification Bar:** Hairline-divided typographic strip holding core physics invariants and live dataset counts.
- **Segmented Controls & Track Tabs:** Connected segmented toggles for chart axes, horizontally scrollable tab bar on mobile, and accessible `40px-44px` interactive targets.
- **Pareto Plot:** High-contrast light SVG figure with collision-free labels, bare-to-phonetic upgrade vectors, and keyboard-focusable points (`Enter`/`Space` opens the 5-track audit drawer).

## Do's and Don'ts

- Do maintain WCAG AA contrast (at least `4.5:1`) on every text token and data label.
- Do provide visible `:focus-visible` keyboard rings on every link, button, input, table row, and SVG data point.
- Don't add pre-heading eyebrows, glowing status dots, decorative version stamps, or nested card-in-card boxes.
- Don't allow horizontal document overflow at `390px` mobile width.
