import { computed, ref } from 'vue'
import * as documentsApi from '@/api/documents'
import * as healthApi from '@/api/health'
import * as librariesApi from '@/api/libraries'
import * as queriesApi from '@/api/queries'
import { apiErrorMessage } from '@/lib/api-error'
import type { DocumentRead, DocumentUpdate, HealthRead, LibraryRead, QueryHit } from '@/types/wiki'

export function useWiki() {
  const libraries = ref<LibraryRead[]>([])
  const documents = ref<DocumentRead[]>([])
  const health = ref<HealthRead | null>(null)
  const selectedLibraryId = ref<number | null>(null)
  const hits = ref<QueryHit[]>([])
  const queryText = ref('')
  /** Trimmed query string that produced ``hits``; drives keyword highlighting. */
  const lastQuery = ref('')
  const loading = ref(false)
  const searching = ref(false)
  const error = ref('')

  const demoMode = computed(() => health.value?.embedding_provider === 'hash')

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
    return data
  }

  async function removeDocument(id: number) {
    await documentsApi.deleteDocument(id)
    documents.value = documents.value.filter((item) => item.id !== id)
    hits.value = hits.value.filter((hit) => hit.document_id !== id)
    if (hits.value.length === 0) {
      lastQuery.value = ''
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
      })
      hits.value = data.items
      lastQuery.value = q
    } catch (err) {
      error.value = apiErrorMessage(err)
    } finally {
      searching.value = false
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
    queryText,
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
    removeDocument,
    search,
  }
}
