/**
 * R7 repair tests (V-F-7-1): snapshot restore is proven at the RENDERED
 * DOM level, not store-only. Each test drives the real flow — open a
 * window through the real store, change its rendered state (input text,
 * scroll position, selection), shelve it through the component's own
 * Shelve button (which captures the snapshot from the DOM), recall it,
 * and assert the REMOUNTED component's DOM matches the captured state.
 *
 * The Api is stubbed at the fetch boundary with canned real-shaped
 * responses (same pattern as shell.test.ts); this proves the cockpit
 * restores rendered state, not that the Api serves it.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { mount, flushPromises, type VueWrapper, type DOMWrapper } from '@vue/test-utils';
import { createPinia, setActivePinia, type Pinia } from 'pinia';
import { nextTick } from 'vue';
import WindowHost from '../WindowHost.vue';
import { useWindowManagerStore } from '../../../stores/windowManager';
import type { WindowAnchor } from '../../../types/windowManager';

const cannedMission = {
  id: 'm-1',
  objective: 'Test mission objective',
  status: 'RUNNING',
  createdAtUtc: '2026-12-06T00:00:00Z',
  updatedAtUtc: '2026-12-06T00:00:00Z',
  specVersion: '1.0.0',
  specHash: 'aa'.repeat(32),
  runs: [
    {
      runId: 'r-1',
      status: 'COMPLETED',
      executionKind: 'TEST',
      grantId: 'g-1',
      c4SealPending: false,
      stepIndex: 1,
      createdAtUtc: '2026-12-06T00:00:00Z',
    },
  ],
};

const cannedRun = {
  id: 'r-1',
  missionId: 'm-1',
  grantId: 'g-1',
  status: 'COMPLETED',
  executionKind: 'TEST',
  idempotencyKey: 'k-1',
  attempt: 1,
  stepIndex: 1,
  priority: 1,
  c4SealPending: false,
  createdAtUtc: '2026-12-06T00:00:00Z',
  steps: [
    { id: 's-0', stepIndex: 0, name: 'step one', action: 'log', status: 'completed', retryCount: 0 },
    { id: 's-1', stepIndex: 1, name: 'step two', action: 'digest', status: 'completed', retryCount: 0 },
  ],
  gateDecisionsJson: '[]',
};

const cannedAuthRequest = {
  id: 'd-1',
  missionId: 'm-1',
  principalId: 'p-1',
  capabilities: ['mission.read'],
  sideEffectClass: 'READ',
  targetResources: ['mission:m-1'],
  riskLevel: 'LOW',
  status: 'PENDING',
  requestedAtUtc: '2026-12-06T00:00:00Z',
  validUntilUtc: '2026-12-06T01:00:00Z',
  consentVersion: 1,
  dualApprovalRequired: false,
  approvals: [],
  specHash: 'bb'.repeat(32),
  specVersion: '1.0.0',
  policyId: 'sec-baseline-c0c4-ratified',
  policyVersion: 1,
};

function stubFetch(): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      let body: unknown = [];
      if (url.includes('/missions/m-1')) body = cannedMission;
      else if (url.includes('/api/v2/runs/r-1')) body = cannedRun;
      else if (url.includes('/auth/requests')) body = [cannedAuthRequest];
      return { ok: true, status: 200, json: async () => body } as Response;
    }),
  );
}

function missionAnchor(id: string): WindowAnchor {
  return { kind: 'mission', id, label: `mission ${id}` };
}

/** Settle the load promise, the loading watcher, and the restore's nextTick. */
async function settle(): Promise<void> {
  await flushPromises();
  await nextTick();
  await nextTick();
  await nextTick();
}

function selectElementText(el: Element): void {
  const range = document.createRange();
  range.selectNodeContents(el);
  const sel = window.getSelection();
  sel?.removeAllRanges();
  sel?.addRange(range);
}

function clickButtonNamed(scope: DOMWrapper<Element>, name: string): void {
  const button = scope.findAll('button').find((b) => b.text() === name);
  expect(button?.exists()).toBe(true);
  void button!.trigger('click');
}

describe('window snapshot restore (rendered DOM)', () => {
  let pinia: Pinia;
  let wrapper: VueWrapper;

  beforeEach(() => {
    pinia = createPinia();
    setActivePinia(pinia);
    stubFetch();
    wrapper = mount(WindowHost, {
      attachTo: document.body,
      global: { plugins: [pinia] },
    });
  });

  afterEach(() => {
    wrapper.unmount();
    vi.unstubAllGlobals();
    window.getSelection()?.removeAllRanges();
  });

  it('recalls a D2 inspector with its rendered state: notes, scroll, selection (V-F-7-1, the verifier probe)', async () => {
    const store = useWindowManagerStore();
    const opened = store.openWindow(2, missionAnchor('m-1'));
    expect(opened.ok).toBe(true);
    const id = opened.ok ? opened.windowId : '';
    await settle();

    const drawer = wrapper.find('[data-testid="inspector-drawer"]');
    expect(drawer.exists()).toBe(true);
    // The verifier's probe: notes 'operator note'.
    const notes = drawer.find('[data-testid="window-notes"]');
    await notes.setValue('operator note');
    // Scroll position (jsdom: settable property, no layout clamping).
    const content = drawer.find('.inspector-content');
    (content.element as HTMLElement).scrollTop = 120;
    // Selection: select the objective text in the rendered detail.
    const objective = drawer.findAll('dd').find((dd) => dd.text() === 'Test mission objective');
    expect(objective?.exists()).toBe(true);
    selectElementText(objective!.element);
    expect(window.getSelection()?.toString()).toBe('Test mission objective');

    // Shelve through the component's own button: captures from the DOM.
    clickButtonNamed(drawer, 'Shelve');
    await nextTick();
    expect(store.windows[id].state).toBe('SHELVED');
    expect(store.windows[id].snapshot).toEqual({
      scrollTop: 120,
      selection: 'Test mission objective',
      inputText: 'operator note',
    });
    expect(wrapper.find('[data-testid="inspector-drawer"]').exists()).toBe(false);

    // Recall: the window remounts and must render the captured state.
    expect(store.recallWindow(id).ok).toBe(true);
    await settle();

    const restored = wrapper.find('[data-testid="inspector-drawer"]');
    expect(restored.exists()).toBe(true);
    expect(restored.find('[data-testid="window-notes"]').element as HTMLInputElement).toHaveProperty(
      'value',
      'operator note',
    );
    expect((restored.find('.inspector-content').element as HTMLElement).scrollTop).toBe(120);
    expect(window.getSelection()?.toString()).toBe('Test mission objective');
    // Consumed exactly once: the record no longer carries the snapshot.
    expect(store.windows[id].snapshot).toBeNull();
  });

  it('a second shelve/recall cycle restores the NEW state, never a stale snapshot', async () => {
    const store = useWindowManagerStore();
    const opened = store.openWindow(2, missionAnchor('m-1'));
    expect(opened.ok).toBe(true);
    const id = opened.ok ? opened.windowId : '';
    await settle();

    const first = wrapper.find('[data-testid="inspector-drawer"]');
    await first.find('[data-testid="window-notes"]').setValue('first note');
    clickButtonNamed(first, 'Shelve');
    await nextTick();
    expect(store.recallWindow(id).ok).toBe(true);
    await settle();
    expect(
      wrapper.find('[data-testid="window-notes"]').element as HTMLInputElement,
    ).toHaveProperty('value', 'first note');

    // Change the notes, shelve again, recall: the new text must win.
    const second = wrapper.find('[data-testid="inspector-drawer"]');
    await second.find('[data-testid="window-notes"]').setValue('second note');
    clickButtonNamed(second, 'Shelve');
    await nextTick();
    expect(store.recallWindow(id).ok).toBe(true);
    await settle();
    expect(
      wrapper.find('[data-testid="window-notes"]').element as HTMLInputElement,
    ).toHaveProperty('value', 'second note');
  });

  it('recalls a D3 decision with scroll and selection (no input on this window)', async () => {
    const store = useWindowManagerStore();
    const opened = store.openWindow(
      3,
      { kind: 'approval', id: 'd-1', label: 'decision d-1' },
      { heldByDecisionId: 'd-1' },
    );
    expect(opened.ok).toBe(true);
    const id = opened.ok ? opened.windowId : '';
    await settle();
    // A D3 window opens HELD and cannot shelve; release it first.
    expect(store.releaseHold(id)).toBe(true);

    const overlay = wrapper.find('[data-testid="decision-overlay"]');
    expect(overlay.exists()).toBe(true);
    const content = overlay.find('.decision-content');
    (content.element as HTMLElement).scrollTop = 45;
    const status = overlay.findAll('dd').find((dd) => dd.text() === 'PENDING');
    expect(status?.exists()).toBe(true);
    selectElementText(status!.element);
    expect(window.getSelection()?.toString()).toBe('PENDING');

    clickButtonNamed(overlay, 'Shelve');
    await nextTick();
    expect(store.windows[id].snapshot).toEqual({
      scrollTop: 45,
      selection: 'PENDING',
      inputText: '',
    });

    expect(store.recallWindow(id).ok).toBe(true);
    await settle();
    const restored = wrapper.find('[data-testid="decision-overlay"]');
    expect(restored.exists()).toBe(true);
    expect((restored.find('.decision-content').element as HTMLElement).scrollTop).toBe(45);
    expect(window.getSelection()?.toString()).toBe('PENDING');
  });

  it('recalls a D5 temporal layer with its scrub position (input text = scrub index)', async () => {
    const store = useWindowManagerStore();
    const d2 = store.openWindow(2, missionAnchor('m-1'));
    expect(d2.ok).toBe(true);
    const d4 = store.openWindow(
      4,
      { kind: 'gate', id: 'r-1', label: 'run r-1' },
      { anchorWindowId: d2.ok ? d2.windowId : '' },
    );
    expect(d4.ok).toBe(true);
    const d5 = store.openWindow(5, { kind: 'event', id: 'r-1', label: 'run r-1' });
    expect(d5.ok).toBe(true);
    const id = d5.ok ? d5.windowId : '';
    await settle();

    const layer = wrapper.find('[data-testid="temporal-layer"]');
    expect(layer.exists()).toBe(true);
    // Load defaults the scrub to the last step (index 1); move it to 0.
    const slider = layer.find('[data-testid="scrub-slider"]');
    await slider.setValue(0);
    expect(layer.find('[data-testid="scrub-step"]').text()).toContain('step one');

    clickButtonNamed(layer, 'Shelve');
    await nextTick();
    expect(store.windows[id].snapshot).toEqual({
      scrollTop: 0,
      selection: '',
      inputText: '0',
    });

    expect(store.recallWindow(id).ok).toBe(true);
    await settle();
    const restored = wrapper.find('[data-testid="temporal-layer"]');
    expect(restored.exists()).toBe(true);
    // The restore must land AFTER load (load resets the scrub to the
    // last step); a pre-load restore would be overwritten to 1.
    expect((restored.find('[data-testid="scrub-slider"]').element as HTMLInputElement).value).toBe(
      '0',
    );
    expect(restored.find('[data-testid="scrub-step"]').text()).toContain('step one');
  });

  it('a fresh open restores nothing (null snapshot)', async () => {
    const store = useWindowManagerStore();
    const opened = store.openWindow(2, missionAnchor('m-1'));
    expect(opened.ok).toBe(true);
    await settle();
    const drawer = wrapper.find('[data-testid="inspector-drawer"]');
    expect(drawer.exists()).toBe(true);
    expect(drawer.find('[data-testid="window-notes"]').element as HTMLInputElement).toHaveProperty(
      'value',
      '',
    );
  });
});
