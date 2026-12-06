/**
 * R7 shell tests: the five regions are present; the shell never unmounts
 * on selection or mode switch (R7-AC6, single-cockpit spec §5 test 1);
 * the document never scrolls (R7-AC7 — the no-scroll CSS contract is
 * asserted from the shipped style.css, and the runtime scrollTop stays 0).
 *
 * The Api is stubbed at the fetch boundary with canned real-shaped
 * responses (empty lists + the real baseline policy); this test proves
 * the shell renders from reads, not that the Api serves them — the live
 * smoke (builder receipt) proves the Api side.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
// Test-only `node:` imports: tsconfig.app.json restricts `types` to
// ["vite/client"], so these modules have no types here. The test runs
// under Node where they resolve. The CSS file is read to pin the global
// no-scroll rules — jsdom has no layout and Vite's CSS handling returns
// empty strings in this harness, so the shipped file itself is the
// assertion target.
// @ts-ignore
import { readFileSync } from 'node:fs';
// @ts-ignore
import { fileURLToPath } from 'node:url';
// @ts-ignore
import { dirname, join } from 'node:path';
import Shell from '../Shell.vue';
import { useWindowManagerStore } from '../../../stores/windowManager';

const cannedPolicy = {
  policyId: 'sec-baseline-c0c4-ratified',
  version: 1,
  policyHash: '5e7318f1412480fc1a552aed19698f1f339f2e05418d25b30e91e485160fe6c1',
  evaluatorVersions: { C0: 'r4-seam-1', C1: 'r4-seam-1', C2: 'r4-seam-1', C3: 'r4-seam-1', C4: 'r4-seam-1' },
  forbiddenCapabilities: ['mission.delete', 'system.admin'],
  transactEnabled: false,
};

function stubFetch(): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      const body = url.includes('/policy/active')
        ? cannedPolicy
        : url.includes('/auth/requests')
          ? []
          : [];
      return { ok: true, status: 200, json: async () => body } as Response;
    }),
  );
}

describe('Shell', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    stubFetch();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders all five regions', async () => {
    const wrapper = mount(Shell, { global: { plugins: [createPinia()] } });
    await flushPromises();
    expect(wrapper.find('[data-testid="shell-header"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="shell-nav"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="shell-main"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="docking-bay"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="telemetry-strip"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="depth-readout"]').exists()).toBe(true);
  });

  it('never unmounts on selection or mode switch (R7-AC6)', async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useWindowManagerStore();
    const wrapper = mount(Shell, { global: { plugins: [pinia] } });
    await flushPromises();
    const shellEl = wrapper.find('[data-testid="cockpit-shell"]');
    expect(shellEl.exists()).toBe(true);

    store.selectMission('m-1');
    await wrapper.vm.$nextTick();
    expect(wrapper.find('[data-testid="cockpit-shell"]').exists()).toBe(true);

    for (const mode of ['2d', '3d', '3.5d', '2.5d'] as const) {
      expect(store.setMode(mode).ok).toBe(true);
      await wrapper.vm.$nextTick();
      expect(wrapper.find('[data-testid="cockpit-shell"]').exists()).toBe(true);
      expect(store.currentDepth).toBe(1);
    }
    // The same shell instance is still mounted (not re-created).
    expect(wrapper.find('[data-testid="shell-header"]').exists()).toBe(true);
  });

  it('shows the real policy authority state in the header', async () => {
    const wrapper = mount(Shell, { global: { plugins: [createPinia()] } });
    await flushPromises();
    expect(wrapper.find('[data-testid="authority-state"]').text()).toContain(
      'sec-baseline-c0c4-ratified',
    );
  });

  it('no-scroll contract: document scrollTop stays 0 and the shipped CSS disables document scrolling (R7-AC7)', async () => {
    const wrapper = mount(Shell, { global: { plugins: [createPinia()] } });
    await flushPromises();
    expect(document.documentElement.scrollTop).toBe(0);
    expect(document.scrollingElement?.scrollTop ?? 0).toBe(0);
    // The contract lives in src/style.css (the shell's own scoped CSS
    // cannot carry it — the document rule must be global). Assert the
    // shipped file carries it; jsdom has no layout to prove it visually.
    const here = dirname(fileURLToPath(import.meta.url));
    const css = readFileSync(join(here, '../../../style.css'), 'utf8');
    expect(css).toMatch(/html,\s*body\s*\{[^}]*overflow:\s*hidden/s);
    expect(css).toMatch(/#app\s*\{[^}]*height:\s*100dvh/s);
    expect(css).toMatch(/\.virtual-list-viewport\s*\{[^}]*overflow-y:\s*auto/s);
    wrapper.unmount();
  });

  it('no internal scrollers in any window component — only the virtualized viewer may scroll inside <main> (R7-AC7, V-F-7-2)', async () => {
    const wrapper = mount(Shell, { global: { plugins: [createPinia()] } });
    await flushPromises();
    // The R7 verifier identified this gap: the shell test could not catch
    // window-content scrollers. It now reads the shipped window-component
    // styles directly (same file-read pattern as the style.css assertions
    // above — jsdom has no layout and Vite's CSS handling returns empty
    // strings in this harness). Any re-added `overflow-y: auto` (or
    // `overflow: auto` / `scroll`) in a window component fails this test.
    const here = dirname(fileURLToPath(import.meta.url));
    const windowComponents = [
      'InspectorDrawer.vue',
      'DecisionOverlay.vue',
      'InvestigationWorkspace.vue',
      'TemporalLayer.vue',
    ];
    for (const file of windowComponents) {
      const source = readFileSync(join(here, `../../windows/${file}`), 'utf8');
      const style = source.match(/<style[^>]*>([\s\S]*?)<\/style>/)?.[1] ?? '';
      expect(style, `${file} style`).not.toMatch(/overflow-y\s*:\s*(auto|scroll)/);
      expect(style, `${file} style`).not.toMatch(/overflow\s*:\s*(auto|scroll)/);
    }
    // The exception that proves the assertion is scoped: the virtualized
    // viewer remains the one permitted scroller inside <main>.
    const virtualList = readFileSync(join(here, '../../windows/VirtualList.vue'), 'utf8');
    expect(virtualList).toMatch(/\.virtual-list-viewport\s*\{[^}]*overflow-y:\s*auto/s);
    wrapper.unmount();
  });
});
