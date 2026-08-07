# Design System Report: miniConcierge Visual Specification

This document provides a comprehensive report and specification of the **miniConcierge Premium Visual System**, analyzing the existing visual characteristics and defining the rules for the Vue 3 + Vite re‑implementation.

---

## 1. Visual Foundation (Dark Sovereign Theme)

The miniConcierge dashboard is not a standard corporate SaaS; it is a high-integrity execution cockpit. The aesthetic blends **cyberpunk sovereign styling** with **glassmorphism interfaces** to evoke absolute precision and deterministic security.

### Color Palette

| Token | Hex Value | Semantic / Use Case |
|---|---|---|
| **Sovereign Base** | `#020408` | Primary background, deep ink-black |
| **Cockpit Dark** | `#070B12` | Main page canvas background |
| **Card Fill** | `rgba(255, 255, 255, 0.08)` | Glass card face (backdrop blur filter) |
| **Cyber Accent** | `#2BB8FF` | Cyan / Teal - represents **deterministic** flow |
| **Pass / Verified** | `#10B981` | Emerald Green - represents **verified / signature** |
| **Hold / Pending** | `#F59E0B` | Amber Yellow - represents **gate hold / manual verification** |
| **Drift / Fail** | `#F43F5E` | Coral Red - represents **drift detected / policy violation** |
| **Text Primary** | `#E0E0FF` | Default light ice-blue text |
| **Text Secondary**| `#94A3B8` | Muted slate-400 text for captions and meta-labels |

### Typography

- **Font Family**: `'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif`
- **Font Weight Structure**:
  - `900` (Black) for main titles, portal tags, tracking codes.
  - `700` (Bold) for secondary headers, buttons, cards.
  - `500` (Medium) for body copy.
  - `400` (Regular) for descriptions.
- **Monospace Font**: `'JetBrains Mono', 'Fira Code', 'Courier New', monospace` (exclusively for cryptographic hashes, checksums, and JSON logs).

---

## 2. Layout Architecture

The viewport is locked at `100vh` to maintain the feeling of a hardware-bound terminal.

```
+-------------------------------------------------------------+
|  Top Indicator Header: Active Capsule Hash & Policy Root    |
+-------------------------------------------------------------+
|  [Side Panel]  |  [Main Cockpit Viewport]                   |
|  - Chat        |  A snapping, vertical scrollway            |
|  - Missions    |  displaying the Five Governance Portals    |
|  - Runs        |  1. RUN_PULSE    (DAG execution speed)     |
|  - Adapters    |  2. GOV_STATE    (C0-C4 gate array)        |
|  - Vault       |  3. TRUST_MAP    (Integrity / hashes)      |
|  - Policy      |  4. ECON_LEDGER  (Cost & token usage)      |
|  - Audit Log   |  5. VAULT_SET    (Evidence bundle list)    |
|  - Meta-DAG    |                                            |
+-------------------------------------------------------------+
```

---

## 3. Micro-Animations & Interactivity

1. **Parallax Portal Shifting**: When a portal card becomes active, a large background icon in low opacity (`0.02`) shifts and rotates slightly (`scale-110 rotate-0`), while inactive cards are scaled down, blurred, and grayscale.
2. **Interactive Stepper Gates**: Gates C0-C4 scale down on press and emit light glow shadows (`shadow-[0_0_20px_rgba(16,185,129,0.2)]`) when passed.
3. **Sealed Verification Ripple**: Sealing a capsule fires a success toast and flashes green border highlights to verify absolute cryptographic stability.
4. **Drift Warning Pulse**: Any mismatch during replay pulses red and locks interactive elements until manual verification is complete.
