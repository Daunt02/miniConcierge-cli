<template>
  <section class="capsule-list" data-testid="capsule-list">
    <h2>Capsules</h2>
    <p v-if="!missionId" class="state-empty">Select a mission to list its capsules.</p>
    <p v-else-if="loading" class="state-loading">Loading capsules…</p>
    <p v-else-if="error" class="state-error" role="alert">Unavailable: {{ error }}</p>
    <p v-else-if="capsules.length === 0" class="state-empty">No capsules sealed for this mission.</p>
    <VirtualList
      v-else
      :items="capsules"
      :row-key="(item) => (item as Capsule).id"
    >
      <template #row="{ item, index }">
        <button
          type="button"
          class="capsule-row"
          @click="inspectCapsule(item as Capsule)"
        >
          <span>{{ index + 1 }}. {{ (item as Capsule).capsuleId }}</span>
          <span>{{ (item as Capsule).verificationStatus }}</span>
          <span>{{ (item as Capsule).keyId }}</span>
        </button>
      </template>
    </VirtualList>
    <p class="read-only-note">
      Verification status is read from `GET /api/v2/capsules/{id}`. Invoking
      verify or seal is the separate Vue evidence slice, not R7.
    </p>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue';
import { useWindowManagerStore } from '../../stores/windowManager';
import { api, type Capsule } from '../../composables/useApi';
import VirtualList from '../windows/VirtualList.vue';

/**
 * Capsules for a mission: real `GET /api/v2/capsules?missionId=` data,
 * virtualized (R7-AC5). Shows verification STATUS read-only; invoking
 * verify is the separate Vue evidence slice, not R7.
 */
const props = defineProps<{
  missionId: string | null;
}>();

const store = useWindowManagerStore();
const loading = ref(false);
const error = ref<string | null>(null);
const capsules = ref<Capsule[]>([]);

function inspectCapsule(capsule: Capsule): void {
  store.openWindow(
    2,
    { kind: 'artifact', id: capsule.id, label: capsule.capsuleId },
    { title: `Capsule ${capsule.capsuleId}` },
  );
}

async function load(): Promise<void> {
  if (!props.missionId) {
    capsules.value = [];
    return;
  }
  loading.value = true;
  error.value = null;
  try {
    capsules.value = await api.listCapsules(props.missionId);
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'unknown error';
  } finally {
    loading.value = false;
  }
}

watch(() => props.missionId, load);
onMounted(load);
</script>

<style scoped>
.capsule-row {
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
