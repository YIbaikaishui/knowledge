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

export type QueryHit = {
  chunk_id: number
  document_id: number
  document_title: string
  ordinal: number
  content: string
  score: number
}

export type QueryResult = {
  library_id: number
  items: QueryHit[]
}

export type QueryRequest = {
  q: string
  library_id?: number | null
  top_k?: number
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
  mode: 'llm' | 'retrieval_only'
  answer: string | null
  citations: AskCitation[]
  hits: QueryHit[]
  notice: string | null
}

export type AskRequest = {
  q: string
  library_id?: number | null
  top_k?: number
}

export type HealthRead = {
  status: string
  embedding_provider: string
  embedding_model: string
  embedding_dimension: number
  llm_configured: boolean
  llm_model: string | null
}
