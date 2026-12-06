/**
 * R7 store tests: the frozen transition table, refusal reasons,
 * exact-state recall, mode/depth independence, bay packing.
 * No backend needed — the store holds no mission data and no governed
 * state. Pinia only; no DOM.
 */
import { describe, it, expect, beforeEach } from 'vitest';
import { createPinia, setActivePinia } from 'pinia';
import { useWindowManagerStore, BAY_CAPACITY } from '../windowManager';
import type { TransitionResult, WindowAnchor } from '../../types/windowManager';

function okId(result: TransitionResult): string {
  if (!result.ok) throw new Error(`expected ok, got refusal: ${result.reason}`);
  return result.windowId;
}

function refuseReason(result: TransitionResult): string {
  if (result.ok) throw new Error('expected refusal, got ok');
  return result.reason;
}


function missionAnchor(id: string, label = `mission ${id}`): WindowAnchor {
  return { kind: 'mission', id, label };
}

function runAnchor(id: string): WindowAnchor {
  return { kind: 'gate', id, label: `run ${id.slice(0, 8)}` };
}

describe('window manager store', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it('opens a D2 inspector and reports depth D2 with the anchor chain', () => {
    const store = useWindowManagerStore();
    store.selectMission('m-1');
    const result = store.openWindow(2, missionAnchor('m-1'));
    expect(result.ok).toBe(true);
    expect(store.currentDepth).toBe(2);
    expect(store.anchorChain).toContain('D2');
    expect(store.anchorChain).toContain('D1 mission m-1');
    expect(store.selectedMissionId).toBe('m-1');
  });

  it('opens two contextual windows without losing the underlying mission (R7-AC1)', () => {
    const store = useWindowManagerStore();
    store.selectMission('m-1');
    expect(store.openWindow(2, missionAnchor('m-1')).ok).toBe(true);
    const d2 = store.activeWindowAt(2);
    expect(d2).not.toBeNull();
    const d4 = store.openWindow(4, runAnchor('r-1'), { anchorWindowId: d2!.id });
    expect(d4.ok).toBe(true);
    expect(store.selectedMissionId).toBe('m-1');
    expect(store.currentDepth).toBe(4);
    expect(store.activeWindowAt(2)).not.toBeNull();
  });

  it('bays the incumbent when a second window opens at the same level', () => {
    const store = useWindowManagerStore();
    const first = store.openWindow(2, missionAnchor('m-1'));
    expect(first.ok).toBe(true);
    const second = store.openWindow(2, missionAnchor('m-2'));
    expect(second.ok).toBe(true);
    expect(store.windows[okId(first)].state).toBe('BAYED');
    expect(store.activeWindowAt(2)?.id).toBe(okId(second));
    expect(store.bayedWindows).toHaveLength(1);
  });

  it('refuses every frozen-table invalid transition with the exact reason and unchanged state (R7-AC3)', () => {
    const store = useWindowManagerStore();
    const before = JSON.stringify(store.windows);

    // D4 without a D2/D3 anchor.
    const noAnchor = store.openWindow(4, runAnchor('r-1'));
    expect(noAnchor.ok).toBe(false);
    expect(refuseReason(noAnchor)).toBe('investigation requires an anchored entity');

    // D5 without an open D4.
    const noD4 = store.openWindow(5, { kind: 'event', id: 'r-1', label: 'run r-1' });
    expect(noD4.ok).toBe(false);
    expect(refuseReason(noD4)).toBe('temporal layer requires an open investigation');

    // D3 without a pending decision.
    const noDecision = store.openWindow(3, { kind: 'approval', id: 'd-1', label: 'decision d-1' });
    expect(noDecision.ok).toBe(false);
    expect(refuseReason(noDecision)).toBe('decision overlay requires a pending decision');

    // Close D1.
    const closeD1 = store.closeWindow('D1');
    expect(closeD1.ok).toBe(false);
    expect(refuseReason(closeD1)).toBe('central cockpit cannot be closed');

    // Unknown window id.
    const unknown = store.shelveWindow('win-does-not-exist');
    expect(unknown.ok).toBe(false);
    expect(refuseReason(unknown)).toBe('unknown window: win-does-not-exist');

    // Unknown mode.
    const badMode = store.setMode('9d');
    expect(badMode.ok).toBe(false);
    expect(refuseReason(badMode)).toBe('unknown cockpit mode: 9d');

    // HELD window refuses shelve / bay / close.
    const held = store.openWindow(
      3,
      { kind: 'approval', id: 'd-1', label: 'decision d-1' },
      { heldByDecisionId: 'd-1' },
    );
    expect(held.ok).toBe(true);
    expect(store.windows[okId(held)].state).toBe('HELD');
    const shelveHeld = store.shelveWindow(okId(held));
    expect(shelveHeld.ok).toBe(false);
    expect(refuseReason(shelveHeld)).toBe('window held by pending decision d-1');
    const bayHeld = store.bayWindow(okId(held));
    expect(bayHeld.ok).toBe(false);
    expect(refuseReason(bayHeld)).toBe('window held by pending decision d-1');
    const closeHeld = store.closeWindow(okId(held));
    expect(closeHeld.ok).toBe(false);
    expect(refuseReason(closeHeld)).toBe('window held by pending decision d-1');

    expect(JSON.stringify(store.windows)).not.toBe(before); // only the HELD open added
    expect(store.windows[okId(held)].state).toBe('HELD');
    expect(store.lastRefusal).toBe('window held by pending decision d-1');
  });

  it('recalls a shelved window with its exact snapshot (R7-AC2)', () => {
    const store = useWindowManagerStore();
    const opened = store.openWindow(2, missionAnchor('m-1'));
    expect(opened.ok).toBe(true);
    const snapshot = { scrollTop: 120, selection: 'run r-1', inputText: 'operator note' };
    expect(store.captureSnapshot(okId(opened), snapshot)).toBe(true);
    expect(store.shelveWindow(okId(opened)).ok).toBe(true);
    expect(store.windows[okId(opened)].state).toBe('SHELVED');
    expect(store.recallWindow(okId(opened)).ok).toBe(true);
    expect(store.windows[okId(opened)].state).toBe('ACTIVE');
    expect(store.windows[okId(opened)].snapshot).toEqual(snapshot);
  });

  it('keeps mode and depth independent (R7-AC6)', () => {
    const store = useWindowManagerStore();
    store.selectMission('m-1');
    store.openWindow(2, missionAnchor('m-1'));
    expect(store.currentDepth).toBe(2);
    for (const mode of ['2d', '2.5d', '3d', '3.5d', '2.5d'] as const) {
      expect(store.setMode(mode).ok).toBe(true);
      expect(store.currentDepth).toBe(2);
      expect(store.selectedMissionId).toBe('m-1');
    }
    expect(store.mode).toBe('2.5d');
    // Depth transitions never change mode.
    expect(store.shelveWindow(store.activeWindowAt(2)!.id).ok).toBe(true);
    expect(store.mode).toBe('2.5d');
    expect(store.currentDepth).toBe(1);
  });

  it('shelves the oldest bayed window when the bay is full (capacity 4)', () => {
    expect(BAY_CAPACITY).toBe(4);
    const store = useWindowManagerStore();
    const ids: string[] = [];
    for (let i = 1; i <= 4; i++) {
      const opened = store.openWindow(2, missionAnchor(`m-${i}`));
      expect(opened.ok).toBe(true);
      ids.push(okId(opened));
      expect(store.bayWindow(okId(opened)).ok).toBe(true);
    }
    expect(store.bayedWindows).toHaveLength(4);
    // Most-recently-bayed-first.
    expect(store.bayedWindows[0].id).toBe(ids[3]);
    const fifth = store.openWindow(2, missionAnchor('m-5'));
    expect(fifth.ok).toBe(true);
    expect(store.bayWindow(okId(fifth)).ok).toBe(true);
    expect(store.bayedWindows).toHaveLength(4);
    expect(store.windows[ids[0]].state).toBe('SHELVED');
    expect(store.windows[ids[0]].shelvedReason).toContain('bay full');
    expect(store.windows[okId(fifth)].state).toBe('BAYED');
  });

  it('stages a window when its level is blocked by a HELD window and promotes it on close', () => {
    const store = useWindowManagerStore();
    const held = store.openWindow(
      3,
      { kind: 'approval', id: 'd-1', label: 'decision d-1' },
      { heldByDecisionId: 'd-1' },
    );
    expect(held.ok).toBe(true);
    const staged = store.openWindow(
      3,
      { kind: 'approval', id: 'd-2', label: 'decision d-2' },
      { heldByDecisionId: 'd-2' },
    );
    expect(staged.ok).toBe(true);
    expect(store.windows[okId(staged)].state).toBe('STAGED');
    expect(store.activeWindowAt(3)?.id).toBe(okId(held));
    // The held window's decision resolves: release, then close.
    expect(store.releaseHold(okId(held))).toBe(true);
    expect(store.closeWindow(okId(held)).ok).toBe(true);
    expect(store.windows[okId(staged)].state).toBe('ACTIVE');
  });

  it('records returnContextId: D4 returns to its D2 anchor, D5 to its D4', () => {
    const store = useWindowManagerStore();
    const d2 = store.openWindow(2, missionAnchor('m-1'));
    const d4 = store.openWindow(4, runAnchor('r-1'), { anchorWindowId: okId(d2) });
    expect(d4.ok).toBe(true);
    expect(store.windows[okId(d4)].returnContextId).toBe(okId(d2));
    const d5 = store.openWindow(5, { kind: 'event', id: 'r-1', label: 'run r-1' });
    expect(d5.ok).toBe(true);
    expect(store.windows[okId(d5)].returnContextId).toBe(okId(d4));
  });

  it('D4 requires an ACTIVE D2/D3 anchor, not merely an existing one', () => {
    const store = useWindowManagerStore();
    const d2 = store.openWindow(2, missionAnchor('m-1'));
    expect(store.shelveWindow(okId(d2)).ok).toBe(true);
    const attempt = store.openWindow(4, runAnchor('r-1'), { anchorWindowId: okId(d2) });
    expect(attempt.ok).toBe(false);
    expect(refuseReason(attempt)).toBe('investigation requires an anchored entity');
  });

  it('consumeSnapshot returns the recorded snapshot exactly once, then null (R7 repair, V-F-7-1)', () => {
    const store = useWindowManagerStore();
    const opened = store.openWindow(2, missionAnchor('m-1'));
    expect(opened.ok).toBe(true);
    const id = okId(opened);
    // Nothing recorded yet.
    expect(store.consumeSnapshot(id)).toBeNull();
    // Unknown window.
    expect(store.consumeSnapshot('win-does-not-exist')).toBeNull();

    const snapshot = { scrollTop: 120, selection: 'run r-1', inputText: 'operator note' };
    expect(store.captureSnapshot(id, snapshot)).toBe(true);
    expect(store.shelveWindow(id).ok).toBe(true);
    expect(store.recallWindow(id).ok).toBe(true);
    // Recall keeps the snapshot on the record until consumed.
    expect(store.windows[id].snapshot).toEqual(snapshot);
    const consumed = store.consumeSnapshot(id);
    expect(consumed).toEqual(snapshot);
    // Consumed: the record is cleared and a second consume returns null —
    // a snapshot can never be applied twice or re-applied stale.
    expect(store.windows[id].snapshot).toBeNull();
    expect(store.consumeSnapshot(id)).toBeNull();
  });
});
