import { ref } from 'vue';
import axios from 'axios';

/**
 * Composable to submit an intent and obtain a correlation/execution id.
 * Supports dry‑run, simulate, supervised and autonomous modes via flags.
 */
export function useIntake() {
  const loading = ref(false);
  const error = ref<Error | null>(null);
  const executionId = ref<string | null>(null);

  /**
   * Submit an intent string.
   * @param intent natural‑language or structured intent payload
   * @param mode one of 'dry', 'simulate', 'supervised', 'autonomous'
   */
  async function submitIntent(intent: string, mode: 'dry' | 'simulate' | 'supervised' | 'autonomous' = 'autonomous') {
    loading.value = true;
    error.value = null;
    try {
      const response = await axios.post('/api/intake', { intent, mode });
      executionId.value = response.data.executionId;
      return response.data;
    } catch (e) {
      error.value = e as Error;
      throw e;
    } finally {
      loading.value = false;
    }
  }

  return { loading, error, executionId, submitIntent };
}
