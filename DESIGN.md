---
name: "Aiployee Clean Obsidian (Linear x Geist)"
description: "Calm, ultra-clean, low-clutter AI operations SaaS design system built on matte dark surfaces, 1px hairline borders, generous whitespace, and strict progressive disclosure."
---

## Overview

**Aiployee Clean Obsidian** embodies clarity through subtraction for AI operations teams. Inspired by Linear and Geist, it pairs matte obsidian surfaces with crisp 1px hairline borders, restrained indigo accents, and generous negative space so operators can scan agent runs, latency, and cost metrics without visual noise.

Show only the information required for the user's immediate decision; tuck secondary debug data, JSON payloads, and configuration switches behind tabs, drawers, or dedicated views.

## Colors

The palette is strictly dark-mode-first, anchored on a flat `#08090D` canvas and `#101218` card surfaces separated by low-opacity white hairline borders (`rgba(255, 255, 255, 0.07)` / `#FFFFFF12` and `rgba(255, 255, 255, 0.14)` / `#FFFFFF24` on hover/focus).

- **Accent discipline:** Reserve `accent` (`#5E6AD2`) strictly for the single primary CTA button on screen and the active sidebar navigation item.
- **Status roles:** `success` (`#10B981`), `warning` (`#F59E0B`), and `danger` (`#EF4444`) communicate operational health. Never rely on color alone—pair status indicators with concise labels or icons.

```yaml
colors:
  canvas: "#08090D"
  surface: "#101218"
  surface-subtle: "#161922"
  border: "#FFFFFF12"
  border-strong: "#FFFFFF24"
  text-primary: "#F4F5F8"
  text-secondary: "#9CA3AF"
  text-muted: "#6B7280"
  accent: "#5E6AD2"
  accent-hover: "#4F5BC4"
  accent-tint: "#5E6AD21F"
  on-accent: "#FFFFFF"
  success: "#10B981"
  warning: "#F59E0B"
  danger: "#EF4444"
```

## Typography

**Inter** handles all interface copy, page titles, and card headers with tight tracking on headings. **JetBrains Mono** (`tabular-nums`) is mandatory for IDs, timestamps, URLs, latency measurements, and USD cost figures so columns align vertically.

## Layout & Spacing

- **Desktop App Shell:** Collapsible `220px` left sidebar + single `48px` top header bar (`Page Title`, quiet `Cmd+K` search input, and single primary action button). **NEVER stack two header bars.**
- **Column & Whitespace Guardrails:** Maximum 2 content columns on any dashboard view; maintain at least 30% clean whitespace/negative space.
- **Table & Row Discipline:** Show at most **ONE** status badge per table row and hide secondary action buttons until row hover.
