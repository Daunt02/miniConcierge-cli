/**
 * R7 window-manager store (Pinia) — the single source of truth for
 * window state. It holds NO mission data and NO governed state; selecting
 * or opening something here authorizes nothing (the `cockpitState.ts`
 * header contract, restated for windows).
 *
 * Discipline (from the scope's frozen transition table): an invalid
 * action returns the UNCHANGED state plus a reason — fail-visible, never
 * a silent partial update. Every action returns a `TransitionResult`
 * (`{ ok: true, windowId }` or `{ ok: false, reason }`) and records the
 * latest refusal in `lastRefusal` so the UI can show it.
 *
 * Frozen by this slice (recorded in the R7 receipt):
 * - Bay capacity: 4. Packing: most-recently-bayed-first, fixed card size.
 *   Bay full → the OLDEST bayed window is SHELVED, with the reason
 *   recorded on the window ("bay full: shelved to make room for <title>").
 * - At most one ACTIVE window per depth level D2–D5. Opening a second
 *   window at an occupied level BAYS the incumbent — unless the incumbent
 *   is HELD, in which case the new window is STAGED (queued) and is
 *   promoted, oldest first, when the held window closes.
 * - D1 (central cockpit) is always ACTIVE and can never be closed.
 * - Mode and depth are independent sub-states (R7-AC6).
 */
import { defineStore } from 'pinia';
import type {
  CockpitMode,
  DepthLevel,
  TransitionResult,
  WindowAnchor,
  WindowLevel,
  WindowRecord,
  WindowSnapshot,
} from '../types/windowManager';
import { COCKPIT_MODES, DEFAULT_MODE, WINDOW_LEVELS } from '../types/windowManager';

/** Bay capacity, frozen by this slice. */
export const BAY_CAPACITY = 4;

let windowSeq = 0;

function nextWindowId(): string {
  windowSeq += 1;
  return `win-${windowSeq}`;
}

function refusal(reason: string): { ok: false; reason: string } {
  return { ok: false, reason };
}

export const useWindowManagerStore = defineStore('windowManager', {
  state: () => ({
    /** Window registry by id. CLOSED windows are removed on close. */
    windows: {} as Record<string, WindowRecord>,
    /** Creation order (oldest first), for deterministic iteration. */
    order: [] as string[],
    /** Bay order: most-recently-bayed-first. */
    bayOrder: [] as string[],
    /** M-axis, independent of depth. */
    mode: DEFAULT_MODE as CockpitMode,
    /** D1 selection (mission id, or null for the list). */
    selectedMissionId: null as string | null,
    /** Latest refusal reason (shown to the operator), or null. */
    lastRefusal: null as string | null,
  }),

  getters: {
    /** Deepest ACTIVE window level; D1 when no window is open. */
    currentDepth(state): DepthLevel {
      let deepest: DepthLevel = 1;
      for (const id of state.order) {
        const w = state.windows[id];
        if (w && (w.state === 'ACTIVE' || w.state === 'HELD') && w.level > deepest) deepest = w.level as DepthLevel;
      }
      return deepest;
    },

    /** Full anchor chain, e.g. `D2 ← D1 mission <id>` (R7-AC4). */
    anchorChain(state): string {
      const parts: string[] = [];
      const d1 = state.selectedMissionId ? `D1 mission ${state.selectedMissionId}` : 'D1 mission list';
      parts.push(d1);
      const active = state.order
        .map((id) => state.windows[id])
        .filter((w): w is WindowRecord => !!w && (w.state === 'ACTIVE' || w.state === 'HELD'))
        .sort((a, b) => a.level - b.level);
      for (const w of active) parts.push(`D${w.level} ${w.anchor.kind} ${w.anchor.label}`);
      return parts.join(' ← ');
    },

    activeWindowAt(state) {
      return (level: WindowLevel): WindowRecord | null => {
        for (const id of state.order) {
          const w = state.windows[id];
          if (w && w.level === level && (w.state === 'ACTIVE' || w.state === 'HELD')) return w;
        }
        return null;
      };
    },

    bayedWindows(state): WindowRecord[] {
      return state.bayOrder
        .map((id) => state.windows[id])
        .filter((w): w is WindowRecord => !!w && w.state === 'BAYED');
    },

    stagedWindows(state): WindowRecord[] {
      return state.order
        .map((id) => state.windows[id])
        .filter((w): w is WindowRecord => !!w && w.state === 'STAGED');
    },

    heldWindows(state): WindowRecord[] {
      return state.order
        .map((id) => state.windows[id])
        .filter((w): w is WindowRecord => !!w && w.state === 'HELD');
    },
  },

  actions: {
    refuse(reason: string): { ok: false; reason: string } {
      this.lastRefusal = reason;
      return refusal(reason);
    },

    clearRefusal(): void {
      this.lastRefusal = null;
    },

    /**
     * Open a window at `level`. Preconditions (frozen table):
     * - D2 requires an anchor; D3 requires a pending decision
     *   (`heldByDecisionId` — the window opens HELD); D4 requires an open
     *   D2/D3 window (`anchorWindowId`); D5 requires an open D4.
     * - At most one ACTIVE per level: the incumbent is BAYED (unless
     *   HELD — then the new window is STAGED and promoted on close).
     */
    openWindow(
      level: WindowLevel,
      anchor: WindowAnchor,
      options: { title?: string; heldByDecisionId?: string; anchorWindowId?: string } = {},
    ): TransitionResult {
      this.clearRefusal();

      if (!anchor || !anchor.id) {
        return this.refuse('inspector requires an anchored entity');
      }
      if (level === 3 && !options.heldByDecisionId) {
        return this.refuse('decision overlay requires a pending decision');
      }
      if (level === 4) {
        const anchorWindow = options.anchorWindowId ? this.windows[options.anchorWindowId] : undefined;
        if (!anchorWindow || (anchorWindow.level !== 2 && anchorWindow.level !== 3) || anchorWindow.state !== 'ACTIVE') {
          return this.refuse('investigation requires an anchored entity');
        }
      }
      if (level === 5) {
        const d4 = this.activeWindowAt(4);
        if (!d4) return this.refuse('temporal layer requires an open investigation');
      }

      const id = nextWindowId();
      const returnContextId =
        level === 4 && options.anchorWindowId
          ? options.anchorWindowId
          : level === 5
            ? (this.activeWindowAt(4)?.id ?? null)
            : null;
      const record: WindowRecord = {
        id,
        level,
        state: 'ACTIVE',
        anchor,
        title: options.title ?? `${anchor.kind} ${anchor.label}`,
        returnContextId,
        snapshot: null,
        heldByDecisionId: options.heldByDecisionId,
      };
      if (level === 3 && options.heldByDecisionId) record.state = 'HELD';

      const incumbent = this.activeWindowAt(level);
      if (incumbent) {
        if (incumbent.state === 'HELD') {
          // Level blocked by a held window: queue, do not displace it.
          record.state = 'STAGED';
          this.windows[id] = record;
          this.order.push(id);
          return { ok: true, windowId: id };
        }
        // Default: the incumbent is BAYED, so it stays visible in the bay.
        this.bayWindowInternal(incumbent.id);
      }

      this.windows[id] = record;
      this.order.push(id);
      return { ok: true, windowId: id };
    },

    /** Shelve an ACTIVE window (refused when HELD). */
    shelveWindow(id: string): TransitionResult {
      this.clearRefusal();
      const w = this.windows[id];
      if (!w) return this.refuse(`unknown window: ${id}`);
      if (w.state === 'HELD') return this.refuse(`window held by pending decision ${w.heldByDecisionId ?? ''}`.trimEnd());
      if (w.state !== 'ACTIVE') return this.refuse(`window ${id} is not active`);
      w.state = 'SHELVED';
      return { ok: true, windowId: id };
    },

    /** Bay an ACTIVE window (refused when HELD). Bay-full shelves the oldest bayed window. */
    bayWindow(id: string): TransitionResult {
      this.clearRefusal();
      const w = this.windows[id];
      if (!w) return this.refuse(`unknown window: ${id}`);
      if (w.state === 'HELD') return this.refuse(`window held by pending decision ${w.heldByDecisionId ?? ''}`.trimEnd());
      if (w.state !== 'ACTIVE') return this.refuse(`window ${id} is not active`);
      this.bayWindowInternal(id);
      return { ok: true, windowId: id };
    },

    /** Internal bay (no precondition checks): applies the bay-full rule. */
    bayWindowInternal(id: string): void {
      const w = this.windows[id];
      if (!w) return;
      if (this.bayOrder.length >= BAY_CAPACITY) {
        const oldestId = this.bayOrder[this.bayOrder.length - 1];
        const oldest = oldestId ? this.windows[oldestId] : undefined;
        if (oldest) {
          oldest.state = 'SHELVED';
          oldest.shelvedReason = `bay full: shelved to make room for ${w.title}`;
          this.bayOrder = this.bayOrder.filter((x) => x !== oldestId);
        }
      }
      w.state = 'BAYED';
      this.bayOrder = [id, ...this.bayOrder.filter((x) => x !== id)];
    },

    /**
     * Close a window (refused when HELD; D1 can never be closed — there is
     * no D1 window record, so closing D1 is refused by id lookup).
     * Closing never closes the anchor. A HELD window's staged successors
     * are promoted, oldest first, on close.
     */
    closeWindow(id: string): TransitionResult {
      this.clearRefusal();
      // Frozen table row: closing D1 is refused — the central cockpit
      // is never a window record, so it is refused by id, not by lookup.
      if (id === 'D1') return this.refuse('central cockpit cannot be closed');
      const w = this.windows[id];
      if (!w) return this.refuse(`unknown window: ${id}`);
      if (w.state === 'HELD') return this.refuse(`window held by pending decision ${w.heldByDecisionId ?? ''}`.trimEnd());
      const level = w.level;
      this.bayOrder = this.bayOrder.filter((x) => x !== id);
      this.order = this.order.filter((x) => x !== id);
      delete this.windows[id];
      // Promote the oldest STAGED window at the freed level, if any.
      const staged = this.order
        .map((x) => this.windows[x])
        .filter((x): x is WindowRecord => !!x && x.level === level && x.state === 'STAGED')
        .sort((a, b) => a.id.localeCompare(b.id))[0];
      if (staged) staged.state = 'ACTIVE';
      return { ok: true, windowId: id };
    },

    /**
     * Recall a SHELVED/BAYED window to ACTIVE, restoring its exact state
     * (R7-AC2). The snapshot was taken from the rendered DOM by the
     * component (V-F-4), not from the store. Recall keeps the snapshot
     * on the record; the remounted component reads it (via the
     * WindowHost `restore-snapshot` prop) and consumes it exactly once
     * with `consumeSnapshot`, so a snapshot can never be applied twice
     * or re-applied stale. If the level is occupied, the incumbent is
     * bayed first (same rule as openWindow).
     */
    recallWindow(id: string): TransitionResult {
      this.clearRefusal();
      const w = this.windows[id];
      if (!w) return this.refuse(`unknown window: ${id}`);
      if (w.state !== 'SHELVED' && w.state !== 'BAYED') {
        return this.refuse(`window ${id} is not shelved or bayed`);
      }
      const incumbent = this.activeWindowAt(w.level);
      if (incumbent && incumbent.id !== id) {
        if (incumbent.state === 'HELD') return this.refuse(`window held by pending decision ${incumbent.heldByDecisionId ?? ''}`.trimEnd());
        this.bayWindowInternal(incumbent.id);
      }
      this.bayOrder = this.bayOrder.filter((x) => x !== id);
      w.state = 'ACTIVE';
      return { ok: true, windowId: id };
    },

    /** Move a SHELVED window into the bay (or a BAYED window back to shelved). */
    moveBetweenShelvedAndBayed(id: string): TransitionResult {
      this.clearRefusal();
      const w = this.windows[id];
      if (!w) return this.refuse(`unknown window: ${id}`);
      if (w.state === 'SHELVED') {
        this.bayWindowInternal(id);
        return { ok: true, windowId: id };
      }
      if (w.state === 'BAYED') {
        w.state = 'SHELVED';
        this.bayOrder = this.bayOrder.filter((x) => x !== id);
        return { ok: true, windowId: id };
      }
      return this.refuse(`window ${id} is neither shelved nor bayed`);
    },

    /** Record a DOM-taken snapshot on a window (R7-AC2 / V-F-4). */
    captureSnapshot(id: string, snapshot: WindowSnapshot): boolean {
      const w = this.windows[id];
      if (!w) return false;
      w.snapshot = { ...snapshot };
      return true;
    },

    /**
     * Consume a window's snapshot exactly once (R7 repair, V-F-7-1):
     * returns a copy of the recorded snapshot and clears it from the
     * record, so the remounted component can apply it on recall and
     * it can never be applied twice or re-applied stale. Returns null
     * when the window is unknown or no snapshot was recorded.
     */
    consumeSnapshot(id: string): WindowSnapshot | null {
      const w = this.windows[id];
      if (!w || !w.snapshot) return null;
      const snapshot = { ...w.snapshot };
      w.snapshot = null;
      return snapshot;
    },

    /**
     * Release a HELD window when its decision is no longer pending
     * (the DecisionOverlay re-reads the request; a decided request
     * un-holds the window). Returns false when the window is unknown
     * or was not held.
     */
    releaseHold(id: string): boolean {
      const w = this.windows[id];
      if (!w || w.state !== 'HELD') return false;
      w.state = 'ACTIVE';
      delete w.heldByDecisionId;
      return true;
    },

    /** M-axis only: validates the mode, never touches depth (R7-AC6). */
    setMode(mode: string): TransitionResult {
      this.clearRefusal();
      if (!(COCKPIT_MODES as readonly string[]).includes(mode)) {
        return this.refuse(`unknown cockpit mode: ${mode}`);
      }
      this.mode = mode as CockpitMode;
      return { ok: true, windowId: '' };
    },

    /** D1 selection-in-place (not a window transition). */
    selectMission(missionId: string | null): void {
      this.selectedMissionId = missionId;
    },

    /** Test/utility helper: list the levels that have an ACTIVE window. */
    activeLevels(): WindowLevel[] {
      return WINDOW_LEVELS.filter((level) => this.activeWindowAt(level) !== null);
    },
  },
});
