import { ref } from 'vue';
import axios from 'axios';

/**
 * Load PolicySnapshot and expose SENTINEL gate status.
 */
export function useSentinel() {
  const loading = ref(false);
  const error = ref<Error | null>(null);
  const policy = ref<any>(null);

  async function load() {
    loading.value = true;
    error.value = null;
    try {
      const resp = await axios.get('/api/policy');
      policy.value = resp.data;
    } catch (e) {
      error.value = e as Error;
    } finally {
      loading.value = false;
    }
  }

  return { loading, error, policy, load };
}
