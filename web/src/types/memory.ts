import type { MatchSource, RetrievalMode } from '@/types/wiki'

/** Layer values mirror the backend `layer` enum: L0 raw, L1 fact, L2 preference/decision. */
export type MemoryLayer = 'raw' | 'fact' | 'preference' | 'decision'

/** A memory as returned by `GET /memories` (never includes the embedding vector). */
export type MemoryRead = {
  id: number
  scope: string
  layer: MemoryLayer
  title: string
  content: string
  tags: string[]
  source_ref: string | null
  created_at: string
  updated_at: string
}

export type MemoryCreate = {
  content: string
  scope?: string
  layer?: MemoryLayer
  title?: string
  tags?: string[]
  source_ref?: string | null
}

export type MemoryUpdate = {
  content?: string
  scope?: string
  layer?: MemoryLayer
  title?: string
  tags?: string[]
  source_ref?: string | null
}

/** One memory returned by `POST /memories/search`, with retrieval provenance. */
export type MemoryHit = MemoryRead & {
  /** Final ranking score: cosine (vector), keyword score, or RRF score (hybrid). */
  score: number
  /** RRF score in hybrid mode (equals `score` there); null for single-path modes. */
  rrf_score: number | null
  vector_rank: number | null
  keyword_rank: number | null
  vector_score: number | null
  keyword_score: number | null
  matched_by: MatchSource[]
}

export type MemorySearchRequest = {
  q: string
  scope?: string | null
  layer?: MemoryLayer | null
  mode?: RetrievalMode
  top_k?: number
}

export type MemorySearchResult = {
  mode: RetrievalMode
  items: MemoryHit[]
}

export type MemoryListParams = {
  scope?: string
  layer?: MemoryLayer
  limit?: number
  offset?: number
}
