# Knowledge

Personal knowledge app: users ingest documents into their own libraries and retrieve relevant slices. v1 is ingest + vector retrieval only — no LLM generation.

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
A retrieval request against **Chunks** in one **Library**. v1 returns ranked chunks with source metadata, not a generated answer.
_Avoid_: chat, ask, RAG (RAG is the capability, not a module), completion

## Relationships

- A **User** owns one or more **Libraries**; every user has a default **Library**
- A **Library** contains zero or more **Documents**
- A **Document** is split into one or more **Chunks**
- A **Query** reads **Chunks** in exactly one **Library** the current **User** owns

## Example dialogue

> **Dev:** "When the user asks a question, does a **Query** call the LLM?"
> **Domain expert:** "Not in v1. A **Query** only returns matching **Chunks** from one of their **Libraries**."
>
> **Dev:** "Can a **Query** search across all of a user's **Libraries**?"
> **Domain expert:** "No. Isolation is per **Library**. Omit `library_id` and we use their default **Library**."

## Flagged ambiguities

- "RAG" names the product capability (retrieve, later generate). It is not a fastgen module. Ingest lives in **Document**; retrieve lives in **Query**; tenancy lives in **Library**.
- "知识库" in product language is **Library**, not the `knowledge` application itself.
