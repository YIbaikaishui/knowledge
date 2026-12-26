# knowledge 架构总览（面试讲解版）

> 代码：`src/app/`（FastAPI 后端 7,242 行）、`web/`（Vue 3 控制台）、`src/app/eval_cli.py`（评测 CLI）
> 规范：`docs/specs/M1`–`M4` · 路线图摘要：[`ROADMAP.md`](specs/ROADMAP.md) · 实测基线：[`benchmarks/retrieval-baseline.md`](benchmarks/retrieval-baseline.md)
> 本文所有数字来自本机实跑（`docs/benchmarks/retrieval-baseline.md`），**hash 演示模式**的结果都单独标注，不伪装成语义能力；真实 LLM 问答已用本机 Magpie 网关的 `opendesign/deepseek-v4.1-flash` 端到端实测（§4.3），真实 embedding 因本机暂无可用模型仍未采集。

## 1. 一句话定位

一个**跑得起来、讲得清楚**的个人/团队知识库：文档入库 → 切块 → 向量化 → 混合检索（关键词 + pgvector，RRF 融合）→ 可选 LLM 带引用作答；编码 Agent 可通过 MCP 直接挂载；项目文档可增量同步；协作记忆可分层沉淀；检索效果用**黄金数据集**量化回归。

它不是"又一个 RAG demo"，区别在于每一层都能回答三点：**为什么这么选、失败时怎样降级、怎么验证它真的更好**。

## 2. 整体架构

```
┌────────────────────────── 使用方 ──────────────────────────┐
│  Vue 3 控制台        Claude Code / Codex        CI / 人     │
│  Wiki · API Key      （MCP 宿主）                （CLI）     │
│  Chat_Memory                                               │
└───────┬──────────────────┬──────────────────────┬──────────┘
        │ /api (Vite 代理) │ stdio JSON-RPC 2.0   │ urllib
        │ JWT Bearer       │                      │
┌───────▼──────────────────▼──────┐    ┌──────────▼──────────┐
│ FastAPI（src/app/main.py）       │    │ mcp_server.py        │ 7 工具，纯 HTTP 代理
│  auth · user · api_key           │◀───│ sync_cli.py          │ 增量同步，纯标准库
│  library · document · query      │    │ eval_cli.py          │ Recall@K/MRR 评测
│  memory                          │    └─────────────────────┘
│  core/config · security          │
│  infrastructure/{db,embeddings,  │
│    vector, chunking, llm}        │
└───────────────┬──────────────────┘
                │ SQLAlchemy 2.x async + asyncpg
┌───────────────▼──────────────────┐
│ PostgreSQL 17 + pgvector         │
│ users · libraries · documents    │
│ chunks(vector + HNSW) · memories │
│ api_keys(SHA-256)                │
└──────────────────────────────────┘
```

**模块职责**（竖切 + 分层，每个域自带 `domain / application / infrastructure / api`）：

| 模块 | 职责 | 关键接口 |
| --- | --- | --- |
| `auth` | 注册 / 登录，签发 JWT | `POST /auth/register`、`/auth/login`、`GET /auth/me` |
| `user` | 账号自助读写（仅本人） | `GET/PATCH/DELETE /users`；`CurrentUser` / `CurrentJwtUser` 依赖在此 |
| `api_key` | 外部凭据签发、吊销、校验 | `POST/GET/DELETE /api-keys`（仅 JWT） |
| `library` | 知识库，用户的隔离边界 | `GET/POST/PATCH/DELETE /libraries` |
| `document` | 入库、上传、编辑、重建、增量同步 | `/documents*`，含 `/sync`、`/reindex` |
| `query` | 三路检索（hybrid/vector/keyword）+ 可选 LLM 作答 | `POST /queries`、`/queries/ask` |
| `memory` | 分层记忆 CRUD + 混合检索 | `/memories*` |
| `mcp_server.py` | stdio MCP，把后端 API 暴露给编码 Agent | 7 个工具 |
| `sync_cli.py` | 目录 → 知识库增量同步 | `python src/app/sync_cli.py DIR` |
| `eval_cli.py` | 黄金数据集评测 | `python src/app/eval_cli.py` |

**设计约束**：跨域只允许"上层服务依赖下层服务/端口"，`api/router.py` 是唯一把领域异常映射成 HTTP 状态码的地方；`domain/` 不含 I/O；`main.py` 显式 `include_router`，不用自动注册表（旧 fastgen 的自动注册已移除）。

## 3. 核心技术取舍

### 3.1 pgvector HNSW vs 独立向量库（Milvus / Qdrant）

**选了 pgvector。** 理由按重要性排序：

1. **规模匹配**：个人/团队知识库在百万 chunk 以内，HNSW 单机就能压住延迟；
2. **少一个组件**：事务、备份、权限、连接池、监控全复用 PostgreSQL，运维面不变，"向量库连不上"这类故障不存在；
3. **混合检索天然同库**：关键词打分是 PostgreSQL 表达式，向量与关键词结果在同一事务快照里融合（M1 的关键词路就是一段参数化 SQL，没有同步延迟与双写一致性）；
4. **元数据过滤简单**：`WHERE library_id = ? AND user_id = ?` 就是行级隔离，独立向量库要在 payload filter 里另建一套。

**什么时候该换**：向量规模到十亿级、需要独立扩缩容、跨地域多副本、或需要原生多路融合与稀疏向量（SPLADE）。到那天要做的是**双写 + 回灌 + 灰度对比**，而不是简单替换。这是面试里"为什么不用 XX"该给的答案——先讲匹配，再讲迁移路径。

### 3.2 Hybrid + RRF 原理

两路分数**量纲不同**：余弦在 `[-1,1]`，关键词分是 `[0,1]` 的覆盖率/词频加权；直接相加需要校准，而校准参数会随语料漂移。RRF 只看名次：

```
RRF(d) = Σ_{r ∈ {vector, keyword}} 1 / (60 + rank_r(d))     k = 60
```

- `k=60` 来自 Cormack et al. (2009)，作用是压平头部差距，让"两路都在中上游"的文档超过"只在一路第一"的文档；
- 每路取候选池 `min(max(top_k*4, 20), 100)`，最终取 `top_k`；
- 结果带 `matched_by` / `vector_rank` / `keyword_rank` / `rrf_score`，前端直接显示「向量+关键词」来源标记——**可解释性是排障和讲解的一半**。

**关键前提**（也是 M4 实测暴露的）：RRF 的鲁棒性建立在"每一路名次都有信息量"上。hash 演示模式下向量路是伪随机排序，两路融合反而把噪声平均进来，hybrid 低于纯 keyword（见 4.2）。这正是为什么"混合一定更好"必须用数据验证，而不是当作公理。

### 3.3 Index（关键词）vs Vector（语义）的适用边界

| 维度 | 关键词 / 倒排 | 稠密向量 |
| --- | --- | --- |
| 强项 | 错误码、函数名、配置键、版本号、中文专有名词、引号短语 | 同义改写、口语提问、跨语言、概念性问题 |
| 弱项 | 换个说法就漏 | 稀有 token、长 ID、下划线标识符区分度低 |
| 成本 | PostgreSQL 表达式，零额外组件 | embedding 调用 + ANN 索引 |

**结论**：互补而非替代。M4 数据支持这个判断：`exact_code` / `keyword_cn` 两类 keyword 的 Recall@5 是 1.00 / 0.92，而"同义改写"类在 hash 模式下两路都不行——真实 embedding 下指望的正是 paraphrase 类由向量路补上。

### 3.4 为什么用 MCP / RAG，而不是 QLoR 微调存项目文档

> QLoR 指 QLoRA 一类"把知识低秩适配进模型权重"的参数化记忆。

| 方案 | 知识更新 | 溯源 | 权限/吊销 | 成本 |
| --- | --- | --- | --- | --- |
| **MCP + 运行时检索**（本方案） | 入库即生效 | 返回 `document_id/chunk_id/matched_by` | 每次请求带 API Key，吊销即时 401 | 一个 Python 脚本 |
| QLoR 微调 | 每次改文档都要重训/换适配器 | 无法给出可靠出处，易编造 | 无法按文档/用户做行级权限，删除无法"遗忘" | GPU + 数据管线 + 版本管理 |

项目文档、错误码、部署流程是**高频变化、需要引用、需要按用户隔离**的知识；微调只适合"稳定风格/领域语感"，不适合作为事实来源。MCP 负责让 Agent 以标准方式"挂载"知识库，API 负责鉴权与检索，两者是上下层关系。

### 3.5 JWT + API Key 双鉴权，Key 只存 SHA-256

- **JWT**（HS256，7 天）给人用；**API Key** 给工具用，`kb_` + 43 位随机字符；
- 服务端**只存 SHA-256 摘要 + 前 8 位前缀**：数据库泄露也拿不到可用 Key；页面只显示前缀，明文只在创建时返回一次；
- **吊销即时生效**：每次请求都查 `key_hash` 且 `revoked_at IS NULL`，不缓存；
- **权限分层**：`CurrentUser` 接受 JWT 或 Key；`CurrentJwtUser`（仅 JWT）守 `/api-keys`，泄露的 Key 不能自助签发或吊销 Key；
- `X-API-Key` 优先于 Bearer 且**不做回退**（非法 Key 不会悄悄降级成 JWT），避免混淆攻击。

### 3.6 无 Alembic，靠幂等 DDL 补列

**取舍**：M2 给 `documents` 加了 `source_path` / `content_hash` 两列。引入 Alembic 意味着迁移目录、版本表、部署流程都要跟着变；当前是单人/小团队、单库、无多环境编排。

**做法**：`prepare_schema()` 在 `create_all` 之后跑幂等 DDL（`ADD COLUMN IF NOT EXISTS` + `CREATE INDEX IF NOT EXISTS`），新库由 `create_all` 建全列，老库原地补列不丢数据，重复执行无副作用。`memories` 是新表，`create_all` 直接建。

**代价与边界**：不支持列改名/删除/类型变更，也不支持回滚。一旦出现需要数据搬迁的变更（例如 embedding 维度变更），走的是"删库重建 + 重新导入"（有专门 runbook）。这是**已知取舍**，不是"忘了用 Alembic"——面试里要能说出什么时候必须补上。

### 3.7 其它值得讲的细节

- **PG 只做基础设施，领域模型用 SQLAlchemy `Mapped[...]`**，`sqlmodel` 虽在依赖里但不用于建模，避免两套风格。
- **`EmbeddingVector.bind_expression`** 给参数显式 `CAST(... AS vector)`，否则 SQLAlchemy 的 `insertmanyvalues` 多行插入会让 asyncpg 把参数推断成 `text` 而报错——这是踩过的坑。
- **写入先算完全部向量再一次性提交**：`/documents/reindex`、`/documents/sync`、`PATCH /documents` 都遵守，维度不符或上游失败时旧数据不变。
- **同步用内容哈希**：`content_hash = sha256(content.strip())`，未变化文件零 embedding 调用；`prune` 只删带 `source_path` 的同步文档，**手工文档永不被删**。
- **降级而非报错**：没有 `LLM_API_KEY` → `/queries/ask` 返回 `retrieval_only` + 命中片段；没有命中 → 明确提示；LLM 故障才 502。

## 4. 实测评测数据（M4）

**数据集**：17 篇短文档（每篇 ≤ 500 字符 = 1 个 chunk）、30 条查询，四类：exact_code 5 / keyword_cn 6 / paraphrase 13 / cross_doc 6。指标按**文档级去重**计算，`K ∈ {1,3,5,10}`，跨查询宏平均。

**运行命令**：`uv run python src/app/eval_cli.py --mode direct`（临时 schema，跑完即删）。完整表格见 [`benchmarks/retrieval-baseline.md`](benchmarks/retrieval-baseline.md)。

### 4.1 hash 基线（指标管线已跑通，语义能力不成立）

`EMBEDDING_PROVIDER=hash` 是 SHA-256 伪随机向量，**没有语义**。K=5 实跑：

| 模式 | Recall@5 | MRR@5 | NDCG@5 |
| --- | --- | --- | --- |
| vector | 0.3667 | 0.3150 | 0.3059 |
| keyword | **0.8333** | **0.7944** | **0.7817** |
| hybrid | 0.7833 | 0.6556 | 0.6617 |

分类（Recall@5 / MRR@5）：

| 类别 | vector | keyword | hybrid |
| --- | --- | --- | --- |
| exact_code | 0.50 / 0.40 | **1.00 / 0.87** | **1.00 / 0.90** |
| keyword_cn | 0.50 / 0.42 | 0.92 / 0.92 | 0.92 / **1.00** |
| paraphrase | 0.35 / 0.28 | **0.69 / 0.65** | 0.62 / 0.38 |
| cross_doc | 0.17 / 0.21 | **0.92 / 0.92** | 0.83 / 0.71 |

**怎么讲这组数**：

1. 关键词路在字面可命中的三类上确实强（0.92–1.00），这是 M1 引入关键词路的直接证据；
2. 向量路是伪随机，所以整体垫底——**这不是"向量检索不行"，是 provider 没有语义**；
3. hybrid 低于 keyword 可以精确解释：RRF 只看名次，向量路随机排进候选池的无关文档每篇都拿 `1/(60+rank)` 底分，把噪声平均进了融合；
4. 因此这条基线**只能证明评测管线正确**，不能证明混合检索的优势。

### 4.2 真实 embedding 的预期（待验证，不是结论）

同样的命令，配置 `EMBEDDING_PROVIDER=openai`（Ollama `nomic-embed-text`，768 维）后重跑，期望看到：

- `paraphrase` 与部分 `cross_doc` 由向量路改善，hybrid 在 MRR 上应接近或超过单路最优；
- `exact_code` 上 keyword 仍应领先或持平（精确词项本来就是它的强项）；
- 如果混合诊断在真实 embedding 下仍 FAIL，那才是**需要调候选池 / RRF k / 分数加权**的信号。

`--mode direct` 每轮在全新临时 schema 里建表，维度从 1536 换到 768 无需清业务库。**在拿到真实模型数字之前，这些只是预期，不能当作已证实的结论。**

**2026-12-26 核查状态**：本机 Magpie 网关 `/v1/models?kind=embedding` 只有 3 个 embedding 模型，全部属于当前不可用的 OpenCode Go 账户（403）；其余已配置供应商、局域网节点与本机 Ollama（未安装）均无可用 embedding 模型。因此本节仍是预期，不是结论；核查明细见基线文档「真实模型联调记录」。

### 4.3 真实 LLM 问答联调（已实测，2026-12-26）

通过本机 Magpie 的 OpenAI 兼容网关接入真实 chat 模型 `opendesign/deepseek-v4.1-flash`，对真实运行的 API + 临时用户/知识库实测 `POST /queries/ask`：

- **回答与引用**：默认 `hybrid` 模式 **4.36s** 返回 `mode="llm"`、`retrieval_mode="hybrid"`、`notice=null`；回答同时标注 `[1]`（灰度 SOP）与 `[2]`（错误率与回滚阈值），要点均能在被引用分块原文中找到；`keyword` 模式 **2.15s** 同样 `llm` 作答。
- **引用可回查**：`citations` 与 `hits` 一一对应（`ref` 连续、`document_id / title / chunk_index / score` 逐项相等）；多分块文档（3 块）中，关键事实位于第 2 块时 `citations[0].chunk_index == 1`，与 `GET /documents/{id}/chunks` 中对应分块原文一致。
- **前端冒烟**：ego-browser 实测 QueryDialog「AI 问答」拿到带 `[1]`/`[2]` 的真实回答；点击引用卡片后打开文档查看器并高亮对应分块（多分块文档准确高亮 `data-chunk-index=1`，即分块 #2）。
- **兼容字段**：推理型模型在 `message` 中附带 `reasoning_content`，`content` 仍为字符串，客户端无需改动；应用不发送 `max_tokens`，避免推理 token 耗尽预算返回空 `content`。

**能说明**：真实模型的问答链路、引用编号与分块映射、前端呈现是通的。**不能说明**：答案忠实度/幻觉率的系统性水平（样本小，未做批量评测）。

## 5. 已知局限与演进方向

| 局限 | 现状 | 下一步 |
| --- | --- | --- |
| 评测规模小 | 17 篇 / 30 条，单标注者；置信区间宽 | 扩到 100+ 文档与跨标注者一致性（Cohen's κ） |
| 只有 hash 实测 | 语义能力未验证；2026-12-26 核查本机 Magpie 与本机 Ollama 均无可用 embedding 模型 | 配真实 embedding 重跑并把数字写回基线文档；在 CI 里跑真实模型的可选任务 |
| 关键词路全表扫描 | 纯 SQL 表达式，大库慢 | 规模上来后启用 `pg_trgm` GIN 或 `tsvector` 列（本机 PG17 已确认可创建 `pg_trgm 1.6`） |
| 无迁移工具 | 幂等 DDL 只能加列 | 出现改列/搬数据需求时引入 Alembic（届时已有真实数据结构，迁移更可控） |
| 记忆无自动抽取 | 只能手工 / MCP 写入，L0→L1 需人 | 增加带人工确认的 LLM 蒸馏与相似度去重；访问衰减与过期清理 |
| 无多租户 | 隔离边界是"用户拥有知识库" | 引入组织/团队层，Key 绑定团队与作用域 |
| 无分布式/多副本 | 单机 PostgreSQL | 读写分离、pgvector 索引重建策略、检索服务独立拆分 |
| 作答质量未评测 | 真实 LLM 带引用作答已端到端冒烟（引用可回查），但无系统评测 | 增加答案忠实度（引用是否支撑结论）与幻觉率评测 |
| 前端仍是控制台 | 无移动端、无协作 | 暂不做，保持单用户控制台定位 |

**面试里最稳的收尾**：这个项目的价值不在"用了多少技术"，而在**每个选择都留了可验证的口子**——M4 把"混合检索更好"变成一张能重跑的表，并且诚实地指出 hash 下它甚至更差。能讲清"我的数字在什么条件下不成立"，比背指标更有说服力。

## 6. 速查：一次请求都经过哪些代码

`POST /queries {"q": "...", "mode": "hybrid"}`：

1. `api/router.py` 解析 `QueryRequest`（Pydantic 校验 `q` 非空、`top_k` 1–50、`mode` 枚举）；
2. `CurrentUser` 依赖（`user/api/deps.py`）解析 JWT 或 `kb_...` Key → `User`；
3. `QueryService.search`（`query/application/query_service.py`）取默认/指定知识库（校验归属）；
4. `embed_query` 产出查询向量（`infrastructure/embeddings.py`）；
5. `SqlChunkRepository.search` 走 pgvector `<=>`；`keyword_search` 走参数化关键词表达式（`query/infrastructure/`）；
6. `fuse_hybrid_hits` 按 RRF 融合（`query/application/fusion.py`），附带来源字段；
7. `QueryResult` 序列化返回；前端弹窗按 `matched_by` 显示来源标记。
