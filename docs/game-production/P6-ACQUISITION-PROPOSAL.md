# P6 Acquisition Proposal — Unity Toolchain

**Mission:** MC-GAME-PRODUCTION-001-P6-ENGINE
**Status:** PROPOSAL ONLY — not authorized, not executed, not installed.

> Acquisition ≠ authorization ≠ installation ≠ execution.
> This document proposes options. Producing it authorizes nothing.

## Prerequisite (unmet)

Unity Editor (2022 LTS or later recommended for the P6 verification ladder:
project opens → scene imports → scripts compile → scene builds → headless test).

## Options

### Option A — Unity Hub + Editor download (official)
- **What:** Download Unity Hub from unity.com, install an LTS Editor version
  (pinned, e.g. 2022.3.x), add Linux Build Support module.
- **Size:** ~5–15 GB depending on modules. Environment has 87G free: feasible.
- **License:** Unity Personal (free) requires account + license activation;
  subject to Unity's terms. License acceptance is a human decision.
- **Reversibility:** High (`rm -rf ~/Unity /opt/Unity`, Hub uninstall).
- **Honest-toolchain fit:** Full — real Editor, real builds.

### Option B — Unity container / CI image
- **What:** Use an official or community Unity Docker/CI image for headless builds.
- **Blockers:** Requires Docker (not verified present); images are large;
  licensing still applies.
- **Honest-toolchain fit:** Full for build verification; weaker for
  editor-interactive checks.

### Option C — Engine substitution (Godot)
- **What:** Re-scope P6 to a Godot adapter instead of Unity.
- **Blockers:** The blueprint and P4's Unity-compatible C# target assume Unity;
  re-scoping is an architectural decision, not a toolchain fix. Godot is also
  not installed (not checked in this slice).
- **Honest-toolchain fit:** N/A — changes the mission, doesn't satisfy it.

### Option D — Leave P6 BLOCKED; build the substrate missions first
- **What:** Accept the P6 blocker; proceed to miniMission/miniBuild/miniSLM/
  miniGit construction (per the 2026-10-07 substrate ruling) and revisit P6
  when/if Unity is provisioned.
- **Honest-toolchain fit:** Preserves the BLOCKED determination; no fabrication.

## Recommendation (advisory only)

Option D for now: the substrate missions are needed regardless, and Unity
acquisition is a heavyweight, license-bearing step that deserves its own
explicit authorization. If/when Unity is desired, Option A is the
straightforward path.

## Explicit non-authorizations

- No download has been started. No installer has been run. No license has been
  accepted. No Unity-adjacent workaround has been implemented.
- Re-running the P6 toolchain check after any future installation is a new,
  separately authorized slice.
