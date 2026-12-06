/**
 * R7 window-manager types (D0–D5 model, frozen by the slice).
 *
 * Depth (D-axis) is navigation nesting, owned by the window manager.
 * Mode (M-axis, 2D/2.5D/3D/3.5D) is presentation dimensionality, an
 * independent sub-state — a mode switch never changes depth and a depth
 * transition never changes mode (R7-AC6, R7-AC12). The `depth.ts`
 * shadow/elevation profile (DepthLevel 0–3, focus-derived) is a third,
 * visual-only concept and appears nowhere here.
 *
 * No enums: tsconfig.app.json sets `erasableSyntaxOnly`, so the model is
 * string-literal unions + const records.
 */

export type CockpitMode = '2d' | '2.5d' | '3d' | '3.5d';

export const COCKPIT_MODES: readonly CockpitMode[] = ['2d', '2.5d', '3d', '3.5d'];

export const DEFAULT_MODE: CockpitMode = '2.5d';

/** Depth levels D0–D5 (scope proposal, frozen by acceptance of R7-SCOPE.md). */
export type DepthLevel = 0 | 1 | 2 | 3 | 4 | 5;

export const DEPTH_NAMES: Readonly<Record<DepthLevel, string>> = {
  0: 'Shell',
  1: 'Central cockpit',
  2: 'Contextual inspector',
  3: 'Decision overlay',
  4: 'Investigation workspace',
  5: 'Temporal / replay layer',
};

/** Levels that are windows (D2–D5). D0 is the frame, D1 the central cockpit. */
export type WindowLevel = 2 | 3 | 4 | 5;

export const WINDOW_LEVELS: readonly WindowLevel[] = [2, 3, 4, 5];

export type WindowState =
  | 'STAGED'
  | 'ACTIVE'
  | 'SHELVED'
  | 'BAYED'
  | 'HELD'
  | 'CLOSED';

export type AnchorKind =
  | 'mission'
  | 'node'
  | 'gate'
  | 'artifact'
  | 'event'
  | 'approval';

/**
 * What a window is anchored to (after the v03 `ModalPlaneContract.anchor`
 * vocabulary). A window without an anchor cannot open at D2/D4.
 */
export interface WindowAnchor {
  kind: AnchorKind;
  /** Server id of the anchored entity (guid string for missions/runs/capsules). */
  id: string;
  /** Human-readable label shown on the window and its bay card. */
  label: string;
}

/**
 * Exact-state snapshot for recall (R7-AC2). Taken from the rendered DOM
 * by the window component (V-F-4: the snapshot must come from the DOM,
 * not from the store), stored on the record, restored on recall.
 */
export interface WindowSnapshot {
  scrollTop: number;
  /** The operator's current selection inside the window (opaque string). */
  selection: string;
  /** Any input text the operator typed inside the window. */
  inputText: string;
}

export interface WindowRecord {
  id: string;
  level: WindowLevel;
  state: WindowState;
  anchor: WindowAnchor;
  title: string;
  /**
   * The recorded return target (the `returnContextId` mechanism the audit
   * notes as declared-but-unused in v03): the window id to return to when
   * this window closes, or null for D1.
   */
  returnContextId: string | null;
  snapshot: WindowSnapshot | null;
  /**
   * Present while the window is HELD: the pending decision id that holds it.
   * The refusal reason names this id.
   */
  heldByDecisionId?: string;
  /**
   * Recorded when the window was shelved by the bay-full rule (never a
   * silent move): "bay full: shelved to make room for <title>".
   */
  shelvedReason?: string;
}

export interface OpenWindowOptions {
  /** Required for D3: the pending decision id; the window opens HELD. */
  heldByDecisionId?: string;
  /** Required for D4: the id of the open D2/D3 window that anchors it. */
  anchorWindowId?: string;
  /** Initial input text (restored from a snapshot on recall). */
  inputText?: string;
}

export type TransitionResult =
  | { ok: true; windowId: string }
  | { ok: false; reason: string };

/**
 * The frozen transition table (R7 scope §"Transition table"). An invalid
 * action returns the UNCHANGED state plus a reason — fail-visible, never
 * a silent partial update (the `cockpitState.ts` reducer discipline).
 */
export const TRANSITION_REFUSALS: Readonly<Record<string, string>> = {
  'close-d1': 'central cockpit cannot be closed',
  'held-shelve': 'window held by pending decision',
  'held-bay': 'window held by pending decision',
  'held-close': 'window held by pending decision',
  'd2-no-anchor': 'inspector requires an anchored entity',
  'd3-no-decision': 'decision overlay requires a pending decision',
  'd4-no-anchor': 'investigation requires an anchored entity',
  'd5-no-d4': 'temporal layer requires an open investigation',
  'unknown-window': 'unknown window',
  'unknown-mode': 'unknown cockpit mode',
} as const;
