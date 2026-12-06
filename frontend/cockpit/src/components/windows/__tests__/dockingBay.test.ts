/**
 * R7 docking-bay tests: bay cards render (title + depth + anchor),
 * click-to-recall restores the window to ACTIVE, bay-full shelving is
 * visible in the store the bay renders.
 */
import { describe, it, expect, beforeEach } from 'vitest';
import { mount } from '@vue/test-utils';
import { createPinia, setActivePinia, getActivePinia } from 'pinia';
import DockingBay from '../DockingBay.vue';
import type { TransitionResult } from '../../../types/windowManager';
import { useWindowManagerStore } from '../../../stores/windowManager';

function okId(result: TransitionResult): string {
  if (!result.ok) throw new Error(`expected ok, got refusal: ${result.reason}`);
  return result.windowId;
}


describe('DockingBay', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  function mountBay() {
    // The mounted component must share the test's active Pinia — a
    // second createPinia() here would mount an empty store.
    return mount(DockingBay, { global: { plugins: [getActivePinia()!] } });
  }

  it('shows the empty state when nothing is docked', () => {
    const wrapper = mountBay();
    expect(wrapper.text()).toContain('No windows docked.');
    expect(wrapper.findAll('[data-testid="bay-card"]')).toHaveLength(0);
  });

  it('renders bay cards with depth + title + anchor, most-recently-bayed-first', async () => {
    const store = useWindowManagerStore();
    const first = store.openWindow(2, { kind: 'mission', id: 'm-1', label: 'mission m-1' });
    expect(store.bayWindow(okId(first)).ok).toBe(true);
    const second = store.openWindow(2, { kind: 'mission', id: 'm-2', label: 'mission m-2' });
    expect(store.bayWindow(okId(second)).ok).toBe(true);
    const wrapper = mountBay();
    const cards = wrapper.findAll('[data-testid="bay-card"]');
    expect(cards).toHaveLength(2);
    // Most-recently-bayed-first: m-2 first.
    expect(cards[0].text()).toContain('mission m-2');
    expect(cards[0].text()).toContain('D2');
    expect(cards[1].text()).toContain('mission m-1');
  });

  it('click-to-recall returns the window to ACTIVE (R7-AC2)', async () => {
    const store = useWindowManagerStore();
    const opened = store.openWindow(2, { kind: 'mission', id: 'm-1', label: 'mission m-1' });
    expect(store.bayWindow(okId(opened)).ok).toBe(true);
    const wrapper = mountBay();
    await wrapper.find('[data-testid="bay-card"] button').trigger('click');
    expect(store.windows[okId(opened)].state).toBe('ACTIVE');
    expect(store.bayedWindows).toHaveLength(0);
  });

  it('reflects bay-full shelving: the oldest bayed window leaves the bay', () => {
    const store = useWindowManagerStore();
    const ids: string[] = [];
    for (let i = 1; i <= 5; i++) {
      const opened = store.openWindow(2, { kind: 'mission', id: `m-${i}`, label: `mission m-${i}` });
      ids.push(okId(opened));
      expect(store.bayWindow(okId(opened)).ok).toBe(true);
    }
    expect(store.bayedWindows).toHaveLength(4);
    expect(store.windows[ids[0]].state).toBe('SHELVED');
    const wrapper = mountBay();
    expect(wrapper.findAll('[data-testid="bay-card"]')).toHaveLength(4);
    expect(wrapper.text()).not.toContain('mission m-1');
  });
});
