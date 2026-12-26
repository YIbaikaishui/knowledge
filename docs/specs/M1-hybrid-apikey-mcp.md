# M1 规范：Hybrid Search + API Key + MCP Server

> 状态：已实施（SDD：本规范先于代码定稿，代码按本规范落地）。
> 关联：[ROADMAP.md](./ROADMAP.md) · [README.md](../../README.md)
> 基线：commit `d16f119`（main）

## 1. 背景与目标

M1 解决三件事：

1. **检索质量与可解释性**：在 pgvector 余弦检索之外增加 PostgreSQL 关键词检索，并用 RRF（k=60）融合；请求可显式选择 `hybrid | vector | keyword`，默认 `hybrid`。响应给出每条命中的来源与名次，前端直接展示「向量+关键词」标记。
2. **机器凭据**：新增 `api_keys` 模块。Key 只在创建时返回一次明文，服务端只存 SHA-256 摘要；可用 `Authorization: Bearer kb_...` 或 `X-API-Key: kb_...` 访问 `/libraries`、`/documents`、`/queries`，身份解析为 Key 所属用户，吊销后立即 401。前端把已有的「API Key」占位页接成真页面。
3. **Agent 入口**：新增 `src/app/mcp_server.py`，用纯标准库实现 MCP stdio（换行分隔 JSON-RPC 2.0），通过 `KNOWLEDGE_API_URL` + `KNOWLEDGE_API_KEY` 调用后端 HTTP API（不直连数据库），暴露 4 个工具，供 Claude Code / Codex 直接挂载。

## 2. 非目标（明确不做）

- 不做 Alembic 迁移；`api_keys` 表由 `prepare_schema` / `Base.metadata.create_all` 在启动与测试时自动创建。
- 不启用 `pg_trgm` / `tsvector` / 外部搜索引擎；不修改 `pg_hba.conf`。
- 不实现 Chat Memory、Skill、CodeGraph 后端（M3 及以后），不改动现有占位页。
- 不做 QLoR 训练脚本。
- 不改 `/queries/ask` 已有的 `mode` 字段语义（仍为 `llm | retrieval_only`）；检索模式放在新字段 `retrieval_mode`。
- 不做 API Key 的过期时间、scope/权限位、轮换（rotate）与用量统计；`last_used_at` 是唯一的活跃度字段。
- 不做 hybrid 下 embedding 失败的静默降级：embedding 不可用仍返回 502（与 `vector` 一致）。

## 3. 数据模型

### 3.1 新表 `api_keys`

| 列 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | integer | PK | 自增 |
| `user_id` | integer | FK `users.id` ON DELETE CASCADE，索引 | Key 所属用户，鉴权后即该用户身份 |
| `name` | varchar(100) | NOT NULL | 用户起的用途名（如 "Claude Code"） |
| `key_prefix` | varchar(16) | NOT NULL | 明文 Key 的前 8 位（如 `kb_AbC12`），仅用于辨认 |
| `key_hash` | varchar(64) | NOT NULL，UNIQUE，索引 | 完整明文 Key 的 SHA-256 十六进制摘要；**绝不明文存库** |
| `last_used_at` | timestamp | NULL | 最近一次凭该 Key 鉴权成功的时间（数据库 `now()`） |
| `revoked_at` | timestamp | NULL | 吊销时间；非空即失效（软吊销，保留审计痕迹） |
| `created_at` | timestamp | NOT NULL，`now()` | 创建时间 |

Key 格式：`kb_` + `secrets.token_urlsafe(32)`（43 个 URL-safe 字符，共 46 字符，约 256 bit 熵）。高熵随机令牌用 SHA-256 摘要存储即可，不需要 argon2 这类慢哈希（后者用于低熵口令防爆破）。

### 3.2 既有表

`users` / `libraries` / `documents` / `chunks` 结构不变。混合检索的关键词路直接对 `chunks.content` 计算，不需要新列或新索引。

## 4. 接口契约

### 4.1 检索模式（`POST /queries`、`POST /queries/ask`）

请求体在原有字段上新增 `mode`：

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `q` | string | 必填 | 非空、非纯空白（422） |
| `library_id` | int \| null | `null` | 省略时用当前用户的默认知识库；不存在或非本人 → 404 |
| `top_k` | int | `5` | 1–50（越界 422） |
| `mode` | `"hybrid" \| "vector" \| "keyword"` | `"hybrid"` | 其它值 422 |

三种模式的语义：

| mode | 行为 | `score` 含义 | 是否调用 embedding |
| --- | --- | --- | --- |
| `vector` | 仅 pgvector 余弦近邻（HNSW 索引），取 `top_k` | 余弦相似度 | 是（失败 → 502） |
| `keyword` | 仅 PostgreSQL 关键词打分（见 5.1），取 `top_k` | 关键词分 `[0, 1]` | **否** |
| `hybrid` | 两路各取候选池 `candidate_k = min(max(top_k * 4, 20), 100)`，RRF(k=60) 融合后取 `top_k` | `rrf_score` | 是（失败 → 502） |

`QueryHit`（`/queries` 的 `items[]` 与 `/queries/ask` 的 `hits[]` 共用）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `chunk_id` / `document_id` / `document_title` / `ordinal` / `content` | 既有 | 切片与来源文档 |
| `score` | float | 最终排序分：vector=余弦；keyword=关键词分；hybrid=RRF 分 |
| `rrf_score` | float \| null | hybrid 下的 RRF 分（与 `score` 相等）；其它模式为 `null` |
| `vector_rank` | int \| null | 在向量路候选池中的名次（1 起）；未命中该路为 `null` |
| `keyword_rank` | int \| null | 在关键词路候选池中的名次（1 起）；未命中该路为 `null` |
| `vector_score` | float \| null | 向量路原始余弦分 |
| `keyword_score` | float \| null | 关键词路原始分 |
| `matched_by` | `("vector" \| "keyword")[]` | 命中来源：`["vector","keyword"]` / `["vector"]` / `["keyword"]` |

响应：

- `POST /queries` → `{ "library_id": int, "mode": "hybrid|vector|keyword", "items": QueryHit[] }`（新增 `mode` 回显）。
- `POST /queries/ask` → 原有字段不变（`library_id`、`mode: "llm" | "retrieval_only"`、`answer`、`citations`、`hits`、`notice`），新增 `"retrieval_mode": "hybrid|vector|keyword"`。`citations[].score` 等于对应 `hit.score`。
- 错误码：`library_id` 非本人/不存在 → 404；embedding 失败（vector/hybrid）→ 502；LLM 失败 → 502；参数非法 → 422；未认证 → 401。

示例（hybrid，默认）：

```json
{
  "library_id": 1,
  "mode": "hybrid",
  "items": [
    {
      "chunk_id": 12,
      "document_id": 4,
      "document_title": "故障排查手册",
      "ordinal": 0,
      "content": "当配额用尽时网关返回 ERR_QUOTA_EXCEEDED，需要联系管理员提升配额。",
      "score": 0.03278688524590164,
      "rrf_score": 0.03278688524590164,
      "vector_rank": 1,
      "keyword_rank": 1,
      "vector_score": 0.81,
      "keyword_score": 0.96,
      "matched_by": ["vector", "keyword"]
    }
  ]
}
```

示例（keyword，只命中字面）：

```json
{
  "library_id": 1,
  "mode": "keyword",
  "items": [
    {
      "chunk_id": 12,
      "document_id": 4,
      "document_title": "故障排查手册",
      "ordinal": 0,
      "content": "当配额用尽时网关返回 ERR_QUOTA_EXCEEDED，需要联系管理员提升配额。",
      "score": 0.96,
      "rrf_score": null,
      "vector_rank": null,
      "keyword_rank": 1,
      "vector_score": null,
      "keyword_score": 0.96,
      "matched_by": ["keyword"]
    }
  ]
}
```

> 兼容性说明：默认模式从 `vector` 改为 `hybrid` 后，不传 `mode` 的调用方拿到的 `score` 是 RRF 分而不是余弦分（量级约 `0.016–0.033`）。需要余弦分请显式传 `mode: "vector"`，或读取 `vector_score`。

### 4.2 API Key 管理

| 方法 | 路径 | 鉴权 | 成功响应 |
| --- | --- | --- | --- |
| POST | `/api-keys` | **仅 JWT** | 201 `ApiKeyCreated`（唯一一次返回完整明文 `key`） |
| GET | `/api-keys` | **仅 JWT** | 200 `ApiKeyRead[]`（仅当前用户、未吊销的 Key，按创建时间倒序） |
| DELETE | `/api-keys/{id}` | **仅 JWT** | 204（软吊销；已吊销再删仍 204，幂等） |

管理接口只接受 JWT，不接受 API Key：泄露的 Key 不能自助签发新 Key（防权限扩散）。

请求/响应模型：

- `POST /api-keys` 请求：`{ "name": string }`，1–100 字符，去首尾空白后不得为空（否则 422）。
- `ApiKeyRead`：`{ id, name, key_prefix, last_used_at, revoked_at, created_at }` —— **不含** `key` 与 `key_hash`。
- `ApiKeyCreated` = `ApiKeyRead` + `key`（完整明文，仅此一次）。
- 错误码：未认证 / Key 无效或已吊销 → 401；`id` 不存在或不属于当前用户 → 404（不泄露他人 Key 是否存在）；`name` 非法 → 422。

```json
// POST /api-keys  → 201
{
  "id": 3,
  "name": "Claude Code",
  "key_prefix": "kb_AbC12",
  "key": "kb_your_api_key_here",
  "last_used_at": null,
  "revoked_at": null,
  "created_at": "2026-12-26T10:00:00"
}
```

### 4.3 鉴权规则（`CurrentUser`）

| 请求携带 | 解析路径 | 结果 |
| --- | --- | --- |
| `X-API-Key: kb_...` | API Key（优先级最高） | 有效且未吊销 → Key 所属用户；否则 401 |
| `Authorization: Bearer kb_...` | 以 `kb_` 开头即视为 API Key | 同上 |
| `Authorization: Bearer <JWT>` | JWT（`sub` → user id） | 有效 → 对应用户；否则 401 |
| 都没有 | — | 401 `Not authenticated`（带 `WWW-Authenticate: Bearer`） |

- 携带了 `X-API-Key` 但无效时直接 401，不回退到 `Authorization`。
- API Key 鉴权成功时更新 `last_used_at`（每次请求一次 UPDATE）；吊销检查每次请求实时查库，**吊销后下一次请求立即 401**。
- `/libraries`、`/documents`、`/queries`、`/queries/ask`、`/auth/me`、`/users/*` 使用 `CurrentUser`（JWT 或 API Key 均可），数据按解析出的 `user_id` 隔离。
- `/api-keys/*` 使用 `CurrentJwtUser`（仅 JWT）。

## 5. 算法规范

### 5.1 关键词路（PostgreSQL 纯 SQL 参数化打分）

实现位置：`modules/query/domain/keyword.py`（切词与常量）、`modules/query/infrastructure/chunk_repository.py`（SQLAlchemy Core 表达式）。所有词项、模式串、权重都以绑定参数传入，**不做任何 SQL 字符串拼接**；不使用 `LIKE`/`ILIKE`（避免 `%`、`_` 通配符注入语义）。

**切词**（`extract_keyword_terms(q)`）：

1. 连续 `[A-Za-z0-9_]+` 视为 ASCII 词项，转小写；丢弃长度 1 的 ASCII 词项。
2. 连续 CJK 字符（`\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff`）视为中文片段：保留整段；长度 ≥ 3 时额外拆出全部 2-gram（长度 2 的片段本身就是 2-gram，不重复）。
3. ASCII 停用词表（`a an the of to in on at for and or is are was were be by with as it this that from`）在还有其它词项时丢弃；若全是停用词则保留。
4. 去重（保序），最多取前 32 个词项。切完为空（如纯标点）→ 关键词路直接返回 `[]`。

**打分**（设词项数 `n`）：

- ASCII 词项：在 `lower(content)` 上以整词匹配（正则 `(?<![a-z0-9_])term(?![a-z0-9_])`，与 locale 无关，中文字符紧邻标识符如 `返回ERR_QUOTA_EXCEEDED，` 时也算词边界）记 `1.0` 分；仅子串命中（`strpos > 0`，例如用 `quota` 命中 `ERR_QUOTA_EXCEEDED`）记 `0.5` 分；否则 0。
- CJK 词项：子串命中（`strpos > 0`）记 `1.0` 分；否则 0。
- 词频 `occ(term) = (length(lower(content)) - length(replace(lower(content), term, ''))) / length(term)`。
- `coverage = Σ credit / n`，`frequency = min(Σ occ, 10) / 10`
- `score = 0.8 * coverage + 0.2 * frequency ∈ [0, 1]`
- 候选条件：至少一个词项命中；排序 `score DESC, Σ occ DESC, chunk.id ASC`；`LIMIT top_k`；范围限定 `chunk.library_id = :library_id`。

**为什么不用 pg_trgm**：本机 PostgreSQL 17.12 已确认 `pg_trgm 1.6` 可用且 `knowledge` 用户可在事务内创建（非 superuser，属 trusted extension）。但启用它需要在 `prepare_schema` 里 `CREATE EXTENSION` 并建 GIN 索引，会给其他部署环境增加权限前提；当前个人知识库体量下 `library_id` 过滤后的表达式扫描足够快。留作 M2+ 的规模化优化项。

### 5.2 向量路

沿用 `SqlChunkRepository.search`：`1 - (embedding <=> CAST(:q AS vector))`，`ORDER BY embedding <=> :q LIMIT top_k`，HNSW 余弦索引。

### 5.3 RRF 融合

实现位置：`modules/query/application/fusion.py`（纯函数，无 I/O）。

- `k = 60`；向量路与关键词路各取 `candidate_k = min(max(top_k * 4, 20), 100)` 条。
- 对候选并集中的每个 `chunk_id`：
  - `rrf_score = (vector_rank ? 1/(60+vector_rank) : 0) + (keyword_rank ? 1/(60+keyword_rank) : 0)`
  - `score = rrf_score`；`matched_by` 按 `["vector", "keyword"]` 顺序列出命中的路。
- 排序：`rrf_score DESC` → 两路中较好的名次 `min(vector_rank, keyword_rank) ASC` → `chunk_id ASC`；取前 `top_k`。
- 单路结果（`vector` / `keyword` 模式）：`score` 为原始分，`matched_by` 只有对应一路，`*_rank` 为该路 1 起名次，`rrf_score = null`。

## 6. MCP Server 规范

文件：`src/app/mcp_server.py`（可执行脚本，**不 import `app.*`**，只依赖标准库 + 已有依赖 `httpx`）。

### 6.1 传输与协议

- stdio，换行分隔 JSON-RPC 2.0（每行一条消息，UTF-8，无内嵌换行）；stdout 只写协议消息，日志一律写 stderr。
- 支持方法：`initialize`、`notifications/initialized`（通知，不响应）、`ping`、`tools/list`、`tools/call`；其它方法 → `-32601`。
- `initialize` 响应：`{ protocolVersion, capabilities: { tools: { listChanged: false } }, serverInfo: { name: "knowledge-mcp", version }, instructions }`。客户端请求的版本在支持列表（`2025-11-25`、`2025-06-18`、`2025-03-26`、`2024-11-05`）内则原样返回，否则返回默认 `2025-06-18`。
- 错误码：解析失败 `-32700`、非法请求 `-32600`、方法不存在 `-32601`、参数/未知工具 `-32602`、内部错误 `-32603`。
- 工具执行失败（参数校验失败、HTTP 4xx/5xx、网络不通、未配置 Key）以工具结果返回：`{ content: [{ type: "text", text: "<原因>" }], isError: true }`，让模型可以自我纠正；成功返回 `{ content: [{ type: "text", text: "<格式化 JSON>" }], isError: false }`。

### 6.2 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `KNOWLEDGE_API_URL` | `http://localhost:8000` | 后端地址（不带 `/api` 前缀，直连 FastAPI） |
| `KNOWLEDGE_API_KEY` | 空 | `kb_...` API Key（以 `X-API-Key` 头发送）；非 `kb_` 开头的值按 JWT 以 `Authorization: Bearer` 发送。为空时服务仍可启动、`tools/list` 正常，`tools/call` 返回 `isError` 并提示配置 |
| `KNOWLEDGE_TIMEOUT_SECONDS` | `60` | HTTP 超时（秒） |

### 6.3 工具

| 工具 | 参数 | 调用后端 | 返回 |
| --- | --- | --- | --- |
| `list_libraries` | 无 | `GET /libraries` | 知识库列表（id、name、is_default、created_at） |
| `search_knowledge` | `query`（必填，非空字符串）、`library_id?`（int ≥ 1）、`mode?`（`hybrid` 默认 / `vector` / `keyword`）、`top_k?`（1–50，默认 5） | `POST /queries` | `{ library_id, mode, items: QueryHit[] }`，含 `matched_by` 等命中来源 |
| `ask_knowledge` | 同上 | `POST /queries/ask` | `{ library_id, mode, retrieval_mode, answer, citations, hits, notice }` |
| `get_document_chunks` | `document_id`（必填，int ≥ 1） | `GET /documents/{document_id}/chunks` | `[{ chunk_index, char_count, content }]` |

参数严格校验：类型不符、布尔冒充整数、越界、未知参数都返回 `isError: true`；未知工具名返回 JSON-RPC `-32602`。

### 6.4 挂载配置

见 [README.md](../../README.md) 的「MCP Server」一节（Claude Code 的 `claude mcp add` / `.mcp.json`，Codex 的 `config.toml`）。文档示例只使用 `kb_your_api_key_here` 与 `/path/to/knowledge` 占位符。

## 7. 前端交互

### 7.1 API Key 页面（`/api-keys`）

- 导航项 `API Key` 去掉 `placeholder`，路由指向 `web/src/views/api-keys/ApiKeysView.vue`。
- 创建：点击「创建 API Key」→ 输入用途名 → 提交后弹窗切换为「已创建」态：醒目提示 **仅展示一次**，等宽字体展示完整 Key，「复制」按钮调用剪贴板并反馈「已复制」；关闭弹窗后不可再查看。
- 列表：名称、Key 前缀（`kb_xxxxx••••`，不显示完整 Key）、创建时间、最后使用时间（从未使用显示「从未使用」）。
- 吊销：「吊销」按钮 → 确认弹窗（说明立即失效、不可恢复）→ 成功后从列表移除并提示。

### 7.2 检索弹窗（`QueryDialog.vue`）

- 新增「检索模式」切换：混合（默认）/ 语义 / 关键词，附带一句说明；切换后下一次检索/问答按所选模式请求（`useWiki.retrievalMode`）。
- `QueryHitList.vue` 每条命中展示来源标记：`matched_by` 同时含两路 →「向量+关键词」；仅向量 →「向量」；仅关键词 →「关键词」。
- 分数显示：hybrid 显示 `RRF 0.0328`；仅关键词显示 `关键词 0.960`；仅向量显示 `余弦 0.812`；悬停提示给出两路名次与原始分（如 `向量路第 1 名（余弦 0.812） · 关键词路第 1 名（关键词分 0.960） · RRF(k=60) = 0.03279`）。

## 8. 验收标准

后端（`uv run pytest`，Postgres 17 + pgvector）：

- [ ] 既有用例全部通过（依赖余弦语义的用例显式传 `mode: "vector"`，断言不弱化）。
- [ ] `keyword` 与 `hybrid` 下，精确错误码（如 `ERR_QUOTA_EXCEEDED`）与中文专有名词（如「向量检索」）稳定命中对应切片；`keyword` 下 `matched_by == ["keyword"]`、`keyword_rank == 1`、`rrf_score is None`。
- [ ] `vector` 下 `score` 仍为余弦（精确原文 > 0.99），`matched_by == ["vector"]`。
- [ ] `hybrid`（及省略 `mode` 的默认请求）返回 `mode == "hybrid"`、`rrf_score == 1/(60+vr) + 1/(60+kr)`、两路都命中的切片排第一、`matched_by == ["vector","keyword"]`。
- [ ] `/queries/ask` 接受 `mode` 并在响应中回显 `retrieval_mode`，`hits` 的来源字段与 `/queries` 一致；无 LLM 时仍为 `retrieval_only`。
- [ ] `keyword` 模式不调用 embedding（embedding 抛错时仍 200）；非法 `mode` → 422；跨用户不泄露切片。
- [ ] API Key：创建返回一次明文 `kb_...`（`key_prefix == key[:8]`）；列表不含 `key` / `key_hash`；数据库中 `key_hash == sha256(key)` 且无明文；`Bearer kb_...` 与 `X-API-Key: kb_...` 均可访问 `/libraries`、`/documents`、`/queries` 且隔离到 Key 所属用户；`last_used_at` 被更新；吊销后立即 401 且列表不再返回；跨用户吊销 404 且对方 Key 仍可用；JWT 与 API Key 共存；管理接口拒绝 API Key（401）；无效 Key → 401。
- [ ] MCP（离线）：`initialize` / `tools/list`（4 个工具及 schema）/ `tools/call`（4 个工具分别命中正确的 HTTP 方法与路径、请求头带 Key、请求体正确）/ 未知方法 `-32601` / 解析错误 `-32700` / 未知工具 `-32602` / 参数错误与 HTTP 401/404 → `isError: true`；子进程管道 JSON-RPC 冒烟通过且 stdout 无非协议输出。

质量门禁：

- [ ] `uv run ruff check src/app`、`uv run ruff format --check src/app` 通过。
- [ ] `pnpm --dir web build`（含 `vue-tsc -b`）通过。
- [ ] 浏览器冒烟（ego-lite）：登录 → `/api-keys` 创建（出现「仅展示一次」与完整 Key）→ 复制反馈 → 列表显示前缀 → 吊销确认后消失；Wiki → 检索弹窗切换 混合/语义/关键词 → 混合结果出现「向量+关键词」标记。

安全与文档：

- [ ] diff 中无真实口令、密钥、`.env` 内容、本机绝对路径、真实邮箱；README / 规范中的 Key 与路径均为占位符。
- [ ] README 补齐混合检索、API Key、MCP 挂载（Claude Code 与 Codex）说明。

## 9. 兼容性与迁移

- 数据库：启动时 `init_db()` → `prepare_schema()` 自动 `CREATE TABLE api_keys`；已有数据不受影响。测试 fixture 每个用例重建全部表。
- API：`/queries` 响应新增 `mode`；`QueryHit` 新增 6 个字段（均有默认值）；`/queries/ask` 响应新增 `retrieval_mode`；均为向后兼容的增量变更。唯一的行为变化是默认检索模式由 `vector` 变为 `hybrid`，已在 4.1 说明。
- 前端：`QueryHit` 类型同步新增字段；`QueryDialog` 新增 props 绑定的 `retrievalMode` 模型（默认 `hybrid`）。

## 10. 风险与后续

| 风险 | 缓解 / 后续 |
| --- | --- |
| 关键词路中文只做整段 + 2-gram 子串，无分词/同义词 | 够用且零依赖；M4 评测集用 Recall@K / MRR 量化后再决定是否引入 `pg_trgm` 或 `zhparser` |
| 英文 2 字母词与子串半权命中可能带来噪声 | 停用词过滤 + 整词 1.0 / 子串 0.5 的权重差；hybrid 下由向量路与 RRF 稀释 |
| 每次 API Key 请求都写 `last_used_at` | 个人体量可接受；规模化后可改为节流（如 60 秒内不重复写） |
| MCP 仅实现 tools 能力（无 resources/prompts） | 当前 4 个工具已覆盖检索/问答/分块预览；后续按需扩展 |
| `hash` 演示模式下向量路近似随机 | 关键词路仍保证精确命中；README 提示配置真实 embedding |
