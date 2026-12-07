<template>
  <aside class="inspector-drawer" data-testid="inspector-drawer" :data-window-id="windowId">
    <header>
      <h2>D2 Inspector — {{ anchor.label }}</h2>
      <div class="window-actions">
        <button type="button" @click="shelve">Shelve</button>
        <button type="button" @click="bay">Dock</button>
        <button type="button" @click="close">Close</button>
      </div>
    </header>
    <div ref="contentRef" class="inspector-content">
      <p v-if="loading" class="state-loading">Loading anchored entity…</p>
      <p v-else-if="error" class="state-error" role="alert">Unavailable: {{ error }}</p>
      <template v-else-if="detail">
        <dl>
          <div v-for="(value, key) in detail" :key="key">
            <dt>{{ key }}</dt>
            <dd>{{ value }}</dd>
          </div>
        </dl>
        <button v-if="runIdForInvestigation" type="button" @click="investigate">
          Investigate (open D4)
        </button>
      </template>
      <p v-else class="state-empty">No anchored entity data.</p>
      <label>
        Notes (preserved on recall)
        <input v-model="notes" type="text" data-testid="window-notes" />
      </label>
      <p v-if="store.lastRefusal" class="window-refusal" role="alert">{{ store.lastRefusal }}</p>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue';
import { useWindowManagerStore } from '../../stores/windowManager';
import { api } from '../../composables/useApi';
import type { WindowAnchor, WindowSnapshot } from '../../types/windowManager';

/**
 * D2 contextual inspector (P1-equivalent): anchored entity context,
 * read-only. Non-authoritative by construction — no state-transition
 * calls. Fetches the real `/api/v2/` (or `/missions`) read for the
 * anchor kind; a failed fetch shows the error, never a fake empty list.
 */
const props = defineProps<{
  windowId: string;
  anchor: WindowAnchor;
  /** Snapshot recorded at shelve/bay time, handed down by WindowHost on recall (R7 repair, V-F-7-1). */
  restoreSnapshot?: WindowSnapshot | null;
}>();

const store = useWindowManagerStore();
const contentRef = ref<HTMLElement | null>(null);
const notes = ref('');
const loading = ref(true);
const error = ref<string | null>(null);
const detail = ref<Record<string, string> | null>(null);
const runIdForInvestigation = ref<string | null>(null);

/**
 * Snapshot stashed at mount, applied once the content has rendered
 * (R7 repair, V-F-7-1). Consumed exactly once at mount so it can
 * never be applied twice or re-applied stale.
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

/** Apply a recorded snapshot to the rendered DOM: input text, scroll position, selection. */
function applySnapshot(snapshot: WindowSnapshot): void {
  notes.value = snapshot.inputText;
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
    inputText: notes.value,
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

function investigate(): void {
  if (!runIdForInvestigation.value) return;
  store.openWindow(
    4,
    { kind: 'gate', id: runIdForInvestigation.value, label: `run ${runIdForInvestigation.value}` },
    { title: `Investigation — run ${runIdForInvestigation.value.slice(0, 8)}`, anchorWindowId: props.windowId },
  );
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    if (props.anchor.kind === 'mission') {
      const m = await api.getMission(props.anchor.id);
      detail.value = {
        id: m.id,
        objective: m.objective,
        status: m.status,
        'spec version': m.specVersion,
        'created (UTC)': m.createdAtUtc,
        runs: m.runs.map((r) => `${r.runId.slice(0, 8)} (${r.status})`).join(', ') || 'none',
      };
      const firstRun = m.runs[0];
      runIdForInvestigation.value = firstRun ? firstRun.runId : null;
    } else if (props.anchor.kind === 'gate' || props.anchor.kind === 'node') {
      const run = await api.getRun(props.anchor.id);
      detail.value = {
        id: run.id,
        'mission id': run.missionId,
        status: run.status,
        'execution kind': run.executionKind,
        'step index': String(run.stepIndex),
        'c4 seal pending': String(run.c4SealPending),
      };
      runIdForInvestigation.value = run.id;
    } else if (props.anchor.kind === 'artifact') {
      const c = await api.getCapsule(props.anchor.id);
      detail.value = {
        id: c.capsuleId,
        'mission id': c.missionId,
        'run id': c.runId,
        'merkle root': c.evidenceMerkleRoot.slice(0, 16),
        'verification status': c.verificationStatus,
        'sealed (UTC)': c.sealedAtUtc,
      };
      runIdForInvestigation.value = c.runId;
    } else {
      detail.value = { kind: props.anchor.kind, id: props.anchor.id, label: props.anchor.label };
    }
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
.inspector-drawer {
  border: 1px solid var(--border, #e5e4e7);
  padding: 1rem;
  max-width: 560px;
}

/* R7 repair (V-F-7-2): this content div carries NO max-height and NO
 * overflow — the window sizes to its natural height, so content can
 * neither clip nor spill. No internal scroller may live here: the
 * no-scroll clause permits exactly one scroller inside <main>, the
 * virtualized viewer (VirtualList). */

.state-error {
  color: #b91c1c;
}

.window-refusal {
  color: #b91c1c;
}
</style>
