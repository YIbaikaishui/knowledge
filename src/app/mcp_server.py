#!/usr/bin/env python3
"""Knowledge MCP server: expose the Knowledge HTTP API to MCP hosts over stdio.

A small, dependency-light Model Context Protocol server:

- Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout (UTF-8). Nothing but
  protocol messages is ever written to stdout; logs go to stderr.
- Protocol: ``initialize``, ``notifications/initialized``, ``ping``, ``tools/list``
  and ``tools/call``.
- Tools: knowledge base (``list_libraries``, ``search_knowledge``, ``ask_knowledge``,
  ``get_document_chunks``) and layered Chat Memory (``save_memory``, ``search_memory``,
  ``list_memories``).
- Backend: pure HTTP proxy over the Knowledge REST API (never touches the database),
  authenticated with an API key created in the web UI (``/api-keys``) or via
  ``POST /api-keys``. The JSON-RPC layer uses only the standard library; HTTP calls
  use ``httpx`` which is already a project dependency.

Environment variables:

- ``KNOWLEDGE_API_URL``          Base URL of the Knowledge API (default ``http://localhost:8000``).
- ``KNOWLEDGE_API_KEY``          ``kb_...`` API key (sent as ``X-API-Key``). A non-``kb_`` value
                                 is sent as ``Authorization: Bearer`` (useful for a JWT).
- ``KNOWLEDGE_TIMEOUT_SECONDS``  HTTP timeout in seconds (default ``60``).
- ``KNOWLEDGE_MCP_LOG_LEVEL``    stderr log level (default ``WARNING``).

Run from the repository root::

    uv run python src/app/mcp_server.py
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Mapping
from typing import Any, TextIO

import httpx

logger = logging.getLogger("knowledge.mcp")

SERVER_NAME = "knowledge-mcp"
SERVER_VERSION = "0.1.0"
DEFAULT_API_URL = "http://localhost:8000"
DEFAULT_TIMEOUT_SECONDS = 60.0
SUPPORTED_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2025-06-18"

# JSON-RPC 2.0 error codes
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

SEARCH_MODES = ("hybrid", "vector", "keyword")
MEMORY_LAYERS = ("raw", "fact", "preference", "decision")

SEARCH_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "minLength": 1,
            "description": "Question or keywords to search for.",
        },
        "library_id": {
            "type": "integer",
            "minimum": 1,
            "description": "Library id from list_libraries. Omit to use the default library.",
        },
        "mode": {
            "type": "string",
            "enum": list(SEARCH_MODES),
            "default": "hybrid",
            "description": (
                "Retrieval strategy: 'hybrid' (default) fuses vector + keyword ranks with "
                "RRF; 'vector' is semantic cosine search; 'keyword' is exact term/substring "
                "search (best for error codes, identifiers and proper nouns)."
            ),
        },
        "top_k": {
            "type": "integer",
            "minimum": 1,
            "maximum": 50,
            "default": 5,
            "description": "Maximum number of chunks to return.",
        },
    },
    "required": ["query"],
    "additionalProperties": False,
}

SAVE_MEMORY_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "content": {
            "type": "string",
            "minLength": 1,
            "maxLength": 8000,
            "description": (
                "Memory text: one atomic fact / preference / decision, or a raw note when "
                "layer='raw'. Stored trimmed; the embedding is computed from this text."
            ),
        },
        "scope": {
            "type": "string",
            "minLength": 1,
            "maxLength": 100,
            "description": "Grouping scope such as a project name; defaults to 'global'.",
        },
        "layer": {
            "type": "string",
            "enum": list(MEMORY_LAYERS),
            "default": "fact",
            "description": (
                "Memory layer: 'raw' (L0 verbatim note), 'fact' (L1 atomic fact, default), "
                "'preference' or 'decision' (L2 stable preference / decision)."
            ),
        },
        "title": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "description": "Optional short title; omitted -> derived from content's first line.",
        },
        "tags": {
            "type": "array",
            "items": {"type": "string", "minLength": 1, "maxLength": 50},
            "maxItems": 20,
            "description": "Optional labels; searchable by the keyword path.",
        },
    },
    "required": ["content"],
    "additionalProperties": False,
}

SEARCH_MEMORY_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "minLength": 1,
            "description": "Question or keywords to search saved memories for.",
        },
        "scope": {
            "type": "string",
            "minLength": 1,
            "maxLength": 100,
            "description": "Only search memories in this scope (exact match).",
        },
        "layer": {
            "type": "string",
            "enum": list(MEMORY_LAYERS),
            "description": "Only search memories in this layer (exact match).",
        },
        "mode": {
            "type": "string",
            "enum": list(SEARCH_MODES),
            "default": "hybrid",
            "description": (
                "Retrieval strategy: 'hybrid' (default) fuses vector + keyword ranks with "
                "RRF; 'vector' is semantic cosine search; 'keyword' is exact term/substring "
                "search over title, content and tags (no embedding call)."
            ),
        },
        "top_k": {
            "type": "integer",
            "minimum": 1,
            "maximum": 50,
            "default": 5,
            "description": "Maximum number of memories to return.",
        },
    },
    "required": ["query"],
    "additionalProperties": False,
}

LIST_MEMORIES_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "scope": {
            "type": "string",
            "minLength": 1,
            "maxLength": 100,
            "description": "Only list memories in this scope (exact match).",
        },
        "layer": {
            "type": "string",
            "enum": list(MEMORY_LAYERS),
            "description": "Only list memories in this layer (exact match).",
        },
        "limit": {
            "type": "integer",
            "minimum": 1,
            "maximum": 500,
            "default": 100,
            "description": "Maximum number of memories to return (most recently updated first).",
        },
    },
    "additionalProperties": False,
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_libraries",
        "description": (
            "List the knowledge libraries owned by the API key's user (id, name, is_default, "
            "created_at). Use a library id as library_id in the other tools."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "search_knowledge",
        "description": (
            "Search chunks in one knowledge library and return ranked hits with source "
            "document title, content, score and provenance (matched_by: vector/keyword, "
            "vector_rank, keyword_rank, rrf_score). Default mode 'hybrid' combines semantic "
            "and exact-term retrieval; use 'keyword' for exact error codes or identifiers."
        ),
        "inputSchema": SEARCH_INPUT_SCHEMA,
    },
    {
        "name": "ask_knowledge",
        "description": (
            "Ask a question against one knowledge library. Retrieves chunks with the chosen "
            "mode and, when the server has an LLM configured, returns a grounded answer with "
            "numbered citations; otherwise returns mode='retrieval_only' with the hits and a "
            "notice. Always cites the retrieved chunks."
        ),
        "inputSchema": SEARCH_INPUT_SCHEMA,
    },
    {
        "name": "get_document_chunks",
        "description": (
            "Return the chunk previews of one document owned by the API key's user: "
            "chunk_index (0-based), char_count and content. No embedding vectors."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "document_id": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Document id returned by search_knowledge or ask_knowledge.",
                }
            },
            "required": ["document_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "save_memory",
        "description": (
            "Save a durable memory for the API key's user: a project preference, a decision, "
            "an atomic fact, or a raw note (layers: raw = L0, fact = L1 default, "
            "preference / decision = L2). Use scope to group memories (e.g. a project name or "
            "'global'). Returns the stored memory with its id, derived title and timestamps."
        ),
        "inputSchema": SAVE_MEMORY_INPUT_SCHEMA,
    },
    {
        "name": "search_memory",
        "description": (
            "Search the API key user's saved memories and return ranked hits with content, "
            "score and provenance (matched_by: vector/keyword, vector_rank, keyword_rank, "
            "rrf_score). Default mode 'hybrid' fuses semantic and exact-term retrieval; "
            "filter by scope and/or layer. Use it to recall project preferences, decisions "
            "and facts before starting work."
        ),
        "inputSchema": SEARCH_MEMORY_INPUT_SCHEMA,
    },
    {
        "name": "list_memories",
        "description": (
            "List the API key user's saved memories, most recently updated first, optionally "
            "filtered by scope and/or layer. Returns id, scope, layer, title, content, tags, "
            "source_ref and timestamps (no embedding vectors, no embedding call)."
        ),
        "inputSchema": LIST_MEMORIES_INPUT_SCHEMA,
    },
]


class KnowledgeApiError(Exception):
    """Raised when the Knowledge HTTP API cannot be reached or answers with an error."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RpcError(Exception):
    """A JSON-RPC protocol error that should be returned as an ``error`` object."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ToolArgumentError(Exception):
    """Invalid tool arguments; reported to the model as an ``isError`` tool result."""


def _extract_detail(response: httpx.Response) -> str:
    """Pull a human-readable message out of a FastAPI error response."""
    try:
        body = response.json()
    except ValueError:
        text = response.text.strip()
        return text[:300] if text else (response.reason_phrase or "request failed")
    if isinstance(body, dict):
        detail = body.get("detail")
        if isinstance(detail, str):
            return detail
        if isinstance(detail, list):
            messages = [
                item["msg"]
                for item in detail
                if isinstance(item, dict) and isinstance(item.get("msg"), str)
            ]
            if messages:
                return "; ".join(messages)
    return json.dumps(body, ensure_ascii=False)[:300]


class KnowledgeApiClient:
    """Thin synchronous HTTP client for the Knowledge API."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = (base_url or DEFAULT_API_URL).rstrip("/")
        self._api_key = (api_key or "").strip()
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(timeout=timeout)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _auth_headers(self) -> dict[str, str]:
        if not self._api_key:
            raise KnowledgeApiError(
                "KNOWLEDGE_API_KEY is not configured. Create an API key on the web UI's "
                "API Key page (or POST /api-keys) and set KNOWLEDGE_API_KEY for the MCP server."
            )
        if self._api_key.startswith("kb_"):
            return {"X-API-Key": self._api_key}
        return {"Authorization": f"Bearer {self._api_key}"}

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        headers = {"Accept": "application/json", **self._auth_headers()}
        url = f"{self._base_url}{path}"
        try:
            response = self._client.request(
                method, url, json=json_body, params=params, headers=headers
            )
        except httpx.HTTPError as exc:
            raise KnowledgeApiError(
                f"Cannot reach the Knowledge API at {self._base_url}: {exc}"
            ) from exc
        if response.status_code >= 400:
            detail = _extract_detail(response)
            raise KnowledgeApiError(
                f"Knowledge API returned HTTP {response.status_code}: {detail}",
                status_code=response.status_code,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise KnowledgeApiError("Knowledge API returned a non-JSON response") from exc

    def list_libraries(self) -> Any:
        return self._request("GET", "/libraries")

    def search(
        self,
        query: str,
        *,
        library_id: int | None = None,
        mode: str | None = None,
        top_k: int | None = None,
    ) -> Any:
        payload: dict[str, Any] = {"q": query}
        if library_id is not None:
            payload["library_id"] = library_id
        if mode is not None:
            payload["mode"] = mode
        if top_k is not None:
            payload["top_k"] = top_k
        return self._request("POST", "/queries", json_body=payload)

    def ask(
        self,
        query: str,
        *,
        library_id: int | None = None,
        mode: str | None = None,
        top_k: int | None = None,
    ) -> Any:
        payload: dict[str, Any] = {"q": query}
        if library_id is not None:
            payload["library_id"] = library_id
        if mode is not None:
            payload["mode"] = mode
        if top_k is not None:
            payload["top_k"] = top_k
        return self._request("POST", "/queries/ask", json_body=payload)

    def get_document_chunks(self, document_id: int) -> Any:
        return self._request("GET", f"/documents/{document_id}/chunks")

    def save_memory(
        self,
        content: str,
        *,
        scope: str | None = None,
        layer: str | None = None,
        title: str | None = None,
        tags: list[str] | None = None,
    ) -> Any:
        payload: dict[str, Any] = {"content": content}
        if scope is not None:
            payload["scope"] = scope
        if layer is not None:
            payload["layer"] = layer
        if title is not None:
            payload["title"] = title
        if tags is not None:
            payload["tags"] = tags
        return self._request("POST", "/memories", json_body=payload)

    def search_memory(
        self,
        query: str,
        *,
        scope: str | None = None,
        layer: str | None = None,
        mode: str | None = None,
        top_k: int | None = None,
    ) -> Any:
        payload: dict[str, Any] = {"q": query}
        if scope is not None:
            payload["scope"] = scope
        if layer is not None:
            payload["layer"] = layer
        if mode is not None:
            payload["mode"] = mode
        if top_k is not None:
            payload["top_k"] = top_k
        return self._request("POST", "/memories/search", json_body=payload)

    def list_memories(
        self,
        *,
        scope: str | None = None,
        layer: str | None = None,
        limit: int | None = None,
    ) -> Any:
        params: dict[str, Any] = {}
        if scope is not None:
            params["scope"] = scope
        if layer is not None:
            params["layer"] = layer
        if limit is not None:
            params["limit"] = limit
        return self._request("GET", "/memories", params=params or None)


def _reject_unknown(arguments: Mapping[str, Any], allowed: frozenset[str]) -> None:
    unknown = sorted(set(arguments) - allowed)
    if unknown:
        raise ToolArgumentError(f"unknown argument(s): {', '.join(unknown)}")


def _as_int(
    value: Any, name: str, *, minimum: int | None = None, maximum: int | None = None
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolArgumentError(f"'{name}' must be an integer")
    if minimum is not None and value < minimum:
        raise ToolArgumentError(f"'{name}' must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise ToolArgumentError(f"'{name}' must be <= {maximum}")
    return value


def _parse_search_arguments(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _reject_unknown(arguments, frozenset({"query", "library_id", "mode", "top_k"}))
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ToolArgumentError("'query' must be a non-empty string")
    parsed: dict[str, Any] = {"query": query.strip()}
    library_id = arguments.get("library_id")
    if library_id is not None:
        parsed["library_id"] = _as_int(library_id, "library_id", minimum=1)
    mode = arguments.get("mode")
    if mode is not None:
        if not isinstance(mode, str) or mode not in SEARCH_MODES:
            raise ToolArgumentError("'mode' must be one of: hybrid, vector, keyword")
        parsed["mode"] = mode
    top_k = arguments.get("top_k")
    if top_k is not None:
        parsed["top_k"] = _as_int(top_k, "top_k", minimum=1, maximum=50)
    return parsed


def _parse_scope(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError("'scope' must be a non-empty string")
    scope = value.strip()
    if len(scope) > 100:
        raise ToolArgumentError("'scope' must be at most 100 characters")
    return scope


def _parse_layer(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in MEMORY_LAYERS:
        raise ToolArgumentError("'layer' must be one of: raw, fact, preference, decision")
    return value


def _parse_tags(value: Any) -> list[str] | None:
    if value is None:
        return None
    if not isinstance(value, list):
        raise ToolArgumentError("'tags' must be an array of strings")
    if len(value) > 20:
        raise ToolArgumentError("'tags' must contain at most 20 items")
    tags: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ToolArgumentError("each tag must be a non-empty string")
        tag = item.strip()
        if len(tag) > 50:
            raise ToolArgumentError("each tag must be at most 50 characters")
        tags.append(tag)
    return tags


def _parse_save_memory_arguments(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _reject_unknown(arguments, frozenset({"content", "scope", "layer", "title", "tags"}))
    content = arguments.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ToolArgumentError("'content' must be a non-empty string")
    content = content.strip()
    if len(content) > 8000:
        raise ToolArgumentError("'content' must be at most 8000 characters")
    parsed: dict[str, Any] = {"content": content}
    scope = _parse_scope(arguments.get("scope"))
    if scope is not None:
        parsed["scope"] = scope
    layer = _parse_layer(arguments.get("layer"))
    if layer is not None:
        parsed["layer"] = layer
    title = arguments.get("title")
    if title is not None:
        if not isinstance(title, str) or not title.strip():
            raise ToolArgumentError("'title' must be a non-empty string")
        title = title.strip()
        if len(title) > 200:
            raise ToolArgumentError("'title' must be at most 200 characters")
        parsed["title"] = title
    tags = _parse_tags(arguments.get("tags"))
    if tags is not None:
        parsed["tags"] = tags
    return parsed


def _parse_search_memory_arguments(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _reject_unknown(arguments, frozenset({"query", "scope", "layer", "mode", "top_k"}))
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ToolArgumentError("'query' must be a non-empty string")
    parsed: dict[str, Any] = {"query": query.strip()}
    scope = _parse_scope(arguments.get("scope"))
    if scope is not None:
        parsed["scope"] = scope
    layer = _parse_layer(arguments.get("layer"))
    if layer is not None:
        parsed["layer"] = layer
    mode = arguments.get("mode")
    if mode is not None:
        if not isinstance(mode, str) or mode not in SEARCH_MODES:
            raise ToolArgumentError("'mode' must be one of: hybrid, vector, keyword")
        parsed["mode"] = mode
    top_k = arguments.get("top_k")
    if top_k is not None:
        parsed["top_k"] = _as_int(top_k, "top_k", minimum=1, maximum=50)
    return parsed


def _parse_list_memories_arguments(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _reject_unknown(arguments, frozenset({"scope", "layer", "limit"}))
    parsed: dict[str, Any] = {}
    scope = _parse_scope(arguments.get("scope"))
    if scope is not None:
        parsed["scope"] = scope
    layer = _parse_layer(arguments.get("layer"))
    if layer is not None:
        parsed["layer"] = layer
    limit = arguments.get("limit")
    if limit is not None:
        parsed["limit"] = _as_int(limit, "limit", minimum=1, maximum=500)
    return parsed


def _tool_text(payload: Any, *, is_error: bool) -> dict[str, Any]:
    text = (
        payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    )
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _error_response(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


class KnowledgeMCPServer:
    """Stateless JSON-RPC dispatcher for the seven Knowledge tools."""

    def __init__(
        self,
        client: KnowledgeApiClient,
        *,
        server_name: str = SERVER_NAME,
        server_version: str = SERVER_VERSION,
    ) -> None:
        self._client = client
        self._server_name = server_name
        self._server_version = server_version

    # ------------------------------------------------------------------ JSON-RPC

    def handle_line(self, line: str) -> str | None:
        """Handle one newline-delimited message; return the response line or ``None``."""
        stripped = line.strip()
        if not stripped:
            return None
        try:
            message = json.loads(stripped)
        except json.JSONDecodeError:
            return json.dumps(_error_response(None, PARSE_ERROR, "Parse error"), ensure_ascii=False)
        response = self.handle_message(message)
        if response is None:
            return None
        return json.dumps(response, ensure_ascii=False, separators=(",", ":"))

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        """Dispatch a decoded JSON-RPC message. Notifications return ``None``."""
        if not isinstance(message, dict):
            return _error_response(None, INVALID_REQUEST, "Invalid Request")
        request_id = message.get("id")
        is_notification = "id" not in message
        if message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return _error_response(None, INVALID_REQUEST, "Invalid Request")
        if not is_notification and (
            isinstance(request_id, bool)
            or not (request_id is None or isinstance(request_id, (str, int)))
        ):
            return _error_response(None, INVALID_REQUEST, "Invalid Request")
        method: str = message["method"]
        params = message.get("params")
        if is_notification:
            # notifications/initialized, notifications/cancelled, ... need no reply.
            logger.debug("notification %s", method)
            return None
        try:
            result = self._dispatch(method, params)
        except RpcError as exc:
            return _error_response(request_id, exc.code, exc.message)
        except Exception:  # never crash the stdio loop on one bad request
            logger.exception("unhandled error while processing %s", method)
            return _error_response(request_id, INTERNAL_ERROR, "Internal error")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _dispatch(self, method: str, params: Any) -> dict[str, Any]:
        if method == "initialize":
            if params is not None and not isinstance(params, dict):
                raise RpcError(INVALID_PARAMS, "params must be an object")
            requested = params.get("protocolVersion") if isinstance(params, dict) else None
            version = (
                requested if requested in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
            )
            return {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": self._server_name, "version": self._server_version},
                "instructions": (
                    "Knowledge base tools: list libraries, search chunks (hybrid / vector / "
                    "keyword), ask grounded questions with citations, and preview document "
                    "chunks. Prefer mode='hybrid'; use mode='keyword' for exact error codes, "
                    "identifiers or proper nouns. Chat Memory tools: save_memory, "
                    "search_memory and list_memories store and recall layered project "
                    "preferences, decisions and atomic facts (layers: raw, fact, preference, "
                    "decision) grouped by scope."
                ),
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            if not isinstance(params, dict):
                raise RpcError(INVALID_PARAMS, "tools/call params must be an object")
            name = params.get("name")
            if not isinstance(name, str) or not name:
                raise RpcError(INVALID_PARAMS, "tools/call requires a tool name")
            arguments = params.get("arguments")
            if arguments is None:
                arguments = {}
            if not isinstance(arguments, dict):
                raise RpcError(INVALID_PARAMS, "tools/call arguments must be an object")
            return self._call_tool(name, arguments)
        raise RpcError(METHOD_NOT_FOUND, f"Method not found: {method}")

    # ------------------------------------------------------------------ tools

    def _call_tool(self, name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
        if name not in {tool["name"] for tool in TOOLS}:
            raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}")
        try:
            if name == "list_libraries":
                _reject_unknown(arguments, frozenset())
                payload = self._client.list_libraries()
            elif name == "search_knowledge":
                payload = self._client.search(**_parse_search_arguments(arguments))
            elif name == "ask_knowledge":
                payload = self._client.ask(**_parse_search_arguments(arguments))
            elif name == "get_document_chunks":
                _reject_unknown(arguments, frozenset({"document_id"}))
                if "document_id" not in arguments:
                    raise ToolArgumentError("'document_id' is required")
                document_id = _as_int(arguments["document_id"], "document_id", minimum=1)
                payload = self._client.get_document_chunks(document_id)
            elif name == "save_memory":
                payload = self._client.save_memory(**_parse_save_memory_arguments(arguments))
            elif name == "search_memory":
                payload = self._client.search_memory(**_parse_search_memory_arguments(arguments))
            else:  # list_memories
                payload = self._client.list_memories(**_parse_list_memories_arguments(arguments))
        except ToolArgumentError as exc:
            return _tool_text(f"Invalid arguments for {name}: {exc}", is_error=True)
        except KnowledgeApiError as exc:
            return _tool_text(str(exc), is_error=True)
        return _tool_text(payload, is_error=False)

    # ------------------------------------------------------------------ stdio loop

    def serve(self, stdin: TextIO, stdout: TextIO) -> None:
        """Read newline-delimited JSON-RPC messages until ``stdin`` reaches EOF."""
        for line in stdin:
            response = self.handle_line(line)
            if response is not None:
                stdout.write(response + "\n")
                stdout.flush()


def _timeout_from_env() -> float:
    raw = os.environ.get("KNOWLEDGE_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        logger.warning("ignoring invalid KNOWLEDGE_TIMEOUT_SECONDS=%r", raw)
        return DEFAULT_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_TIMEOUT_SECONDS


def _force_utf8(stream: TextIO) -> None:
    reconfigure = getattr(stream, "reconfigure", None)
    if callable(reconfigure):
        try:
            reconfigure(encoding="utf-8", newline="\n")
        except (ValueError, OSError):  # pragma: no cover - exotic stream wrappers
            logger.debug("could not reconfigure stdio stream to UTF-8")


def main() -> int:
    logging.basicConfig(
        stream=sys.stderr,
        level=os.environ.get("KNOWLEDGE_MCP_LOG_LEVEL", "WARNING").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    _force_utf8(sys.stdin)
    _force_utf8(sys.stdout)
    api_url = os.environ.get("KNOWLEDGE_API_URL", "").strip() or DEFAULT_API_URL
    api_key = os.environ.get("KNOWLEDGE_API_KEY", "")
    client = KnowledgeApiClient(api_url, api_key, timeout=_timeout_from_env())
    try:
        KnowledgeMCPServer(client).serve(sys.stdin, sys.stdout)
    except KeyboardInterrupt:  # pragma: no cover - interactive shutdown
        pass
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
