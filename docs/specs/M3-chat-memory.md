# M3 规范：Chat Memory 分层事实记忆

> 状态：已实施（SDD：本规范先于代码定稿，代码按本规范落地）。
> 关联：[ROADMAP.md](./ROADMAP.md) · [M1 规范](./M1-hybrid-apikey-mcp.md) · [M2 规范](./M2-doc-sync-cli.md) · [README.md](../../README.md)
> 基线：commit `6e8c9d5`（main）

## 1. 背景与目标

M1 让外部 Agent 能通过 MCP 实时检索项目文档，M2 让项目文档可以一条命令增量入库。两者解决的都是**静态长期记忆**；而"用户偏好、已拍板的决策、原子事实"这类随协作产生、需要跨会话复用的**动态记忆**还没有落点。

M3 对标 TencentDB-Agent-Memory 的 Chat Memory 支柱，在 `knowledge` 内新增一条独立的记忆垂直切片：

1. **分层写入**：每条记忆带 `layer`（L0 `raw` / L1 `fact` / L2 `preference` | `decision`）与 `scope`（如项目名或 `global`），支持手工录入、HTTP API 与 MCP 工具写入。
2. **与项目文档同构的检索**：`POST /memories/search` 复用 M1 的关键词打分与 RRF（k=60）融合，支持 `hybrid`（默认）/ `vector` / `keyword`，返回 `matched_by`、名次与分数等可解释字段。
3. **机器可读可写**：`src/app/mcp_server.py` 新增 `save_memory`、`search_memory`、`list_memories`，Claude Code / Codex 可在编码会话中读写项目偏好、决策与原子事实。
4. **人可管理**：前端 `Chat_Memory` 占位页替换为真页面（按 scope / layer 筛选、记忆卡片增删改、检索弹窗展示命中来源「向量+关键词」）。

## 2. 分层概念（L0 / L1 / L2）

| 层 | `layer` 取值 | 含义 | 典型内容 |
| --- | --- | --- | --- |
| L0 原始层 | `raw` | 会话原文片段、引用、未加工记录 | 用户原话、报错日志摘录、会议要点原文 |
| L1 事实层 | `fact`（默认） | 从对话中沉淀的原子事实，一条只讲一件事 | "网关配额上限是 1000 QPS"、"发布窗口是周四 20:00" |
| L2 稳定层 | `preference` | 跨会话稳定的偏好 | "回答用中文、先给结论"、"测试用 pytest 不用 unittest" |
| L2 稳定层 | `decision` | 已拍板且需长期遵守的决策 | "向量库用 pgvector，不引入独立向量库" |

- 本轮**只提供分层的手工 / HTTP / MCP 写入与检索**；L0→L1 的自动蒸馏（LLM 从对话抽取事实）、相似度去重合并、访问衰减与过期清理**不在本轮范围**（见第 3 节）。
- 分层是显式标签而非强校验：写入时不限制 L2 必须由 L1 升级而来；检索可按 `layer` 精确过滤。

## 3. 非目标（明确不做）

- 不做 LLM 自动抽取对话记忆（L0→L1 自动蒸馏）、去重合并、重要度打分、访问衰减、过期清理。
- 不做 Skill / CodeGraph 后端；不改动 `/queries`、`/documents`、`/api-keys` 的既有语义。
- 不做 Alembic；`memories` 是新表，由 `create_all` 自动创建，HNSW 索引在 `prepare_schema` 中用幂等 DDL 创建。
- 不做记忆与知识库（Library）/ 文档的关联、跨用户共享或团队记忆；隔离边界仍是单个用户。
- 不把记忆混入 `/queries` 的文档召回（统一召回留待后续）。
- 不做向量写入失败后的后台重试；写入时 embedding 失败直接 502，不落库。

## 4. 数据模型

### 4.1 表 `memories`

| 列 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | int | PK | |
| `user_id` | int | FK `users.id` ON DELETE CASCADE，索引 | 归属用户，隔离边界 |
| `scope` | varchar(100) | NOT NULL，默认 `global` | 记忆作用域，自由文本（如项目名、`global`） |
| `layer` | varchar(32) | NOT NULL，默认 `fact` | `raw` \| `fact` \| `preference` \| `decision` |
| `title` | varchar(200) | NOT NULL | 标题；省略时由正文首行推导 |
| `content` | text | NOT NULL | 记忆正文（去除首尾空白后存储） |
| `tags` | varchar(500) | NOT NULL，默认空串 | 逗号分隔的标签文本；API 层暴露为 `list[str]` |
| `embedding` | `vector(EMBEDDING_DIMENSION)` | NOT NULL | 由 `content` 生成的 pgvector 向量 |
| `source_ref` | varchar(500) | NULL | 可选来源引用（会话 id、仓库相对路径、文件名等），**不得是本机绝对路径** |
| `created_at` | timestamp | NOT NULL，`now()` | 创建时间 |
| `updated_at` | timestamp | NOT NULL，`now()`，更新时刷新 | 最近修改时间 |

- 索引：`ix_memories_user_id (user_id)`、`ix_memories_user_scope (user_id, scope)`、`ix_memories_user_layer (user_id, layer)`（模型内声明，`create_all` 创建）；`ix_memories_embedding_hnsw ON memories USING hnsw (embedding vector_cosine_ops)` 在 `prepare_schema` 中 `CREATE INDEX IF NOT EXISTS`（与 `chunks` 一致）。
- **tags 规范化**：每个标签按逗号拆分、去首尾空白、丢弃空串、按首次出现去重；最多 20 个、单个 ≤ 50 字符、拼接后总长 ≤ 500 字符；存储为 `",".join(tags)`，读取时拆回 `list[str]`（空串 → `[]`）。
- **title 推导**：`title` 省略或为 `null` 时取正文第一条非空行，压缩连续空白后截断到 200 字符；显式传入的 `title` 去首尾空白后不得为空（1–200 字符）。
- **scope 规范化**：去首尾空白，1–100 字符，不得为空白；默认 `"global"`。
- **source_ref 规范化**：去首尾空白，`\` 统一为 `/`，丢弃空段与 `.` 段；拒绝空串以外的 NUL、前导 `/`、Windows 盘符（`^[A-Za-z]:`）与任何 `..` 段；长度 ≤ 500；空串视为 `null`。规则与 M2 的 `source_path` 一致，避免本机绝对路径进入记忆。
- **embedding 文本**：只对 `content`（`strip()` 后）调用 embedding；`title` 变更不触发重算，`content` 变更才重算。
- **关键词检索文本（haystack）**：`title || ' ' || content || ' ' || tags`（小写化后打分），因此按标题或标签里的专有名词也能命中。

### 4.2 老库兼容

`memories` 是全新表：`prepare_schema` 中 `Base.metadata.create_all` 会为任何数据库（新库或已有库）自动建表与 btree 索引，随后幂等创建 HNSW 索引；不改动任何既有表。

## 5. 接口契约：`/memories`

鉴权：`CurrentUser`（JWT 或 API Key：`X-API-Key: kb_...` / `Authorization: Bearer kb_...`）。未认证 / Key 失效 → 401。所有读写按 `user_id` 过滤：访问他人的记忆与访问不存在的 id 一样返回 **404**；列表与检索只返回本人的记忆。

`MemoryRead`（所有响应共用，**不包含 `embedding`**）：

```json
{
  "id": 12,
  "scope": "knowledge",
  "layer": "decision",
  "title": "向量库选型",
  "content": "向量库用 pgvector，不引入独立向量库。",
  "tags": ["architecture", "pgvector"],
  "source_ref": "codex/session-42",
  "created_at": "2026-12-26T10:00:00",
  "updated_at": "2026-12-26T10:00:00"
}
```

### 5.1 `POST /memories` → 201

请求体（`MemoryCreate`）：

| 字段 | 类型 | 默认 | 约束 |
| --- | --- | --- | --- |
| `content` | string | 必填 | 去首尾空白后 1–8000 字符；纯空白 → 422 |
| `scope` | string | `"global"` | 去空白后 1–100 字符；空白 → 422 |
| `layer` | string | `"fact"` | `raw` \| `fact` \| `preference` \| `decision`；其他 → 422 |
| `title` | string \| null | `null` | ≤ 200 字符；提供时去空白后不得为空；省略则由正文首行推导 |
| `tags` | string[] | `[]` | 规范化见 4.1 |
| `source_ref` | string \| null | `null` | 规范化见 4.1；非法 → 422 |

行为：先校验、再对 `content` 调 embedding、全部成功后才写库并返回 `MemoryRead`。embedding 维度与 `memories.embedding` 存储列不一致 → 409；embedding 上游失败 → 502；两种情况都不落库。

### 5.2 `GET /memories` → 200 `MemoryRead[]`

| 查询参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `scope` | string \| null | 不过滤 | 精确匹配；空串等同省略 |
| `layer` | string \| null | 不过滤 | 非法取值 → 422 |
| `limit` | int | `100` | 1–500 |
| `offset` | int | `0` | ≥ 0 |

- 排序：`updated_at DESC, id DESC`（最近修改的在前，id 兜底保证确定性）。
- 返回纯数组（与 `GET /documents` 一致），不含总数；不含 `embedding`。

### 5.3 `GET /memories/{id}` → 200 `MemoryRead`

不存在或非本人 → 404。

### 5.4 `PATCH /memories/{id}` → 200 `MemoryRead`

请求体（`MemoryUpdate`，所有字段可选，省略或传 `null` 视为不修改；`source_ref: null` 例外，表示清空）：

| 字段 | 说明 |
| --- | --- |
| `content` | 去空白后 1–8000 字符；与现有内容不同才重算 embedding（相同则零 embedding 调用） |
| `scope` / `layer` / `title` / `tags` | 校验规则同创建 |
| `source_ref` | 提供字符串则规范化后写入；显式传 `null` 清空 |

- 先完成校验与（必要时）embedding，再一次性写回；维度不符 → 409、embedding 失败 → 502，**旧内容与旧向量保持不变**。
- 任何字段实际变化都会刷新 `updated_at`；仅改 `title` / `scope` / `layer` / `tags` / `source_ref` 不调用 embedding。
- 不存在或非本人 → 404；`content` 纯空白 → 422（Pydantic 校验）。

### 5.5 `DELETE /memories/{id}` → 204

硬删除；不存在或非本人 → 404。删除后该记忆不再出现在列表与任何模式的检索结果中。

### 5.6 `POST /memories/search` → 200 `MemorySearchResult`

请求体（`MemorySearchRequest`）：

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `q` | string | 必填 | 去首尾空白后非空，空白 → 422 |
| `scope` | string \| null | 不过滤 | 精确匹配；空串等同省略 |
| `layer` | string \| null | 不过滤 | 精确匹配；非法 → 422 |
| `mode` | `hybrid` \| `vector` \| `keyword` | `hybrid` | 检索策略；其他 → 422 |
| `top_k` | int | `5` | 1–50 |

响应：

```json
{
  "mode": "hybrid",
  "items": [
    {
      "id": 12, "scope": "knowledge", "layer": "decision", "title": "向量库选型",
      "content": "向量库用 pgvector，不引入独立向量库。", "tags": ["architecture"],
      "source_ref": null, "created_at": "2026-12-26T10:00:00", "updated_at": "2026-12-26T10:00:00",
      "score": 0.03278688524590164,
      "rrf_score": 0.03278688524590164,
      "vector_rank": 1, "keyword_rank": 1,
      "vector_score": 0.71, "keyword_score": 0.82,
      "matched_by": ["vector", "keyword"]
    }
  ]
}
```

`MemoryHit` = `MemoryRead` 全部字段 + `score` / `rrf_score` / `vector_rank` / `keyword_rank` / `vector_score` / `keyword_score` / `matched_by`，语义与 M1 的 `QueryHit` 完全一致：

- `vector`：pgvector 余弦距离（`<=>`），`score = vector_score = 余弦相似度`，`matched_by = ["vector"]`。
- `keyword`：复用 M1 关键词打分（`app/modules/query/infrastructure/keyword_sql.py` 的覆盖率 0.8 + 词频 0.2 公式，haystack 见 4.1），**不调用 embedding**；`score = keyword_score`，`matched_by = ["keyword"]`。
- `hybrid`：对 `q` 做一次 embedding；向量路与关键词路各取 `rrf_candidate_k(top_k) = min(max(top_k * 4, 20), 100)` 条候选，复用 `fuse_rankings`（RRF，`k = 60`）融合，`score = rrf_score`；两路都命中的记忆 `matched_by = ["vector", "keyword"]`，单路命中为 `["vector"]` 或 `["keyword"]`。
- 排序与并列规则沿用 M1：`rrf_score` 降序 → 单路最好名次升序 → 记忆 id 升序。
- `scope` / `layer` 过滤在两路召回与关键词打分之前生效（只在该用户、该过滤范围内取 top 候选）。
- 检索时的 embedding 失败（含维度不符）→ 502；`keyword` 模式永不调用 embedding。

### 5.7 错误码汇总

| 情况 | HTTP |
| --- | --- |
| 未认证 / API Key 失效或被吊销 | 401 |
| 请求体 / 查询参数校验失败（空 content、非法 layer / mode、超长、非法 source_ref） | 422 |
| 记忆不存在或属于他人（GET / PATCH / DELETE） | 404 |
| 写入时 embedding 维度与存储列不一致（POST / PATCH） | 409（无写入） |
| 写入时 embedding 上游失败（POST / PATCH） | 502（无写入） |
| 检索时 embedding 上游失败或维度不符（POST /memories/search 的 vector / hybrid） | 502 |

## 6. MCP 工具（`src/app/mcp_server.py`）

零新增依赖，沿用现有 JSON-RPC 实现与 `KnowledgeApiClient`；新增 3 个工具（总计 7 个），参数严格校验，未知参数 / 非法类型返回 `isError: true` 且不发起 HTTP 请求。

| 工具 | 参数 | 映射到 HTTP API |
| --- | --- | --- |
| `save_memory` | `content`（必填，非空字符串）、`scope?`（≤100）、`layer?`（`raw` \| `fact` \| `preference` \| `decision`，默认 `fact`）、`title?`（≤200，非空）、`tags?`（字符串数组，≤20 项，每项非空 ≤50） | `POST /memories`，body `{content, scope?, layer?, title?, tags?}`，省略的可选字段不发送 |
| `search_memory` | `query`（必填，非空字符串）、`scope?`、`layer?`、`mode?`（`hybrid` 默认 / `vector` / `keyword`）、`top_k?`（1–50，默认 5） | `POST /memories/search`，body `{q: query, scope?, layer?, mode?, top_k?}` |
| `list_memories` | `scope?`、`layer?`、`limit?`（1–500，默认 100） | `GET /memories?scope=&layer=&limit=`（仅发送已提供的参数） |

- 返回体原样透传 API 的 JSON（记忆字段 + 检索命中来源字段），错误以 `isError: true` + 文本返回。
- `initialize` 的 `instructions` 补充记忆工具说明。

## 7. 前端 Chat_Memory 页面（`/chat-memory`）

- 路由 `/chat-memory` 从 `PlaceholderView` 切换为 `views/chat-memory/MemoryView.vue`；`nav.ts` 中移除该菜单项的 `placeholder` 标记（侧栏不再显示「待建」）。
- 视觉与交互沿用 `WikiView` / `ApiKeysView`：同一套 `Card`、错误 / 成功提示条、`Button`、`Select`、`Input`、`Textarea`、`ConfirmDialog`，不引入新 UI 库或额外装饰。
- 筛选栏：`scope` 下拉（「全部 scope」+ 已知 scope 列表，选项来自全量加载结果与新建 / 编辑后的记忆）与 `layer` 下拉（全部 / L0 原始 `raw` / L1 事实 `fact` / L2 偏好 `preference` / L2 决策 `decision`）；切换即带 `scope` / `layer` 参数请求 `GET /memories`（服务端筛选）。
- 记忆卡片：展示层徽标、scope、标题、正文、标签、`source_ref`（如有）、更新时间；每条提供「编辑」「删除」（删除走二次确认）。
- 新建 / 编辑弹窗：`layer`、`scope`、`title`（可空，留空由正文推导）、`content`（必填）、`tags`（逗号分隔）、`source_ref`（可空）；提交调用 `POST /memories` 或 `PATCH /memories/{id}`，成功后刷新列表并提示。
- 检索弹窗：输入关键词，切换检索模式（混合 / 语义 / 关键词），可选 `scope` / `layer` 过滤；结果卡片展示层徽标、标题、正文、分数与命中来源标记「向量+关键词」/「向量」/「关键词」（与 Wiki 检索弹窗同一套样式与文案）。
- 演示模式提示沿用 `GET /health` 的 `embedding_provider === 'hash'` 判断（与 Wiki 一致）。

## 8. 验收标准

后端（DB 测试 `src/app/tests/test_memory.py`）：

1. CRUD：`POST /memories` 201 返回完整字段且**不含 `embedding`**；默认 `scope=global`、`layer=fact`、标题由正文首行推导、`tags=[]`；`GET /memories/{id}`、`PATCH`、`DELETE`（204）正常；删除后 `GET` 404 且检索不到。
2. `PATCH` 修改 `content` 会重算 embedding（向量随内容变化）；仅改 `title` / `scope` / `layer` / `tags` 时 embedding 调用次数为 0；`source_ref: null` 可清空。
3. 列表筛选与分页：`scope`、`layer` 单独与组合过滤正确；`limit` / `offset` 生效；按 `updated_at DESC, id DESC` 排序；非法 `layer` / 越界 `limit` → 422。
4. 混合检索：`hybrid`（默认）返回 `rrf_score`、`vector_rank`、`keyword_rank`、`matched_by`；精确错误码 / 中文专有名词在两路都命中时为 `["vector", "keyword"]` 且排第一；`keyword` 模式不调用 embedding（monkeypatch 断言）；`vector` 模式返回余弦分与 `["vector"]`；`scope` / `layer` 过滤在三种模式下都生效。
5. 跨用户隔离：用户 B 对用户 A 的记忆 `GET` / `PATCH` / `DELETE` 均 404；`GET /memories` 与 `POST /memories/search`（三种模式）不返回他人记忆。
6. API Key 鉴权：用 JWT 创建 `kb_...` Key 后，凭 `X-API-Key` 可 `POST /memories`、`GET /memories`、`POST /memories/search`，记忆归属 Key 所属用户；吊销后 401；未认证 401。
7. 维度不符：写入（POST / PATCH）时 embedding 维度与存储列不一致 → 409 且不落库 / 旧内容与旧向量不变；embedding 上游失败 → 502 且无写入；检索时 embedding 失败 → 502。
8. 校验：空 `content`、空白 `scope`、空白 `title`、非法 `layer` / `mode`、超长 `content`、非法 `source_ref`（绝对路径 / 盘符 / `..`）→ 422；`tags` 逗号拆分、去重、去空。
9. 老库兼容：`prepare_schema` 重复执行幂等，`memories` 表与 HNSW 索引存在。
10. RRF 纯函数：`fuse_rankings` 的公式、并列规则与 `fuse_hybrid_hits` 既有测试全部保持通过。

MCP（离线测试 `src/app/tests/test_mcp_server.py`，`httpx.MockTransport` + 子进程 stdio 往返）：

1. `tools/list` 返回 7 个工具，3 个新工具的 schema 包含正确的必填项、枚举与范围。
2. `save_memory` → `POST /memories`，完整参数与省略可选字段两种请求体都正确；`search_memory` → `POST /memories/search`（`query` 映射为 `q`）；`list_memories` → `GET /memories` 且只带已提供的查询参数。
3. 非法参数（空 content、非法 layer / mode、top_k / limit 越界、tags 非字符串数组、未知参数）返回 `isError` 且不发起 HTTP 请求；HTTP 错误原样透传为 `isError`。

前端（ego-browser 冒烟，真实前后端）：

1. 登录后进入 `/chat-memory`：新建记忆（选择 layer / scope / tags）→ 卡片出现。
2. 按 scope、layer 筛选 → 列表按服务端过滤结果更新。
3. 打开检索弹窗搜索关键词 → 命中卡片展示「向量+关键词」来源标记与 RRF 分数。
4. 编辑记忆（改正文）→ 卡片更新；删除记忆（二次确认）→ 卡片消失、检索不再命中。

## 9. 风险与缓解

| 风险 | 缓解 |
| --- | --- |
| 记忆污染（写入错误 / 过时事实） | 每条记忆带 `source_ref` 可溯源；用户可逐条编辑 / 删除；本轮不做自动抽取，避免模型幻觉写入 |
| 隐私泄露 | 严格按 `user_id` 隔离，跨用户一律 404；`source_ref` 拒绝绝对路径 / 盘符 / `..`；响应不返回向量 |
| 与文档检索混淆 | 记忆独立成表、独立接口 `/memories/*`，不混入 `/queries`；MCP 工具命名区分 `*_knowledge` 与 `*_memor*` |
| embedding 维度切换 | 写入前比对 `memories.embedding` 存储列维度，不符 409 不写脏数据；检索失败 502 |
| 关键词路全表扫描 | 先按 `user_id`（及 `scope` / `layer`）过滤再打分；个人记忆体量小，暂不需要 `pg_trgm` |
| 老库升级 | 新表由 `create_all` 自动创建，HNSW 索引 `IF NOT EXISTS` 幂等创建，不影响既有表与数据 |
