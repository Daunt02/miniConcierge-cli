<template>
  <section class="decision-overlay" data-testid="decision-overlay" :data-window-id="windowId">
    <header>
      <h2>D3 Decision — {{ decisionId.slice(0, 8) }}</h2>
      <p class="held-note">HELD: this window cannot be shelved, docked, or closed while the decision is pending.</p>
      <div class="window-actions">
        <button type="button" @click="refresh">Refresh status</button>
        <button type="button" @click="shelve">Shelve</button>
        <button type="button" @click="bay">Dock</button>
        <button type="button" @click="close">Close</button>
      </div>
    </header>
    <div ref="contentRef" class="decision-content">
      <p v-if="loading" class="state-loading">Loading pending decision…</p>
      <p v-else-if="error" class="state-error" role="alert">Unavailable: {{ error }}</p>
      <template v-else-if="request">
        <dl>
          <div><dt>status</dt><dd>{{ request.status }}</dd></div>
          <div><dt>mission id</dt><dd>{{ request.missionId }}</dd></div>
          <div><dt>capabilities</dt><dd>{{ request.capabilities.join(', ') }}</dd></div>
          <div><dt>side-effect class</dt><dd>{{ request.sideEffectClass }}</dd></div>
          <div><dt>risk level</dt><dd>{{ request.riskLevel }}</dd></div>
          <div><dt>target resources</dt><dd>{{ request.targetResources.join(', ') }}</dd></div>
          <div><dt>valid until (UTC)</dt><dd>{{ request.validUntilUtc }}</dd></div>
          <div><dt>dual approval required</dt><dd>{{ String(request.dualApprovalRequired) }}</dd></div>
          <div><dt>approvals</dt><dd>{{ request.approvals.length }}</dd></div>
        </dl>
        <p class="read-only-note">
          Read-only display. Approve/deny actions are R8 Governance Chamber's surface, not R7's.
        </p>
      </template>
      <p v-else class="state-empty">No pending decision with this id.</p>
      <p v-if="store.lastRefusal" class="window-refusal" role="alert">{{ store.lastRefusal }}</p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue';
import { useWindowManagerStore } from '../../stores/windowManager';
import { api, type AuthRequest } from '../../composables/useApi';
import type { WindowSnapshot } from '../../types/windowManager';

/**
 * D3 decision overlay (P2-equivalent): pending decision display,
 * read-only. HELD semantics live here: while the decision is pending
 * the window cannot be shelved, bayed, or closed (the store refuses
 * with the reason naming the decision id). "Refresh status" re-reads
 * the request; a decided request releases the hold.
 */
const props = defineProps<{
  windowId: string;
  decisionId: string;
  /** Snapshot recorded at shelve/bay time, handed down by WindowHost on recall (R7 repair, V-F-7-1). */
  restoreSnapshot?: WindowSnapshot | null;
}>();

const store = useWindowManagerStore();
const contentRef = ref<HTMLElement | null>(null);
const loading = ref(true);
const error = ref<string | null>(null);
const request = ref<AuthRequest | null>(null);

/**
 * Snapshot stashed at mount, applied once the content has rendered
 * (R7 repair, V-F-7-1). Consumed exactly once at mount so it can
 * never be applied twice or re-applied stale. This window has no
 * input, so only scroll position and selection are restored.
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

async function refresh(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    const pending = await api.listAuthRequests('PENDING');
    request.value = pending.find((r) => r.id === props.decisionId) ?? null;
    if (!request.value) {
      // No longer pending: re-read without the filter to confirm decided.
      const all = await api.listAuthRequests();
      request.value = all.find((r) => r.id === props.decisionId) ?? null;
    }
    if (request.value && request.value.status !== 'PENDING') {
      store.releaseHold(props.windowId);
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
  void refresh();
});
</script>

<style scoped>
.decision-overlay {
  border: 1px solid var(--border, #e5e4e7);
  padding: 1rem;
  max-width: 560px;
}

/* R7 repair (V-F-7-2): this content div carries NO max-height and NO
 * overflow — the window sizes to its natural height, so content can
 * neither clip nor spill. No internal scroller may live here: the
 * no-scroll clause permits exactly one scroller inside <main>, the
 * virtualized viewer (VirtualList). */

.held-note {
  font-weight: 600;
}

.state-error,
.window-refusal {
  color: #b91c1c;
}
</style>
