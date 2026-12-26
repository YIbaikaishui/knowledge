import http from '@/lib/http'
import type { AskRequest, AskResult, QueryRequest, QueryResult } from '@/types/wiki'

/** LLM generation can take longer than the default request timeout. */
const ASK_REQUEST = { timeout: 60_000 }

export function searchQuery(payload: QueryRequest) {
  return http.post<QueryResult>('/queries', payload)
}

export function askQuery(payload: AskRequest) {
  return http.post<AskResult>('/queries/ask', payload, ASK_REQUEST)
}
