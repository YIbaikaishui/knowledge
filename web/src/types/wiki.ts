export type LibraryRead = {
  id: number
  name: string
  is_default: boolean
  created_at: string
}

export type LibraryCreate = {
  name: string
}

export type DocumentRead = {
  id: number
  library_id: number
  title: string
  content: string
  status: string
  error: string | null
  /** POSIX relative path for documents synced by the CLI; null for manual ones. */
  source_path: string | null
  /** SHA-256 hex digest of the stripped content; null for legacy manual documents. */
  content_hash: string | null
  created_at: string
}

export type DocumentCreate = {
  title: string
  content: string
  library_id?: number | null
}

export type DocumentUpdate = {
  title?: string
  content?: string
}

/** Payload emitted by the ingest dialog: pasted text or an uploaded text file. */
export type IngestPayload =
  | { kind: 'text'; title: string; content: string }
  | { kind: 'file'; title: string; file: File }

/** Retrieval strategy: hybrid (vector + keyword, RRF fused), vector-only, or keyword-only. */
export type RetrievalMode = 'hybrid' | 'vector' | 'keyword'

/** Which retrieval path(s) recalled a hit. */
export type MatchSource = 'vector' | 'keyword'

export type QueryHit = {
  chunk_id: number
  document_id: number
  document_title: string
  ordinal: number
  content: string
  /** Final ranking score: cosine (vector), keyword score, or RRF score (hybrid). */
  score: number
  /** RRF score in hybrid mode (equals `score` there); null for single-path modes. */
  rrf_score: number | null
  /** 1-based rank in the vector candidate list; null when not recalled by it. */
  vector_rank: number | null
  /** 1-based rank in the keyword candidate list; null when not recalled by it. */
  keyword_rank: number | null
  vector_score: number | null
  keyword_score: number | null
  matched_by: MatchSource[]
}

export type QueryResult = {
  library_id: number
  mode: RetrievalMode
  items: QueryHit[]
}

export type QueryRequest = {
  q: string
  library_id?: number | null
  top_k?: number
  mode?: RetrievalMode
}

/** One chunk of a document without its embedding vector (chunk_index is 0-based). */
export type ChunkPreview = {
  chunk_index: number
  char_count: number
  content: string
}

export type ReindexResult = {
  reindexed_documents: number
  reindexed_chunks: number
}

export type AskCitation = {
  /** 1-based number matching the `[ref]` markers in the answer. */
  ref: number
  document_id: number
  title: string
  chunk_index: number
  score: number
}

export type AskResult = {
  library_id: number
  /** Answer mode: `llm` when an answer was generated, otherwise retrieval-only. */
  mode: 'llm' | 'retrieval_only'
  /** Retrieval strategy that produced `hits` (echoes the request's `mode`). */
  retrieval_mode: RetrievalMode
  answer: string | null
  citations: AskCitation[]
  hits: QueryHit[]
  notice: string | null
}

export type AskRequest = {
  q: string
  library_id?: number | null
  top_k?: number
  mode?: RetrievalMode
}

export type HealthRead = {
  status: string
  embedding_provider: string
  embedding_model: string
  embedding_dimension: number
  llm_configured: boolean
  llm_model: string | null
}
