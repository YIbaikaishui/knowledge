"""Tests for M3 Chat Memory: pure helpers, RRF core, and DB-backed /memories API."""

from datetime import datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import settings
from app.infrastructure.database import prepare_schema
from app.infrastructure.embeddings import EmbeddingError
from app.modules.memory.application import memory_service
from app.modules.memory.application.schemas import (
    derive_title,
    normalize_source_ref,
    normalize_tags,
    validate_tags,
)
from app.modules.query.application.fusion import RRF_K, RankedItem, fuse_rankings

PASSWORD = "supersecret123"
MEMORY_FIELDS = {
    "id",
    "scope",
    "layer",
    "title",
    "content",
    "tags",
    "source_ref",
    "created_at",
    "updated_at",
}


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    payload = {"email": email, "password": PASSWORD}
    await client.post("/auth/register", json=payload)
    login = await client.post("/auth/login", json=payload)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def create_memory(
    client: AsyncClient, headers: dict[str, str], content: str, **fields: object
) -> dict:
    response = await client.post("/memories", json={"content": content, **fields}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def counting_memory_embed(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Record every ``memory_service.embed_texts`` call while using the real provider."""
    calls: list[list[str]] = []
    original = memory_service.embed_texts

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        calls.append(list(texts))
        return await original(texts)

    monkeypatch.setattr(memory_service, "embed_texts", fake_embed_texts)
    return calls


# --------------------------------------------------------------------------- pure units


def test_derive_title_uses_first_non_empty_line_collapsed_and_capped() -> None:
    assert derive_title("\n   \n  第一行\t标题  内容 \n第二行") == "第一行 标题 内容"
    long_title = derive_title("x" * 260)
    assert len(long_title) == 200
    assert long_title == "x" * 200


def test_normalize_tags_splits_trims_dedupes_and_drops_empties() -> None:
    assert normalize_tags(["a, b", " a ", "", "  ", "b,c"]) == ["a", "b", "c"]
    assert normalize_tags([]) == []


def test_validate_tags_enforces_limits() -> None:
    assert validate_tags([f"t{index}" for index in range(20)]) == [
        f"t{index}" for index in range(20)
    ]
    with pytest.raises(ValueError, match="at most 20 tags"):
        validate_tags([f"t{index}" for index in range(21)])
    with pytest.raises(ValueError, match="at most 50 characters"):
        validate_tags(["x" * 51])
    with pytest.raises(ValueError, match="in total"):
        validate_tags([f"{index:02d}" + "x" * 48 for index in range(12)])


def test_normalize_source_ref_keeps_relative_posix_and_rejects_absolute_paths() -> None:
    assert normalize_source_ref(None) is None
    assert normalize_source_ref("   ") is None
    assert normalize_source_ref("codex\\session-42") == "codex/session-42"
    assert normalize_source_ref("./docs//a.md") == "docs/a.md"
    for bad in ("/etc/passwd", "C:\\Users\\me\\notes.md", "d:relative", "../secret", "a/../b"):
        with pytest.raises(ValueError):
            normalize_source_ref(bad)
    with pytest.raises(ValueError, match="NUL"):
        normalize_source_ref("a\x00b")


def test_fuse_rankings_rrf_formula_provenance_and_tie_break() -> None:
    ranks = fuse_rankings(
        [RankedItem(1, 0.9), RankedItem(2, 0.8)],
        [RankedItem(2, 0.95), RankedItem(3, 0.5)],
        top_k=3,
    )
    assert [rank.item_id for rank in ranks] == [2, 1, 3]
    both = ranks[0]
    assert both.rrf_score == pytest.approx(1 / (RRF_K + 2) + 1 / (RRF_K + 1))
    assert both.vector_rank == 2
    assert both.keyword_rank == 1
    assert both.vector_score == 0.8
    assert both.keyword_score == 0.95
    assert both.matched_by == ["vector", "keyword"]
    assert ranks[1].matched_by == ["vector"]
    assert ranks[1].keyword_rank is None
    assert ranks[2].matched_by == ["keyword"]
    assert ranks[2].vector_rank is None

    # Same RRF and same best rank -> item_id ascending; top_k truncates.
    tied = fuse_rankings(
        [RankedItem(2, 0.9), RankedItem(1, 0.8)],
        [RankedItem(1, 0.9), RankedItem(2, 0.8)],
        top_k=1,
    )
    assert [rank.item_id for rank in tied] == [1]
    assert fuse_rankings([], [], top_k=5) == []


# --------------------------------------------------------------------------- CRUD


async def test_create_memory_defaults_and_response_shape(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    content = "\n  网关配额上限是 1000 QPS。\n超限时返回 ERR_QUOTA_EXCEEDED。  "
    created = await create_memory(client, headers, content)

    assert set(created) == MEMORY_FIELDS
    assert "embedding" not in created
    assert isinstance(created["id"], int)
    assert created["scope"] == "global"
    assert created["layer"] == "fact"
    assert created["title"] == "网关配额上限是 1000 QPS。"
    assert created["content"] == "网关配额上限是 1000 QPS。\n超限时返回 ERR_QUOTA_EXCEEDED。"
    assert created["tags"] == []
    assert created["source_ref"] is None
    assert datetime.fromisoformat(created["created_at"])
    assert datetime.fromisoformat(created["updated_at"])

    fetched = await client.get(f"/memories/{created['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json() == created

    listing = await client.get("/memories", headers=headers)
    assert listing.status_code == 200
    assert listing.json() == [created]


async def test_create_memory_with_all_fields_and_normalization(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await create_memory(
        client,
        headers,
        "向量库用 pgvector，不引入独立向量库。",
        scope="  knowledge  ",
        layer="decision",
        title="  向量库选型  ",
        tags=["architecture, pgvector", "architecture", "  ", "决策"],
        source_ref="codex\\session-42",
    )
    assert created["scope"] == "knowledge"
    assert created["layer"] == "decision"
    assert created["title"] == "向量库选型"
    assert created["tags"] == ["architecture", "pgvector", "决策"]
    assert created["source_ref"] == "codex/session-42"

    # An explicit null/blank source_ref is stored as null; tags can be updated to [].
    plain = await create_memory(client, headers, "无来源的记忆", source_ref="   ")
    assert plain["source_ref"] is None


async def test_max_length_content_is_accepted_and_title_is_truncated(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await create_memory(client, headers, "x" * 8000)
    assert len(created["content"]) == 8000
    assert len(created["title"]) == 200
    assert created["title"] == "x" * 200


async def test_patch_memory_metadata_content_and_delete(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await create_memory(
        client,
        headers,
        "旧的正文：发布窗口是周三。",
        scope="knowledge",
        layer="fact",
        tags=["release"],
        source_ref="docs/release.md",
    )
    memory_id = created["id"]

    # Metadata-only edit: updated_at moves forward and fields change.
    patched = await client.patch(
        f"/memories/{memory_id}",
        json={
            "title": "发布窗口",
            "scope": "ops",
            "layer": "decision",
            "tags": ["release", "窗口, 发布"],
            "source_ref": None,
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["title"] == "发布窗口"
    assert body["scope"] == "ops"
    assert body["layer"] == "decision"
    assert body["tags"] == ["release", "窗口", "发布"]
    assert body["source_ref"] is None
    assert body["content"] == created["content"]
    assert datetime.fromisoformat(body["updated_at"]) >= datetime.fromisoformat(
        created["updated_at"]
    )

    # Content edit re-embeds: a vector search with the new content is a near-exact match.
    new_content = "新的正文：发布窗口改为周四 20:00，ERR_RELEASE_FREEZE 期间禁止发布。"
    patched_content = await client.patch(
        f"/memories/{memory_id}", json={"content": new_content}, headers=headers
    )
    assert patched_content.status_code == 200, patched_content.text
    assert patched_content.json()["content"] == new_content
    vector = await client.post(
        "/memories/search",
        json={"q": new_content, "mode": "vector", "top_k": 3},
        headers=headers,
    )
    assert vector.status_code == 200, vector.text
    hit = vector.json()["items"][0]
    assert hit["id"] == memory_id
    assert hit["vector_score"] > 0.99
    assert hit["matched_by"] == ["vector"]
    assert hit["vector_rank"] == 1
    assert hit["keyword_rank"] is None
    assert hit["rrf_score"] is None
    assert hit["score"] == pytest.approx(hit["vector_score"])

    # source_ref can be set again, then the memory can be deleted.
    reset = await client.patch(
        f"/memories/{memory_id}", json={"source_ref": "chat/session-7"}, headers=headers
    )
    assert reset.json()["source_ref"] == "chat/session-7"

    deleted = await client.delete(f"/memories/{memory_id}", headers=headers)
    assert deleted.status_code == 204
    assert (await client.get(f"/memories/{memory_id}", headers=headers)).status_code == 404
    assert (await client.delete(f"/memories/{memory_id}", headers=headers)).status_code == 404
    assert (await client.get("/memories", headers=headers)).json() == []
    for mode in ("hybrid", "vector", "keyword"):
        search = await client.post(
            "/memories/search", json={"q": "ERR_RELEASE_FREEZE", "mode": mode}, headers=headers
        )
        assert search.status_code == 200
        assert search.json()["items"] == []


async def test_patch_reembeds_only_when_content_changes(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    calls = counting_memory_embed(monkeypatch)
    created = await create_memory(client, headers, "生产环境使用蓝绿部署。")
    memory_id = created["id"]
    assert calls == [["生产环境使用蓝绿部署。"]]

    title_only = await client.patch(
        f"/memories/{memory_id}", json={"title": "部署方式", "layer": "preference"}, headers=headers
    )
    assert title_only.status_code == 200
    assert len(calls) == 1  # metadata edit never embeds

    same_content = await client.patch(
        f"/memories/{memory_id}",
        json={"content": "  生产环境使用蓝绿部署。  "},
        headers=headers,
    )
    assert same_content.status_code == 200
    assert len(calls) == 1  # unchanged content never embeds

    changed = await client.patch(
        f"/memories/{memory_id}",
        json={"content": "生产环境使用灰度发布，先放量 5%。"},
        headers=headers,
    )
    assert changed.status_code == 200
    assert calls[-1] == ["生产环境使用灰度发布，先放量 5%。"]
    assert len(calls) == 2


async def test_list_orders_by_updated_at_then_id_and_supports_filters_and_paging(
    client: AsyncClient,
) -> None:
    headers = await auth_headers(client)
    first = await create_memory(client, headers, "记忆一", scope="knowledge", layer="fact")
    second = await create_memory(client, headers, "记忆二", scope="knowledge", layer="decision")
    third = await create_memory(client, headers, "记忆三", scope="global", layer="decision")
    fourth = await create_memory(client, headers, "记忆四", scope="ops", layer="preference")

    # Newest first (id descending when timestamps tie or are equal within a transaction).
    listed = await client.get("/memories", headers=headers)
    assert [item["id"] for item in listed.json()] == [
        fourth["id"],
        third["id"],
        second["id"],
        first["id"],
    ]
    assert all(set(item) == MEMORY_FIELDS for item in listed.json())

    # Updating the oldest memory moves it to the front.
    await client.patch(f"/memories/{first['id']}", json={"title": "记忆一（改）"}, headers=headers)
    reordered = await client.get("/memories", headers=headers)
    assert reordered.json()[0]["id"] == first["id"]

    by_scope = await client.get("/memories", params={"scope": "knowledge"}, headers=headers)
    assert {item["id"] for item in by_scope.json()} == {first["id"], second["id"]}

    by_layer = await client.get("/memories", params={"layer": "decision"}, headers=headers)
    assert {item["id"] for item in by_layer.json()} == {second["id"], third["id"]}

    combined = await client.get(
        "/memories", params={"scope": "knowledge", "layer": "decision"}, headers=headers
    )
    assert [item["id"] for item in combined.json()] == [second["id"]]

    # Blank scope means "no filter"; empty scope values never match anything.
    blank_scope = await client.get("/memories", params={"scope": "  "}, headers=headers)
    assert len(blank_scope.json()) == 4

    page = await client.get("/memories", params={"limit": 2, "offset": 1}, headers=headers)
    full = reordered.json()
    assert [item["id"] for item in page.json()] == [item["id"] for item in full[1:3]]

    beyond = await client.get("/memories", params={"offset": 99}, headers=headers)
    assert beyond.json() == []

    for params in ({"layer": "summary"}, {"limit": 0}, {"limit": 501}, {"offset": -1}):
        bad = await client.get("/memories", params=params, headers=headers)
        assert bad.status_code == 422, params


# --------------------------------------------------------------------------- search


async def test_search_hybrid_puts_exact_match_on_both_paths_first(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    code = "ERR_QUOTA_EXCEEDED"
    quota = await create_memory(
        client,
        headers,
        f"当配额用尽时网关返回 {code}，需要联系管理员提升配额。",
        title="配额故障",
    )
    await create_memory(client, headers, "番茄炒蛋需要先炒鸡蛋再加入番茄。")
    await create_memory(client, headers, "网络抖动时客户端应当重试，并记录请求编号。")

    hybrid = await client.post("/memories/search", json={"q": code, "top_k": 3}, headers=headers)
    assert hybrid.status_code == 200, hybrid.text
    body = hybrid.json()
    assert body["mode"] == "hybrid"
    first = body["items"][0]
    assert set(first) == MEMORY_FIELDS | {
        "score",
        "rrf_score",
        "vector_rank",
        "keyword_rank",
        "vector_score",
        "keyword_score",
        "matched_by",
    }
    assert "embedding" not in first
    assert first["id"] == quota["id"]
    assert first["title"] == quota["title"]
    assert first["matched_by"] == ["vector", "keyword"]
    assert first["keyword_rank"] == 1
    assert first["vector_rank"] is not None
    # Single ASCII term, whole-word hit (1.0 credit), one occurrence: 0.8 + 0.2 * 0.1.
    assert first["keyword_score"] == pytest.approx(0.82)
    assert first["vector_score"] is not None
    expected_rrf = 1 / (RRF_K + first["vector_rank"]) + 1 / (RRF_K + 1)
    assert first["rrf_score"] == pytest.approx(expected_rrf)
    assert first["score"] == pytest.approx(first["rrf_score"])

    keyword = await client.post(
        "/memories/search", json={"q": code, "top_k": 3, "mode": "keyword"}, headers=headers
    )
    assert keyword.status_code == 200, keyword.text
    keyword_body = keyword.json()
    assert keyword_body["mode"] == "keyword"
    assert [item["id"] for item in keyword_body["items"]] == [quota["id"]]
    hit = keyword_body["items"][0]
    assert hit["matched_by"] == ["keyword"]
    assert hit["keyword_rank"] == 1
    assert hit["vector_rank"] is None
    assert hit["rrf_score"] is None
    assert hit["vector_score"] is None
    assert hit["keyword_score"] == pytest.approx(0.82)
    assert hit["score"] == pytest.approx(0.82)


async def test_search_vector_mode_keeps_cosine_score_and_provenance(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    unique = "The purple mango telescope inverted quietly."
    target = await create_memory(client, headers, unique)
    await create_memory(client, headers, "Ordinary cooking instructions for rice.")

    response = await client.post(
        "/memories/search", json={"q": unique, "top_k": 3, "mode": "vector"}, headers=headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "vector"
    first = body["items"][0]
    assert first["id"] == target["id"]
    assert first["content"] == unique
    assert first["score"] > 0.99
    assert first["vector_score"] == pytest.approx(first["score"])
    assert first["vector_rank"] == 1
    assert first["keyword_rank"] is None
    assert first["rrf_score"] is None
    assert first["keyword_score"] is None
    assert first["matched_by"] == ["vector"]


async def test_search_keyword_matches_chinese_title_and_tags(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    target = await create_memory(
        client,
        headers,
        "生产环境发布前先做灰度验证。",
        title="部署偏好",
        tags=["蓝绿部署", "release"],
        layer="preference",
    )
    other = await create_memory(client, headers, "关键词检索适合精确匹配错误码。")

    by_title = await client.post(
        "/memories/search", json={"q": "部署偏好", "mode": "keyword"}, headers=headers
    )
    assert by_title.status_code == 200, by_title.text
    assert [item["id"] for item in by_title.json()["items"]] == [target["id"]]

    by_tag = await client.post(
        "/memories/search", json={"q": "蓝绿部署", "mode": "keyword"}, headers=headers
    )
    assert by_tag.status_code == 200, by_tag.text
    assert [item["id"] for item in by_tag.json()["items"]] == [target["id"]]
    # Haystack = title + content + tags: the 4-char CJK run yields 4 terms
    # (run + 3 bigrams), all hit in the tag; "部署" also hits the title -> 5 occurrences.
    assert by_tag.json()["items"][0]["keyword_score"] == pytest.approx(0.8 + 0.2 * 5 / 10)

    by_content = await client.post(
        "/memories/search", json={"q": "错误码", "mode": "keyword"}, headers=headers
    )
    assert [item["id"] for item in by_content.json()["items"]] == [other["id"]]

    # Punctuation-only keyword queries have no terms and simply return nothing.
    empty = await client.post(
        "/memories/search", json={"q": "？！…… ---", "mode": "keyword"}, headers=headers
    )
    assert empty.status_code == 200
    assert empty.json() == {"mode": "keyword", "items": []}


async def test_search_keyword_mode_never_calls_embedding(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    await create_memory(client, headers, "网关返回 ERR_QUOTA_EXCEEDED 时请提升配额。")

    async def fail_embed(texts: list[str]) -> list[list[float]]:
        raise AssertionError("keyword mode must not call the embedding provider")

    monkeypatch.setattr(memory_service, "embed_texts", fail_embed)

    response = await client.post(
        "/memories/search",
        json={"q": "ERR_QUOTA_EXCEEDED", "mode": "keyword"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["matched_by"] == ["keyword"]


async def test_search_filters_by_scope_and_layer_in_every_mode(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    shared = "deploy rollback checklist ERR_DEPLOY_ROLLBACK"
    knowledge_fact = await create_memory(client, headers, shared, scope="knowledge", layer="fact")
    knowledge_decision = await create_memory(
        client, headers, shared, scope="knowledge", layer="decision"
    )
    ops_fact = await create_memory(client, headers, shared, scope="ops", layer="fact")

    for mode in ("hybrid", "vector", "keyword"):
        by_scope = await client.post(
            "/memories/search",
            json={"q": shared, "scope": "knowledge", "mode": mode, "top_k": 10},
            headers=headers,
        )
        assert by_scope.status_code == 200, (mode, by_scope.text)
        assert {item["id"] for item in by_scope.json()["items"]} == {
            knowledge_fact["id"],
            knowledge_decision["id"],
        }, mode

        by_layer = await client.post(
            "/memories/search",
            json={"q": shared, "layer": "decision", "mode": mode, "top_k": 10},
            headers=headers,
        )
        assert [item["id"] for item in by_layer.json()["items"]] == [knowledge_decision["id"]], mode

        both = await client.post(
            "/memories/search",
            json={
                "q": shared,
                "scope": "knowledge",
                "layer": "fact",
                "mode": mode,
                "top_k": 10,
            },
            headers=headers,
        )
        assert [item["id"] for item in both.json()["items"]] == [knowledge_fact["id"]], mode

        limited = await client.post(
            "/memories/search",
            json={"q": shared, "scope": "knowledge", "mode": mode, "top_k": 1},
            headers=headers,
        )
        assert len(limited.json()["items"]) == 1, mode

        missing = await client.post(
            "/memories/search",
            json={"q": shared, "scope": "nope", "mode": mode},
            headers=headers,
        )
        assert missing.json()["items"] == [], mode

    # ops_fact is still reachable without filters.
    unfiltered = await client.post(
        "/memories/search",
        json={"q": "ERR_DEPLOY_ROLLBACK", "mode": "keyword", "top_k": 10},
        headers=headers,
    )
    assert {item["id"] for item in unfiltered.json()["items"]} == {
        knowledge_fact["id"],
        knowledge_decision["id"],
        ops_fact["id"],
    }


# --------------------------------------------------------------------------- isolation & auth


async def test_cross_user_access_is_404_and_search_is_isolated(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    secret = await create_memory(
        client, alice, "内部错误码 ERR_INTERNAL_SECRET 只对 alice 可见。", scope="knowledge"
    )
    bob = await auth_headers(client, "bob@example.com")

    assert (await client.get(f"/memories/{secret['id']}", headers=bob)).status_code == 404
    assert (
        await client.patch(f"/memories/{secret['id']}", json={"title": "x"}, headers=bob)
    ).status_code == 404
    assert (await client.delete(f"/memories/{secret['id']}", headers=bob)).status_code == 404
    assert (await client.get("/memories", headers=bob)).json() == []

    for mode in ("hybrid", "vector", "keyword"):
        search = await client.post(
            "/memories/search",
            json={"q": "ERR_INTERNAL_SECRET", "mode": mode},
            headers=bob,
        )
        assert search.status_code == 200
        assert search.json()["items"] == [], mode

    # Alice's memory is untouched and still searchable by her.
    still_there = await client.get(f"/memories/{secret['id']}", headers=alice)
    assert still_there.status_code == 200
    assert still_there.json()["title"] == secret["title"]
    alice_search = await client.post(
        "/memories/search", json={"q": "ERR_INTERNAL_SECRET", "mode": "keyword"}, headers=alice
    )
    assert [item["id"] for item in alice_search.json()["items"]] == [secret["id"]]

    # Bob can only see his own memories.
    bob_memory = await create_memory(client, bob, "bob 自己的记忆 ERR_INTERNAL_SECRET")
    bob_list = await client.get("/memories", headers=bob)
    assert [item["id"] for item in bob_list.json()] == [bob_memory["id"]]


async def test_api_key_can_read_and_write_memories_until_revoked(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    created_key = await client.post("/api-keys", json={"name": "Claude Code"}, headers=alice)
    assert created_key.status_code == 201
    key_body = created_key.json()
    api_headers = {"X-API-Key": key_body["key"]}

    created = await client.post(
        "/memories",
        json={"content": "通过 API Key 写入的决策 ERR_API_KEY_MEMORY", "layer": "decision"},
        headers=api_headers,
    )
    assert created.status_code == 201, created.text
    memory_id = created.json()["id"]

    listing = await client.get("/memories", headers=api_headers)
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()] == [memory_id]

    search = await client.post(
        "/memories/search", json={"q": "ERR_API_KEY_MEMORY", "mode": "hybrid"}, headers=api_headers
    )
    assert search.status_code == 200, search.text
    assert search.json()["items"][0]["id"] == memory_id

    # Bearer kb_... works the same way.
    bearer = {"Authorization": f"Bearer {key_body['key']}"}
    patched = await client.patch(
        f"/memories/{memory_id}", json={"title": "API Key 决策"}, headers=bearer
    )
    assert patched.status_code == 200
    assert patched.json()["title"] == "API Key 决策"

    # The memory belongs to the key's owner.
    alice_list = await client.get("/memories", headers=alice)
    assert [item["id"] for item in alice_list.json()] == [memory_id]
    bob = await auth_headers(client, "bob@example.com")
    assert (await client.get(f"/memories/{memory_id}", headers=bob)).status_code == 404

    # Revocation takes effect on the very next call.
    revoked = await client.delete(f"/api-keys/{key_body['id']}", headers=alice)
    assert revoked.status_code == 204
    for method, path, body in (
        ("GET", "/memories", None),
        ("POST", "/memories", {"content": "revoked"}),
        ("POST", "/memories/search", {"q": "ERR_API_KEY_MEMORY"}),
    ):
        response = await client.request(method, path, json=body, headers=api_headers)
        assert response.status_code == 401, (method, path)

    deleted = await client.delete(f"/memories/{memory_id}", headers=bearer)
    assert deleted.status_code == 401


async def test_unauthenticated_memory_requests_are_401(client: AsyncClient) -> None:
    for method, path, body in (
        ("GET", "/memories", None),
        ("POST", "/memories", {"content": "x"}),
        ("POST", "/memories/search", {"q": "x"}),
        ("GET", "/memories/1", None),
        ("PATCH", "/memories/1", {"title": "x"}),
        ("DELETE", "/memories/1", None),
    ):
        response = await client.request(method, path, json=body)
        assert response.status_code == 401, (method, path)


# --------------------------------------------------------------------------- failures


async def test_create_dimension_mismatch_returns_409_and_writes_nothing(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    monkeypatch.setattr(settings, "embedding_dimension", 8)
    response = await client.post("/memories", json={"content": "维度不匹配的记忆"}, headers=headers)
    assert response.status_code == 409, response.text
    assert "dimension" in response.json()["detail"].lower()
    assert (await client.get("/memories", headers=headers)).json() == []


async def test_patch_dimension_mismatch_returns_409_and_keeps_old_content_and_vector(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    original = "原始内容：发布窗口是周三。"
    created = await create_memory(client, headers, original)
    memory_id = created["id"]

    monkeypatch.setattr(settings, "embedding_dimension", 8)
    response = await client.patch(
        f"/memories/{memory_id}",
        json={"content": "新内容不应该被写入", "title": "也不应该改标题"},
        headers=headers,
    )
    assert response.status_code == 409, response.text
    assert "dimension" in response.json()["detail"].lower()

    unchanged = await client.get(f"/memories/{memory_id}", headers=headers)
    assert unchanged.json()["content"] == original
    assert unchanged.json()["title"] == created["title"]

    # Restore the real provider dimension: the old vector is still intact.
    monkeypatch.undo()
    vector = await client.post(
        "/memories/search", json={"q": original, "mode": "vector"}, headers=headers
    )
    assert vector.status_code == 200, vector.text
    assert vector.json()["items"][0]["id"] == memory_id
    assert vector.json()["items"][0]["vector_score"] > 0.99


async def test_embedding_failure_returns_502_without_writes(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)

    async def failing_embed(texts: list[str]) -> list[list[float]]:
        raise EmbeddingError("upstream embedding is down")

    monkeypatch.setattr(memory_service, "embed_texts", failing_embed)
    created = await client.post("/memories", json={"content": "写不进去的记忆"}, headers=headers)
    assert created.status_code == 502, created.text
    assert "upstream embedding is down" in created.json()["detail"]
    assert (await client.get("/memories", headers=headers)).json() == []

    # Hybrid and vector search need the embedder -> 502; keyword search does not -> 200.
    for mode in ("hybrid", "vector"):
        search = await client.post(
            "/memories/search", json={"q": "任何问题", "mode": mode}, headers=headers
        )
        assert search.status_code == 502, mode
        assert "upstream embedding is down" in search.json()["detail"]
    keyword = await client.post(
        "/memories/search", json={"q": "任何问题", "mode": "keyword"}, headers=headers
    )
    assert keyword.status_code == 200
    assert keyword.json() == {"mode": "keyword", "items": []}

    # A working provider stores the memory; a later failed content edit keeps the old state.
    monkeypatch.undo()
    original = "原始内容：先写成功。"
    memory = await create_memory(client, headers, original)
    monkeypatch.setattr(memory_service, "embed_texts", failing_embed)
    patched = await client.patch(
        f"/memories/{memory['id']}",
        json={"content": "失败的新内容", "title": "失败的新标题"},
        headers=headers,
    )
    assert patched.status_code == 502, patched.text
    unchanged = await client.get(f"/memories/{memory['id']}", headers=headers)
    assert unchanged.json()["content"] == original
    assert unchanged.json()["title"] == memory["title"]


async def test_search_dimension_mismatch_returns_502_but_keyword_still_works(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    memory = await create_memory(client, headers, "网关返回 ERR_QUOTA_EXCEEDED 时请提升配额。")

    monkeypatch.setattr(settings, "embedding_dimension", 8)
    for mode in ("hybrid", "vector"):
        search = await client.post(
            "/memories/search", json={"q": "ERR_QUOTA_EXCEEDED", "mode": mode}, headers=headers
        )
        assert search.status_code == 502, (mode, search.text)
        assert "dimension" in search.json()["detail"].lower()

    keyword = await client.post(
        "/memories/search", json={"q": "ERR_QUOTA_EXCEEDED", "mode": "keyword"}, headers=headers
    )
    assert keyword.status_code == 200, keyword.text
    assert [item["id"] for item in keyword.json()["items"]] == [memory["id"]]


# --------------------------------------------------------------------------- validation


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"content": ""},
        {"content": "   "},
        {"content": "x", "scope": ""},
        {"content": "x", "scope": "  "},
        {"content": "x", "scope": "s" * 101},
        {"content": "x", "layer": "summary"},
        {"content": "x", "layer": ""},
        {"content": "x", "title": "   "},
        {"content": "x", "title": "t" * 201},
        {"content": "x", "tags": "a,b"},
        {"content": "x", "tags": [1, 2]},
        {"content": "x", "tags": ["a" * 51]},
        {"content": "x", "tags": [f"t{i}" for i in range(21)]},
        {"content": "x", "source_ref": "/etc/passwd"},
        {"content": "x", "source_ref": "C:\\Users\\me\\notes.md"},
        {"content": "x", "source_ref": "../secret.txt"},
        {"content": "x", "source_ref": "a/../b.md"},
        {"content": "x" * 8001},
    ],
)
async def test_create_memory_validation_errors(client: AsyncClient, payload: dict) -> None:
    headers = await auth_headers(client)
    response = await client.post("/memories", json=payload, headers=headers)
    assert response.status_code == 422, (payload, response.text)
    assert (await client.get("/memories", headers=headers)).json() == []


@pytest.mark.parametrize(
    "payload",
    [
        {"q": ""},
        {"q": "   "},
        {"q": "x", "mode": "bm25"},
        {"q": "x", "mode": "HYBRID"},
        {"q": "x", "layer": "summary"},
        {"q": "x", "top_k": 0},
        {"q": "x", "top_k": 51},
        {"q": "x", "top_k": "abc"},
    ],
)
async def test_search_memory_validation_errors(client: AsyncClient, payload: dict) -> None:
    headers = await auth_headers(client)
    response = await client.post("/memories/search", json=payload, headers=headers)
    assert response.status_code == 422, (payload, response.text)


async def test_patch_memory_validation_errors(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    created = await create_memory(client, headers, "保持不变的记忆")
    for payload in (
        {"content": "   "},
        {"content": "x" * 8001},
        {"scope": ""},
        {"scope": "s" * 101},
        {"layer": "summary"},
        {"title": "   "},
        {"title": "t" * 201},
        {"tags": "a,b"},
        {"source_ref": "/abs/path"},
        {"source_ref": "C:\\local\\file.md"},
        {"source_ref": "../escape"},
    ):
        response = await client.patch(f"/memories/{created['id']}", json=payload, headers=headers)
        assert response.status_code == 422, (payload, response.text)
    unchanged = await client.get(f"/memories/{created['id']}", headers=headers)
    assert unchanged.json() == created


# --------------------------------------------------------------------------- schema


async def test_prepare_schema_is_idempotent_and_creates_memory_hnsw_index(
    db_engine: AsyncEngine,
) -> None:
    async with db_engine.begin() as conn:
        await prepare_schema(conn)
        await prepare_schema(conn)
        table = await conn.scalar(text("SELECT to_regclass('public.memories')"))
        assert table == "memories"
        indexes = {
            row[0]
            for row in await conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'memories'")
            )
        }
        assert "ix_memories_embedding_hnsw" in indexes
        assert "ix_memories_user_scope" in indexes
        assert "ix_memories_user_layer" in indexes
        assert "ix_memories_user_id" in indexes
