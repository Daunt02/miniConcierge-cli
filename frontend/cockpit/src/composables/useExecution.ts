import { ref } from 'vue';
import axios from 'axios';

/**
 * Stream ExecutionState, TelemetryEvents, and Adapter activity.
 * Uses Server‑Sent Events (EventSource) for live updates.
 */
export function useExecution() {
  const loading = ref(false);
  const error = ref<Error | null>(null);
  const state = ref<any>(null);
  const telemetry = ref<any[]>([]);
  const adapterActivity = ref<any[]>([]);

  let eventSource: EventSource | null = null;

  function start(executionId: string) {
    loading.value = true;
    error.value = null;
    try {
      eventSource = new EventSource(`/api/execution/${executionId}/stream`);
      eventSource.onmessage = (e) => {
        const data = JSON.parse(e.data);
        if (data.type === 'state') state.value = data.payload;
        else if (data.type === 'telemetry') telemetry.value.push(data.payload);
        else if (data.type === 'adapter') adapterActivity.value.push(data.payload);
      };
      eventSource.onerror = (e) => {
        error.value = new Error('Stream error');
        stop();
      };
    } catch (e) {
      error.value = e as Error;
    } finally {
      loading.value = false;
    }
  }

  function stop() {
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
  }

  return { loading, error, state, telemetry, adapterActivity, start, stop };
}
