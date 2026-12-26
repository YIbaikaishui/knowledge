import { computed, ref } from 'vue'
import * as documentsApi from '@/api/documents'
import * as healthApi from '@/api/health'
import * as librariesApi from '@/api/libraries'
import * as queriesApi from '@/api/queries'
import { apiErrorMessage } from '@/lib/api-error'
import type {
  AskResult,
  ChunkPreview,
  DocumentRead,
  DocumentUpdate,
  HealthRead,
  LibraryRead,
  QueryHit,
  RetrievalMode,
} from '@/types/wiki'

export function useWiki() {
  const libraries = ref<LibraryRead[]>([])
  const documents = ref<DocumentRead[]>([])
  const health = ref<HealthRead | null>(null)
  const selectedLibraryId = ref<number | null>(null)
  const hits = ref<QueryHit[]>([])
  const queryText = ref('')
  /** Retrieval strategy sent with the next search/ask request (persists across dialog opens). */
  const retrievalMode = ref<RetrievalMode>('hybrid')
  /** Trimmed query string that produced ``hits``; drives keyword highlighting. */
  const lastQuery = ref('')
  const askResult = ref<AskResult | null>(null)
  const askError = ref('')
  const asking = ref(false)
  /** Trimmed query string that produced ``askResult``; drives keyword highlighting. */
  const lastAskQuery = ref('')
  const chunks = ref<ChunkPreview[]>([])
  const chunksLoading = ref(false)
  const chunksError = ref('')
  /** Document whose chunks are currently cached in ``chunks``. */
  const chunksDocumentId = ref<number | null>(null)
  const loading = ref(false)
  const searching = ref(false)
  const error = ref('')

  const demoMode = computed(() => health.value?.embedding_provider === 'hash')

  function resetAsk() {
    askResult.value = null
    askError.value = ''
    lastAskQuery.value = ''
  }

  function resetChunks() {
    chunks.value = []
    chunksError.value = ''
    chunksDocumentId.value = null
    chunksLoading.value = false
  }

  async function loadHealth() {
    try {
      const { data } = await healthApi.fetchHealth()
      health.value = data
    } catch {
      health.value = null
    }
  }

  async function loadLibraries() {
    const { data } = await librariesApi.listLibraries()
    libraries.value = data
    if (selectedLibraryId.value === null && data[0]) {
      selectedLibraryId.value = data[0].id
    }
  }

  async function loadDocuments() {
    if (selectedLibraryId.value === null) {
      documents.value = []
      return
    }
    const { data } = await documentsApi.listDocuments(selectedLibraryId.value)
    documents.value = data
  }

  async function load() {
    loading.value = true
    error.value = ''
    try {
      await loadHealth()
      await loadLibraries()
      await loadDocuments()
    } catch (err) {
      error.value = apiErrorMessage(err)
    } finally {
      loading.value = false
    }
  }

  async function selectLibrary(id: number) {
    selectedLibraryId.value = id
    hits.value = []
    lastQuery.value = ''
    resetAsk()
    resetChunks()
    await loadDocuments()
  }

  async function createLibrary(name: string) {
    const { data } = await librariesApi.createLibrary({ name })
    libraries.value.push(data)
    await selectLibrary(data.id)
  }

  async function renameLibrary(id: number, name: string) {
    const { data } = await librariesApi.updateLibrary(id, { name })
    const index = libraries.value.findIndex((item) => item.id === id)
    if (index !== -1) {
      libraries.value[index] = data
    }
    return data
  }

  async function removeLibrary(id: number) {
    await librariesApi.deleteLibrary(id)
    libraries.value = libraries.value.filter((item) => item.id !== id)
    if (selectedLibraryId.value === id) {
      hits.value = []
      lastQuery.value = ''
      resetAsk()
      resetChunks()
      const fallback = libraries.value.find((item) => item.is_default) ?? libraries.value[0]
      selectedLibraryId.value = fallback ? fallback.id : null
    }
    await loadDocuments()
  }

  async function ingest(title: string, content: string) {
    if (selectedLibraryId.value === null) {
      return
    }
    await documentsApi.createDocument({
      title,
      content,
      library_id: selectedLibraryId.value,
    })
    await loadDocuments()
  }

  async function upload(title: string, file: File) {
    if (selectedLibraryId.value === null) {
      return
    }
    await documentsApi.uploadDocument(file, {
      title: title.trim() || undefined,
      libraryId: selectedLibraryId.value,
    })
    await loadDocuments()
  }

  async function fetchDocument(id: number) {
    const { data } = await documentsApi.getDocument(id)
    return data
  }

  async function updateDocument(id: number, payload: DocumentUpdate) {
    const { data } = await documentsApi.updateDocument(id, payload)
    const index = documents.value.findIndex((item) => item.id === id)
    if (index !== -1) {
      documents.value[index] = data
    }
    if (payload.content !== undefined) {
      hits.value = []
      lastQuery.value = ''
      resetAsk()
      // The chunk list of this document changed; drop the cached preview.
      if (chunksDocumentId.value === id) {
        resetChunks()
      }
    }
    return data
  }

  async function reindexDocument(id: number) {
    const { data } = await documentsApi.reindexDocument(id)
    const index = documents.value.findIndex((item) => item.id === id)
    if (index !== -1) {
      documents.value[index] = data
    }
    hits.value = []
    lastQuery.value = ''
    resetAsk()
    return data
  }

  async function reindexAll(libraryId: number) {
    const { data } = await documentsApi.reindexAllDocuments(libraryId)
    hits.value = []
    lastQuery.value = ''
    resetAsk()
    return data
  }

  /** Lazily load (and cache per document) the chunk preview of one document. */
  async function loadChunks(documentId: number) {
    if (chunksDocumentId.value === documentId && !chunksError.value) {
      return
    }
    chunksDocumentId.value = documentId
    chunks.value = []
    chunksError.value = ''
    chunksLoading.value = true
    try {
      const { data } = await documentsApi.listDocumentChunks(documentId)
      if (chunksDocumentId.value === documentId) {
        chunks.value = data
      }
    } catch (err) {
      if (chunksDocumentId.value === documentId) {
        chunksError.value = apiErrorMessage(err)
      }
    } finally {
      if (chunksDocumentId.value === documentId) {
        chunksLoading.value = false
      }
    }
  }

  async function removeDocument(id: number) {
    await documentsApi.deleteDocument(id)
    documents.value = documents.value.filter((item) => item.id !== id)
    hits.value = hits.value.filter((hit) => hit.document_id !== id)
    if (hits.value.length === 0) {
      lastQuery.value = ''
    }
    resetAsk()
    if (chunksDocumentId.value === id) {
      resetChunks()
    }
  }

  async function search() {
    const q = queryText.value.trim()
    if (!q || selectedLibraryId.value === null) {
      return
    }
    searching.value = true
    error.value = ''
    try {
      const { data } = await queriesApi.searchQuery({
        q,
        library_id: selectedLibraryId.value,
        top_k: 8,
        mode: retrievalMode.value,
      })
      hits.value = data.items
      lastQuery.value = q
    } catch (err) {
      error.value = apiErrorMessage(err)
    } finally {
      searching.value = false
    }
  }

  async function ask() {
    const q = queryText.value.trim()
    if (!q || selectedLibraryId.value === null) {
      return
    }
    asking.value = true
    askError.value = ''
    try {
      const { data } = await queriesApi.askQuery({
        q,
        library_id: selectedLibraryId.value,
        top_k: 5,
        mode: retrievalMode.value,
      })
      askResult.value = data
      lastAskQuery.value = q
    } catch (err) {
      askResult.value = null
      lastAskQuery.value = ''
      askError.value = apiErrorMessage(err)
    } finally {
      asking.value = false
    }
  }

  return {
    libraries,
    documents,
    health,
    demoMode,
    selectedLibraryId,
    hits,
    lastQuery,
    askResult,
    askError,
    asking,
    lastAskQuery,
    chunks,
    chunksLoading,
    chunksError,
    queryText,
    retrievalMode,
    loading,
    searching,
    error,
    load,
    selectLibrary,
    createLibrary,
    renameLibrary,
    removeLibrary,
    ingest,
    upload,
    fetchDocument,
    updateDocument,
    reindexDocument,
    reindexAll,
    loadChunks,
    removeDocument,
    search,
    ask,
  }
}
