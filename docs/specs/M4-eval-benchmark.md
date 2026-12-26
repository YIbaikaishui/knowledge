# M4 规范：检索评测基准（Recall@K / MRR）

> 状态：已实施（SDD：本规范先于代码定稿，代码按本规范落地）。
> 关联：[ROADMAP.md](./ROADMAP.md) · [M1 规范](./M1-hybrid-apikey-mcp.md) · [M2 规范](./M2-doc-sync-cli.md) · [M3 规范](./M3-chat-memory.md) · [README.md](../../README.md)
> 基线：commit `3daac9d`（main）

## 1. 背景与目标

M1 让检索变成关键词 + 向量的混合召回，M2 / M3 把项目文档与协作记忆持续写入知识库。但"检索效果到底好不好"一直只有体感：

1. **无法回归**：调整切块参数、换 embedding 模型、改 RRF 常数，没有任何数字能说明变好还是变坏；
2. **无法解释**：面试或复盘时说"混合检索更好"，拿不出可复现的证据；
3. **基线缺失**：默认 `EMBEDDING_PROVIDER=hash` 是伪随机向量，若不标注清楚，很容易把噪声当语义能力。

M4 用一套小而有代表性的黄金数据集，把三种检索模式（`vector` / `keyword` / `hybrid`）放到同一把尺子上：

1. **纯函数指标**：`Recall@K`、`HitRate@K`、`MRR@K`、`NDCG@K`（二元相关性简化版），与数据库、网络完全解耦，可单测；
2. **两种运行方式**：`--mode direct` 在本地 PostgreSQL 的**临时 schema** 里走真实入库与检索链路；`--mode http` 通过 `KNOWLEDGE_API_URL` + `KNOWLEDGE_API_KEY` 对运行中的 API 跑同一套数据；
3. **可复现报告**：Markdown 表格与 `--json` 结构化输出，正面写清 `hash` 基线的含义。

## 2. 非目标（明确不做）

- 不做 LLM 生成质量评测（答案正确性、引用准确性、幻觉率）；M4 只评**检索排序**。
- 不做人工相关性分级（0/1/2/3 级标注），只用文档级二元标注（相关 / 不相关），NDCG 按二元增益计算。
- 不引入 `ranx`、`ir_measures`、`pytrec_eval` 等评测库，也不引入 pytest 之外的任何新依赖。
- 不接 CI 硬门禁：ROADMAP 里"hybrid MRR 不低于单路最优"在 `hash` 模式下**不具判定意义**，本规范把它落成报告中的**诊断结论**（PASS / FAIL + 解释），不产生 CI 退出码。
- 不做大规模语料评测、不做参数网格搜索、不做 A/B 分流；数据集只用于回归和讲解。
- 不改已有业务代码、接口与数据模型；不写数据库迁移。

## 3. 指标定义

评分粒度是**文档**而不是切片：同一条查询的命中列表先按 `document_id` 去重（保留首次出现的名次），再截断到 `K`。理由是一个文档可能被切成多块，同一文档占据多个 top-k 名额会虚高召回。

| 指标 | 定义 | 取值范围 |
| --- | --- | --- |
| `Recall@K` | 相关文档 ∩ top-K 的条数 ÷ 相关文档总数 | `[0, 1]` |
| `HitRate@K` | top-K 中命中至少一个相关文档则为 `1`，否则为 `0` | `{0, 1}` |
| `MRR@K` | `1 / rank`，`rank` 是 top-K 中**第一个**相关文档的名次（1 起）；未命中为 `0` | `[0, 1]` |
| `NDCG@K` | `DCG@K / IDCG@K`，二元增益：`DCG = Σ rel_i / log2(i + 1)`，`IDCG` 用 `min(相关文档数, K)` 个理想名次 | `[0, 1]` |

约定：

- `K ∈ {1, 3, 5, 10}`（CLI 可改），报告同时给出所有 `K`；跨查询聚合一律是**宏平均**（每条查询权重相同，按类别再平均）。
- 检索深度固定为 `max(K)`（默认 10），三种模式使用同一深度，保证可比。
- 边界情况：`K < 1` 抛 `ValueError`；`relevant` 为空抛 `ValueError`（没有答案的查询不参与评分，数据集校验阶段就拒绝）；命中列表为空时四项指标均为 `0`；重复 id 只按首次出现的名次计算。
- 示例：相关文档 `{A, B}`，命中顺序 `[C, A, D]`：
  - `Recall@1 = 0`，`Recall@3 = 1/2`；
  - `HitRate@1 = 0`，`HitRate@3 = 1`；
  - `MRR@3 = 1/2`；
  - `NDCG@3 = (1/log2(3)) / (1 + 1/log2(3)) ≈ 0.3869`。

## 4. 数据集格式（`eval/dataset.json`）

```json
{
  "version": 1,
  "name": "knowledge-retrieval-golden",
  "description": "……",
  "documents": [
    {
      "id": "api-rate-limit",
      "title": "API 限流与配额规范",
      "content": "……（≤ 500 字符，保证默认切块下只有一块）"
    }
  ],
  "queries": [
    {
      "id": "q01",
      "q": "ERR_QUOTA_EXCEEDED",
      "category": "exact_code",
      "relevant": ["api-rate-limit"],
      "note": "可选，标注理由"
    }
  ]
}
```

校验规则（`validate_dataset`，数据集不合格直接退出码 `2`）：

- `documents` 12–18 篇、`queries` 25–35 条；`id` 唯一，只允许 `[a-z0-9][a-z0-9._-]*`；`title` / `content` 非空；`content.strip()` ≤ 500 字符（与默认 `CHUNK_SIZE` 一致，保证一篇文档对应一个切片，指标不受多块文档干扰）。
- `category` 必须是 `exact_code` / `keyword_cn` / `paraphrase` / `cross_doc` 之一，且四类都至少有一条。
- `relevant` 非空、不重复，且每个 id 都存在于 `documents`；`cross_doc` 至少 2 个相关文档。

类别含义：

| 类别 | 含义 | 例子 |
| --- | --- | --- |
| `exact_code` | 精确错误码、配置项、函数名 | `ERR_QUOTA_EXCEEDED`、`normalize_source_path` |
| `keyword_cn` | 中文专有名词 / 术语 | `灰度发布`、`幂等补列`、`钉钉机器人` |
| `paraphrase` | 同义改写、自然语言问法 | "换了新的向量模型，输出长度不一样了，老数据怎么办？" |
| `cross_doc` | 多个文档共同回答 | "被限流返回 429 以后，客户端应该怎么退避？" → 限流规范 + 重试策略 |

## 5. 运行方式

### 5.1 `--mode direct`（默认）

```bash
uv run python src/app/eval_cli.py --mode direct
uv run python src/app/eval_cli.py --mode direct --json --output eval/latest.json
uv run python src/app/eval_cli.py --mode direct --modes keyword,hybrid --ks 1,5,10
```

- 连接 `DATABASE_URL`（默认 `postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge`），创建唯一命名的临时 schema `m4_eval_<12 位十六进制>`，用 `table.to_metadata(md, schema=...)` + `md.create_all` 在该 schema 内建表（**不调用** `prepare_schema`，避免其中未限定 schema 的 `ALTER TABLE` / `CREATE INDEX` 落到 `public`）。
- 临时 schema 内不建 HNSW 索引：十几篇文档做精确全表余弦扫描更准确也更快；正式环境的 HNSW 行为由 M1 的 DB 测试覆盖。
- 用真实链路入库：`DocumentService.create`（切块 + embedding）与 `QueryService.search`（`keyword` / `vector` / `hybrid`，RRF k=60 取自 `fusion.py`），因此测的是线上同一套代码。
- **清理保证**：无论成功、数据错误还是查询异常，`finally` 中都执行 `DROP SCHEMA IF EXISTS ... CASCADE`；丢弃前校验名字匹配 `^m4_eval_[0-9a-f]{12}$`，绝不 `DROP` 其他 schema。运行前后各取一次 `public.users / libraries / documents / chunks / memories / api_keys` 行数快照，写进报告元数据（只读，用于自证未污染业务数据；并发写入时该快照可能变化，仅作诊断）。
- 运行结束会列出仍存在的 `m4_eval_*` schema（并发运行或历史崩溃残留），只提示、不自动删除。

### 5.2 `--mode http`

```bash
KNOWLEDGE_API_URL=http://localhost:8000 KNOWLEDGE_API_KEY=kb_... \
  uv run python src/app/eval_cli.py --mode http
```

- `GET /health` 读取当前 embedding 配置；`POST /libraries` 建一个 `m4-eval-<时间戳>-<随机后缀>` 临时知识库；`POST /documents/sync` 以 `source_path = eval/<doc id>.md` 幂等入库；`GET /documents` 建立 `document_id → 数据集文档 id` 映射；`POST /queries` 按模式检索。
- 结束后 `DELETE /libraries/<id>`（除非 `--keep-library`，此时在 stderr 打印库名与 id）；不会写入默认知识库，也不碰该用户的其他数据。
- 传输层用标准库 `urllib.request`，零新增依赖；`kb_` 开头走 `X-API-Key`，其他值走 `Authorization: Bearer`（与 M1 / M2 一致）。

### 5.3 输出

- 默认打印 Markdown 报告（总体指标表、分类指标表、逐条查询首命中名次、混合诊断表）。
- `--json` 输出结构化结果（数据集指纹、embedding 元数据、每模式 `overall` / `per_category` / `queries`、诊断结论、诚实提示）。
- `--output PATH` 写入文件；`--url` / `--api-key` 覆盖环境变量（推荐用环境变量，避免密钥进入 shell 历史）。

## 6. 诚实原则（硬性）

- 报告元数据必须写明 `embedding_provider` / `embedding_model` / `embedding_dimension`。
- 当 provider 为 `hash` 时，Markdown 与 JSON 都必须带上固定提示：**"hash 演示模式仅代表伪随机向量基线，真实语义优势需在配置真实 embedding 后重跑同一命令复现"**，且报告标题与结论不得出现"语义检索提升 xx%"这类表述。
- 不得为了数字好看修改查询措辞或标注；发现问题只允许修正明显的标注错误（相关文档确实答非所问），并在报告里记录修改。
- 混合诊断（`hybrid MRR@K vs max(vector, keyword)`）在 `hash` 下标注为"不具备判定意义"；真实 embedding 下才作为回归信号。

## 7. 验收标准

1. 指标纯函数：`src/app/tests/test_eval_cli.py` 精确校验 `Recall@K` / `HitRate@K` / `MRR@K` / `NDCG@K` 的取值与边界（`K<=0`、空相关集、空命中、重复 id、超出 K 的相关文档）。
2. 数据集校验：仓内 `eval/dataset.json` 通过校验（12–18 篇 / 25–35 条 / 四类齐全 / 相关 id 均存在 / 单篇 ≤ 500 字符）；非法结构、未知类别、未知相关 id、重复 id、空相关集均被拒绝。
3. 报告渲染：Markdown 含总体指标表与分类表；`hash` 下含诚实提示，非 `hash` 下不含；JSON 含三种模式的完整指标与诊断。
4. 实跑基线：`uv run python src/app/eval_cli.py --mode direct` 在本机 PostgreSQL 上成功产出数字，结果落盘 `docs/benchmarks/retrieval-baseline.md`，并确认 `public` schema 行数快照前后一致、无 `m4_eval_*` 残留。
5. 全量回归：`uv run pytest`、`uv run ruff check`、`uv run ruff format --check` 全绿。

## 8. 风险与缓解

| 风险 | 缓解 |
| --- | --- |
| 数据集偏差（偏向某一类查询） | 四类分层统计；总体与分类都报告；查询数固定并在报告中写明 |
| `hash` 基线被误读为语义能力 | 报告强制标注；真实 embedding 重跑命令写进基线文档 |
| 评测污染业务数据 | 独立临时 schema / 临时知识库；`finally` 清理；前后行数快照 |
| 临时 schema 建表落到 `public` | 不使用 `prepare_schema`；schema 限定 `MetaData` 建表；丢弃前校验名字 |
| 数据集标注错误 | 只用文档级二元标注；`note` 字段记录理由；修正记录在报告中 |
