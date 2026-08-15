import http from '@/lib/http'
import type { DocumentCreate, DocumentRead } from '@/types/wiki'

export function listDocuments(libraryId?: number) {
  return http.get<DocumentRead[]>('/documents', {
    params: libraryId === undefined ? undefined : { library_id: libraryId },
  })
}

export function createDocument(payload: DocumentCreate) {
  return http.post<DocumentRead>('/documents', payload)
}

export function deleteDocument(id: number) {
  return http.delete(`/documents/${id}`)
}
