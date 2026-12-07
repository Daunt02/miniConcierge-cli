<template>
  <section class="temporal-layer" data-testid="temporal-layer" :data-window-id="windowId">
    <header>
      <h2>D5 Temporal layer — run {{ runId.slice(0, 8) }}</h2>
      <div class="window-actions">
        <button type="button" @click="shelve">Shelve</button>
        <button type="button" @click="bay">Dock</button>
        <button type="button" @click="close">Close</button>
      </div>
    </header>
    <div ref="contentRef" class="temporal-content">
      <p v-if="loading" class="state-loading">Loading run history…</p>
      <p v-else-if="error" class="state-error" role="alert">Unavailable: {{ error }}</p>
      <template v-else-if="run">
        <label>
          Scrub position (step {{ scrubIndex + 1 }} of {{ run.steps.length }})
          <input
            v-model.number="scrubIndex"
            type="range"
            min="0"
            :max="Math.max(0, run.steps.length - 1)"
            data-testid="scrub-slider"
          />
        </label>
        <div v-if="currentStep" data-testid="scrub-step">
          <dl>
            <div><dt>step</dt><dd>{{ currentStep.stepIndex }} — {{ currentStep.name }}</dd></div>
            <div><dt>action</dt><dd>{{ currentStep.action }}</dd></div>
            <div><dt>status</dt><dd>{{ currentStep.status }}</dd></div>
            <div><dt>retries</dt><dd>{{ currentStep.retryCount }}</dd></div>
          </dl>
        </div>
        <p v-else class="state-empty">This run has no steps yet.</p>
        <h3>Gate decisions at this point</h3>
        <pre data-testid="gate-decisions">{{ gateDecisionsText }}</pre>
        <p class="scope-note">
          Run-scoped history only. The ledger-backed causality trail is R8
          Replay/Temporal Lab's surface — no ledger data is shown here.
        </p>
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

/**
 * D5 temporal / replay layer: scrub position + run-scoped history
 * (gate decisions, steps) at a point in time. No ledger data, no
 * invented trail (the D5 boundary: the full ledger-backed causality
 * trail is R8's Replay/Temporal Lab).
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
const scrubIndex = ref(0);

const currentStep = computed(() => run.value?.steps[scrubIndex.value] ?? null);
const gateDecisionsText = computed(() => run.value?.gateDecisionsJson ?? 'none recorded');

/**
 * Snapshot stashed at mount, applied once the content has rendered
 * (R7 repair, V-F-7-1). Consumed exactly once at mount so it can
 * never be applied twice or re-applied stale. The input text here is
 * the scrub position (captured as String(scrubIndex)); it is parsed
 * back and clamped to the loaded step range — an unparseable or
 * out-of-range value keeps the load's default (last step).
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

/** Apply a recorded snapshot to the rendered DOM: scrub position, scroll position, selection. */
function applySnapshot(snapshot: WindowSnapshot): void {
  const parsed = Number.parseInt(snapshot.inputText, 10);
  if (!Number.isNaN(parsed) && run.value) {
    scrubIndex.value = Math.min(Math.max(0, parsed), Math.max(0, run.value.steps.length - 1));
  }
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
    inputText: String(scrubIndex.value),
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

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    run.value = await api.getRun(props.runId);
    scrubIndex.value = Math.max(0, (run.value?.steps.length ?? 1) - 1);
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
.temporal-layer {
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
