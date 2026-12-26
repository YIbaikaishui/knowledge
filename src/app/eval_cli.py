#!/usr/bin/env python3
"""Retrieval evaluation CLI (M4): Recall@K / HitRate@K / MRR@K / NDCG@K.

Compares the three retrieval modes (``vector`` / ``keyword`` / ``hybrid``) on a
small golden dataset. Two runners:

- ``--mode direct`` (default): creates a uniquely named temporary PostgreSQL
  **schema**, builds the table set there with schema-qualified DDL, ingests the
  dataset through the real ``DocumentService`` and queries it through the real
  ``QueryService``. The schema is dropped in ``finally``; ``public`` (the
  business data) is never written. Requires ``DATABASE_URL`` and PostgreSQL with
  pgvector, the app's normal prerequisites.
- ``--mode http``: uses ``KNOWLEDGE_API_URL`` + ``KNOWLEDGE_API_KEY`` against a
  running API, creates a temporary library, syncs the dataset through
  ``POST /documents/sync``, queries it, and deletes the library afterwards.

The metric maths, dataset validation and Markdown rendering are pure functions,
so they are unit tested without a database. Run directly from a checkout::

    uv run python src/app/eval_cli.py --mode direct
    uv run python src/app/eval_cli.py --mode direct --json --output eval/latest.json

Honesty rule: under ``EMBEDDING_PROVIDER=hash`` the vectors are pseudo-random,
so every report says so explicitly. Do not read those numbers as semantic
quality; configure a real embedding provider and rerun the same command.

Exit codes: ``0`` success, ``1`` runtime / API error, ``2`` usage or dataset error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

DEFAULT_DATASET_PATH = Path(__file__).resolve().parents[2] / "eval" / "dataset.json"
DEFAULT_API_URL = "http://localhost:8000"
DEFAULT_TIMEOUT_SECONDS = 120.0
DEFAULT_KS: tuple[int, ...] = (1, 3, 5, 10)
DEFAULT_TOP_K = 10
MODES: tuple[str, ...] = ("vector", "keyword", "hybrid")
CATEGORIES: tuple[str, ...] = ("exact_code", "keyword_cn", "paraphrase", "cross_doc")

MIN_DOCUMENTS = 12
MAX_DOCUMENTS = 18
MIN_QUERIES = 25
MAX_QUERIES = 35
#: Default ``CHUNK_SIZE`` is 500, so a shorter document is exactly one chunk.
MAX_CONTENT_CHARS = 500
MAX_TOP_K = 50
#: The API's ``GET /documents`` page size ceiling.
MAX_DOCUMENT_PAGE = 500

EXIT_OK = 0
EXIT_RUNTIME_ERROR = 1
EXIT_USAGE_ERROR = 2

#: Fixed wording, required whenever the vector path uses the hash provider.
HASH_DEMO_NOTICE = (
    "hash 演示模式仅代表伪随机向量基线，真实语义优势需在配置真实 embedding 后重跑同一命令复现。"
)
REAL_EMBEDDING_NOTICE = "本报告使用真实 embedding 模型；数值会随模型、维度与语料变化，比较时请固定同一数据集与同一命令。"
DIAGNOSTIC_NOTE = (
    "混合诊断只比较 MRR：hybrid 低于单路最优时说明融合放大了噪声。"
    "在 hash 演示模式下向量路是伪随机排序，该结论不具备判定意义，仅供观察。"
)

_DOC_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_TEMP_SCHEMA_PATTERN = re.compile(r"^m4_eval_[0-9a-f]{12}$")
_SOURCE_PREFIX = "eval/"
_PUBLIC_TABLES: tuple[str, ...] = (
    "users",
    "libraries",
    "documents",
    "chunks",
    "memories",
    "api_keys",
)
_METRIC_NAMES: tuple[str, ...] = ("recall", "hit_rate", "mrr", "ndcg")


class EvalError(Exception):
    """Base error for the evaluation CLI."""


class DatasetError(EvalError):
    """The dataset file is missing, malformed, or violates the schema rules."""


class ApiError(EvalError):
    """The Knowledge API could not be reached or answered with an error."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _ensure_app_importable() -> None:
    """Allow ``python src/app/eval_cli.py`` to import the ``app`` package."""
    try:
        import app  # noqa: F401
    except ImportError:
        src = Path(__file__).resolve().parents[1]
        if str(src) not in sys.path:
            sys.path.insert(0, str(src))


# --------------------------------------------------------------------- metrics


def _checked_k(k: int) -> int:
    if isinstance(k, bool) or not isinstance(k, int):
        raise TypeError(f"k must be an integer, got {type(k).__name__}")
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    return k


def _checked_relevant(relevant: Collection[str]) -> set[str]:
    resolved = set(relevant)
    if not resolved:
        raise ValueError("relevant must not be empty")
    return resolved


def dedupe_ranked(ranked: Iterable[str]) -> list[str]:
    """Collapse a ranked id list to first occurrences (document-level evaluation).

    One document can own several retrieved chunks; counting it more than once
    would inflate recall and shift the first relevant rank.
    """
    seen: set[str] = set()
    unique: list[str] = []
    for item in ranked:
        if item in seen:
            continue
        seen.add(item)
        unique.append(item)
    return unique


def top_k_docs(ranked: Sequence[str], k: int) -> list[str]:
    """Deduplicated ranked ids truncated to ``k``."""
    return dedupe_ranked(ranked)[: _checked_k(k)]


def recall_at_k(ranked: Sequence[str], relevant: Collection[str], k: int) -> float:
    """``|relevant ∩ top-K| / |relevant|``."""
    rel = _checked_relevant(relevant)
    return len(set(top_k_docs(ranked, k)) & rel) / len(rel)


def hit_rate_at_k(ranked: Sequence[str], relevant: Collection[str], k: int) -> float:
    """``1.0`` when at least one relevant document appears in the top ``K``."""
    rel = _checked_relevant(relevant)
    return 1.0 if set(top_k_docs(ranked, k)) & rel else 0.0


def first_relevant_rank(ranked: Sequence[str], relevant: Collection[str], k: int) -> int | None:
    """1-based rank of the first relevant document within the top ``K``."""
    rel = _checked_relevant(relevant)
    for rank, doc_id in enumerate(top_k_docs(ranked, k), start=1):
        if doc_id in rel:
            return rank
    return None


def mrr_at_k(ranked: Sequence[str], relevant: Collection[str], k: int) -> float:
    """Reciprocal rank of the first relevant document; ``0.0`` when none is found."""
    rank = first_relevant_rank(ranked, relevant, k)
    return 0.0 if rank is None else 1.0 / rank


def ndcg_at_k(ranked: Sequence[str], relevant: Collection[str], k: int) -> float:
    """Binary-relevance NDCG@K with ``rel_i ∈ {0, 1}`` and log2 discounting."""
    rel = _checked_relevant(relevant)
    depth = _checked_k(k)
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, doc_id in enumerate(top_k_docs(ranked, depth), start=1)
        if doc_id in rel
    )
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(len(rel), depth) + 1))
    return dcg / ideal if ideal else 0.0


def metrics_for_query(
    ranked: Sequence[str], relevant: Collection[str], ks: Sequence[int]
) -> dict[str, dict[str, float]]:
    """All four metrics for every ``k``, keyed by ``str(k)`` so JSON stays valid."""
    return {
        str(k): {
            "recall": recall_at_k(ranked, relevant, k),
            "hit_rate": hit_rate_at_k(ranked, relevant, k),
            "mrr": mrr_at_k(ranked, relevant, k),
            "ndcg": ndcg_at_k(ranked, relevant, k),
        }
        for k in ks
    }


def mean_metrics(
    per_query: Sequence[Mapping[str, dict[str, float]]], ks: Sequence[int]
) -> dict[str, dict[str, float]]:
    """Macro-average metric values across queries (each query weighs the same)."""
    if not per_query:
        return {str(k): dict.fromkeys(_METRIC_NAMES, 0.0) for k in ks}
    return {
        str(k): {
            name: sum(query[str(k)][name] for query in per_query) / len(per_query)
            for name in _METRIC_NAMES
        }
        for k in ks
    }


# --------------------------------------------------------------------- dataset


def _require_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DatasetError(f"{field} must be a non-empty string")
    return value


def validate_dataset(data: Any) -> dict[str, Any]:
    """Validate the golden dataset structure and return it unchanged.

    Raises :class:`DatasetError` with a specific message for the first problem,
    so a broken dataset never produces misleading numbers.
    """
    if not isinstance(data, dict):
        raise DatasetError("dataset root must be a JSON object")
    if data.get("version") != 1:
        raise DatasetError("dataset version must be 1")
    _require_str(data.get("name"), "name")

    documents = data.get("documents")
    queries = data.get("queries")
    if not isinstance(documents, list):
        raise DatasetError("documents must be a list")
    if not isinstance(queries, list):
        raise DatasetError("queries must be a list")
    if not MIN_DOCUMENTS <= len(documents) <= MAX_DOCUMENTS:
        raise DatasetError(
            f"documents must contain {MIN_DOCUMENTS}-{MAX_DOCUMENTS} items, got {len(documents)}"
        )
    if not MIN_QUERIES <= len(queries) <= MAX_QUERIES:
        raise DatasetError(
            f"queries must contain {MIN_QUERIES}-{MAX_QUERIES} items, got {len(queries)}"
        )

    doc_ids: set[str] = set()
    for index, document in enumerate(documents):
        if not isinstance(document, dict):
            raise DatasetError(f"documents[{index}] must be an object")
        doc_id = _require_str(document.get("id"), f"documents[{index}].id")
        if not _DOC_ID_PATTERN.match(doc_id):
            raise DatasetError(f"documents[{index}].id is not a valid slug: {doc_id!r}")
        if doc_id in doc_ids:
            raise DatasetError(f"duplicate document id: {doc_id}")
        doc_ids.add(doc_id)
        _require_str(document.get("title"), f"documents[{index}].title")
        content = _require_str(document.get("content"), f"documents[{index}].content")
        if len(content.strip()) > MAX_CONTENT_CHARS:
            raise DatasetError(
                f"documents[{index}] ({doc_id}) is {len(content.strip())} chars; keep every "
                f"document <= {MAX_CONTENT_CHARS} so it stays a single chunk"
            )

    query_ids: set[str] = set()
    seen_categories: set[str] = set()
    for index, query in enumerate(queries):
        if not isinstance(query, dict):
            raise DatasetError(f"queries[{index}] must be an object")
        query_id = _require_str(query.get("id"), f"queries[{index}].id")
        if not _DOC_ID_PATTERN.match(query_id):
            raise DatasetError(f"queries[{index}].id is not a valid slug: {query_id!r}")
        if query_id in query_ids:
            raise DatasetError(f"duplicate query id: {query_id}")
        query_ids.add(query_id)
        _require_str(query.get("q"), f"queries[{index}].q")
        category = query.get("category")
        if category not in CATEGORIES:
            raise DatasetError(
                f"queries[{index}].category must be one of {', '.join(CATEGORIES)}, got {category!r}"
            )
        seen_categories.add(str(category))
        relevant = query.get("relevant")
        if not isinstance(relevant, list) or not relevant:
            raise DatasetError(f"queries[{index}].relevant must be a non-empty list")
        if len(set(relevant)) != len(relevant):
            raise DatasetError(f"queries[{index}].relevant contains duplicates")
        for target in relevant:
            if not isinstance(target, str) or target not in doc_ids:
                raise DatasetError(
                    f"queries[{index}].relevant references unknown document: {target!r}"
                )
        if category == "cross_doc" and len(relevant) < 2:
            raise DatasetError(
                f"queries[{index}] is cross_doc but has fewer than 2 relevant documents"
            )

    missing = set(CATEGORIES) - seen_categories
    if missing:
        raise DatasetError(
            f"dataset must cover every category; missing: {', '.join(sorted(missing))}"
        )
    return data


REPO_ROOT = Path(__file__).resolve().parents[2]


def display_path(path: str | os.PathLike[str]) -> str:
    """Repo-relative POSIX path when the file lives inside the repo, else the path itself.

    Reports are committed, so they must not leak a local absolute path.
    """
    try:
        return Path(path).resolve().relative_to(REPO_ROOT).as_posix()
    except (OSError, ValueError):
        return str(path)


def load_dataset(path: str | os.PathLike[str]) -> tuple[dict[str, Any], str, str]:
    """Load, validate and fingerprint a dataset. Returns ``(data, display path, sha256)``."""
    dataset_path = Path(path)
    try:
        raw = dataset_path.read_bytes()
    except OSError as exc:
        raise DatasetError(f"cannot read dataset {dataset_path}: {exc}") from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise DatasetError(f"dataset is not valid UTF-8 JSON: {exc}") from exc
    validate_dataset(data)
    return data, display_path(dataset_path), hashlib.sha256(raw).hexdigest()


def category_counts(queries: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Number of queries per category, in canonical category order."""
    counts = {category: 0 for category in CATEGORIES}
    for query in queries:
        category = str(query["category"])
        counts[category] = counts.get(category, 0) + 1
    return counts


# --------------------------------------------------------------------- evaluation


def evaluate_rankings(
    dataset: Mapping[str, Any],
    ranked_by_query: Mapping[str, Sequence[str]],
    ks: Sequence[int],
) -> dict[str, Any]:
    """Score one mode: overall, per-category and per-query metric sections."""
    query_metrics: list[dict[str, dict[str, float]]] = []
    per_query: list[dict[str, Any]] = []
    by_category: dict[str, list[dict[str, dict[str, float]]]] = {
        category: [] for category in CATEGORIES
    }

    for query in dataset["queries"]:
        query_id = str(query["id"])
        relevant = list(query["relevant"])
        ranked = list(ranked_by_query.get(query_id, []))
        metrics = metrics_for_query(ranked, relevant, ks)
        query_metrics.append(metrics)
        by_category.setdefault(str(query["category"]), []).append(metrics)
        per_query.append(
            {
                "id": query_id,
                "q": query["q"],
                "category": query["category"],
                "relevant": relevant,
                "ranked": dedupe_ranked(ranked),
                "first_rank": {str(k): first_relevant_rank(ranked, relevant, k) for k in ks},
                "metrics": metrics,
            }
        )

    return {
        "overall": mean_metrics(query_metrics, ks),
        "per_category": {
            category: {"queries": len(values), "metrics": mean_metrics(values, ks)}
            for category, values in by_category.items()
            if values
        },
        "queries": per_query,
    }


def build_diagnostics(
    modes: Mapping[str, Mapping[str, Any]],
    ks: Sequence[int],
    *,
    hybrid: str = "hybrid",
) -> list[dict[str, Any]]:
    """Compare hybrid MRR@K against the best single path (diagnostic, not a gate)."""
    if hybrid not in modes:
        return []
    singles = [mode for mode in modes if mode != hybrid]
    if not singles:
        return []
    diagnostics: list[dict[str, Any]] = []
    for k in ks:
        key = str(k)
        hybrid_mrr = float(modes[hybrid]["overall"][key]["mrr"])
        best_mode = max(singles, key=lambda mode: float(modes[mode]["overall"][key]["mrr"]))
        best_mrr = float(modes[best_mode]["overall"][key]["mrr"])
        diagnostics.append(
            {
                "k": k,
                "hybrid_mrr": hybrid_mrr,
                "best_single_mode": best_mode,
                "best_single_mrr": best_mrr,
                "delta": hybrid_mrr - best_mrr,
                "passed": hybrid_mrr >= best_mrr - 1e-12,
            }
        )
    return diagnostics


def build_report(
    *,
    dataset: Mapping[str, Any],
    dataset_path: str,
    dataset_digest: str,
    embedding: Mapping[str, Any],
    run_mode: str,
    ks: Sequence[int],
    top_k: int,
    ranked_by_mode: Mapping[str, Mapping[str, Sequence[str]]],
    environment: Mapping[str, Any] | None = None,
    notes: Sequence[str] = (),
) -> dict[str, Any]:
    """Assemble the JSON report consumed by the Markdown renderer."""
    modes = {
        mode: evaluate_rankings(dataset, rankings, ks) for mode, rankings in ranked_by_mode.items()
    }
    demo_mode = str(embedding.get("provider", "")).strip().lower() == "hash"
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "run_mode": run_mode,
        "dataset": {
            "name": dataset.get("name"),
            "version": dataset.get("version"),
            "path": dataset_path,
            "sha256": dataset_digest,
            "documents": len(dataset["documents"]),
            "queries": len(dataset["queries"]),
            "categories": category_counts(dataset["queries"]),
        },
        "embedding": dict(embedding),
        "ks": list(ks),
        "top_k": top_k,
        "modes": modes,
        "diagnostics": build_diagnostics(modes, ks),
        "honesty": {
            "demo_mode": demo_mode,
            "notice": HASH_DEMO_NOTICE if demo_mode else REAL_EMBEDDING_NOTICE,
        },
        "environment": dict(environment or {}),
        "notes": list(notes),
    }


# --------------------------------------------------------------------- rendering


def _fmt(value: float) -> str:
    return f"{value:.4f}"


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def focus_k(ks: Sequence[int]) -> int:
    """K used for the per-category and per-query tables: 5 when present, else the middle."""
    if 5 in ks:
        return 5
    return list(ks)[len(ks) // 2]


def render_overall_table(report: Mapping[str, Any]) -> list[str]:
    lines = [
        "| K | 模式 | Recall@K | HitRate@K | MRR@K | NDCG@K |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for k in report["ks"]:
        key = str(k)
        for mode, detail in report["modes"].items():
            metrics = detail["overall"][key]
            lines.append(
                f"| {k} | {mode} | {_fmt(metrics['recall'])} | {_fmt(metrics['hit_rate'])} "
                f"| {_fmt(metrics['mrr'])} | {_fmt(metrics['ndcg'])} |"
            )
    return lines


def render_category_table(report: Mapping[str, Any]) -> list[str]:
    k = focus_k(report["ks"])
    key = str(k)
    modes = report["modes"]
    categories = list(modes[next(iter(modes))]["per_category"])
    lines = [
        f"| 类别 | 查询数 | 模式 | Recall@{k} | HitRate@{k} | MRR@{k} | NDCG@{k} |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for category in categories:
        for mode, mode_detail in modes.items():
            section = mode_detail["per_category"].get(category)
            if section is None:
                continue
            metrics = section["metrics"][key]
            lines.append(
                f"| {category} | {section['queries']} | {mode} | {_fmt(metrics['recall'])} "
                f"| {_fmt(metrics['hit_rate'])} | {_fmt(metrics['mrr'])} | {_fmt(metrics['ndcg'])} |"
            )
    return lines


def render_query_table(report: Mapping[str, Any]) -> list[str]:
    modes = list(report["modes"])
    k = focus_k(report["ks"])
    header = "| ID | 类别 | 查询 | " + " | ".join(f"{mode} 首命中@{k}" for mode in modes) + " |"
    lines = [header, "| --- | --- | --- | " + " | ".join("---" for _ in modes) + " |"]
    index = {
        mode: {item["id"]: item for item in detail["queries"]}
        for mode, detail in report["modes"].items()
    }
    for query in report["modes"][modes[0]]["queries"]:
        query_id = query["id"]
        cells = []
        for mode in modes:
            rank = index[mode][query_id]["first_rank"][str(k)]
            cells.append("—" if rank is None else str(rank))
        lines.append(
            f"| {query_id} | {query['category']} | {_cell(query['q'])} | "
            + " | ".join(cells)
            + " |"
        )
    return lines


def render_diagnostics(report: Mapping[str, Any]) -> list[str]:
    diagnostics = report.get("diagnostics") or []
    if not diagnostics:
        return ["（未同时运行 hybrid 与单路模式，跳过混合诊断。）"]
    demo = bool(report["honesty"]["demo_mode"])
    lines = [
        "| K | hybrid MRR@K | 单路最优 | 最优模式 | 差值 | 诊断结论 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in diagnostics:
        if demo:
            verdict = "不具备判定意义（hash）"
        else:
            verdict = "PASS" if row["passed"] else "FAIL"
        lines.append(
            f"| {row['k']} | {_fmt(row['hybrid_mrr'])} | {_fmt(row['best_single_mrr'])} "
            f"| {row['best_single_mode']} | {row['delta']:+.4f} | {verdict} |"
        )
    if demo:
        lines.append("")
        lines.append(
            "> hash 模式下向量路是伪随机排序，hybrid 相比 keyword 的差距反映的是噪声被平均进融合结果，"
            "不代表混合检索的真实能力；配置真实 embedding 后同一张表才有判定意义。"
        )
    return lines


def render_markdown(report: Mapping[str, Any]) -> str:
    """Render the human report: overall, per-category, per-query and diagnostics."""
    dataset = report["dataset"]
    embedding = report["embedding"]
    lines: list[str] = [f"# 检索评测报告：{dataset['name']}", ""]
    lines.append(f"- 生成时间（UTC）：`{report['generated_at']}`")
    lines.append(f"- 运行模式：`{report['run_mode']}`；检索模式：{', '.join(report['modes'])}")
    lines.append(
        f"- 数据集：`{dataset['path']}`（sha256 `{str(dataset['sha256'])[:12]}`，"
        f"{dataset['documents']} 篇文档 / {dataset['queries']} 条查询）"
    )
    lines.append(
        "- 分类分布："
        + "，".join(f"{category} {count}" for category, count in dataset["categories"].items())
    )
    if report["honesty"]["demo_mode"]:
        model_label = f"{embedding.get('model')}（hash 模式未使用该模型，仅显示配置值）"
    else:
        model_label = str(embedding.get("model"))
    lines.append(
        f"- Embedding：`provider={embedding.get('provider')}`、"
        f"`model={model_label}`、`dimension={embedding.get('dimension')}`"
    )
    lines.append(
        f"- K 取值：{', '.join(str(k) for k in report['ks'])}（检索深度 {report['top_k']}）"
    )
    lines.append("")
    lines.append("> **诚实声明**：" + str(report["honesty"]["notice"]))
    lines.append("")
    lines.append("## 总体指标")
    lines.append("")
    lines.extend(render_overall_table(report))
    lines.append("")
    lines.append(f"## 分类指标（K={focus_k(report['ks'])}）")
    lines.append("")
    lines.extend(render_category_table(report))
    lines.append("")
    lines.append(f"## 逐条查询首命中名次（K={focus_k(report['ks'])}，— 表示未命中）")
    lines.append("")
    lines.extend(render_query_table(report))
    lines.append("")
    lines.append("## 混合诊断（hybrid MRR vs 单路最优）")
    lines.append("")
    lines.extend(render_diagnostics(report))
    lines.append("")
    lines.append("> " + DIAGNOSTIC_NOTE)
    lines.append("")
    lines.append("## 复现方式")
    lines.append("")
    lines.append("```bash")
    if report["run_mode"] == "direct":
        lines.append("uv run python src/app/eval_cli.py --mode direct")
    else:
        lines.append("KNOWLEDGE_API_URL=http://localhost:8000 KNOWLEDGE_API_KEY=kb_... \\")
        lines.append("  uv run python src/app/eval_cli.py --mode http")
    lines.append("```")
    lines.append("")
    lines.append("真实语义评测（Ollama 示例，配好后重跑同一命令）：")
    lines.append("")
    lines.append("```dotenv")
    lines.append("EMBEDDING_PROVIDER=openai")
    lines.append("EMBEDDING_API_KEY=ollama")
    lines.append("EMBEDDING_BASE_URL=http://localhost:11434/v1")
    lines.append("EMBEDDING_MODEL=nomic-embed-text")
    lines.append("EMBEDDING_DIMENSION=768")
    lines.append("```")
    if report.get("notes"):
        lines.append("")
        lines.append("## 说明")
        lines.append("")
        lines.extend(f"- {_cell(note)}" for note in report["notes"])
    if report.get("environment"):
        lines.append("")
        lines.append("## 运行环境")
        lines.append("")
        for key, value in report["environment"].items():
            if isinstance(value, dict):
                rendered = "，".join(f"{name}={count}" for name, count in value.items())
            else:
                rendered = str(value)
            lines.append(f"- `{key}`：{_cell(rendered)}")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------- direct runner


def _table_counts(conn: Any) -> dict[str, int]:
    """Row counts of the business tables in ``public`` (diagnostic, read-only)."""
    from sqlalchemy import text

    counts: dict[str, int] = {}
    for table in _PUBLIC_TABLES:
        try:
            counts[table] = int(conn.scalar(text(f"SELECT count(*) FROM public.{table}")) or 0)
        except Exception:  # noqa: BLE001 - a missing table is diagnostic, not fatal
            counts[table] = -1
    return counts


async def run_direct(
    dataset: Mapping[str, Any],
    modes: Sequence[str],
    ks: Sequence[int],
    *,
    database_url: str,
    top_k: int,
) -> tuple[dict[str, dict[str, list[str]]], dict[str, Any], dict[str, Any], list[str]]:
    """Ingest + query the dataset inside a disposable PostgreSQL schema.

    Returns ``(ranked_by_mode, embedding, environment, notes)``. The temporary
    schema is dropped in ``finally`` even when ingest or retrieval raises, so a
    failed run never leaves tables or data behind.
    """
    from sqlalchemy import MetaData, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    # Importing the models registers every table on ``Base.metadata``; the document
    # models come in through ``DocumentService`` below.
    import app.modules.api_key.domain.model  # noqa: F401 - registers the api_keys table
    from app.core.config import settings
    from app.infrastructure.database import Base, attach_pgvector
    from app.modules.document.application.document_service import DocumentService
    from app.modules.document.application.schemas import DocumentCreate
    from app.modules.document.infrastructure.document_repository import SqlDocumentRepository
    from app.modules.library.domain.model import Library
    from app.modules.library.infrastructure.library_repository import SqlLibraryRepository
    from app.modules.query.application.query_service import QueryService
    from app.modules.query.application.schemas import QueryRequest
    from app.modules.query.infrastructure.chunk_repository import SqlChunkRepository
    from app.modules.user.domain.model import User
    from app.modules.user.infrastructure.user_repository import SqlUserRepository

    schema = f"m4_eval_{uuid.uuid4().hex[:12]}"
    if not _TEMP_SCHEMA_PATTERN.match(schema):  # pragma: no cover - defensive
        raise EvalError("internal error: refusing to create an unverified schema name")

    url = make_url(database_url)
    safe_url = url.render_as_string(hide_password=True)
    admin = create_async_engine(database_url)
    engine = None
    counts_before: dict[str, int] = {}
    ranked_by_mode: dict[str, dict[str, list[str]]] = {}
    notes = [
        (
            f"direct 模式在临时 schema `{schema}` 内建表并入库，结束后 `DROP SCHEMA ... CASCADE`；"
            "临时 schema 不建 HNSW 索引（十几篇文档的精确余弦扫描更准确），正式环境的 HNSW "
            "行为由 M1 的数据库测试覆盖。"
        ),
        "指标按文档去重后计算：同一文档的多个切片只保留首次出现的名次。",
    ]
    try:
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            try:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            except Exception as exc:  # noqa: BLE001 - an installed extension needs no privilege
                notes.append(f"跳过 CREATE EXTENSION vector（{exc}），使用已安装的扩展。")
            await conn.scalar(text("SELECT 'vector'::regtype"))
            try:
                counts_before = await conn.run_sync(_table_counts_sync)
            except Exception:  # noqa: BLE001
                counts_before = {}

        engine = create_async_engine(
            database_url,
            connect_args={"server_settings": {"search_path": f'"{schema}", public'}},
        )
        attach_pgvector(engine)
        metadata = MetaData()
        for table in Base.metadata.tables.values():
            table.to_metadata(metadata, schema=schema)
        async with engine.begin() as conn:
            await conn.run_sync(metadata.create_all)

        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            user = await SqlUserRepository(session).add(
                User(
                    email=f"m4-eval-{uuid.uuid4().hex[:8]}@example.invalid",
                    password_hash="-",
                    is_active=True,
                )
            )
            library = await SqlLibraryRepository(session).add(
                Library(user_id=user.id, name="M4 Eval", is_default=True)
            )
            document_service = DocumentService.from_repositories(
                SqlDocumentRepository(session), SqlLibraryRepository(session)
            )
            id_by_document: dict[int, str] = {}
            for document in dataset["documents"]:
                created = await document_service.create(
                    user.id,
                    DocumentCreate(
                        title=document["title"],
                        content=document["content"],
                        library_id=library.id,
                    ),
                )
                id_by_document[created.id] = str(document["id"])

            query_service = QueryService.from_repositories(
                SqlChunkRepository(session), SqlLibraryRepository(session)
            )
            for mode in modes:
                ranked: dict[str, list[str]] = {}
                for query in dataset["queries"]:
                    result = await query_service.search(
                        user.id,
                        QueryRequest(q=query["q"], library_id=library.id, top_k=top_k, mode=mode),
                    )
                    ranked[str(query["id"])] = [
                        id_by_document[hit.document_id]
                        for hit in result.items
                        if hit.document_id in id_by_document
                    ]
                ranked_by_mode[mode] = ranked

        embedding = {
            "provider": settings.embedding_provider,
            "model": settings.embedding_model,
            "dimension": settings.embedding_dimension,
        }
    finally:
        if engine is not None:
            await engine.dispose()
        try:
            async with admin.begin() as conn:
                if _TEMP_SCHEMA_PATTERN.match(schema) and schema != "public":
                    await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        finally:
            async with admin.begin() as conn:
                leftovers = [
                    str(row[0])
                    for row in await conn.execute(
                        text("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'm4\\_eval\\_%'")
                    )
                ]
                try:
                    counts_after = await conn.run_sync(_table_counts_sync)
                except Exception:  # noqa: BLE001
                    counts_after = {}
            await admin.dispose()

    if leftovers:
        notes.append(
            "检测到仍存在的临时 schema（可能是并发运行或历史崩溃残留，不会自动删除）："
            + "，".join(leftovers)
        )
    environment: dict[str, Any] = {
        "database": safe_url,
        "temp_schema": f"{schema}（已删除）",
        "public_rows_before": counts_before,
        "public_rows_after": counts_after,
    }
    if counts_before and counts_after and counts_before != counts_after:
        notes.append(
            "public 表行数在运行期间发生变化：可能是其他进程并发写入，不影响本次评测（临时 schema 隔离）。"
        )
    return ranked_by_mode, embedding, environment, notes


def _table_counts_sync(sync_conn: Any) -> dict[str, int]:
    return _table_counts(sync_conn)


# --------------------------------------------------------------------- HTTP runner


def _extract_detail(raw: bytes, fallback: str) -> str:
    """Pull a readable message out of a FastAPI error response."""
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        text = raw.decode("utf-8", errors="replace").strip()
        return text[:300] if text else fallback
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


class KnowledgeClient:
    """Minimal synchronous client for the endpoints the HTTP runner needs."""

    def __init__(self, base_url: str, api_key: str, *, timeout: float) -> None:
        self._base_url = (base_url or DEFAULT_API_URL).rstrip("/")
        self._api_key = (api_key or "").strip()
        if not self._api_key:
            raise EvalError(
                "KNOWLEDGE_API_KEY is not configured; pass --api-key or set KNOWLEDGE_API_KEY"
            )
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        if self._api_key.startswith("kb_"):
            return {"X-API-Key": self._api_key}
        return {"Authorization": f"Bearer {self._api_key}"}

    def request(self, method: str, path: str, payload: Mapping[str, Any] | None = None) -> Any:
        headers = {"Accept": "application/json", **self._headers()}
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        request = urllib.request.Request(
            f"{self._base_url}{path}", data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                status = int(getattr(response, "status", 200) or 200)
                raw = response.read()
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
            except OSError:
                body = b""
            raise ApiError(
                f"Knowledge API returned HTTP {exc.code}: {_extract_detail(body, str(exc))}",
                status_code=int(exc.code),
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise ApiError(f"cannot reach the Knowledge API at {self._base_url}: {reason}") from exc
        if status >= 400:  # pragma: no cover - urllib raises HTTPError first
            raise ApiError(f"Knowledge API returned HTTP {status}", status_code=status)
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ApiError("Knowledge API returned a non-JSON response") from exc

    def health(self) -> dict[str, Any]:
        body = self.request("GET", "/health")
        if not isinstance(body, dict):
            raise ApiError("Knowledge API returned an unexpected /health payload")
        return body

    def create_library(self, name: str) -> int:
        body = self.request("POST", "/libraries", {"name": name})
        if not isinstance(body, dict) or not isinstance(body.get("id"), int):
            raise ApiError("Knowledge API returned an unexpected library payload")
        return int(body["id"])

    def delete_library(self, library_id: int) -> None:
        self.request("DELETE", f"/libraries/{library_id}")

    def sync(self, library_id: int, files: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        body = self.request(
            "POST",
            "/documents/sync",
            {"library_id": library_id, "files": list(files), "prune": False, "dry_run": False},
        )
        if not isinstance(body, dict):
            raise ApiError("Knowledge API returned an unexpected sync payload")
        return body

    def list_documents(self, library_id: int) -> list[dict[str, Any]]:
        body = self.request(
            "GET",
            f"/documents?library_id={library_id}&limit={MAX_DOCUMENT_PAGE}",
        )
        if not isinstance(body, list):
            raise ApiError("Knowledge API returned an unexpected document list")
        return [item for item in body if isinstance(item, dict)]

    def query(self, library_id: int, q: str, mode: str, top_k: int) -> list[dict[str, Any]]:
        body = self.request(
            "POST",
            "/queries",
            {"q": q, "library_id": library_id, "top_k": top_k, "mode": mode},
        )
        if not isinstance(body, dict) or not isinstance(body.get("items"), list):
            raise ApiError("Knowledge API returned an unexpected query payload")
        return [item for item in body["items"] if isinstance(item, dict)]


def _source_path_for(doc_id: str) -> str:
    return f"{_SOURCE_PREFIX}{doc_id}.md"


def run_http(
    dataset: Mapping[str, Any],
    modes: Sequence[str],
    ks: Sequence[int],
    *,
    base_url: str,
    api_key: str,
    timeout: float,
    top_k: int,
    keep_library: bool,
    stderr: TextIO,
) -> tuple[dict[str, dict[str, list[str]]], dict[str, Any], dict[str, Any], list[str]]:
    """Ingest + query against a running API inside a disposable library."""
    client = KnowledgeClient(base_url, api_key, timeout=timeout)
    health = client.health()
    embedding = {
        "provider": health.get("embedding_provider"),
        "model": health.get("embedding_model"),
        "dimension": health.get("embedding_dimension"),
    }
    library_name = f"m4-eval-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    library_id = client.create_library(library_name)
    notes: list[str] = [
        (
            f"http 模式在临时知识库 `{library_name}`（id={library_id}）内同步数据集，"
            "结束后删除该知识库，不写入默认知识库。"
        ),
        "指标按文档去重后计算：同一文档的多个切片只保留首次出现的名次。",
    ]
    ranked_by_mode: dict[str, dict[str, list[str]]] = {}
    environment: dict[str, Any] = {
        "api_url": base_url,
        "library": f"{library_name}（id={library_id}）",
    }
    deleted = False
    try:
        files = [
            {
                "source_path": _source_path_for(str(document["id"])),
                "title": document["title"],
                "content": document["content"],
            }
            for document in dataset["documents"]
        ]
        summary = client.sync(library_id, files)
        added = summary.get("added")
        updated = summary.get("updated")
        skipped = summary.get("skipped")
        notes.append(f"入库结果：added={added} updated={updated} skipped={skipped}。")

        id_by_source = {
            str(item.get("source_path")): int(item["id"])
            for item in client.list_documents(library_id)
            if isinstance(item.get("id"), int) and item.get("source_path")
        }
        missing = [
            document["id"]
            for document in dataset["documents"]
            if _source_path_for(str(document["id"])) not in id_by_source
        ]
        if missing:
            raise EvalError(
                "the API did not return these synced documents; cannot map hits: "
                + ", ".join(missing)
            )
        id_by_document = {
            document_id: source.removeprefix(_SOURCE_PREFIX).removesuffix(".md")
            for source, document_id in id_by_source.items()
        }

        for mode in modes:
            ranked: dict[str, list[str]] = {}
            for query in dataset["queries"]:
                items = client.query(library_id, str(query["q"]), mode, top_k)
                ranked[str(query["id"])] = [
                    id_by_document[int(item["document_id"])]
                    for item in items
                    if isinstance(item.get("document_id"), int)
                    and int(item["document_id"]) in id_by_document
                ]
            ranked_by_mode[mode] = ranked
    finally:
        if not keep_library:
            try:
                client.delete_library(library_id)
                deleted = True
            except ApiError as exc:  # pragma: no cover - cleanup best effort
                stderr.write(f"warning: could not delete the temp library: {exc}\n")
    if keep_library:
        environment["library_kept"] = f"保留（--keep-library）：id={library_id}"
    else:
        environment["library_deleted"] = deleted
    return ranked_by_mode, embedding, environment, notes


# --------------------------------------------------------------------- CLI


def parse_modes(values: Sequence[str] | None) -> list[str]:
    """Parse ``--modes`` (comma separated or repeated) into a validated mode list."""
    if not values:
        return list(MODES)
    chosen: list[str] = []
    for raw in values:
        for token in str(raw).split(","):
            mode = token.strip().lower()
            if not mode:
                continue
            if mode not in MODES:
                raise ValueError(f"unknown mode: {token!r} (choose from {', '.join(MODES)})")
            if mode not in chosen:
                chosen.append(mode)
    if not chosen:
        raise ValueError("--modes needs at least one mode")
    return chosen


def parse_ks(values: Sequence[str] | None) -> list[int]:
    """Parse ``--ks`` into sorted unique positive integers."""
    if not values:
        return list(DEFAULT_KS)
    ks: list[int] = []
    for raw in values:
        for token in str(raw).split(","):
            item = token.strip()
            if not item:
                continue
            try:
                value = int(item)
            except ValueError as exc:
                raise ValueError(f"invalid K: {item!r}") from exc
            if value < 1:
                raise ValueError(f"K must be >= 1, got {value}")
            if value > MAX_TOP_K:
                raise ValueError(f"K must be <= {MAX_TOP_K}, got {value}")
            if value not in ks:
                ks.append(value)
    if not ks:
        raise ValueError("--ks needs at least one value")
    return sorted(ks)


def resolve_report_payload(report: Mapping[str, Any], *, as_json: bool) -> str:
    if as_json:
        return json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    return render_markdown(report)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eval_cli.py",
        description=(
            "Evaluate vector / keyword / hybrid retrieval on a golden dataset "
            "(Recall@K, HitRate@K, MRR@K, NDCG@K)."
        ),
    )
    parser.add_argument(
        "--dataset",
        default=str(DEFAULT_DATASET_PATH),
        help="Golden dataset JSON (default: eval/dataset.json)",
    )
    parser.add_argument(
        "--mode",
        choices=("direct", "http"),
        default="direct",
        help="direct: disposable PostgreSQL schema; http: a running API (default: direct)",
    )
    parser.add_argument(
        "--modes",
        action="append",
        default=[],
        metavar="MODE[,MODE...]",
        help="Retrieval modes to compare (default: vector,keyword,hybrid)",
    )
    parser.add_argument("--ks", action="append", default=[], metavar="K[,K...]", help="K values")
    parser.add_argument(
        "--json", dest="as_json", action="store_true", help="Print the JSON report instead"
    )
    parser.add_argument("--output", default=None, help="Also write the report to this file")
    parser.add_argument(
        "--database-url",
        default=None,
        help="direct only: PostgreSQL URL (default: DATABASE_URL or the app default)",
    )
    parser.add_argument(
        "--url",
        default=None,
        help="http only: API base URL (default: KNOWLEDGE_API_URL or http://localhost:8000)",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="http only: kb_... API key or JWT (default: KNOWLEDGE_API_KEY)",
    )
    parser.add_argument(
        "--keep-library",
        action="store_true",
        help="http only: keep the temporary library for inspection",
    )
    return parser


def _force_utf8(stream: TextIO) -> None:
    reconfigure = getattr(stream, "reconfigure", None)
    if callable(reconfigure):
        try:
            reconfigure(encoding="utf-8", errors="replace", newline="\n")
        except (ValueError, OSError):  # pragma: no cover - exotic stream wrappers
            pass


def _timeout_from_env(env: Mapping[str, str]) -> float:
    try:
        value = float(str(env.get("KNOWLEDGE_TIMEOUT_SECONDS", "")).strip())
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_TIMEOUT_SECONDS


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    env_map: Mapping[str, str] = os.environ if env is None else env
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    if stdout is None:
        _force_utf8(out)
    if stderr is None:
        _force_utf8(err)

    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else EXIT_USAGE_ERROR

    try:
        modes = parse_modes(args.modes)
        ks = parse_ks(args.ks)
    except ValueError as exc:
        err.write(f"error: {exc}\n")
        return EXIT_USAGE_ERROR
    top_k = max(ks)

    try:
        dataset, dataset_path, dataset_digest = load_dataset(args.dataset)
    except DatasetError as exc:
        err.write(f"error: {exc}\n")
        return EXIT_USAGE_ERROR

    try:
        if args.mode == "direct":
            _ensure_app_importable()
            import asyncio

            database_url = (
                args.database_url
                or str(env_map.get("DATABASE_URL", "")).strip()
                or os.environ.get("DATABASE_URL", "").strip()
            )
            if not database_url:
                from app.core.config import settings

                database_url = settings.database_url
            ranked_by_mode, embedding, environment, notes = asyncio.run(
                run_direct(
                    dataset,
                    modes,
                    ks,
                    database_url=database_url,
                    top_k=top_k,
                )
            )
        else:
            base_url = (args.url or env_map.get("KNOWLEDGE_API_URL", "")).strip()
            api_key = (
                args.api_key if args.api_key is not None else env_map.get("KNOWLEDGE_API_KEY", "")
            )
            ranked_by_mode, embedding, environment, notes = run_http(
                dataset,
                modes,
                ks,
                base_url=base_url or DEFAULT_API_URL,
                api_key=api_key,
                timeout=_timeout_from_env(env_map),
                top_k=top_k,
                keep_library=args.keep_library,
                stderr=err,
            )
    except DatasetError as exc:
        err.write(f"error: {exc}\n")
        return EXIT_USAGE_ERROR
    except (EvalError, ApiError) as exc:
        err.write(f"error: {exc}\n")
        return EXIT_RUNTIME_ERROR
    except Exception as exc:  # noqa: BLE001 - surface DB/provider failures as exit 1
        err.write(f"error: {type(exc).__name__}: {exc}\n")
        return EXIT_RUNTIME_ERROR

    report = build_report(
        dataset=dataset,
        dataset_path=dataset_path,
        dataset_digest=dataset_digest,
        embedding=embedding,
        run_mode=args.mode,
        ks=ks,
        top_k=top_k,
        ranked_by_mode=ranked_by_mode,
        environment=environment,
        notes=notes,
    )
    payload = resolve_report_payload(report, as_json=args.as_json)
    out.write(payload)
    if args.output:
        try:
            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(payload, encoding="utf-8")
        except OSError as exc:
            err.write(f"error: cannot write report to {args.output}: {exc}\n")
            return EXIT_RUNTIME_ERROR
        err.write(f"wrote {args.output}\n")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
