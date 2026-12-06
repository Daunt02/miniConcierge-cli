<template>
  <div class="cockpit-shell" data-testid="cockpit-shell">
    <header class="shell-header" data-testid="shell-header">
      <span class="shell-title">miniConcierge cockpit</span>
      <span class="shell-environment">environment: local</span>
      <span v-if="policy" class="shell-authority" data-testid="authority-state">
        policy {{ policy.policyId }} v{{ policy.version }} · transact
        {{ policy.transactEnabled ? 'enabled' : 'disabled' }}
      </span>
      <span v-else-if="policyError" class="shell-authority-error" role="alert">
        authority state unavailable: {{ policyError }}
      </span>
      <span v-else class="shell-authority">authority state: loading…</span>
      <label class="mode-selector">
        mode
        <span role="group" aria-label="Cockpit mode">
          <button
            v-for="m in modes"
            :key="m"
            type="button"
            :data-testid="`mode-${m}`"
            :aria-pressed="store.mode === m"
            @click="setMode(m)"
          >
            {{ m }}
          </button>
        </span>
      </label>
      <DepthReadout />
    </header>

    <nav class="shell-nav" data-testid="shell-nav" aria-label="Cockpit sections">
      <button
        v-for="panel in panels"
        :key="panel"
        type="button"
        :data-testid="`nav-${panel}`"
        :aria-pressed="d1Panel === panel"
        @click="d1Panel = panel"
      >
        {{ panel }}
      </button>
    </nav>

    <main class="shell-main" data-testid="shell-main">
      <section v-if="d1Panel === 'missions'" class="d1-missions">
        <MissionList />
        <div v-if="selectedMission" class="d1-mission-detail" data-testid="mission-detail">
          <h2>{{ selectedMission.objective }}</h2>
          <dl>
            <div><dt>status</dt><dd>{{ selectedMission.status }}</dd></div>
            <div><dt>spec version</dt><dd>{{ selectedMission.specVersion }}</dd></div>
            <div><dt>runs</dt><dd>{{ selectedMission.runs.length }}</dd></div>
          </dl>
          <ul>
            <li v-for="run in selectedMission.runs" :key="run.runId">
              <span>run {{ run.runId.slice(0, 8) }} ({{ run.status }})</span>
              <button type="button" @click="inspectRun(run.runId)">Inspect (D2)</button>
            </li>
          </ul>
        </div>
        <p v-else-if="store.selectedMissionId" class="state-error" role="alert">
          Previously selected mission not found.
        </p>
      </section>

      <section v-else-if="d1Panel === 'queue'" class="d1-queue">
        <QueueList />
      </section>

      <section v-else-if="d1Panel === 'evidence'" class="d1-evidence">
        <CapsuleList :mission-id="store.selectedMissionId" />
      </section>

      <section v-else-if="d1Panel === 'governance'" class="d1-governance">
        <h2>Pending decisions</h2>
        <p v-if="decisionsLoading" class="state-loading">Loading decisions…</p>
        <p v-else-if="decisionsError" class="state-error" role="alert">
          Unavailable: {{ decisionsError }}
        </p>
        <p v-else-if="pendingDecisions.length === 0" class="state-empty">
          No pending decisions.
        </p>
        <ul v-else>
          <li v-for="d in pendingDecisions" :key="d.id">
            <span>{{ d.id.slice(0, 8) }} — {{ d.capabilities.join(', ') }} ({{ d.riskLevel }})</span>
            <button type="button" @click="openDecision(d.id)">Open decision (D3)</button>
          </li>
        </ul>
      </section>

      <section v-else-if="d1Panel === 'runs'" class="d1-runs">
        <RunStepList :run-id="selectedRunId" />
      </section>

      <WindowHost />
    </main>

    <DockingBay />

    <footer class="shell-telemetry" data-testid="telemetry-strip">
      <span>missions: {{ counts.missions }}</span>
      <span>queue: {{ counts.queue }}</span>
      <span>pending decisions: {{ counts.decisions }}</span>
      <span>capsules: {{ counts.capsules }}</span>
      <span>last updated: {{ lastUpdated ?? 'never' }}</span>
      <span v-if="telemetryError" class="state-error" role="alert">
        telemetry unavailable: {{ telemetryError }}
      </span>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue';
import { useWindowManagerStore } from '../../stores/windowManager';
import { COCKPIT_MODES, type CockpitMode } from '../../types/windowManager';
import { api, type AuthRequest, type Mission, type Policy } from '../../composables/useApi';
import DepthReadout from '../windows/DepthReadout.vue';
import DockingBay from '../windows/DockingBay.vue';
import WindowHost from '../windows/WindowHost.vue';
import MissionList from '../cockpit/MissionList.vue';
import QueueList from '../cockpit/QueueList.vue';
import CapsuleList from '../cockpit/CapsuleList.vue';
import RunStepList from '../cockpit/RunStepList.vue';

/**
 * R7 shell: the single persistent application shell (five regions).
 * The shell never unmounts on selection or mode switch (single-cockpit
 * spec §5 test 1). Navigation (left nav) switches the D1 panel only;
 * destinations render inside the central cockpit or as windows — the
 * URL is never the navigation authority (the router mounts this shell
 * at `/` and nothing else; see router/index.ts).
 *
 * Telemetry strip counts come from the existing `/api/v2/` reads
 * (missions, queue, auth requests, capsules); no new data pipeline,
 * no fake events. A failed read shows the error, never invented data.
 */
const store = useWindowManagerStore();
const modes = COCKPIT_MODES;
const panels = ['missions', 'queue', 'evidence', 'governance', 'runs'] as const;
type Panel = (typeof panels)[number];
const d1Panel = ref<Panel>('missions');

const policy = ref<Policy | null>(null);
const policyError = ref<string | null>(null);
const selectedMission = ref<Mission | null>(null);
const selectedRunId = ref<string | null>(null);
const pendingDecisions = ref<AuthRequest[]>([]);
const decisionsLoading = ref(false);
const decisionsError = ref<string | null>(null);
const counts = ref({ missions: 0, queue: 0, decisions: 0, capsules: 0 });
const lastUpdated = ref<string | null>(null);
const telemetryError = ref<string | null>(null);

function setMode(mode: CockpitMode): void {
  store.setMode(mode);
}

function inspectRun(runId: string): void {
  store.openWindow(
    2,
    { kind: 'gate', id: runId, label: `run ${runId.slice(0, 8)}` },
    { title: `Run ${runId.slice(0, 8)}` },
  );
}

function openDecision(decisionId: string): void {
  store.openWindow(
    3,
    { kind: 'approval', id: decisionId, label: `decision ${decisionId.slice(0, 8)}` },
    { title: `Decision ${decisionId.slice(0, 8)}`, heldByDecisionId: decisionId },
  );
}

async function loadSelectedMission(): Promise<void> {
  const id = store.selectedMissionId;
  if (!id) {
    selectedMission.value = null;
    selectedRunId.value = null;
    return;
  }
  try {
    selectedMission.value = await api.getMission(id);
    selectedRunId.value = selectedMission.value.runs[0]?.runId ?? null;
  } catch {
    // Reload rule: a mission that no longer exists shows the explicit
    // "not found" state in the template (selectedMission stays null
    // while selectedMissionId is set) — never a stale mission.
    selectedMission.value = null;
    selectedRunId.value = null;
  }
}

async function loadTelemetry(): Promise<void> {
  try {
    const [missions, queue, decisions] = await Promise.all([
      api.listMissions(),
      api.listQueueItems(),
      api.listAuthRequests('PENDING'),
    ]);
    const capsules = store.selectedMissionId
      ? await api.listCapsules(store.selectedMissionId)
      : [];
    counts.value = {
      missions: missions.length,
      queue: queue.length,
      decisions: decisions.length,
      capsules: capsules.length,
    };
    pendingDecisions.value = decisions;
    lastUpdated.value = new Date().toISOString();
    telemetryError.value = null;
  } catch (e) {
    telemetryError.value = e instanceof Error ? e.message : 'unknown error';
  }
}

async function loadPolicy(): Promise<void> {
  try {
    policy.value = await api.getActivePolicy();
  } catch (e) {
    policyError.value = e instanceof Error ? e.message : 'unknown error';
  }
}

async function loadDecisions(): Promise<void> {
  decisionsLoading.value = true;
  decisionsError.value = null;
  try {
    pendingDecisions.value = await api.listAuthRequests('PENDING');
  } catch (e) {
    decisionsError.value = e instanceof Error ? e.message : 'unknown error';
  } finally {
    decisionsLoading.value = false;
  }
}

watch(
  () => store.selectedMissionId,
  () => {
    void loadSelectedMission();
    void loadTelemetry();
  },
);

watch(d1Panel, (panel) => {
  if (panel === 'governance') void loadDecisions();
});

onMounted(() => {
  void loadPolicy();
  void loadSelectedMission();
  void loadTelemetry();
});
</script>

<style scoped>
.cockpit-shell {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  overflow: hidden;
}

.shell-header {
  flex: 0 0 auto;
  display: flex;
  gap: 1rem;
  align-items: center;
  padding: 0.5rem 1rem;
  border-bottom: 1px solid var(--border, #e5e4e7);
}

.shell-nav {
  flex: 0 0 auto;
  display: flex;
  gap: 0.5rem;
  padding: 0.5rem 1rem;
  border-bottom: 1px solid var(--border, #e5e4e7);
}

.shell-main {
  flex: 1 1 auto;
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  padding: 0 1rem;
}

.shell-telemetry {
  flex: 0 0 auto;
  display: flex;
  gap: 1rem;
  padding: 0.5rem 1rem;
  border-top: 1px solid var(--border, #e5e4e7);
}

.state-error {
  color: #b91c1c;
}
</style>
