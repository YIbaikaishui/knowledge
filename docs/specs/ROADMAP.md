# 知识库架构路线图（对标 WeKnora / TencentDB-Agent-Memory）

> 状态：M1、M2 已在本次迭代落地（分别见 [M1-hybrid-apikey-mcp.md](./M1-hybrid-apikey-mcp.md)、[M2-doc-sync-cli.md](./M2-doc-sync-cli.md)），M3–M4 为规划。
> 适用范围：`knowledge` 应用（FastAPI + PostgreSQL/pgvector + Vue 3）。

## 1. 背景与对标

`knowledge` 目前是一个可用的个人 RAG 应用：文档入库 → 切块 → 向量化 → 余弦检索 → 可选 LLM 带引用作答。
它能回答"意思相近"的问题，但在真实工程场景里有三个明显短板：

1. **只靠向量会漏精确命中**：错误码（`ERR_QUOTA_EXCEEDED`）、函数名、配置项、版本号、专有名词在 embedding 空间里区分度很低；
2. **没有机器可用的入口**：知识库只能通过网页和手写 HTTP 请求访问，Claude Code / Codex 这类编码 Agent 无法在写代码时直接"查一下项目知识"；
3. **没有凭据体系**：外部工具只能复用用户 JWT，无法按用途签发、审计、吊销。

两个对标项目给出了方向：

| 对标项目 | 公开定位 | 我们借鉴什么 |
| --- | --- | --- |
| [Tencent/WeKnora](https://github.com/Tencent/WeKnora) | 开源的企业级文档理解、语义检索与推理框架（RAG + Agent + Wiki），检索侧同时提供关键词、向量、知识图谱等多种召回 | **混合检索**：稠密向量与稀疏关键词两路召回，再融合排序；检索结果要能解释"为什么命中" |
| [TencentCloud/TencentDB-Agent-Memory](https://github.com/TencentCloud/tencentdb-agent-memory) | 面向 AI Agent 的团队级记忆中枢：把对话、文档、代码沉淀为可复用的记忆资产，强调分层记忆（短期/长期）与向量+全文+关系多路检索 | **记忆分层**：项目文档（静态长期记忆）、对话记忆（动态）、评测（记忆质量）分阶段建设，不把易变知识塞进模型权重 |

`knowledge` 不照搬它们的重型组件（多模态解析、知识图谱、独立向量库、记忆抽取管线），只吸收与当前体量匹配的架构决策，并在每个阶段给出可验证的验收标准。

## 2. 核心设计决策

### 2.1 Index（关键词/倒排）vs Semantic（稠密向量）的适用边界

| 维度 | 关键词 / 倒排索引（Sparse） | 语义向量（Dense） |
| --- | --- | --- |
| 匹配依据 | 字面词项、子串、词频 | 高维向量空间中的余弦相似度 |
| 强项 | 错误码、函数名、配置键、版本号、人名/产品名、引号内的精确短语、中文专有名词 | 同义改写、口语化提问、跨语言、拼写不完全一致、概念性提问 |
| 弱项 | 同义词/改写（"额度超限" ≠ "ERR_QUOTA_EXCEEDED"）、词形变化、跨语言 | 稀有 token / 长数字 ID / 下划线标识符区分度低；`hash` 演示模式下几乎只能原文命中 |
| 典型失败 | 用户换个说法就召回不到 | 用户贴一段报错，向量把"长得像"的无关文档排到前面 |
| 可解释性 | 高：命中了哪些词、出现几次一目了然 | 中：只能给出余弦分数 |
| 成本 | 低：PostgreSQL 表达式即可，无需额外引擎 | 中：需要 embedding 模型调用与 ANN 索引 |

**结论**：两者是互补而非替代关系。精确 token 交给关键词路，语义意图交给向量路，查询时两路并行召回、融合排序（Hybrid）。只选一路都会在某一类查询上系统性失败。

### 2.2 Hybrid + RRF 原理

两路检索的原始分数量纲完全不同：向量路是余弦相似度（约 `[-1, 1]`，`hash` 演示模式下甚至只有 0 或 1），关键词路是 `[0, 1]` 的覆盖率/词频加权分。直接把分数相加需要做分数校准（min-max、z-score），而校准参数会随语料漂移。

**Reciprocal Rank Fusion（RRF）** 只使用名次、不使用原始分数：

```
RRF(d) = Σ_{r ∈ {vector, keyword}} 1 / (k + rank_r(d))        k = 60
```

- `rank_r(d)` 是文档 `d` 在第 `r` 路结果中的名次（从 1 开始）；未出现在该路结果中则不计入。
- `k = 60` 来自 Cormack 等人的原始论文，作用是压平头部名次的差距，让"两路都排中游"的文档能超过"只在一路排第一"的文档。
- 不需要任何分数归一化，天然对异常分数鲁棒；计算是 `O(N)` 的哈希合并。
- 每一路只取候选池 `candidate_k = min(max(top_k * 4, 20), 100)` 条参与融合，最终取 `top_k`。

算例（`k = 60`，`top_k = 5` → 候选池 20）：

| 文档 | 向量名次 | 关键词名次 | RRF | 说明 |
| --- | --- | --- | --- | --- |
| A | 1 | 1 | `1/61 + 1/61 = 0.032787` | 两路都命中：精确 + 语义 |
| B | 2 | — | `1/62 = 0.016129` | 只有语义相关 |
| C | — | 2 | `1/62 = 0.016129` | 只有字面命中 |
| D | 5 | 3 | `1/65 + 1/63 = 0.031257` | 两路都在中上游，仍高于单路第一名 |

返回结果同时带出可解释字段：`rrf_score`、`vector_rank`、`keyword_rank`、`vector_score`、`keyword_score`、`matched_by`（`["vector"]` / `["keyword"]` / `["vector","keyword"]`），前端直接展示「向量+关键词」标记，面试讲解和线上排障都能一眼看清命中来源。

### 2.3 MCP vs API vs QLoR：为什么项目文档不进模型权重

> 这里的 **QLoR** 指 QLoRA 一类"用低秩适配把知识微调进模型权重"的参数化记忆方案。

| 方案 | 本质 | 知识更新 | 溯源/引用 | 权限与吊销 | 成本 |
| --- | --- | --- | --- | --- | --- |
| **MCP Server**（本次采用） | 给 Agent 的标准工具协议，运行时通过 HTTP 查知识库 | 实时：入库即可查 | 返回 `document_id` / `chunk_id` / `title` / `matched_by`，可逐条引用 | 每次请求携带 API Key，吊销立刻 401 | 极低：一个纯 Python 脚本 |
| **HTTP API**（本次采用，MCP 的底座） | 前后端、MCP、CLI 共用的唯一契约 | 实时 | 同上 | JWT + API Key，按 `user_id` 隔离 | 低：已有 FastAPI |
| **QLoR 微调** | 把文档"背"进模型权重（参数化记忆） | 每次改文档都要重新训练/换适配器 | 无法给出可靠出处，容易编造 | 无法按文档/用户做行级权限；删除文档无法"遗忘" | 高：GPU、数据管线、版本管理 |

**决策**：项目文档、代码说明、错误码这类**高频变化、需要引用、需要按用户隔离**的知识，一律放在数据库里，通过 MCP / HTTP API 在运行时检索；不训练、不微调、不把文档写进权重。QLoR 只适合"稳定行为/风格/领域语感"的塑造，不适合作为事实来源。MCP 负责让 Claude Code / Codex 以标准方式"挂载"知识库，API 负责鉴权、隔离与检索实现，两者是上下层关系而非二选一。

## 3. 架构总览

```
┌──────────────────┐   stdio JSON-RPC 2.0   ┌────────────────────┐
│ Claude Code /    │ ◀────────────────────▶ │ src/app/mcp_server │  (M1，纯 stdlib + httpx)
│ Codex / 其他宿主  │   initialize/tools/*   │ 4 个工具，纯 HTTP 代理│
└──────────────────┘                        └─────────┬──────────┘
                                                      │ HTTP + API Key
┌──────────────────┐    /api (Vite 代理)    ┌─────────▼──────────┐
│ Vue 3 控制台      │ ◀────────────────────▶ │ FastAPI (src/app)  │
│ Wiki / API Key   │   JWT Bearer           │ auth · library ·   │
└──────────────────┘                        │ document · query   │
                                            │ api_key (M1)       │
                                            └─────────┬──────────┘
                                                      │ SQLAlchemy async
                                            ┌─────────▼──────────┐
                                            │ PostgreSQL 17      │
                                            │ pgvector (HNSW)    │
                                            │ chunks / api_keys  │
                                            └────────────────────┘
```

## 4. 四阶段路线图

| 阶段 | 主题 | 状态 | 一句话目标 |
| --- | --- | --- | --- |
| **M1** | Hybrid Search + API Key + MCP Server | **本次落地** | 检索从"只有向量"升级为可解释的混合检索；外部 Agent 可以凭 API Key 通过 MCP 直接查知识库 |
| M2 | 项目文档增量同步 CLI | **已落地**（见 [M2-doc-sync-cli.md](./M2-doc-sync-cli.md)） | 一条命令把仓库里的文档/代码说明按内容哈希增量同步进知识库 |
| M3 | Chat Memory | 规划 | 把对话沉淀为可分层的记忆，与项目文档统一检索 |
| M4 | 评测集 Recall@K & MRR | 规划 | 用黄金查询集量化向量/关键词/混合三种模式，回归可度量 |

### M1 — Hybrid + API Key + MCP（本次落地）

- **范围**：`POST /queries`、`POST /queries/ask` 新增 `mode: hybrid | vector | keyword`（默认 `hybrid`）；Postgres 纯 SQL 参数化关键词打分；RRF(k=60) 融合与可解释字段；`api_keys` 模块（SHA-256 摘要、`kb_` 前缀、`Bearer` / `X-API-Key` 鉴权、吊销即时生效）；`src/app/mcp_server.py` 暴露 4 个工具；前端 API Key 页面与检索弹窗模式切换 + 命中来源标记。
- **验收**：见 M1 规范第 9 节；核心指标是"错误码/专有名词在 keyword 与 hybrid 下稳定命中"，"吊销后下一次请求立即 401"。
- **明确不做**：Alembic、Chat Memory、Skill、CodeGraph、QLoR 训练、外部搜索引擎（Elasticsearch 等）。

### M2 — 项目文档增量同步 CLI（已落地）

> 实施契约以 [M2-doc-sync-cli.md](./M2-doc-sync-cli.md) 为准。以下是立项时的原始范围，落地时收敛为：服务端 `POST /documents/sync` 统一比对 `content_hash`（替代逐文件 POST/PATCH/DELETE 编排与客户端 manifest 文件）；CLI 落在 `src/app/sync_cli.py`；默认扩展名为 `.txt/.md/.markdown/.json/.csv`（不含 `.rst` 与代码文件）；删除开关命名为 `--prune`（默认关闭）。

- **目标**：让"代码仓库 → 知识库"变成一条可重复执行的命令，而不是手工粘贴。
- **范围**：
  - 新增 `scripts/kb_sync.py`（或独立包入口 `python -m app.cli.sync`）：遍历指定目录的 `*.md` / `*.rst` / `*.txt` / 指定代码文件，按 `(相对路径, sha256)` 生成 manifest；
  - 新增/变更的文件 `POST /documents` 或 `PATCH /documents/{id}`，删除的文件调用 `DELETE /documents/{id}`；标题使用仓库相对路径，知识库按项目名创建；
  - 幂等：重复执行不产生重复文档；`--dry-run` 只打印差异；`--delete-missing` 显式开启删除；
  - 文档与仓库的映射表（manifest 文件放 `.knowledge-sync.json`，加入 `.gitignore` 可选项）。
- **验收**：同一目录连续同步两次，第二次 `created=0, updated=0, deleted=0`；修改一个文件只触发该文档重建向量；删除文件后知识库不再能检索到它；支持 `KNOWLEDGE_API_URL` + `KNOWLEDGE_API_KEY` 环境变量（复用 M1 的 API Key）。
- **风险**：大仓库首次全量入库耗时 → 分批 + 并发上限；误删 → 默认不删除，需显式开关。

### M3 — Chat Memory

- **目标**：把与 AI 的对话（问题、答案、引用、用户反馈）沉淀为可检索的记忆，与项目文档统一召回。
- **范围**：
  - 新垂直切片 `modules/memory/`：`memories` 表（`user_id`、`library_id?`、`kind: fact | preference | summary`、`content`、`embedding`、`source_query_id`、`importance`、`created_at`、`last_accessed_at`、`expires_at?`）；
  - 分层：会话内工作记忆（最近 N 轮原文）→ 会话摘要（LLM 压缩）→ 长期记忆（抽取出的稳定事实/偏好），对应前端 `Chat_Memory` 占位页；
  - 检索：与 `chunks` 共用混合检索思路（向量 + 关键词 + RRF），可按 `library_id` 过滤；
  - 生命周期：写入去重（相似度阈值）、访问衰减、过期清理、用户可手动删除。
- **验收**：同一会话追问能引用上文；跨会话能召回已沉淀的偏好；删除记忆后不可再检索；评测集（M4）纳入记忆类查询。
- **风险**：记忆污染与隐私 → 仅本人可见、可一键清空、抽取结果标注来源。

### M4 — 评测集 Recall@K & MRR

- **目标**：把"检索效果好不好"从感觉变成可回归的数字。
- **范围**：
  - `docs/eval/` 或 `src/app/eval/`：黄金查询集（查询、期望命中的 `document_id`/关键片段、语言、类型：精确词 / 语义改写 / 中英混合），至少覆盖错误码、专有名词、同义改写、跨语言四类；
  - 指标：`Recall@K`（K=1/3/5/10）、`MRR`、`nDCG@K`；按 `mode ∈ {vector, keyword, hybrid}` 分别计算并输出对比表；
  - 命令：`uv run python -m app.eval.run --dataset docs/eval/golden.jsonl --modes vector,keyword,hybrid`，输出 Markdown 报告；
  - 回归：固定数据集上 `hybrid` 的 MRR 不低于 `vector` 与 `keyword` 的较大值，否则 CI 失败；
  - 可复用 `hash` 演示模式跑离线基线，真实 embedding 下再跑语义子集。
- **验收**：报告能回答"混合检索比单路提升多少"；调整 `k`、权重或候选池时指标变化可复现。
- **风险**：数据集偏差 → 查询按类型分层统计；标注成本 → 先用 `document_id` 级弱标注。

## 5. 非目标（全阶段）

- 不引入 Elasticsearch / OpenSearch 等外部搜索引擎：当前体量下 PostgreSQL 表达式 + pgvector 足够，少一个运维组件。
- 不做 Alembic 迁移：表结构由启动时 `prepare_schema` / `create_all` 维护（新增表自动创建）。
- 不做多租户组织/团队权限：隔离边界仍是"用户拥有知识库"。
- 不做 QLoR/微调训练脚本：见 2.3。

## 6. 风险与演进

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 关键词路为纯 SQL 表达式，大库全表扫描 | 单库数十万 chunk 时延迟上升 | 先用 `library_id` 过滤 + 候选池；规模上来后再启用 `pg_trgm` GIN 索引或 `tsvector` 列（本机 PG17 已确认 `pg_trgm 1.6` 可创建） |
| 混合检索默认值改变了 `/queries` 的 `score` 语义 | 老调用方把 `score` 当余弦用会困惑 | 响应回显 `mode`，`vector_score` 单独给出；调用方需要余弦时显式传 `mode: "vector"` |
| API Key 泄露 | 他人以该用户身份读写知识库 | 只展示一次、仅存 SHA-256、页面只显示前缀、吊销立即 401、Key 管理接口只接受 JWT |
| MCP 宿主差异（Claude Code / Codex 版本） | 协议版本或启动命令不兼容 | `initialize` 协商版本；stdio 仅输出 JSON-RPC，日志走 stderr；README 给出两种宿主配置 |
