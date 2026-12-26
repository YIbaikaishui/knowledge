"""Tests for hybrid / vector / keyword retrieval (unit maths + DB-backed API)."""

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.modules.query.application import query_service
from app.modules.query.application.fusion import RRF_K, fuse_hybrid_hits, rrf_candidate_k
from app.modules.query.domain.keyword import extract_keyword_terms
from app.modules.query.domain.repository import ChunkMatch

PASSWORD = "supersecret123"


async def auth_headers(client: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    payload = {"email": email, "password": PASSWORD}
    await client.post("/auth/register", json=payload)
    login = await client.post("/auth/login", json=payload)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def ingest(client: AsyncClient, headers: dict[str, str], title: str, content: str) -> int:
    response = await client.post(
        "/documents", json={"title": title, "content": content}, headers=headers
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


# --------------------------------------------------------------------------- pure units


def test_extract_keyword_terms_mixed_chinese_and_english() -> None:
    terms = extract_keyword_terms("ERR_QUOTA_EXCEEDED 是什么？向量检索")
    by_text = {term.text: term.kind for term in terms}
    assert by_text["err_quota_exceeded"] == "ascii"
    assert by_text["向量检索"] == "cjk"
    assert by_text["向量"] == "cjk"
    assert by_text["量检"] == "cjk"
    assert by_text["检索"] == "cjk"


def test_extract_keyword_terms_drops_stopwords_and_single_ascii() -> None:
    terms = extract_keyword_terms("What is the error code for a C failure?")
    assert [term.text for term in terms] == ["what", "error", "code", "failure"]


def test_extract_keyword_terms_keeps_stopword_when_it_is_all_there_is() -> None:
    assert [term.text for term in extract_keyword_terms("the")] == ["the"]


def test_extract_keyword_terms_punctuation_only_is_empty() -> None:
    assert extract_keyword_terms("？！…… ---") == []


def test_extract_keyword_terms_is_capped() -> None:
    terms = extract_keyword_terms(" ".join(f"word{index:03d}" for index in range(100)))
    assert len(terms) == 32


def test_rrf_fusion_formula_ranks_and_provenance() -> None:
    vector = [
        ChunkMatch(1, 10, "A", 0, "a", 0.9),
        ChunkMatch(2, 11, "B", 0, "b", 0.8),
        ChunkMatch(3, 12, "C", 0, "c", 0.7),
    ]
    keyword = [
        ChunkMatch(2, 11, "B", 0, "b", 0.95),
        ChunkMatch(4, 13, "D", 0, "d", 0.5),
    ]

    hits = fuse_hybrid_hits(vector, keyword, top_k=3)

    # Chunk 2 is the only one found by both paths, so RRF puts it first.
    assert [hit.chunk_id for hit in hits] == [2, 1, 4]
    both = hits[0]
    assert both.rrf_score == pytest.approx(1 / (RRF_K + 2) + 1 / (RRF_K + 1))
    assert both.score == both.rrf_score
    assert both.vector_rank == 2
    assert both.keyword_rank == 1
    assert both.vector_score == 0.8
    assert both.keyword_score == 0.95
    assert both.matched_by == ["vector", "keyword"]

    vector_only = hits[1]
    assert vector_only.rrf_score == pytest.approx(1 / (RRF_K + 1))
    assert vector_only.vector_rank == 1
    assert vector_only.keyword_rank is None
    assert vector_only.keyword_score is None
    assert vector_only.matched_by == ["vector"]

    keyword_only = hits[2]
    assert keyword_only.rrf_score == pytest.approx(1 / (RRF_K + 2))
    assert keyword_only.vector_rank is None
    assert keyword_only.keyword_rank == 2
    assert keyword_only.matched_by == ["keyword"]


def test_rrf_fusion_double_path_beats_single_path_first_place() -> None:
    vector = [ChunkMatch(index, index, f"D{index}", 0, "x", 0.1) for index in range(1, 6)]
    keyword = [
        ChunkMatch(9, 9, "K", 0, "y", 0.9),
        ChunkMatch(8, 8, "K", 0, "y", 0.8),
        ChunkMatch(5, 5, "D5", 0, "x", 0.7),
    ]
    hits = fuse_hybrid_hits(vector, keyword, top_k=5)
    # Chunk 5: vector rank 5 + keyword rank 3 = 1/65 + 1/63 = 0.031257 > 1/61 = 0.016393.
    assert hits[0].chunk_id == 5
    assert hits[0].matched_by == ["vector", "keyword"]
    assert hits[0].rrf_score == pytest.approx(1 / 65 + 1 / 63)


def test_rrf_fusion_tie_breaks_on_better_rank_then_chunk_id() -> None:
    vector = [ChunkMatch(2, 20, "B", 0, "b", 0.9), ChunkMatch(1, 10, "A", 0, "a", 0.8)]
    keyword = [ChunkMatch(1, 10, "A", 0, "a", 0.9), ChunkMatch(2, 20, "B", 0, "b", 0.8)]
    hits = fuse_hybrid_hits(vector, keyword, top_k=2)
    # Same RRF and same best rank -> chunk_id ascending.
    assert [hit.chunk_id for hit in hits] == [1, 2]


def test_rrf_candidate_pool_bounds() -> None:
    assert rrf_candidate_k(1) == 20
    assert rrf_candidate_k(5) == 20
    assert rrf_candidate_k(10) == 40
    assert rrf_candidate_k(50) == 100


# --------------------------------------------------------------------------- DB-backed


async def test_keyword_and_hybrid_hit_exact_error_code(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    code = "ERR_QUOTA_EXCEEDED"
    quota_id = await ingest(
        client, headers, "故障排查", f"当配额用尽时网关返回 {code}，需要联系管理员提升配额。"
    )
    await ingest(client, headers, "烹饪", "番茄炒蛋需要先炒鸡蛋再加入番茄。")
    await ingest(client, headers, "网络", "网络抖动时客户端应当重试，并记录请求编号。")

    keyword = await client.post(
        "/queries", json={"q": code, "top_k": 3, "mode": "keyword"}, headers=headers
    )
    assert keyword.status_code == 200, keyword.text
    body = keyword.json()
    assert body["mode"] == "keyword"
    assert [item["document_id"] for item in body["items"]] == [quota_id]
    hit = body["items"][0]
    assert hit["matched_by"] == ["keyword"]
    assert hit["keyword_rank"] == 1
    assert hit["vector_rank"] is None
    assert hit["rrf_score"] is None
    assert hit["vector_score"] is None
    # Single ASCII term, whole-word hit (1.0 credit), one occurrence: 0.8 + 0.2 * 0.1.
    assert hit["keyword_score"] == pytest.approx(0.82)
    assert hit["score"] == pytest.approx(0.82)

    # Omitting mode uses the hybrid default: exact match is rank 1 on both paths.
    hybrid = await client.post("/queries", json={"q": code, "top_k": 3}, headers=headers)
    assert hybrid.status_code == 200, hybrid.text
    body = hybrid.json()
    assert body["mode"] == "hybrid"
    first = body["items"][0]
    assert first["document_id"] == quota_id
    assert first["matched_by"] == ["vector", "keyword"]
    assert first["keyword_rank"] == 1
    # The query is not the full chunk text, so the hash-provider vector rank is
    # arbitrary; the keyword rank-1 hit plus any vector rank still wins on RRF.
    assert first["vector_rank"] is not None
    assert first["keyword_score"] == pytest.approx(0.82)
    assert first["vector_score"] is not None
    expected_rrf = 1 / (RRF_K + first["vector_rank"]) + 1 / (RRF_K + 1)
    assert first["rrf_score"] == pytest.approx(expected_rrf)
    assert first["score"] == pytest.approx(first["rrf_score"])


async def test_keyword_mode_matches_chinese_proper_noun(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    target_id = await ingest(
        client,
        headers,
        "架构说明",
        "我们的混合检索采用向量检索与关键词检索两路召回，再用 RRF 融合排序。",
    )
    other_id = await ingest(client, headers, "其他", "关键词检索适合精确匹配错误码，但与向量无关。")
    await ingest(client, headers, "无关", "今天天气不错，适合散步。")

    response = await client.post(
        "/queries", json={"q": "向量检索", "top_k": 5, "mode": "keyword"}, headers=headers
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["document_id"] for item in items] == [target_id, other_id]
    # Target hits all four terms (whole run + 3 bigrams), 6 occurrences: 0.8 + 0.2 * 0.6.
    assert items[0]["keyword_score"] == pytest.approx(0.92)
    # Other only hits "向量" and "检索" (2 of 4 terms, 2 occurrences): 0.4 + 0.04.
    assert items[1]["keyword_score"] == pytest.approx(0.44)
    assert all(item["matched_by"] == ["keyword"] for item in items)
    assert [item["keyword_rank"] for item in items] == [1, 2]

    hybrid = await client.post("/queries", json={"q": "向量检索", "top_k": 5}, headers=headers)
    assert hybrid.status_code == 200, hybrid.text
    hits = hybrid.json()["items"]
    target = next(item for item in hits if item["document_id"] == target_id)
    assert target["keyword_rank"] == 1
    assert "keyword" in target["matched_by"]
    expected_rrf = 1 / (RRF_K + target["keyword_rank"])
    if target["vector_rank"] is not None:
        expected_rrf += 1 / (RRF_K + target["vector_rank"])
    assert target["rrf_score"] == pytest.approx(expected_rrf)


async def test_keyword_mode_ranks_whole_word_above_substring_only(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    whole_id = await ingest(client, headers, "Whole", "The cat sleeps on the mat.")
    partial_id = await ingest(
        client, headers, "Partial", "This category of category theory is hard."
    )

    response = await client.post(
        "/queries", json={"q": "cat", "top_k": 5, "mode": "keyword"}, headers=headers
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["document_id"] for item in items] == [whole_id, partial_id]
    # Whole word: 1.0 credit, 1 occurrence -> 0.82. Substring only: 0.5 credit, 2 -> 0.44.
    assert items[0]["keyword_score"] == pytest.approx(0.82)
    assert items[1]["keyword_score"] == pytest.approx(0.44)


async def test_keyword_mode_ranks_coverage_then_frequency(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    both_id = await ingest(client, headers, "Both", "quota exceeded")
    one_id = await ingest(client, headers, "One", "quota")

    response = await client.post(
        "/queries", json={"q": "quota exceeded", "top_k": 5, "mode": "keyword"}, headers=headers
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["document_id"] for item in items] == [both_id, one_id]
    # Both terms, 2 occurrences: 0.8 + 0.2 * 0.2 = 0.84. One of two terms: 0.4 + 0.02 = 0.42.
    assert items[0]["keyword_score"] == pytest.approx(0.84)
    assert items[1]["keyword_score"] == pytest.approx(0.42)


async def test_vector_mode_keeps_cosine_score_and_vector_provenance(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    unique = "The purple mango telescope inverted quietly."
    await ingest(client, headers, "Odd note", unique)
    await ingest(client, headers, "Other", "Ordinary cooking instructions for rice.")

    response = await client.post(
        "/queries", json={"q": unique, "top_k": 3, "mode": "vector"}, headers=headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "vector"
    first = body["items"][0]
    assert first["content"] == unique
    assert first["score"] > 0.99
    assert first["vector_score"] == pytest.approx(first["score"])
    assert first["vector_rank"] == 1
    assert first["keyword_rank"] is None
    assert first["rrf_score"] is None
    assert first["keyword_score"] is None
    assert first["matched_by"] == ["vector"]


async def test_hybrid_default_returns_rrf_and_matched_by(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    unique = "ERR_QUOTA_EXCEEDED happens when the gateway quota is exhausted."
    await ingest(client, headers, "Quota", unique)
    await ingest(client, headers, "Rice", "Ordinary cooking instructions for rice.")

    response = await client.post("/queries", json={"q": unique, "top_k": 3}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "hybrid"
    first, second = body["items"]
    assert first["content"] == unique
    assert first["matched_by"] == ["vector", "keyword"]
    assert first["vector_rank"] == 1
    assert first["keyword_rank"] == 1
    assert first["rrf_score"] == pytest.approx(2 / (RRF_K + 1))
    assert first["score"] == pytest.approx(first["rrf_score"])
    assert first["vector_score"] > 0.99
    assert 0 < first["keyword_score"] <= 1

    # The other chunk is only recalled by the vector path and scores 1/(k + 2).
    assert second["matched_by"] == ["vector"]
    assert second["vector_rank"] == 2
    assert second["keyword_rank"] is None
    assert second["rrf_score"] == pytest.approx(1 / (RRF_K + 2))


async def test_hybrid_puts_double_path_hit_above_single_path_hits(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    both_id = await ingest(client, headers, "Both", "deploy rollback checklist")
    # Shares some words with the query but not all, and is not identical to it.
    await ingest(client, headers, "Partial", "deploy notes for the weekly meeting")

    response = await client.post(
        "/queries", json={"q": "deploy rollback checklist", "top_k": 5}, headers=headers
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert items[0]["document_id"] == both_id
    assert items[0]["matched_by"] == ["vector", "keyword"]
    assert items[0]["rrf_score"] > items[1]["rrf_score"]


async def test_keyword_mode_does_not_call_embedding(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await auth_headers(client)
    await ingest(client, headers, "故障排查", "网关返回 ERR_QUOTA_EXCEEDED 时请提升配额。")

    async def fail_embed(text: str) -> list[float]:
        raise AssertionError("keyword mode must not call the embedding provider")

    monkeypatch.setattr(query_service, "embed_query", fail_embed)

    response = await client.post(
        "/queries", json={"q": "ERR_QUOTA_EXCEEDED", "mode": "keyword"}, headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["matched_by"] == ["keyword"]


async def test_keyword_mode_punctuation_only_query_returns_empty(client: AsyncClient) -> None:
    headers = await auth_headers(client)
    await ingest(client, headers, "Doc", "anything here")
    response = await client.post(
        "/queries", json={"q": "？！…… ---", "mode": "keyword"}, headers=headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "keyword"
    assert body["items"] == []


async def test_keyword_mode_respects_top_k_and_user_isolation(client: AsyncClient) -> None:
    alice = await auth_headers(client, "alice@example.com")
    for index in range(3):
        await ingest(client, alice, f"Doc {index}", f"quota note number {index}")

    limited = await client.post(
        "/queries", json={"q": "quota", "top_k": 2, "mode": "keyword"}, headers=alice
    )
    assert limited.status_code == 200
    assert len(limited.json()["items"]) == 2

    bob = await auth_headers(client, "bob@example.com")
    for mode in ("keyword", "hybrid", "vector"):
        response = await client.post("/queries", json={"q": "quota", "mode": mode}, headers=bob)
        assert response.status_code == 200
        assert response.json()["items"] == []


async def test_ask_accepts_mode_and_echoes_retrieval_mode(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "llm_api_key", "")
    headers = await auth_headers(client)
    await ingest(client, headers, "故障排查", "网关返回 ERR_QUOTA_EXCEEDED 时请提升配额。")
    await ingest(client, headers, "烹饪", "番茄炒蛋需要先炒鸡蛋。")

    keyword = await client.post(
        "/queries/ask", json={"q": "ERR_QUOTA_EXCEEDED", "mode": "keyword"}, headers=headers
    )
    assert keyword.status_code == 200, keyword.text
    body = keyword.json()
    assert body["mode"] == "retrieval_only"
    assert body["retrieval_mode"] == "keyword"
    assert body["hits"][0]["document_title"] == "故障排查"
    assert body["hits"][0]["matched_by"] == ["keyword"]
    assert body["hits"][0]["keyword_rank"] == 1
    assert body["notice"] and "LLM_API_KEY" in body["notice"]

    hybrid = await client.post("/queries/ask", json={"q": "ERR_QUOTA_EXCEEDED"}, headers=headers)
    assert hybrid.status_code == 200, hybrid.text
    body = hybrid.json()
    assert body["mode"] == "retrieval_only"
    assert body["retrieval_mode"] == "hybrid"
    assert body["hits"][0]["document_title"] == "故障排查"
    assert "keyword" in body["hits"][0]["matched_by"]
    assert body["hits"][0]["rrf_score"] is not None

    vector = await client.post(
        "/queries/ask", json={"q": "ERR_QUOTA_EXCEEDED", "mode": "vector"}, headers=headers
    )
    assert vector.status_code == 200, vector.text
    assert vector.json()["retrieval_mode"] == "vector"
    assert vector.json()["hits"][0]["matched_by"] == ["vector"]


@pytest.mark.parametrize(
    "payload",
    [
        {"q": "hello", "mode": "bm25"},
        {"q": "hello", "mode": ""},
        {"q": "hello", "mode": "HYBRID"},
    ],
)
async def test_invalid_mode_is_rejected(client: AsyncClient, payload: dict) -> None:
    headers = await auth_headers(client)
    for path in ("/queries", "/queries/ask"):
        response = await client.post(path, json=payload, headers=headers)
        assert response.status_code == 422
