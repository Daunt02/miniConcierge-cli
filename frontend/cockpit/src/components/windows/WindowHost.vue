<template>
  <div class="window-host" data-testid="window-host">
    <template v-for="w in openWindows" :key="w.id">
      <InspectorDrawer
        v-if="w.level === 2"
        :window-id="w.id"
        :anchor="w.anchor"
      />
      <DecisionOverlay
        v-else-if="w.level === 3"
        :window-id="w.id"
        :decision-id="w.heldByDecisionId ?? w.anchor.id"
      />
      <InvestigationWorkspace
        v-else-if="w.level === 4"
        :window-id="w.id"
        :run-id="w.anchor.id"
      />
      <TemporalLayer
        v-else-if="w.level === 5"
        :window-id="w.id"
        :run-id="w.anchor.id"
      />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useWindowManagerStore } from '../../stores/windowManager';
import InspectorDrawer from './InspectorDrawer.vue';
import DecisionOverlay from './DecisionOverlay.vue';
import InvestigationWorkspace from './InvestigationWorkspace.vue';
import TemporalLayer from './TemporalLayer.vue';

/**
 * R7 window host: renders the open window at each depth level D2–D5.
 * A window opened at a deeper level never unmounts the shallower
 * windows — the D1 central cockpit stays mounted and visible
 * behind/around it (R7-AC1). Open = ACTIVE or HELD (a HELD window is
 * open and occupies its level).
 */
const store = useWindowManagerStore();

const openWindows = computed(() =>
  Object.values(store.windows)
    .filter((w) => w.state === 'ACTIVE' || w.state === 'HELD')
    .sort((a, b) => a.level - b.level),
);
</script>

<style scoped>
.window-host {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}
</style>
