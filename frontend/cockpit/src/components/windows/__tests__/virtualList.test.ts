/**
 * R7 virtualization tests (R7-AC5): the rendered row-node count stays
 * within the frozen bound (visible rows + overscan: 400px viewport /
 * 40px rows / 5 overscan = at most 20 rows) at scroll positions
 * 0/25/50/75/100% of a 1,000-row list, does NOT grow with list length
 * (1,000 vs 10,000 rows), and scroll position survives re-render.
 */
import { describe, it, expect } from 'vitest';
import { mount } from '@vue/test-utils';
import { nextTick } from 'vue';
import VirtualList from '../VirtualList.vue';

function makeItems(n: number): Array<{ id: number; label: string }> {
  return Array.from({ length: n }, (_, i) => ({ id: i, label: `row ${i}` }));
}

function rowCount(wrapper: ReturnType<typeof mount>): number {
  return wrapper.findAll('[data-row-index]').length;
}

function mountList(n: number) {
  return mount(VirtualList, {
    props: { items: makeItems(n), rowHeight: 40, viewportHeight: 400, overscan: 5 },
    slots: { row: `<template #row="{ item }"><span>{{ item.label }}</span></template>` },
  });
}

describe('VirtualList', () => {
  it('renders at most the frozen bound (21 rows) at every scroll position of a 1,000-row list', async () => {
    const wrapper = mountList(1000);
    const vm = wrapper.vm as unknown as { setScrollTop: (v: number) => void };
    const total = 1000 * 40;
    for (const fraction of [0, 0.25, 0.5, 0.75, 1]) {
      vm.setScrollTop(Math.floor((total - 400) * fraction));
      await nextTick();
      expect(rowCount(wrapper)).toBeLessThanOrEqual(21);
      expect(rowCount(wrapper)).toBeGreaterThan(0);
    }
  });

  it('does not grow with list length: 1,000-row and 10,000-row counts are equal', async () => {
    const small = mountList(1000);
    const large = mountList(10000);
    const smallVm = small.vm as unknown as { setScrollTop: (v: number) => void };
    const largeVm = large.vm as unknown as { setScrollTop: (v: number) => void };
    smallVm.setScrollTop(20000);
    largeVm.setScrollTop(20000);
    await nextTick();
    expect(rowCount(small)).toBe(rowCount(large));
    expect(rowCount(large)).toBeLessThanOrEqual(21);
  });

  it('renders the correct window of rows for a mid-list scroll position', async () => {
    const wrapper = mountList(1000);
    const vm = wrapper.vm as unknown as { setScrollTop: (v: number) => void };
    vm.setScrollTop(4000); // row 100; overscan 5 -> first rendered row 95
    await nextTick();
    const first = wrapper.find('[data-row-index]');
    expect(first.attributes('data-row-index')).toBe('95');
    expect(wrapper.text()).toContain('row 95');
    expect(wrapper.text()).not.toContain('row 0');
  });

  it('preserves scroll position across a re-render with the same items', async () => {
    const wrapper = mountList(1000);
    const vm = wrapper.vm as unknown as { setScrollTop: (v: number) => void };
    vm.setScrollTop(8000);
    await nextTick();
    const before = wrapper.findAll('[data-row-index]').map((el) => el.attributes('data-row-index'));
    await wrapper.setProps({ items: makeItems(1000) });
    await nextTick();
    const after = wrapper.findAll('[data-row-index]').map((el) => el.attributes('data-row-index'));
    expect(after).toEqual(before);
  });
});
