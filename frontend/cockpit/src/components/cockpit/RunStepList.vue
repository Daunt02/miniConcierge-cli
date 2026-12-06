<template>
  <section class="run-step-list" data-testid="run-step-list">
    <h2>Run steps</h2>
    <p v-if="!runId" class="state-empty">No run selected.</p>
    <p v-else-if="loading" class="state-loading">Loading run steps…</p>
    <p v-else-if="error" class="state-error" role="alert">Unavailable: {{ error }}</p>
    <p v-else-if="steps.length === 0" class="state-empty">This run has no steps yet.</p>
    <VirtualList
      v-else
      :items="steps"
      :row-key="(item) => (item as RunStep).id"
    >
      <template #row="{ item, index }">
        <div class="run-step-row">
          <span>{{ index + 1 }}. step {{ (item as RunStep).stepIndex }} — {{ (item as RunStep).name }}</span>
          <span>{{ (item as RunStep).action }}</span>
          <span>{{ (item as RunStep).status }}</span>
          <span v-if="(item as RunStep).failureReason">failure: {{ (item as RunStep).failureReason }}</span>
        </div>
      </template>
    </VirtualList>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue';
import { api, type RunStep } from '../../composables/useApi';
import VirtualList from '../windows/VirtualList.vue';

/** Run steps: real `GET /api/v2/runs/{id}` data, virtualized (R7-AC5). */
const props = defineProps<{
  runId: string | null;
}>();

const loading = ref(false);
const error = ref<string | null>(null);
const steps = ref<RunStep[]>([]);

async function load(): Promise<void> {
  if (!props.runId) {
    steps.value = [];
    return;
  }
  loading.value = true;
  error.value = null;
  try {
    const run = await api.getRun(props.runId);
    steps.value = run.steps;
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'unknown error';
  } finally {
    loading.value = false;
  }
}

watch(() => props.runId, load);
onMounted(load);
</script>

<style scoped>
.run-step-row {
  display: flex;
  gap: 1rem;
}

.state-error {
  color: #b91c1c;
}
</style>
