import http from '@/lib/http'
import type { LibraryCreate, LibraryRead } from '@/types/wiki'

export function listLibraries() {
  return http.get<LibraryRead[]>('/libraries')
}

export function createLibrary(payload: LibraryCreate) {
  return http.post<LibraryRead>('/libraries', payload)
}

export function updateLibrary(id: number, payload: { name: string }) {
  return http.patch<LibraryRead>(`/libraries/${id}`, payload)
}

export function deleteLibrary(id: number) {
  return http.delete(`/libraries/${id}`)
}
