# Knowledge

Personal knowledge app: users ingest documents into their own libraries and retrieve relevant slices. Retrieval is always available; when an LLM is configured, a **Query** can also produce an answer grounded strictly in the retrieved **Chunks**.

## Language

**Library**:
A named collection of **Documents** owned by exactly one **User**. The unit of retrieval and isolation.
_Avoid_: knowledge base (collides with the app name), corpus, collection, namespace

**Document**:
A source text ingested into a **Library**.
_Avoid_: file, article, knowledge item

**Chunk**:
A slice of a **Document** stored with an embedding. Not a user-facing resource; no CRUD API.
_Avoid_: segment, passage, vector (the embedding is a field, not the entity)

**Query**:
A retrieval request against **Chunks** in one **Library**. Returns ranked chunks with source metadata; the optional ask mode (`POST /queries/ask`) also returns a grounded answer with numbered citations when an LLM is configured, and otherwise degrades to retrieval-only.
_Avoid_: chat, RAG (RAG is the capability, not a module), completion

## Relationships

- A **User** owns one or more **Libraries**; every user has a default **Library**
- A **Library** contains zero or more **Documents**
- A **Document** is split into one or more **Chunks**
- A **Query** reads **Chunks** in exactly one **Library** the current **User** owns

## Example dialogue

> **Dev:** "When the user asks a question, does a **Query** call the LLM?"
> **Domain expert:** "Only when an LLM is configured. Retrieval (`POST /queries`) never does; ask mode (`POST /queries/ask`) answers strictly from the retrieved **Chunks** and cites them as `[1]`, `[2]`. Without a key it falls back to retrieval-only."
>
> **Dev:** "Can a **Query** search across all of a user's **Libraries**?"
> **Domain expert:** "No. Isolation is per **Library**. Omit `library_id` and we use their default **Library**."

## Flagged ambiguities

- "RAG" names the product capability (retrieve, then optionally generate). It is not a fastgen module. Ingest lives in **Document**; retrieve and optional grounded answering live in **Query**; tenancy lives in **Library**. "Ask" is a mode of **Query**, not a separate domain.
- "知识库" in product language is **Library**, not the `knowledge` application itself.
