import http from '@/lib/http'
import type { ApiKeyCreate, ApiKeyCreated, ApiKeyRead } from '@/types/api-key'

export function listApiKeys() {
  return http.get<ApiKeyRead[]>('/api-keys')
}

export function createApiKey(payload: ApiKeyCreate) {
  return http.post<ApiKeyCreated>('/api-keys', payload)
}

export function revokeApiKey(id: number) {
  return http.delete(`/api-keys/${id}`)
}
