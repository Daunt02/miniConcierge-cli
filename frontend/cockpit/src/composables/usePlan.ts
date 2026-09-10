import { ref } from 'vue';
import axios from 'axios';

/**
 * Retrieve the PlanGraph (DAG) for a given execution.
 */
export function usePlan() {
  const loading = ref(false);
  const error = ref<Error | null>(null);
  const plan = ref<any>(null);

  async function load(executionId: string) {
    loading.value = true;
    error.value = null;
    try {
      const resp = await axios.get(`/api/plan/${executionId}`);
      plan.value = resp.data;
    } catch (e) {
      error.value = e as Error;
    } finally {
      loading.value = false;
    }
  }

  return { loading, error, plan, load };
}
