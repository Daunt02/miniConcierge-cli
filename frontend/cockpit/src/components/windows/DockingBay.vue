<template>
  <section class="docking-bay" data-testid="docking-bay" aria-label="Docking bay">
    <h3>Docked windows ({{ store.bayedWindows.length }}/{{ BAY_CAPACITY }})</h3>
    <p v-if="store.bayedWindows.length === 0" class="bay-empty">No windows docked.</p>
    <ul class="bay-cards">
      <li
        v-for="w in store.bayedWindows"
        :key="w.id"
        class="bay-card"
        data-testid="bay-card"
        :data-window-id="w.id"
      >
        <button type="button" @click="recall(w.id)">
          <span class="bay-card-level">D{{ w.level }}</span>
          <span class="bay-card-title">{{ w.title }}</span>
          <span class="bay-card-anchor">{{ w.anchor.kind }}: {{ w.anchor.label }}</span>
        </button>
      </li>
    </ul>
    <p v-if="store.lastRefusal" class="bay-refusal" role="alert">{{ store.lastRefusal }}</p>
  </section>
</template>

<script setup lang="ts">
import { useWindowManagerStore, BAY_CAPACITY } from '../../stores/windowManager';

/**
 * R7 docking bay: BAYED window cards (title + depth + anchor), packed
 * most-recently-bayed-first, fixed card size, no overlap. Click recalls
 * the window to ACTIVE with exact state (R7-AC2). Bay-full shelving is
 * the store's rule (oldest bayed → SHELVED, reason recorded on the
 * window); the bay only renders the store's order.
 */
const store = useWindowManagerStore();

function recall(id: string): void {
  store.recallWindow(id);
}
</script>

<style scoped>
.docking-bay {
  border-top: 1px solid var(--border, #e5e4e7);
  padding: 0.5rem 1rem;
}

.bay-cards {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  gap: 0.5rem;
}

.bay-card {
  flex: 0 0 180px;
  width: 180px;
}

.bay-card button {
  display: flex;
  flex-direction: column;
  width: 100%;
  text-align: left;
  padding: 0.5rem;
  cursor: pointer;
}

.bay-refusal {
  color: #b91c1c;
}
</style>
