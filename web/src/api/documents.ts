import http from '@/lib/http'
import type { DocumentCreate, DocumentRead, DocumentUpdate } from '@/types/wiki'

/** Large uploads and re-embeds can take longer than the default request timeout. */
const SLOW_REQUEST = { timeout: 60_000 }

export function listDocuments(libraryId?: number) {
  return http.get<DocumentRead[]>('/documents', {
    params: libraryId === undefined ? undefined : { library_id: libraryId },
  })
}

export function getDocument(id: number) {
  return http.get<DocumentRead>(`/documents/${id}`)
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

export function deleteDocument(id: number) {
  return http.delete(`/documents/${id}`)
}
