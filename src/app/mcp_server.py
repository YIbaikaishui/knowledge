#!/usr/bin/env python3
"""Knowledge MCP server: expose the Knowledge HTTP API to MCP hosts over stdio.

A small, dependency-light Model Context Protocol server:

- Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout (UTF-8). Nothing but
  protocol messages is ever written to stdout; logs go to stderr.
- Protocol: ``initialize``, ``notifications/initialized``, ``ping``, ``tools/list``
  and ``tools/call``.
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


def _tool_text(payload: Any, *, is_error: bool) -> dict[str, Any]:
    text = (
        payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    )
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _error_response(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


class KnowledgeMCPServer:
    """Stateless JSON-RPC dispatcher for the four Knowledge tools."""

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
                    "identifiers or proper nouns."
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
            else:  # get_document_chunks
                _reject_unknown(arguments, frozenset({"document_id"}))
                if "document_id" not in arguments:
                    raise ToolArgumentError("'document_id' is required")
                document_id = _as_int(arguments["document_id"], "document_id", minimum=1)
                payload = self._client.get_document_chunks(document_id)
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
