import http from '@/lib/http'
import type { QueryRequest, QueryResult } from '@/types/wiki'

export function searchQuery(payload: QueryRequest) {
  return http.post<QueryResult>('/queries', payload)
}
