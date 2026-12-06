<template>
  <section class="queue-list" data-testid="queue-list">
    <h2>Queue</h2>
    <p v-if="loading" class="state-loading">Loading queue items…</p>
    <p v-else-if="error" class="state-error" role="alert">Unavailable: {{ error }}</p>
    <p v-else-if="items.length === 0" class="state-empty">The queue is empty.</p>
    <VirtualList
      v-else
      :items="items"
      :row-key="(item) => (item as QueueItem).queueId"
    >
      <template #row="{ item, index }">
        <div class="queue-row">
          <span>{{ index + 1 }}. position {{ (item as QueueItem).position }}</span>
          <span>priority {{ (item as QueueItem).priority }}</span>
          <span>{{ (item as QueueItem).eligibility ? 'eligible' : 'ineligible' }}</span>
          <span>{{ (item as QueueItem).eligibilityReason }}</span>
          <span>{{ (item as QueueItem).runStatus }}</span>
        </div>
      </template>
    </VirtualList>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { api, type QueueItem } from '../../composables/useApi';
import VirtualList from '../windows/VirtualList.vue';

/** Queue items: real `GET /api/v2/queue/items` data, virtualized (R7-AC5). */
const loading = ref(true);
const error = ref<string | null>(null);
const items = ref<QueueItem[]>([]);

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    items.value = await api.listQueueItems();
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'unknown error';
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.queue-row {
  display: flex;
  gap: 1rem;
}

.state-error {
  color: #b91c1c;
}
</style>
