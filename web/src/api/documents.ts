import http from '@/lib/http'
import type {
  ChunkPreview,
  DocumentCreate,
  DocumentRead,
  DocumentUpdate,
  ReindexResult,
} from '@/types/wiki'

/** Large uploads and re-embeds can take longer than the default request timeout. */
const SLOW_REQUEST = { timeout: 60_000 }
/** A batch reindex may re-embed many documents in one request. */
const BATCH_REINDEX_REQUEST = { timeout: 300_000 }

export function listDocuments(
  libraryId?: number,
  pagination: { limit?: number; offset?: number } = {},
) {
  const params: Record<string, number> = {}
  if (libraryId !== undefined) {
    params.library_id = libraryId
  }
  if (pagination.limit !== undefined) {
    params.limit = pagination.limit
  }
  if (pagination.offset !== undefined) {
    params.offset = pagination.offset
  }
  return http.get<DocumentRead[]>('/documents', {
    params: Object.keys(params).length > 0 ? params : undefined,
  })
}

export function getDocument(id: number) {
  return http.get<DocumentRead>(`/documents/${id}`)
}

export function listDocumentChunks(id: number) {
  return http.get<ChunkPreview[]>(`/documents/${id}/chunks`)
}

export function createDocument(payload: DocumentCreate) {
  return http.post<DocumentRead>('/documents', payload)
}

export function uploadDocument(
  file: File,
  options: { title?: string; libraryId?: number } = {},
) {
  const form = new FormData()
  form.append('file', file)
  if (options.title) {
    form.append('title', options.title)
  }
  if (options.libraryId !== undefined) {
    form.append('library_id', String(options.libraryId))
  }
  return http.post<DocumentRead>('/documents/upload', form, SLOW_REQUEST)
}

export function updateDocument(id: number, payload: DocumentUpdate) {
  return http.patch<DocumentRead>(`/documents/${id}`, payload, SLOW_REQUEST)
}

export function reindexDocument(id: number) {
  return http.post<DocumentRead>(`/documents/${id}/reindex`, undefined, SLOW_REQUEST)
}

export function reindexAllDocuments(libraryId?: number) {
  return http.post<ReindexResult>(
    '/documents/reindex',
    undefined,
    {
      ...BATCH_REINDEX_REQUEST,
      params: libraryId === undefined ? undefined : { library_id: libraryId },
    },
  )
}

export function deleteDocument(id: number) {
  return http.delete(`/documents/${id}`)
}
