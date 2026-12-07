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
import { computed, nextTick, onMounted, ref, watch } from 'vue';
import { useWindowManagerStore } from '../../stores/windowManager';
import { api, type Run } from '../../composables/useApi';
import type { WindowSnapshot } from '../../types/windowManager';
import RunStepList from '../cockpit/RunStepList.vue';

/**
 * D4 investigation workspace (P3-equivalent): deep inspection of an
 * anchored run — steps (virtualized), gate decisions — read-only.
 */
const props = defineProps<{
  windowId: string;
  runId: string;
  /** Snapshot recorded at shelve/bay time, handed down by WindowHost on recall (R7 repair, V-F-7-1). */
  restoreSnapshot?: WindowSnapshot | null;
}>();

const store = useWindowManagerStore();
const contentRef = ref<HTMLElement | null>(null);
const loading = ref(true);
const error = ref<string | null>(null);
const run = ref<Run | null>(null);

const gateDecisionsText = computed(() => run.value?.gateDecisionsJson ?? 'none recorded');

/**
 * Snapshot stashed at mount, applied once the content has rendered
 * (R7 repair, V-F-7-1). Consumed exactly once at mount so it can
 * never be applied twice or re-applied stale. This window has no
 * input, so only scroll position and selection are restored. (The
 * step list inside is the virtualized viewer — its own scroll
 * position is the viewer's state, not this window's snapshot.)
 */
const pendingRestore = ref<WindowSnapshot | null>(null);

/** Best-effort selection restore: select the first occurrence of the captured text. Skips silently when the text is no longer present. */
function restoreSelectionIn(el: HTMLElement, text: string): void {
  if (!text) return;
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let node: Text | null = null;
  let start = -1;
  while ((node = walker.nextNode() as Text | null)) {
    const idx = node.data.indexOf(text);
    if (idx >= 0) {
      start = idx;
      break;
    }
  }
  if (!node || start < 0) return;
  const range = document.createRange();
  range.setStart(node, start);
  range.setEnd(node, start + text.length);
  const sel = window.getSelection();
  sel?.removeAllRanges();
  sel?.addRange(range);
}

/** Apply a recorded snapshot to the rendered DOM: scroll position, selection. */
function applySnapshot(snapshot: WindowSnapshot): void {
  const el = contentRef.value;
  if (el) {
    el.scrollTop = snapshot.scrollTop;
    restoreSelectionIn(el, snapshot.selection);
  }
}

async function applyPendingRestore(): Promise<void> {
  const snapshot = pendingRestore.value;
  if (!snapshot) return;
  pendingRestore.value = null;
  await nextTick();
  applySnapshot(snapshot);
}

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

watch(loading, (isLoading) => {
  if (!isLoading) void applyPendingRestore();
});

onMounted(() => {
  if (props.restoreSnapshot) {
    pendingRestore.value = { ...props.restoreSnapshot };
    store.consumeSnapshot(props.windowId);
    if (!loading.value) void applyPendingRestore();
  }
  void load();
});
</script>

<style scoped>
.investigation-workspace {
  border: 1px solid var(--border, #e5e4e7);
  padding: 1rem;
  max-width: 720px;
}

/* R7 repair (V-F-7-2): this content div carries NO max-height and NO
 * overflow — the window sizes to its natural height, so content can
 * neither clip nor spill. No internal scroller may live here: the
 * no-scroll clause permits exactly one scroller inside <main>, the
 * virtualized viewer (VirtualList). */

.state-error,
.window-refusal {
  color: #b91c1c;
}
</style>
