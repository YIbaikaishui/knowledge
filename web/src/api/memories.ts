import http from '@/lib/http'
import type {
  MemoryCreate,
  MemoryListParams,
  MemoryRead,
  MemorySearchRequest,
  MemorySearchResult,
  MemoryUpdate,
} from '@/types/memory'

export function listMemories(params: MemoryListParams = {}) {
  return http.get<MemoryRead[]>('/memories', { params })
}

export function createMemory(payload: MemoryCreate) {
  return http.post<MemoryRead>('/memories', payload)
}

export function updateMemory(id: number, payload: MemoryUpdate) {
  return http.patch<MemoryRead>(`/memories/${id}`, payload)
}

export function deleteMemory(id: number) {
  return http.delete(`/memories/${id}`)
}

export function searchMemories(payload: MemorySearchRequest) {
  return http.post<MemorySearchResult>('/memories/search', payload)
}
