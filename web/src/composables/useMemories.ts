import { computed, reactive, ref } from 'vue'
import * as healthApi from '@/api/health'
import * as memoriesApi from '@/api/memories'
import { apiErrorMessage } from '@/lib/api-error'
import { isMemoryLayer } from '@/lib/memory'
import type {
  MemoryCreate,
  MemoryHit,
  MemoryLayer,
  MemoryListParams,
  MemoryRead,
  MemoryUpdate,
} from '@/types/memory'
import type { HealthRead, RetrievalMode } from '@/types/wiki'

/** The page loads the newest memories in one go; the API caps a page at 500. */
const LIST_LIMIT = 500
const SEARCH_TOP_K = 10

/** State and actions for the Chat_Memory page (list, filters, CRUD, search). */
export function useMemories() {
  const memories = ref<MemoryRead[]>([])
  const knownScopes = ref<string[]>(['global'])
  const health = ref<HealthRead | null>(null)
  const loading = ref(false)
  const error = ref('')
  /** Filter values are strings from the selects; applied server-side via query params. */
  const filters = reactive({ scope: '', layer: '' })

  const searchOpen = ref(false)
  const searchQuery = ref('')
  const searchMode = ref<RetrievalMode>('hybrid')
  const searchScope = ref('')
  const searchLayer = ref('')
  const searchResults = ref<MemoryHit[]>([])
  /** Trimmed query that produced ``searchResults``; drives the empty state. */
  const searchedQuery = ref('')
  const searching = ref(false)
  const searchError = ref('')

  const demoMode = computed(() => health.value?.embedding_provider === 'hash')

  function toLayer(value: string): MemoryLayer | undefined {
    return isMemoryLayer(value) ? value : undefined
  }

  async function loadHealth() {
    try {
      const { data } = await healthApi.fetchHealth()
      health.value = data
    } catch {
      health.value = null
    }
  }

  async function load() {
    loading.value = true
    error.value = ''
    try {
      const params: MemoryListParams = { limit: LIST_LIMIT }
      if (filters.scope) {
        params.scope = filters.scope
      }
      const layer = toLayer(filters.layer)
      if (layer) {
        params.layer = layer
      }
      // The filtered list drives the cards; the unfiltered list keeps the scope options complete.
      const [filtered, all] = await Promise.all([
        memoriesApi.listMemories(params),
        memoriesApi.listMemories({ limit: LIST_LIMIT }),
      ])
      memories.value = filtered.data
      const scopes = new Set<string>(['global'])
      for (const memory of all.data) {
        scopes.add(memory.scope)
      }
      if (filters.scope) {
        scopes.add(filters.scope)
      }
      knownScopes.value = [...scopes].sort((left, right) => left.localeCompare(right))
    } catch (err) {
      error.value = apiErrorMessage(err)
    } finally {
      loading.value = false
    }
  }

  async function create(payload: MemoryCreate): Promise<MemoryRead> {
    const { data } = await memoriesApi.createMemory(payload)
    await load()
    return data
  }

  async function update(id: number, payload: MemoryUpdate): Promise<MemoryRead> {
    const { data } = await memoriesApi.updateMemory(id, payload)
    await load()
    return data
  }

  async function remove(id: number): Promise<void> {
    await memoriesApi.deleteMemory(id)
    await load()
  }

  async function runSearch() {
    const q = searchQuery.value.trim()
    if (!q || searching.value) {
      return
    }
    searching.value = true
    searchError.value = ''
    try {
      const layer = toLayer(searchLayer.value)
      const { data } = await memoriesApi.searchMemories({
        q,
        mode: searchMode.value,
        top_k: SEARCH_TOP_K,
        scope: searchScope.value || undefined,
        layer: layer ?? undefined,
      })
      searchResults.value = data.items
      searchedQuery.value = q
    } catch (err) {
      searchResults.value = []
      searchedQuery.value = ''
      searchError.value = apiErrorMessage(err)
    } finally {
      searching.value = false
    }
  }

  return {
    memories,
    knownScopes,
    health,
    demoMode,
    loading,
    error,
    filters,
    load,
    loadHealth,
    create,
    update,
    remove,
    searchOpen,
    searchQuery,
    searchMode,
    searchScope,
    searchLayer,
    searchResults,
    searchedQuery,
    searching,
    searchError,
    runSearch,
  }
}
