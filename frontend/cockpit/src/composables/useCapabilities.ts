import { ref } from 'vue';
import axios from 'axios';

/**
 * Fetch the CapabilityRegistry and expose it reactively.
 */
export function useCapabilities() {
  const loading = ref(false);
  const error = ref<Error | null>(null);
  const capabilities = ref<any[]>([]);

  async function load() {
    loading.value = true;
    error.value = null;
    try {
      const resp = await axios.get('/api/capabilities');
      capabilities.value = resp.data;
    } catch (e) {
      error.value = e as Error;
    } finally {
      loading.value = false;
    }
  }

  return { loading, error, capabilities, load };
}
