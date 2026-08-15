"""Plain-text splitter used at ingest time."""


def split_text(text: str, size: int, overlap: int) -> list[str]:
    """Split ``text`` into overlapping windows. Empty/whitespace input yields []."""
    body = text.strip()
    if not body:
        return []
    if overlap < 0 or overlap >= size:
        raise ValueError("chunk overlap must be >= 0 and < chunk size")
    if len(body) <= size:
        return [body]
    chunks: list[str] = []
    start = 0
    while start < len(body):
        end = min(start + size, len(body))
        chunks.append(body[start:end])
        if end >= len(body):
            break
        start = end - overlap
    return chunks
