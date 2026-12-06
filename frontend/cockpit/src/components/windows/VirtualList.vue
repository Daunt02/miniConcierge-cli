<template>
  <div
    class="virtual-list-viewport"
    :style="{ height: `${viewportHeight}px` }"
    role="list"
    :aria-rowcount="items.length"
    @scroll="onScroll"
  >
    <div :style="{ height: `${topSpacerHeight}px` }" aria-hidden="true" />
    <div
      v-for="(item, i) in visibleItems"
      :key="rowKey(item, startIndex + i)"
      class="virtual-list-row"
      role="listitem"
      :data-row-index="startIndex + i"
      :style="{ height: `${rowHeight}px` }"
    >
      <slot name="row" :item="item" :index="startIndex + i" />
    </div>
    <div :style="{ height: `${bottomSpacerHeight}px` }" aria-hidden="true" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';

/**
 * R7 generic virtualized viewer. Renders only the visible rows plus
 * overscan — the rendered-row count is bounded by
 * `ceil(viewportHeight / rowHeight) + 2 * overscan + 1` (frozen bound:
 * default 400px viewport / 40px rows / 5 overscan = at most 21 rows —
 * the +1 is the partial row that can appear at each viewport edge),
 * independent of list length (R7-AC5). The viewport height is a prop,
 * not a measured clientHeight, so the bound is deterministic in tests
 * (jsdom has no layout) and in the browser alike.
 */
const props = withDefaults(
  defineProps<{
    items: unknown[];
    rowHeight?: number;
    viewportHeight?: number;
    overscan?: number;
    rowKey?: (item: unknown, index: number) => string | number;
  }>(),
  {
    rowHeight: 40,
    viewportHeight: 400,
    overscan: 5,
    rowKey: (_item: unknown, index: number) => index,
  },
);

const emit = defineEmits<{
  scroll: [scrollTop: number];
}>();

const scrollTop = ref(0);

/** Frozen bound for this viewer (visible rows + overscan). */
const maxRenderedRows = computed(
  () => Math.ceil(props.viewportHeight / props.rowHeight) + 2 * props.overscan + 1,
);

const startIndex = computed(() =>
  Math.max(0, Math.floor(scrollTop.value / props.rowHeight) - props.overscan),
);

const endIndex = computed(() =>
  Math.min(
    props.items.length,
    Math.ceil((scrollTop.value + props.viewportHeight) / props.rowHeight) + props.overscan,
  ),
);

const visibleItems = computed(() => props.items.slice(startIndex.value, endIndex.value));
const topSpacerHeight = computed(() => startIndex.value * props.rowHeight);
const bottomSpacerHeight = computed(
  () => (props.items.length - endIndex.value) * props.rowHeight,
);

function onScroll(event: Event): void {
  const target = event.target as HTMLElement | null;
  if (target) {
    scrollTop.value = target.scrollTop;
    emit('scroll', target.scrollTop);
  }
}

/** Test/live hook: drive the scroll position without a real scroll event. */
function setScrollTop(value: number): void {
  scrollTop.value = Math.max(0, value);
  emit('scroll', scrollTop.value);
}

defineExpose({ setScrollTop, maxRenderedRows, startIndex, endIndex });
</script>

<style scoped>
.virtual-list-viewport {
  overflow-y: auto;
  overflow-x: hidden;
  position: relative;
}

.virtual-list-row {
  box-sizing: border-box;
  overflow: hidden;
}
</style>
