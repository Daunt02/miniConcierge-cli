import { ref } from 'vue';
import axios from 'axios';

/**
 * Fetch receipt ledger and sealed capsules for verification.
 */
export function useReceipts() {
  const loading = ref(false);
  const error = ref<Error | null>(null);
  const receipts = ref<any[]>([]);
  const sealedCapsules = ref<any[]>([]);

  async function load() {
    loading.value = true;
    error.value = null;
    try {
      const [rResp, sResp] = await Promise.all([
        axios.get('/api/receipts'),
        axios.get('/api/sealed-capsules'),
      ]);
      receipts.value = rResp.data;
      sealedCapsules.value = sResp.data;
    } catch (e) {
      error.value = e as Error;
    } finally {
      loading.value = false;
    }
  }

  return { loading, error, receipts, sealedCapsules, load };
}
