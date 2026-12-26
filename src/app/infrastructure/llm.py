"""Optional OpenAI-compatible chat completions client for grounded answers."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

import httpx

from app.core.config import settings

logger = logging.getLogger("app.llm")

SYSTEM_PROMPT = (
    "You are a retrieval-augmented question answering assistant for a personal knowledge base. "
    "Answer the user's question using ONLY the retrieved snippets provided below. "
    "Do not use outside knowledge. "
    "Cite every claim with the snippet number in square brackets, for example [1] or [2]. "
    "If the snippets do not contain enough information to answer, say so explicitly instead of "
    "guessing. Answer in the same language as the user's question."
)


class LLMError(Exception):
    """Raised when an answer cannot be produced."""


@dataclass(frozen=True)
class AnswerSource:
    """One retrieved snippet offered to the model under a 1-based reference number."""

    ref: int
    title: str
    content: str
    chunk_index: int = 0


def build_messages(question: str, sources: Sequence[AnswerSource]) -> list[dict[str, str]]:
    """Build the chat messages: a strict grounding system prompt plus numbered snippets."""
    snippets = "\n\n".join(
        f"[{source.ref}] {source.title} (chunk #{source.chunk_index + 1})\n{source.content}"
        for source in sources
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"Retrieved snippets:\n\n{snippets}\n\nQuestion: {question}",
        },
    ]


async def generate_answer(
    question: str,
    sources: Sequence[AnswerSource],
    *,
    client: httpx.AsyncClient | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Ask the configured chat model to answer ``question`` from ``sources`` only.

    ``client`` / ``transport`` are optional injection points so tests can run
    without touching the network.
    """
    if not settings.llm_configured:
        raise LLMError("LLM is not configured; set LLM_API_KEY and LLM_MODEL to enable answers")
    if not sources:
        raise LLMError("no retrieved snippets to answer from")
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.llm_api_key.strip()}"}
    payload = {
        "model": settings.llm_model.strip(),
        "messages": build_messages(question, sources),
        "temperature": 0.2,
    }
    try:
        if client is not None:
            response = await client.post(url, headers=headers, json=payload)
        else:
            async with httpx.AsyncClient(
                timeout=settings.llm_timeout_seconds, transport=transport
            ) as owned:
                response = await owned.post(url, headers=headers, json=payload)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise LLMError(f"llm request failed: {exc}") from exc
    try:
        body = response.json()
    except ValueError as exc:
        raise LLMError("llm response is not valid JSON") from exc
    choices = body.get("choices") if isinstance(body, dict) else None
    if not isinstance(choices, list) or not choices:
        raise LLMError("llm response is missing choices")
    first = choices[0]
    message = first.get("message") if isinstance(first, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise LLMError("llm response has empty content")
    return content.strip()
