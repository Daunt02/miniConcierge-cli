<template>
  <section class="mission-list" data-testid="mission-list">
    <h2>Missions</h2>
    <p v-if="loading" class="state-loading">Loading missions…</p>
    <p v-else-if="error" class="state-error" role="alert">Unavailable: {{ error }}</p>
    <p v-else-if="missions.length === 0" class="state-empty">No missions exist yet.</p>
    <VirtualList
      v-else
      :items="missions"
      :row-key="(item) => (item as Mission).id"
      @scroll="onScroll"
    >
      <template #row="{ item, index }">
        <button
          type="button"
          class="mission-row"
          :data-selected="store.selectedMissionId === (item as Mission).id"
          @click="selectMission(item as Mission)"
        >
          <span>{{ index + 1 }}. {{ (item as Mission).objective }}</span>
          <span>{{ (item as Mission).status }}</span>
          <span>{{ (item as Mission).runs.length }} run(s)</span>
        </button>
      </template>
    </VirtualList>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useWindowManagerStore } from '../../stores/windowManager';
import { api, type Mission } from '../../composables/useApi';
import VirtualList from '../windows/VirtualList.vue';

/**
 * D1 mission list: real `GET /missions` data, virtualized (R7-AC5).
 * Selection opens the mission in D1 in place — selection is not
 * navigation (single-cockpit spec §4 R-4). Explicit loading/error/
 * empty states (R2's rule); a failed fetch shows the error, never a
 * fake empty list.
 */
const store = useWindowManagerStore();
const loading = ref(true);
const error = ref<string | null>(null);
const missions = ref<Mission[]>([]);

function onScroll(_scrollTop: number): void {
  // Scroll position is preserved by VirtualList itself; the handler
  // exists so the scroll event is observable (snapshot capture).
}

function selectMission(mission: Mission): void {
  store.selectMission(mission.id);
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    missions.value = await api.listMissions();
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'unknown error';
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.mission-row {
  display: flex;
  gap: 1rem;
  width: 100%;
  text-align: left;
  cursor: pointer;
}

.state-error {
  color: #b91c1c;
}
</style>
