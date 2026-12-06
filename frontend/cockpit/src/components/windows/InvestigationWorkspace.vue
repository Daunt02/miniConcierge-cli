<template>
  <section
    class="investigation-workspace"
    data-testid="investigation-workspace"
    :data-window-id="windowId"
  >
    <header>
      <h2>D4 Investigation — run {{ runId.slice(0, 8) }}</h2>
      <div class="window-actions">
        <button type="button" @click="openTemporal">Open temporal layer (D5)</button>
        <button type="button" @click="shelve">Shelve</button>
        <button type="button" @click="bay">Dock</button>
        <button type="button" @click="close">Close</button>
      </div>
    </header>
    <div ref="contentRef" class="investigation-content">
      <p v-if="loading" class="state-loading">Loading run…</p>
      <p v-else-if="error" class="state-error" role="alert">Unavailable: {{ error }}</p>
      <template v-else-if="run">
        <dl>
          <div><dt>status</dt><dd>{{ run.status }}</dd></div>
          <div><dt>mission id</dt><dd>{{ run.missionId }}</dd></div>
          <div><dt>execution kind</dt><dd>{{ run.executionKind }}</dd></div>
          <div><dt>step index</dt><dd>{{ run.stepIndex }}</dd></div>
          <div><dt>c4 seal pending</dt><dd>{{ String(run.c4SealPending) }}</dd></div>
        </dl>
        <h3>Gate decisions</h3>
        <pre data-testid="gate-decisions">{{ gateDecisionsText }}</pre>
        <h3>Steps</h3>
        <RunStepList :run-id="runId" />
      </template>
      <p v-else class="state-empty">No run with this id.</p>
      <p v-if="store.lastRefusal" class="window-refusal" role="alert">{{ store.lastRefusal }}</p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useWindowManagerStore } from '../../stores/windowManager';
import { api, type Run } from '../../composables/useApi';
import RunStepList from '../cockpit/RunStepList.vue';

/**
 * D4 investigation workspace (P3-equivalent): deep inspection of an
 * anchored run — steps (virtualized), gate decisions — read-only.
 */
const props = defineProps<{
  windowId: string;
  runId: string;
}>();

const store = useWindowManagerStore();
const contentRef = ref<HTMLElement | null>(null);
const loading = ref(true);
const error = ref<string | null>(null);
const run = ref<Run | null>(null);

const gateDecisionsText = computed(() => run.value?.gateDecisionsJson ?? 'none recorded');

function captureSnapshot(): void {
  const el = contentRef.value;
  store.captureSnapshot(props.windowId, {
    scrollTop: el ? el.scrollTop : 0,
    selection: window.getSelection()?.toString() ?? '',
    inputText: '',
  });
}

function shelve(): void {
  captureSnapshot();
  store.shelveWindow(props.windowId);
}

function bay(): void {
  captureSnapshot();
  store.bayWindow(props.windowId);
}

function close(): void {
  store.closeWindow(props.windowId);
}

function openTemporal(): void {
  store.openWindow(
    5,
    { kind: 'event', id: props.runId, label: `run ${props.runId.slice(0, 8)}` },
    { title: `Temporal — run ${props.runId.slice(0, 8)}` },
  );
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    run.value = await api.getRun(props.runId);
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'unknown error';
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.investigation-workspace {
  border: 1px solid var(--border, #e5e4e7);
  padding: 1rem;
  max-width: 720px;
}

.investigation-content {
  max-height: 60vh;
  overflow-y: auto;
}

.state-error,
.window-refusal {
  color: #b91c1c;
}
</style>
