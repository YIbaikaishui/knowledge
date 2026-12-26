import { ref } from 'vue'
import * as apiKeysApi from '@/api/api-keys'
import { apiErrorMessage } from '@/lib/api-error'
import type { ApiKeyCreated, ApiKeyRead } from '@/types/api-key'

/** State and actions for the API Key page. */
export function useApiKeys() {
  const keys = ref<ApiKeyRead[]>([])
  const loading = ref(false)
  const error = ref('')

  async function load() {
    loading.value = true
    error.value = ''
    try {
      const { data } = await apiKeysApi.listApiKeys()
      keys.value = data
    } catch (err) {
      error.value = apiErrorMessage(err)
    } finally {
      loading.value = false
    }
  }

  /** Create a key; returns the response that carries the one-time plaintext key. */
  async function create(name: string): Promise<ApiKeyCreated> {
    const { data } = await apiKeysApi.createApiKey({ name })
    keys.value = [data, ...keys.value]
    return data
  }

  async function revoke(id: number) {
    await apiKeysApi.revokeApiKey(id)
    keys.value = keys.value.filter((key) => key.id !== id)
  }

  return { keys, loading, error, load, create, revoke }
}
