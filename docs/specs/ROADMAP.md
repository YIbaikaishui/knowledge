# 知识库架构路线图（对标 WeKnora / TencentDB-Agent-Memory）

> 状态：M1、M2、M3、M4 全部落地（分别见 [M1-hybrid-apikey-mcp.md](./M1-hybrid-apikey-mcp.md)、[M2-doc-sync-cli.md](./M2-doc-sync-cli.md)、[M3-chat-memory.md](./M3-chat-memory.md)、[M4-eval-benchmark.md](./M4-eval-benchmark.md)）。实测基线与取舍总结见 [retrieval-baseline.md](../benchmarks/retrieval-baseline.md) 与 [INTERVIEW.md](../INTERVIEW.md)。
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
│ Claude Code /    │ ◀────────────────────▶ │ src/app/mcp_server │  (M1/M3，纯 stdlib + httpx)
│ Codex / 其他宿主  │   initialize/tools/*   │ 7 个工具，纯 HTTP 代理│
└──────────────────┘                        └─────────┬──────────┘
                                                      │ HTTP + API Key
┌──────────────────┐    /api (Vite 代理)    ┌─────────▼──────────┐
│ Vue 3 控制台      │ ◀────────────────────▶ │ FastAPI (src/app)  │
│ Wiki / API Key   │   JWT Bearer           │ auth · library ·   │
│ Chat_Memory      │                        │ document · query   │
└──────────────────┘                        │ api_key · memory   │
                                            └─────────┬──────────┘
                                                      │ SQLAlchemy async
                                            ┌─────────▼──────────┐
                                            │ PostgreSQL 17      │
                                            │ pgvector (HNSW)    │
                                            │ chunks / api_keys  │
                                            │ memories (M3)      │
                                            └────────────────────┘

┌──────────────────────────── 旁路工具（纯标准库） ───────────────────────────┐
│ src/app/sync_cli.py  → POST /documents/sync（M2 增量同步）                   │
│ src/app/eval_cli.py  → 临时 schema / 临时知识库（M4 检索评测，跑完即删）       │
└─────────────────────────────────────────────────────────────────────────────┘
```

## 4. 四阶段路线图

| 阶段 | 主题 | 状态 | 一句话目标 |
| --- | --- | --- | --- |
| **M1** | Hybrid Search + API Key + MCP Server | **已落地** | 检索从"只有向量"升级为可解释的混合检索；外部 Agent 可以凭 API Key 通过 MCP 直接查知识库 |
| M2 | 项目文档增量同步 CLI | **已落地**（见 [M2-doc-sync-cli.md](./M2-doc-sync-cli.md)） | 一条命令把仓库里的文档/代码说明按内容哈希增量同步进知识库 |
| M3 | Chat Memory | **已落地**（见 [M3-chat-memory.md](./M3-chat-memory.md)） | 把项目偏好、决策与原子事实沉淀为可分层的记忆，复用混合检索，并通过 MCP 供编码 Agent 读写 |
| M4 | 评测基准 Recall@K & MRR | **已落地**（见 [M4-eval-benchmark.md](./M4-eval-benchmark.md)） | 用黄金查询集量化 vector / keyword / hybrid 三种模式，回归可度量 |

### M1 — Hybrid + API Key + MCP（已落地）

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

### M3 — Chat Memory（已落地）

> 实施契约以 [M3-chat-memory.md](./M3-chat-memory.md) 为准。以下是立项时的原始范围，落地时收敛为：独立 `memories` 表（不复用 `library_id` / `source_query_id`，也不做 `importance` / `last_accessed_at` / `expires_at`）；`kind: fact | preference | summary` 改为显式分层 `layer: raw | fact | preference | decision`（对应 L0 / L1 / L2）；本轮只提供手工 / HTTP / MCP 的分层写入与检索，不做 LLM 自动抽取、去重合并、访问衰减与过期清理；记忆不混入 `/queries`，而是通过 `/memories/search` 复用 M1 的关键词打分与 RRF 融合；MCP Server 新增 `save_memory` / `search_memory` / `list_memories`（共 7 个工具），前端 `Chat_Memory` 占位页替换为真页面。

- **目标**：把与 AI 的协作沉淀为可检索的分层记忆（项目偏好、决策、原子事实），让 Claude Code / Codex 能通过 MCP 读写，并与项目文档使用同一套混合检索思路。
- **落地范围**：
  - 新垂直切片 `modules/memory/`：`memories` 表（`user_id`、`scope`、`layer`、`title`、`content`、`tags`、`embedding`、`source_ref`、`created_at`、`updated_at`）+ HNSW 索引；`/memories` CRUD 与 `POST /memories/search`（`hybrid` / `vector` / `keyword`）；按 `user_id` 严格隔离，跨用户 404；
  - 分层：L0 `raw`（会话原文片段、引用）→ L1 `fact`（原子事实，默认）→ L2 `preference` / `decision`（跨会话稳定的偏好与决策）；
  - 检索：复用 `query` 模块的关键词 SQL 打分（haystack 为 `title + content + tags`）与 RRF（k=60）`fuse_rankings`，返回 `matched_by` / 名次 / `rrf_score`；`scope` / `layer` 过滤在两路召回前生效；
  - MCP：`save_memory`、`search_memory`、`list_memories` 三个工具；
  - 前端：`/chat-memory` 真页面（scope / layer 筛选、卡片增删改、检索弹窗展示「向量+关键词」来源标记）。
- **验收**：见 [M3-chat-memory.md](./M3-chat-memory.md) 第 8 节（DB 测试 `src/app/tests/test_memory.py`、MCP 离线测试 `test_mcp_server.py`、ego-browser 冒烟）。
- **风险**：记忆污染与隐私 → 仅本人可见、`source_ref` 可溯源、逐条可编辑删除；本轮不做自动抽取，避免模型幻觉写入。
- **后续增强（本轮不做）**：L0→L1 LLM 自动蒸馏、相似度去重、访问衰减与过期清理、记忆纳入 `/queries` 统一召回，以及把记忆检索纳入 M4 评测集（M4 目前只评文档检索）。

### M4 — 评测基准 Recall@K & MRR（已落地）

> 实施契约以 [M4-eval-benchmark.md](./M4-eval-benchmark.md) 为准。实测数字与读法见 [retrieval-baseline.md](../benchmarks/retrieval-baseline.md)。以下是立项时的原始范围，落地时收敛为：

- **数据集**：`eval/dataset.json`（17 篇 ≤ 500 字符短文档 + 30 条查询，四类 `exact_code` / `keyword_cn` / `paraphrase` / `cross_doc` 分层标注），文档级二元相关；替代原计划的 `docs/eval/golden.jsonl` 与 `app.eval.run` 模块路径。
- **指标**：`Recall@K`、`HitRate@K`、`MRR@K`、`NDCG@K`（二元相关性简化版），按 `mode ∈ {vector, keyword, hybrid}` 分别计算；评分前按文档去重，避免同文档多切片虚高召回。
- **命令**：`uv run python src/app/eval_cli.py`（`--mode direct` 临时 schema 走真实服务链路，跑完即删；`--mode http` 对运行中的 API 用临时知识库复评；`--json` / `--output` / `--modes` / `--ks`）。
- **回归**：`hybrid MRR ≥ max(vector, keyword)` 落地为报告中的**诊断结论**（PASS / FAIL + 解释），**不接 CI 硬门禁**——`hash` 演示模式下向量路是伪随机排序，该比较不具备判定意义；真实 embedding 下才作为回归信号。
- **诚实原则**：报告在 `hash` 下强制标注"伪随机向量基线，真实语义优势需配置真实 embedding 后重跑"。
- **测试**：`src/app/tests/test_eval_cli.py`（指标边界、数据集 schema、空结果、Markdown 渲染、CLI 退出码）。
- **明确不做**：LLM 作答质量评测、人工分级标注、引入评测库、参数网格搜索、CI 硬门禁、改动业务代码。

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
