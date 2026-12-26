"""Tests for the M4 retrieval evaluation CLI (pure metrics, dataset schema, rendering)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.eval_cli import (
    CATEGORIES,
    DEFAULT_DATASET_PATH,
    HASH_DEMO_NOTICE,
    MAX_CONTENT_CHARS,
    DatasetError,
    build_diagnostics,
    build_report,
    category_counts,
    dedupe_ranked,
    evaluate_rankings,
    first_relevant_rank,
    focus_k,
    hit_rate_at_k,
    load_dataset,
    main,
    mean_metrics,
    metrics_for_query,
    mrr_at_k,
    ndcg_at_k,
    parse_ks,
    parse_modes,
    recall_at_k,
    render_markdown,
    top_k_docs,
    validate_dataset,
)

# --------------------------------------------------------------------------- metrics


def test_recall_at_k_counts_relevant_documents_only() -> None:
    ranked = ["c", "a", "d"]
    relevant = ["a", "b"]
    assert recall_at_k(ranked, relevant, 1) == 0.0
    assert recall_at_k(ranked, relevant, 2) == 0.5
    assert recall_at_k(ranked, relevant, 3) == 0.5
    # K deeper than the ranking cannot invent documents.
    assert recall_at_k(ranked, relevant, 10) == 0.5


def test_recall_at_k_reaches_one_when_every_relevant_document_is_in_top_k() -> None:
    assert recall_at_k(["x", "a", "b"], {"a", "b"}, 3) == 1.0


def test_hit_rate_at_k_is_binary() -> None:
    assert hit_rate_at_k(["a", "b"], {"c"}, 2) == 0.0
    assert hit_rate_at_k(["a", "b"], {"b"}, 2) == 1.0
    assert hit_rate_at_k(["a", "b"], {"b"}, 1) == 0.0


def test_first_relevant_rank_and_mrr() -> None:
    ranked = ["c", "a", "d", "b"]
    relevant = {"a", "b"}
    assert first_relevant_rank(ranked, relevant, 4) == 2
    assert mrr_at_k(ranked, relevant, 4) == pytest.approx(0.5)
    assert first_relevant_rank(ranked, relevant, 1) is None
    assert mrr_at_k(ranked, relevant, 1) == 0.0
    # A relevant document just outside the cutoff does not count.
    assert mrr_at_k(["c", "a"], {"a"}, 1) == 0.0


def test_mrr_uses_the_first_relevant_document() -> None:
    assert mrr_at_k(["a", "b"], {"a", "b"}, 5) == pytest.approx(1.0)
    assert mrr_at_k(["x", "y", "a"], {"a"}, 5) == pytest.approx(1 / 3)


def test_ndcg_at_k_matches_hand_computed_value() -> None:
    # relevant {a, b}; ranking [c, a, d] -> DCG = 1/log2(3), IDCG = 1 + 1/log2(3).
    expected = (1 / 1.5849625007211562) / (1 + 1 / 1.5849625007211562)
    assert ndcg_at_k(["c", "a", "d"], {"a", "b"}, 3) == pytest.approx(expected)
    assert ndcg_at_k(["a", "b"], {"a", "b"}, 2) == pytest.approx(1.0)


def test_ndcg_at_k_ideal_uses_min_relevant_and_k() -> None:
    # Three relevant docs but K=2: IDCG only spans two ideal positions.
    value = ndcg_at_k(["a", "b"], {"a", "b", "c"}, 2)
    assert value == pytest.approx(1.0)
    # One relevant doc found at rank 2 of K=2.
    value = ndcg_at_k(["x", "a"], {"a"}, 2)
    assert value == pytest.approx((1 / 1.5849625007211562) / 1.0)


def test_ndcg_is_between_zero_and_one() -> None:
    assert ndcg_at_k(["x", "y"], {"a"}, 5) == 0.0
    assert 0.0 <= ndcg_at_k(["a", "x", "y"], {"a", "b"}, 3) <= 1.0


def test_metrics_handle_empty_and_duplicate_rankings() -> None:
    assert recall_at_k([], {"a"}, 5) == 0.0
    assert hit_rate_at_k([], {"a"}, 5) == 0.0
    assert mrr_at_k([], {"a"}, 5) == 0.0
    assert ndcg_at_k([], {"a"}, 5) == 0.0
    # Duplicate ids keep only the first occurrence: the second 'a' does not
    # consume position 2, so 'b' lands at rank 2.
    assert dedupe_ranked(["a", "a", "b"]) == ["a", "b"]
    assert mrr_at_k(["x", "x", "b"], {"b"}, 5) == pytest.approx(0.5)


def test_invalid_k_and_empty_relevant_are_rejected() -> None:
    for bad_k in (0, -1):
        with pytest.raises(ValueError):
            recall_at_k(["a"], {"a"}, bad_k)
        with pytest.raises(ValueError):
            mrr_at_k(["a"], {"a"}, bad_k)
        with pytest.raises(ValueError):
            ndcg_at_k(["a"], {"a"}, bad_k)
    with pytest.raises(ValueError):
        recall_at_k(["a"], set(), 5)
    with pytest.raises(TypeError):
        recall_at_k(["a"], {"a"}, 1.5)  # type: ignore[arg-type]


def test_top_k_docs_dedupes_then_truncates() -> None:
    assert top_k_docs(["a", "a", "b", "c"], 2) == ["a", "b"]


def test_metrics_for_query_returns_every_metric_per_k() -> None:
    metrics = metrics_for_query(["a", "b"], {"b"}, [1, 3])
    assert set(metrics) == {"1", "3"}
    for key in ("1", "3"):
        assert set(metrics[key]) == {"recall", "hit_rate", "mrr", "ndcg"}
    assert metrics["1"]["recall"] == 0.0
    assert metrics["3"]["recall"] == 1.0


def test_mean_metrics_is_a_macro_average() -> None:
    per_query = [
        {"1": {"recall": 1.0, "hit_rate": 1.0, "mrr": 1.0, "ndcg": 1.0}},
        {"1": {"recall": 0.0, "hit_rate": 0.0, "mrr": 0.0, "ndcg": 0.0}},
    ]
    means = mean_metrics(per_query, [1])
    assert means["1"]["recall"] == pytest.approx(0.5)
    assert mean_metrics([], [1])["1"]["recall"] == 0.0


def test_focus_k_prefers_five() -> None:
    assert focus_k([1, 3, 5, 10]) == 5
    assert focus_k([1, 3]) == 3


# --------------------------------------------------------------------------- dataset


def load_repo_dataset() -> dict:
    data, path, digest = load_dataset(DEFAULT_DATASET_PATH)
    assert path.endswith("eval/dataset.json")
    assert len(digest) == 64
    return data


def test_repository_dataset_is_valid() -> None:
    data = load_repo_dataset()
    assert 12 <= len(data["documents"]) <= 18
    assert 25 <= len(data["queries"]) <= 35
    # Every document stays one chunk so document-level metrics are unambiguous.
    assert all(len(doc["content"].strip()) <= MAX_CONTENT_CHARS for doc in data["documents"])
    counts = category_counts(data["queries"])
    assert set(counts) == set(CATEGORIES)
    assert all(count > 0 for count in counts.values())


def test_validate_dataset_accepts_a_minimal_valid_dataset() -> None:
    documents = [
        {"id": f"doc-{index}", "title": f"T{index}", "content": f"content {index}"}
        for index in range(12)
    ]
    queries = [
        {
            "id": f"q{index:02d}",
            "q": f"question {index}",
            "category": "paraphrase",
            "relevant": ["doc-0"],
        }
        for index in range(25)
    ]
    for index, category in enumerate(CATEGORIES):
        queries[index]["category"] = category
        if category == "cross_doc":
            queries[index]["relevant"] = ["doc-0", "doc-1"]
    data = {"version": 1, "name": "tiny", "documents": documents, "queries": queries}
    assert validate_dataset(data) is data


def test_validate_dataset_rejects_bad_roots() -> None:
    with pytest.raises(DatasetError, match="JSON object"):
        validate_dataset([])
    with pytest.raises(DatasetError, match="version"):
        validate_dataset({"version": 2, "name": "x", "documents": [], "queries": []})
    with pytest.raises(DatasetError, match="name"):
        validate_dataset({"version": 1, "name": " ", "documents": [], "queries": []})


def _base_dataset() -> dict:
    documents = [
        {"id": f"doc-{index}", "title": f"T{index}", "content": f"content {index}"}
        for index in range(12)
    ]
    queries = [
        {
            "id": f"q{index:02d}",
            "q": f"question {index}",
            "category": CATEGORIES[index % len(CATEGORIES)],
            "relevant": ["doc-0", "doc-1"] if index % len(CATEGORIES) == 3 else ["doc-0"],
        }
        for index in range(25)
    ]
    return {"version": 1, "name": "tiny", "documents": documents, "queries": queries}


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d["documents"].pop(), "documents must contain 12-18"),
        (lambda d: d["queries"].pop(0), "queries must contain 25-35"),
        (lambda d: d["documents"][0].update(id="Bad ID"), "not a valid slug"),
        (lambda d: d["documents"].append(dict(d["documents"][0])), "duplicate document id"),
        (lambda d: d["documents"][0].update(content="x" * 501), "stays a single chunk"),
        (lambda d: d["queries"][0].update(category="unknown"), "category must be one of"),
        (lambda d: d["queries"][0].update(relevant=[]), "non-empty list"),
        (lambda d: d["queries"][0].update(relevant=["doc-0", "doc-0"]), "duplicates"),
        (lambda d: d["queries"][0].update(relevant=["nope"]), "unknown document"),
    ],
)
def test_validate_dataset_rejects_specific_problems(mutate, message: str) -> None:
    data = _base_dataset()
    mutate(data)
    with pytest.raises(DatasetError, match=message):
        validate_dataset(data)


def test_validate_dataset_requires_every_category() -> None:
    data = _base_dataset()
    for query in data["queries"]:
        if query["category"] == "keyword_cn":
            query["category"] = "paraphrase"
    with pytest.raises(DatasetError, match="every category"):
        validate_dataset(data)


def test_validate_dataset_requires_cross_doc_to_name_two_documents() -> None:
    data = _base_dataset()
    for query in data["queries"]:
        if query["category"] == "cross_doc":
            query["relevant"] = ["doc-0"]
    with pytest.raises(DatasetError, match="cross_doc"):
        validate_dataset(data)


def test_load_dataset_reports_missing_and_malformed_files(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="cannot read dataset"):
        load_dataset(tmp_path / "missing.json")
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(DatasetError, match="not valid UTF-8 JSON"):
        load_dataset(broken)


def test_load_dataset_keeps_external_absolute_paths_out_of_reports(tmp_path: Path) -> None:
    dataset = _base_dataset()
    external = tmp_path / "dataset.json"
    external.write_text(json.dumps(dataset), encoding="utf-8")
    _, path, _ = load_dataset(external)
    assert path == str(external)  # outside the repo: keep the path the caller gave


# --------------------------------------------------------------------------- evaluation


def _tiny_dataset() -> dict:
    return {
        "version": 1,
        "name": "tiny",
        "documents": [
            {"id": "a", "title": "A", "content": "alpha"},
            {"id": "b", "title": "B", "content": "beta"},
        ],
        "queries": [
            {"id": "q1", "q": "alpha", "category": "keyword_cn", "relevant": ["a"]},
            {"id": "q2", "q": "beta", "category": "paraphrase", "relevant": ["b"]},
        ],
    }


def test_evaluate_rankings_scores_overall_and_per_category() -> None:
    results = evaluate_rankings(_tiny_dataset(), {"q1": ["a"], "q2": ["a"]}, [1])
    assert results["overall"]["1"]["recall"] == pytest.approx(0.5)
    assert results["overall"]["1"]["mrr"] == pytest.approx(0.5)
    assert results["per_category"]["keyword_cn"]["queries"] == 1
    assert results["per_category"]["keyword_cn"]["metrics"]["1"]["recall"] == 1.0
    assert results["per_category"]["paraphrase"]["metrics"]["1"]["recall"] == 0.0
    assert results["queries"][1]["ranked"] == ["a"]
    assert results["queries"][1]["first_rank"] == {"1": None}
    # A query missing from the rankings scores zero rather than raising.
    missing = evaluate_rankings(_tiny_dataset(), {"q1": ["a"]}, [1])
    assert missing["queries"][1]["ranked"] == []
    assert missing["queries"][1]["first_rank"] == {"1": None}


def test_evaluate_rankings_dedupes_chunk_level_document_ids() -> None:
    results = evaluate_rankings(_tiny_dataset(), {"q1": ["b", "b", "a"], "q2": []}, [3])
    assert results["queries"][0]["ranked"] == ["b", "a"]
    assert results["queries"][0]["first_rank"]["3"] == 2


def test_build_diagnostics_flags_a_weaker_hybrid() -> None:
    modes = {
        "keyword": {"overall": {"1": {"mrr": 0.8}}},
        "vector": {"overall": {"1": {"mrr": 0.3}}},
        "hybrid": {"overall": {"1": {"mrr": 0.6}}},
    }
    rows = build_diagnostics(modes, [1])
    assert rows[0]["best_single_mode"] == "keyword"
    assert rows[0]["passed"] is False
    assert rows[0]["delta"] == pytest.approx(-0.2)
    assert build_diagnostics({"keyword": modes["keyword"]}, [1]) == []


def test_build_diagnostics_passes_when_hybrid_matches_the_best_single_path() -> None:
    modes = {
        "keyword": {"overall": {"1": {"mrr": 0.5}}},
        "vector": {"overall": {"1": {"mrr": 0.4}}},
        "hybrid": {"overall": {"1": {"mrr": 0.5}}},
    }
    assert build_diagnostics(modes, [1])[0]["passed"] is True


# --------------------------------------------------------------------------- rendering


def _report(provider: str = "hash") -> dict:
    dataset = _tiny_dataset()
    ranked = {"q1": ["a"], "q2": ["b"]}
    return build_report(
        dataset=dataset,
        dataset_path="eval/dataset.json",
        dataset_digest="0" * 64,
        embedding={"provider": provider, "model": "text-embedding-3-small", "dimension": 3},
        run_mode="direct",
        ks=[1, 5],
        top_k=5,
        ranked_by_mode={"keyword": ranked, "vector": ranked, "hybrid": ranked},
        environment={"public_rows_before": {"users": 1}},
        notes=["测试说明"],
    )


def test_render_markdown_includes_tables_and_honesty_notice_in_hash_mode() -> None:
    text = render_markdown(_report("hash"))
    assert "# 检索评测报告：tiny" in text
    assert "| K | 模式 | Recall@K | HitRate@K | MRR@K | NDCG@K |" in text
    assert "## 分类指标（K=5）" in text
    assert "## 逐条查询首命中名次（K=5" in text
    assert "| q1 | keyword_cn | alpha |" in text
    assert HASH_DEMO_NOTICE in text
    assert "不具备判定意义（hash）" in text
    assert "hash 模式未使用该模型" in text
    assert "测试说明" in text
    assert "`public_rows_before`：users=1" in text


def test_render_markdown_uses_the_real_embedding_notice_when_configured() -> None:
    text = render_markdown(_report("openai"))
    assert HASH_DEMO_NOTICE not in text
    assert "本报告使用真实 embedding 模型" in text
    assert "不具备判定意义（hash）" not in text
    assert "| PASS |" in text


def test_render_markdown_skips_diagnostics_when_hybrid_is_not_run() -> None:
    report = _report()
    report["modes"] = {"keyword": report["modes"]["keyword"]}
    report["diagnostics"] = []
    text = render_markdown(report)
    assert "跳过混合诊断" in text


def test_render_markdown_escapes_pipes_in_cells() -> None:
    report = _report()
    report["modes"]["keyword"]["queries"][0]["q"] = "a | b"
    text = render_markdown(report)
    assert "| q1 | keyword_cn | a \\| b |" in text


def test_report_marks_hash_mode_as_demo() -> None:
    assert _report("hash")["honesty"]["demo_mode"] is True
    assert _report("openai")["honesty"]["demo_mode"] is False


# --------------------------------------------------------------------------- CLI


def test_parse_modes_and_ks() -> None:
    assert parse_modes([]) == ["vector", "keyword", "hybrid"]
    assert parse_modes(["keyword,hybrid"]) == ["keyword", "hybrid"]
    with pytest.raises(ValueError, match="unknown mode"):
        parse_modes(["bm25"])
    assert parse_ks([]) == [1, 3, 5, 10]
    assert parse_ks(["10,1,1"]) == [1, 10]
    with pytest.raises(ValueError, match="K must be"):
        parse_ks(["0"])
    with pytest.raises(ValueError, match="invalid K"):
        parse_ks(["five"])


def test_main_rejects_a_bad_dataset_with_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"version": 1}), encoding="utf-8")
    assert main(["--dataset", str(bad), "--mode", "direct"]) == 2
    assert "error:" in capsys.readouterr().err


def test_main_rejects_bad_arguments_with_exit_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--modes", "bm25"]) == 2
    assert "unknown mode" in capsys.readouterr().err
    assert main(["--ks", "0"]) == 2


def test_main_http_mode_requires_an_api_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dataset = tmp_path / "dataset.json"
    dataset.write_text(json.dumps(_base_dataset()), encoding="utf-8")
    code = main(["--dataset", str(dataset), "--mode", "http"], env={})
    assert code == 1
    assert "KNOWLEDGE_API_KEY" in capsys.readouterr().err


def test_load_repo_dataset_fingerprint_is_stable() -> None:
    # The dataset digest is recorded in committed reports; keep it reproducible so
    # a docs/benchmarks update can be traced back to an exact dataset revision.
    _, path, digest = load_dataset(DEFAULT_DATASET_PATH)
    again = load_dataset(DEFAULT_DATASET_PATH)
    assert path == again[1] and digest == again[2]
    assert len(digest) == 64
