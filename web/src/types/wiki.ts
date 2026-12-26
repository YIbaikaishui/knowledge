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

export type HealthRead = {
  status: string
  embedding_provider: string
  embedding_model: string
  embedding_dimension: number
}
