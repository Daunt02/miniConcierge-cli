<template>
  <div class="depth-readout" data-testid="depth-readout" aria-live="polite">
    <span class="depth-level">D{{ store.currentDepth }}</span>
    <span class="depth-name">{{ depthName }}</span>
    <span class="depth-chain">{{ store.anchorChain }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useWindowManagerStore } from '../../stores/windowManager';
import { DEPTH_NAMES } from '../../types/windowManager';

/**
 * R7-AC4 / R7-AC12: the current depth display — deepest open level +
 * full anchor chain, updated on every depth transition, never stale.
 * Displays the D-axis (navigation depth) only — never the mode, never
 * the `depth.ts` shadow/elevation level.
 */
const store = useWindowManagerStore();
const depthName = computed(() => DEPTH_NAMES[store.currentDepth]);
</script>

<style scoped>
.depth-readout {
  display: flex;
  gap: 0.5rem;
  align-items: baseline;
  font-family: ui-monospace, Consolas, monospace;
}

.depth-level {
  font-weight: 700;
}

.depth-chain {
  opacity: 0.8;
}
</style>
