/** Masked API key as returned by `GET /api-keys` (never includes the plaintext key). */
export type ApiKeyRead = {
  id: number
  name: string
  /** First 8 characters of the plaintext key, e.g. `kb_AbC12`. */
  key_prefix: string
  last_used_at: string | null
  revoked_at: string | null
  created_at: string
}

/** Creation response: `key` is the full plaintext key and is shown only this once. */
export type ApiKeyCreated = ApiKeyRead & {
  key: string
}

export type ApiKeyCreate = {
  name: string
}
