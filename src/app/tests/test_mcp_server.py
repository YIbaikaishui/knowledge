"""Offline tests for the Knowledge MCP server (httpx.MockTransport + real stdio pipe)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest

from app import mcp_server
from app.mcp_server import KnowledgeApiClient, KnowledgeMCPServer

SCRIPT = Path(mcp_server.__file__).resolve()
API_KEY = "kb_unit_test_key_123456"


def make_server(
    handler: Any, *, api_key: str = API_KEY
) -> tuple[KnowledgeMCPServer, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    http_client = httpx.Client(transport=httpx.MockTransport(wrapped))
    client = KnowledgeApiClient("https://knowledge.test", api_key, http_client=http_client)
    return KnowledgeMCPServer(client), seen


def rpc(
    server: KnowledgeMCPServer, method: str, params: dict[str, Any] | None = None, *, rid: Any = 1
) -> dict[str, Any]:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        message["params"] = params
    response = server.handle_message(message)
    assert response is not None
    return response


def call_tool(
    server: KnowledgeMCPServer, name: str, arguments: dict[str, Any] | None = None
) -> dict:
    response = rpc(server, "tools/call", {"name": name, "arguments": arguments or {}})
    assert "result" in response, response
    return response["result"]


def tool_payload(result: dict[str, Any]) -> Any:
    assert result["isError"] is False, result
    assert len(result["content"]) == 1
    assert result["content"][0]["type"] == "text"
    return json.loads(result["content"][0]["text"])


LIBRARIES = [{"id": 1, "name": "Default", "is_default": True, "created_at": "2026-12-26T10:00:00"}]
SEARCH_RESULT = {
    "library_id": 1,
    "mode": "hybrid",
    "items": [
        {
            "chunk_id": 12,
            "document_id": 4,
            "document_title": "故障排查手册",
            "ordinal": 0,
            "content": "网关返回 ERR_QUOTA_EXCEEDED。",
            "score": 0.03278688524590164,
            "rrf_score": 0.03278688524590164,
            "vector_rank": 1,
            "keyword_rank": 1,
            "vector_score": 0.81,
            "keyword_score": 0.82,
            "matched_by": ["vector", "keyword"],
        }
    ],
}
ASK_RESULT = {
    "library_id": 1,
    "mode": "retrieval_only",
    "retrieval_mode": "keyword",
    "answer": None,
    "citations": [],
    "hits": SEARCH_RESULT["items"],
    "notice": "未配置 LLM（LLM_API_KEY），当前为纯检索模式，仅返回检索片段。",
}
CHUNKS = [{"chunk_index": 0, "char_count": 12, "content": "网关返回 ERR_QUOTA_EXCEEDED。"}]
MEMORY = {
    "id": 12,
    "scope": "knowledge",
    "layer": "decision",
    "title": "向量库选型",
    "content": "向量库用 pgvector，不引入独立向量库。",
    "tags": ["architecture", "pgvector"],
    "source_ref": "codex/session-42",
    "created_at": "2026-12-26T10:00:00",
    "updated_at": "2026-12-26T10:00:00",
}
MEMORIES = [MEMORY]
MEMORY_SEARCH_RESULT = {
    "mode": "hybrid",
    "items": [
        {
            **MEMORY,
            "score": 0.03278688524590164,
            "rrf_score": 0.03278688524590164,
            "vector_rank": 1,
            "keyword_rank": 1,
            "vector_score": 0.71,
            "keyword_score": 0.9,
            "matched_by": ["vector", "keyword"],
        }
    ],
}


# --------------------------------------------------------------------------- protocol


@pytest.mark.parametrize("requested", mcp_server.SUPPORTED_PROTOCOL_VERSIONS)
def test_initialize_echoes_supported_protocol_version(requested: str) -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=[]))
    response = rpc(
        server,
        "initialize",
        {
            "protocolVersion": requested,
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        },
        rid="init-1",
    )
    assert response["id"] == "init-1"
    result = response["result"]
    assert result["protocolVersion"] == requested
    assert result["capabilities"]["tools"] == {"listChanged": False}
    assert result["serverInfo"]["name"] == "knowledge-mcp"
    assert result["serverInfo"]["version"]
    assert isinstance(result["instructions"], str)
    assert seen == []


def test_initialize_falls_back_to_default_protocol_version() -> None:
    server, _ = make_server(lambda request: httpx.Response(200, json=[]))
    result = rpc(server, "initialize", {"protocolVersion": "1999-01-01"})["result"]
    assert result["protocolVersion"] == mcp_server.DEFAULT_PROTOCOL_VERSION


def test_notifications_get_no_response() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=[]))
    assert server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert (
        server.handle_message(
            {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}}
        )
        is None
    )
    assert server.handle_line('{"jsonrpc":"2.0","method":"notifications/initialized"}') is None
    assert seen == []


def test_ping_returns_empty_result() -> None:
    server, _ = make_server(lambda request: httpx.Response(200, json=[]))
    assert rpc(server, "ping")["result"] == {}


def test_tools_list_exposes_seven_tools_with_schemas() -> None:
    server, _ = make_server(lambda request: httpx.Response(200, json=[]))
    tools = rpc(server, "tools/list")["result"]["tools"]
    assert [tool["name"] for tool in tools] == [
        "list_libraries",
        "search_knowledge",
        "ask_knowledge",
        "get_document_chunks",
        "save_memory",
        "search_memory",
        "list_memories",
    ]
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"
    search = tools[1]["inputSchema"]
    assert search["required"] == ["query"]
    assert set(search["properties"]) == {"query", "library_id", "mode", "top_k"}
    assert search["properties"]["mode"]["enum"] == ["hybrid", "vector", "keyword"]
    assert search["properties"]["mode"]["default"] == "hybrid"
    assert search["properties"]["top_k"]["minimum"] == 1
    assert search["properties"]["top_k"]["maximum"] == 50
    chunks = tools[3]["inputSchema"]
    assert chunks["required"] == ["document_id"]

    save = tools[4]["inputSchema"]
    assert save["required"] == ["content"]
    assert set(save["properties"]) == {"content", "scope", "layer", "title", "tags"}
    assert save["properties"]["layer"]["enum"] == ["raw", "fact", "preference", "decision"]
    assert save["properties"]["layer"]["default"] == "fact"
    assert save["properties"]["tags"]["type"] == "array"
    assert save["properties"]["tags"]["maxItems"] == 20
    memory_search = tools[5]["inputSchema"]
    assert memory_search["required"] == ["query"]
    assert set(memory_search["properties"]) == {"query", "scope", "layer", "mode", "top_k"}
    assert memory_search["properties"]["mode"]["enum"] == ["hybrid", "vector", "keyword"]
    assert memory_search["properties"]["mode"]["default"] == "hybrid"
    assert memory_search["properties"]["layer"]["enum"] == [
        "raw",
        "fact",
        "preference",
        "decision",
    ]
    memory_list = tools[6]["inputSchema"]
    assert "required" not in memory_list
    assert set(memory_list["properties"]) == {"scope", "layer", "limit"}
    assert memory_list["properties"]["limit"]["minimum"] == 1
    assert memory_list["properties"]["limit"]["maximum"] == 500


def test_unknown_method_returns_method_not_found() -> None:
    server, _ = make_server(lambda request: httpx.Response(200, json=[]))
    response = rpc(server, "resources/list", rid=7)
    assert response["id"] == 7
    assert response["error"]["code"] == mcp_server.METHOD_NOT_FOUND
    assert "resources/list" in response["error"]["message"]


def test_parse_error_and_invalid_request() -> None:
    server, _ = make_server(lambda request: httpx.Response(200, json=[]))
    parse_error = json.loads(server.handle_line("{not json"))
    assert parse_error["error"]["code"] == mcp_server.PARSE_ERROR
    assert parse_error["id"] is None

    for bad in ('{"jsonrpc":"1.0","id":1,"method":"ping"}', "[1,2,3]", '{"id":1}', '"text"'):
        response = json.loads(server.handle_line(bad))
        assert response["error"]["code"] == mcp_server.INVALID_REQUEST, bad

    bad_id = json.loads(server.handle_line('{"jsonrpc":"2.0","id":{"x":1},"method":"ping"}'))
    assert bad_id["error"]["code"] == mcp_server.INVALID_REQUEST
    assert server.handle_line("   ") is None


def test_tools_call_requires_name_and_object_arguments() -> None:
    server, _ = make_server(lambda request: httpx.Response(200, json=[]))
    missing_name = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call"})
    assert missing_name["error"]["code"] == mcp_server.INVALID_PARAMS
    bad_arguments = server.handle_message(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "x", "arguments": 3}}
    )
    assert bad_arguments["error"]["code"] == mcp_server.INVALID_PARAMS


def test_unknown_tool_is_a_protocol_error() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=[]))
    response = rpc(server, "tools/call", {"name": "drop_database", "arguments": {}})
    assert response["error"]["code"] == mcp_server.INVALID_PARAMS
    assert "Unknown tool" in response["error"]["message"]
    assert seen == []


# --------------------------------------------------------------------------- tool calls


def test_list_libraries_calls_api_with_api_key_header() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=LIBRARIES))
    result = call_tool(server, "list_libraries")
    assert tool_payload(result) == LIBRARIES
    assert len(seen) == 1
    request = seen[0]
    assert request.method == "GET"
    assert str(request.url) == "https://knowledge.test/libraries"
    assert request.headers["x-api-key"] == API_KEY
    assert "authorization" not in request.headers


def test_non_kb_credential_is_sent_as_bearer_token() -> None:
    jwt_like = "eyJhbGciOiJIUzI1NiJ9.payload.signature"
    server, seen = make_server(
        lambda request: httpx.Response(200, json=LIBRARIES), api_key=jwt_like
    )
    assert tool_payload(call_tool(server, "list_libraries")) == LIBRARIES
    assert seen[0].headers["authorization"] == f"Bearer {jwt_like}"
    assert "x-api-key" not in seen[0].headers


def test_search_knowledge_posts_full_payload() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=SEARCH_RESULT))
    result = call_tool(
        server,
        "search_knowledge",
        {"query": "ERR_QUOTA_EXCEEDED", "library_id": 2, "mode": "keyword", "top_k": 3},
    )
    payload = tool_payload(result)
    assert payload == SEARCH_RESULT
    assert payload["items"][0]["matched_by"] == ["vector", "keyword"]
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == "https://knowledge.test/queries"
    assert request.headers["x-api-key"] == API_KEY
    assert request.headers["content-type"].startswith("application/json")
    assert json.loads(request.content) == {
        "q": "ERR_QUOTA_EXCEEDED",
        "library_id": 2,
        "mode": "keyword",
        "top_k": 3,
    }


def test_search_knowledge_omits_unset_optional_fields() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=SEARCH_RESULT))
    call_tool(server, "search_knowledge", {"query": "  向量检索  "})
    assert json.loads(seen[0].content) == {"q": "向量检索"}


def test_ask_knowledge_posts_to_queries_ask() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=ASK_RESULT))
    result = call_tool(
        server, "ask_knowledge", {"query": "配额用尽怎么办", "library_id": 1, "mode": "hybrid"}
    )
    assert tool_payload(result) == ASK_RESULT
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == "https://knowledge.test/queries/ask"
    assert json.loads(request.content) == {
        "q": "配额用尽怎么办",
        "library_id": 1,
        "mode": "hybrid",
    }


def test_get_document_chunks_gets_document_chunks() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=CHUNKS))
    result = call_tool(server, "get_document_chunks", {"document_id": 7})
    assert tool_payload(result) == CHUNKS
    assert seen[0].method == "GET"
    assert str(seen[0].url) == "https://knowledge.test/documents/7/chunks"


def test_save_memory_posts_full_payload() -> None:
    server, seen = make_server(lambda request: httpx.Response(201, json=MEMORY))
    result = call_tool(
        server,
        "save_memory",
        {
            "content": "  向量库用 pgvector，不引入独立向量库。  ",
            "scope": " knowledge ",
            "layer": "decision",
            "title": " 向量库选型 ",
            "tags": ["architecture", " pgvector "],
        },
    )
    assert tool_payload(result) == MEMORY
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == "https://knowledge.test/memories"
    assert request.headers["x-api-key"] == API_KEY
    assert json.loads(request.content) == {
        "content": "向量库用 pgvector，不引入独立向量库。",
        "scope": "knowledge",
        "layer": "decision",
        "title": "向量库选型",
        "tags": ["architecture", "pgvector"],
    }


def test_save_memory_omits_unset_optional_fields() -> None:
    server, seen = make_server(lambda request: httpx.Response(201, json=MEMORY))
    call_tool(server, "save_memory", {"content": "  一条原子事实  "})
    assert json.loads(seen[0].content) == {"content": "一条原子事实"}


def test_search_memory_posts_to_memories_search() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=MEMORY_SEARCH_RESULT))
    result = call_tool(
        server,
        "search_memory",
        {
            "query": "  向量库选型  ",
            "scope": "knowledge",
            "layer": "decision",
            "mode": "keyword",
            "top_k": 3,
        },
    )
    payload = tool_payload(result)
    assert payload == MEMORY_SEARCH_RESULT
    assert payload["items"][0]["matched_by"] == ["vector", "keyword"]
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == "https://knowledge.test/memories/search"
    assert request.headers["x-api-key"] == API_KEY
    assert json.loads(request.content) == {
        "q": "向量库选型",
        "scope": "knowledge",
        "layer": "decision",
        "mode": "keyword",
        "top_k": 3,
    }


def test_search_memory_omits_unset_optional_fields() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=MEMORY_SEARCH_RESULT))
    call_tool(server, "search_memory", {"query": "发布窗口"})
    assert json.loads(seen[0].content) == {"q": "发布窗口"}


def test_list_memories_sends_only_provided_query_params() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=MEMORIES))
    result = call_tool(
        server, "list_memories", {"scope": " knowledge ", "layer": "preference", "limit": 20}
    )
    assert tool_payload(result) == MEMORIES
    request = seen[0]
    assert request.method == "GET"
    assert request.url.path == "/memories"
    assert dict(request.url.params) == {"scope": "knowledge", "layer": "preference", "limit": "20"}
    assert request.headers["x-api-key"] == API_KEY

    call_tool(server, "list_memories", {})
    assert seen[1].url.path == "/memories"
    assert dict(seen[1].url.params) == {}


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("search_knowledge", {}),
        ("search_knowledge", {"query": "   "}),
        ("search_knowledge", {"query": 123}),
        ("search_knowledge", {"query": "ok", "top_k": 0}),
        ("search_knowledge", {"query": "ok", "top_k": 51}),
        ("search_knowledge", {"query": "ok", "top_k": True}),
        ("search_knowledge", {"query": "ok", "top_k": "5"}),
        ("search_knowledge", {"query": "ok", "mode": "bm25"}),
        ("search_knowledge", {"query": "ok", "library_id": 0}),
        ("search_knowledge", {"query": "ok", "library_id": "1"}),
        ("search_knowledge", {"query": "ok", "extra": 1}),
        ("ask_knowledge", {"query": ""}),
        ("ask_knowledge", {"query": "ok", "mode": "HYBRID"}),
        ("get_document_chunks", {}),
        ("get_document_chunks", {"document_id": 0}),
        ("get_document_chunks", {"document_id": "7"}),
        ("get_document_chunks", {"document_id": True}),
        ("get_document_chunks", {"document_id": 7, "extra": "x"}),
        ("list_libraries", {"unexpected": 1}),
        ("save_memory", {}),
        ("save_memory", {"content": "   "}),
        ("save_memory", {"content": 123}),
        ("save_memory", {"content": "x" * 8001}),
        ("save_memory", {"content": "ok", "scope": "   "}),
        ("save_memory", {"content": "ok", "scope": 3}),
        ("save_memory", {"content": "ok", "scope": "s" * 101}),
        ("save_memory", {"content": "ok", "layer": "summary"}),
        ("save_memory", {"content": "ok", "layer": ""}),
        ("save_memory", {"content": "ok", "title": "   "}),
        ("save_memory", {"content": "ok", "title": 5}),
        ("save_memory", {"content": "ok", "title": "t" * 201}),
        ("save_memory", {"content": "ok", "tags": "a,b"}),
        ("save_memory", {"content": "ok", "tags": [1]}),
        ("save_memory", {"content": "ok", "tags": ["  "]}),
        ("save_memory", {"content": "ok", "tags": ["a" * 51]}),
        ("save_memory", {"content": "ok", "tags": [f"t{i}" for i in range(21)]}),
        ("save_memory", {"content": "ok", "extra": 1}),
        ("search_memory", {}),
        ("search_memory", {"query": "   "}),
        ("search_memory", {"query": 5}),
        ("search_memory", {"query": "ok", "mode": "bm25"}),
        ("search_memory", {"query": "ok", "layer": "summary"}),
        ("search_memory", {"query": "ok", "scope": "  "}),
        ("search_memory", {"query": "ok", "top_k": 0}),
        ("search_memory", {"query": "ok", "top_k": 51}),
        ("search_memory", {"query": "ok", "top_k": True}),
        ("search_memory", {"query": "ok", "extra": 1}),
        ("list_memories", {"layer": "summary"}),
        ("list_memories", {"scope": "  "}),
        ("list_memories", {"limit": 0}),
        ("list_memories", {"limit": 501}),
        ("list_memories", {"limit": True}),
        ("list_memories", {"limit": "10"}),
        ("list_memories", {"extra": 1}),
    ],
)
def test_invalid_arguments_return_is_error_without_calling_api(
    name: str, arguments: dict[str, Any]
) -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json={}))
    result = call_tool(server, name, arguments)
    assert result["isError"] is True
    assert "Invalid arguments" in result["content"][0]["text"]
    assert seen == []


def test_http_error_is_returned_as_is_error_result() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/libraries":
            return httpx.Response(401, json={"detail": "Invalid or revoked API key"})
        if request.url.path == "/documents/99/chunks":
            return httpx.Response(404, json={"detail": "Document not found"})
        if request.url.path == "/memories" and request.method == "POST":
            return httpx.Response(409, json={"detail": "embedding dimension 8 does not match"})
        return httpx.Response(422, json={"detail": [{"msg": "q must not be blank"}]})

    server, _ = make_server(handler)

    unauthorized = call_tool(server, "list_libraries")
    assert unauthorized["isError"] is True
    assert "HTTP 401" in unauthorized["content"][0]["text"]
    assert "Invalid or revoked API key" in unauthorized["content"][0]["text"]

    missing = call_tool(server, "get_document_chunks", {"document_id": 99})
    assert missing["isError"] is True
    assert "HTTP 404" in missing["content"][0]["text"]
    assert "Document not found" in missing["content"][0]["text"]

    validation = call_tool(server, "search_knowledge", {"query": "ok"})
    assert validation["isError"] is True
    assert "q must not be blank" in validation["content"][0]["text"]

    conflict = call_tool(server, "save_memory", {"content": "维度不符"})
    assert conflict["isError"] is True
    assert "HTTP 409" in conflict["content"][0]["text"]
    assert "embedding dimension 8 does not match" in conflict["content"][0]["text"]


def test_network_failure_is_returned_as_is_error_result() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    server, _ = make_server(handler)
    result = call_tool(server, "list_libraries")
    assert result["isError"] is True
    assert (
        "Cannot reach the Knowledge API at https://knowledge.test" in result["content"][0]["text"]
    )


def test_missing_api_key_is_reported_on_tool_call() -> None:
    server, seen = make_server(lambda request: httpx.Response(200, json=[]), api_key="")
    # The server still speaks the protocol without a key...
    assert rpc(server, "tools/list")["result"]["tools"]
    # ...and explains the missing configuration when a tool is called.
    result = call_tool(server, "list_libraries")
    assert result["isError"] is True
    assert "KNOWLEDGE_API_KEY" in result["content"][0]["text"]
    assert seen == []


# --------------------------------------------------------------------------- stdio transport


def test_serve_loop_over_text_pipes() -> None:
    server, _ = make_server(lambda request: httpx.Response(200, json=LIBRARIES))
    incoming = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            "",
            "this is not json",
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "list_libraries", "arguments": {}},
                }
            ),
        ]
    )
    import io

    stdout = io.StringIO()
    server.serve(io.StringIO(incoming + "\n"), stdout)
    lines = stdout.getvalue().splitlines()
    assert len(lines) == 4
    responses = [json.loads(line) for line in lines]
    assert [response["id"] for response in responses] == [1, 2, None, 3]
    assert responses[0]["result"]["serverInfo"]["name"] == "knowledge-mcp"
    assert len(responses[1]["result"]["tools"]) == 7
    assert responses[2]["error"]["code"] == mcp_server.PARSE_ERROR
    assert json.loads(responses[3]["result"]["content"][0]["text"]) == LIBRARIES


class _FakeKnowledgeApi(BaseHTTPRequestHandler):
    """Tiny real HTTP server used by the subprocess round-trip test."""

    seen: ClassVar[list[tuple[str, str, dict[str, str], Any]]] = []

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        headers = {key.lower(): value for key, value in self.headers.items()}
        type(self).seen.append(("GET", self.path, headers, None))
        if self.headers.get("X-API-Key") != "kb_e2e_test_key":
            self._send(401, {"detail": "Invalid or revoked API key"})
            return
        path = self.path.split("?", 1)[0]
        if path == "/libraries":
            self._send(200, LIBRARIES)
        elif path == "/documents/4/chunks":
            self._send(200, CHUNKS)
        elif path == "/memories":
            self._send(200, MEMORIES)
        else:
            self._send(404, {"detail": "Not Found"})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        headers = {key.lower(): value for key, value in self.headers.items()}
        type(self).seen.append(("POST", self.path, headers, payload))
        if self.headers.get("X-API-Key") != "kb_e2e_test_key":
            self._send(401, {"detail": "Invalid or revoked API key"})
            return
        if self.path == "/queries":
            self._send(200, SEARCH_RESULT)
        elif self.path == "/queries/ask":
            self._send(200, ASK_RESULT)
        elif self.path == "/memories":
            self._send(201, MEMORY)
        elif self.path == "/memories/search":
            self._send(200, MEMORY_SEARCH_RESULT)
        else:
            self._send(404, {"detail": "Not Found"})


def test_subprocess_stdio_round_trip_against_real_http_server() -> None:
    _FakeKnowledgeApi.seen = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FakeKnowledgeApi)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
    env = {
        **os.environ,
        "KNOWLEDGE_API_URL": base_url,
        "KNOWLEDGE_API_KEY": "kb_e2e_test_key",
        "KNOWLEDGE_MCP_LOG_LEVEL": "WARNING",
    }
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18"},
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_libraries", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "search_knowledge",
                "arguments": {"query": "向量检索", "mode": "keyword"},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "ask_knowledge",
                "arguments": {"query": "配额用尽怎么办", "top_k": 2},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "get_document_chunks", "arguments": {"document_id": 4}},
        },
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "nope", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {
                "name": "save_memory",
                "arguments": {
                    "content": "向量库用 pgvector，不引入独立向量库。",
                    "scope": "knowledge",
                    "layer": "decision",
                    "tags": ["architecture"],
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {
                "name": "search_memory",
                "arguments": {"query": "向量库", "scope": "knowledge", "top_k": 3},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "list_memories", "arguments": {"scope": "knowledge"}},
        },
    ]
    stdin_text = "\n".join(json.dumps(item, ensure_ascii=False) for item in requests) + "\n"
    try:
        completed = subprocess.run(
            [sys.executable, str(SCRIPT)],
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            env=env,
            check=False,
        )
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)

    assert completed.returncode == 0, completed.stderr
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    assert len(lines) == 10, completed.stdout
    responses = {item["id"]: item for item in (json.loads(line) for line in lines)}
    assert sorted(responses) == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert responses[1]["result"]["protocolVersion"] == "2025-06-18"
    assert responses[2]["result"]["tools"][0]["name"] == "list_libraries"
    assert json.loads(responses[3]["result"]["content"][0]["text"]) == LIBRARIES
    assert json.loads(responses[4]["result"]["content"][0]["text"]) == SEARCH_RESULT
    assert json.loads(responses[5]["result"]["content"][0]["text"]) == ASK_RESULT
    assert json.loads(responses[6]["result"]["content"][0]["text"]) == CHUNKS
    assert responses[7]["error"]["code"] == mcp_server.INVALID_PARAMS
    assert json.loads(responses[8]["result"]["content"][0]["text"]) == MEMORY
    assert json.loads(responses[9]["result"]["content"][0]["text"]) == MEMORY_SEARCH_RESULT
    assert json.loads(responses[10]["result"]["content"][0]["text"]) == MEMORIES

    # The MCP server really proxied to HTTP with the API key and preserved UTF-8.
    assert [(method, path) for method, path, _, _ in _FakeKnowledgeApi.seen] == [
        ("GET", "/libraries"),
        ("POST", "/queries"),
        ("POST", "/queries/ask"),
        ("GET", "/documents/4/chunks"),
        ("POST", "/memories"),
        ("POST", "/memories/search"),
        ("GET", "/memories?scope=knowledge"),
    ]
    assert all(
        headers.get("x-api-key") == "kb_e2e_test_key" for _, _, headers, _ in _FakeKnowledgeApi.seen
    )
    assert _FakeKnowledgeApi.seen[1][3] == {"q": "向量检索", "mode": "keyword"}
    assert _FakeKnowledgeApi.seen[2][3] == {"q": "配额用尽怎么办", "top_k": 2}
    assert _FakeKnowledgeApi.seen[4][3] == {
        "content": "向量库用 pgvector，不引入独立向量库。",
        "scope": "knowledge",
        "layer": "decision",
        "tags": ["architecture"],
    }
    assert _FakeKnowledgeApi.seen[5][3] == {"q": "向量库", "scope": "knowledge", "top_k": 3}
