# miniConcierge cockpit (Vue)

The canonical cockpit: one persistent shell with a window manager
(D0–D5 depth model), a docking bay, a depth readout, and virtualized
viewers over real `/api/v2/` data. Built by R7
(MINICONCIERGE-V03-FULL-REMEDIATION-001); see `R7-SCOPE.md` in the
mission directory for the accepted scope.

## Contract

- **One persistent shell** (`src/components/layout/Shell.vue`): global
  header, left navigation, central cockpit (D1), window host (D2–D5),
  docking bay, bottom telemetry strip. The shell never unmounts on
  selection or mode switch.
- **Window manager** (`src/stores/windowManager.ts`, Pinia): window
  states STAGED / ACTIVE / SHELVED / BAYED / HELD / CLOSED with a frozen
  transition table. An invalid transition returns the unchanged state
  plus a reason — fail-visible, never a silent partial update. At most
  one ACTIVE window per depth level D2–D5. Bay capacity 4,
  most-recently-bayed-first; a full bay shelves the oldest bayed window
  with the reason recorded. Recall restores exact state (same session);
  reload restores D0 + D1 only.
- **Depth (D-axis) vs mode (M-axis)**: orthogonal. Depth is navigation
  nesting (D0 shell, D1 central cockpit, D2 inspector, D3 decision,
  D4 investigation, D5 temporal layer). Mode (2D / 2.5D / 3D / 3.5D) is
  presentation dimensionality only — R7 adds the mode selector and mode
  state, NOT the per-mode rendering (no 3D scene). A mode switch never
  changes depth; a depth transition never changes mode.
- **No-scroll completion**: the document never scrolls; `<main>` has no
  internal scroller except virtualized viewers; header and telemetry
  strip are fixed. Every long list is a virtualized viewer
  (`VirtualList.vue`) with a frozen bound: visible rows + overscan
  (default 400px viewport / 40px rows / 5 overscan = at most 21 rows).
- **Reads only**: the cockpit reads real data through
  `src/composables/useApi.ts` (typed `fetch`, no axios) and shows an
  explicit unavailable/error state on failure — never a fake empty list
  (R2 honest labeling). It invokes NO write endpoint: no dispatch,
  approve/deny, hold/resume/abort, seal, or verify. Visual selection is
  not authorization.

## Real endpoints used

| Read | Purpose |
|---|---|
| `GET /missions` | Mission list (see note below) |
| `GET /missions/{id}` | Selected-mission detail, reload restore |
| `GET /api/v2/queue/items` | Queue list |
| `GET /api/v2/runs/{id}` | Run steps, D4 investigation, D5 history |
| `GET /api/v2/capsules?missionId=` | Capsule list |
| `GET /api/v2/capsules/{id}` | Capsule verification-status display |
| `GET /api/v2/auth/requests` | D3 pending-decision display |
| `GET /api/v2/policy/active` | Header authority-state display |

Note: the mission endpoints are mounted at `/missions`, not
`/api/v2/missions` (verified live against the real Api — `/api/v2/missions`
returns 404). The scope's endpoint table lists the `/api/v2/` form;
the client uses the real mount. There is no ledger/outbox read
endpoint; any window displaying ledger history is out of R7.

## Running it

```sh
npm ci
npm run dev     # Vite dev server
npm run build   # vue-tsc + vite build
npm run test    # vitest (jsdom) — store, virtualization, bay, shell
```

The Api must be running for live data (default
`http://127.0.0.1:5199`); set `VITE_API_BASE_URL` to point elsewhere
and supply a session token via `VITE_API_TOKEN`. Without a token the
lists show their explicit unavailable state.

## What R7 does NOT build

The eight R8 product surfaces, the R9 observability/quality system,
the 3D topology scene, Quasar adoption (FIX-006 rules it; R7 uses
custom CSS), URL routing (the router mounts the shell at `/` only;
navigation authority is the Pinia store), the verification button /
seal invocation, approve/deny actions, window-state server persistence.
