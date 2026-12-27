<div align="center">

# 企业自建RAG知识库

**一站式私有化 RAG 知识底座：导入文档 → 切块向量化 → 混合检索（RRF）→ AI 引用问答 → 跨会话记忆**

FastAPI · PostgreSQL + pgvector · Vue 3 · MCP Server · 零云依赖

[![Backend](https://img.shields.io/badge/backend-FastAPI-009688)](#)
[![DB](https://img.shields.io/badge/storage-PostgreSQL%20%2B%20pgvector-336791)](#)
[![Frontend](https://img.shields.io/badge/frontend-Vue%203%20%2B%20Vite-42b883)](#)
[![MCP](https://img.shields.io/badge/tools-MCP%207%20tools-3b5bdb)](#)
[![License](https://img.shields.io/badge/license-MIT-blue)](#license)

</div>

## 这是什么

企业自建RAG知识库把「文档知识」变成「可检索、可问答、可被 Agent 接入」的资产，并且**全部跑在你自己的基础设施上**：一条 `make start` 拉起 API、Web 控制台和本地 PostgreSQL + pgvector，数据、向量与记忆都不出内网。

## 核心能力

| 能力 | 说明 |
| --- | --- |
| 🔀 **混合检索 + RRF** | pgvector 余弦语义召回 + PostgreSQL 关键词召回，RRF(k=60) 融合名次；`hybrid` / `vector` / `keyword` 可切换，每条命中带 `matched_by`、双路名次与 `rrf_score`，全程可解释。 |
| 🔑 **API Key 访问** | 创建时只展示一次 `kb_...`，服务端仅存 SHA-256 摘要 + 8 位前缀；`X-API-Key` 或 `Bearer` 均可访问，吊销即生效。 |
| 🧩 **MCP 7 工具** | 纯标准库 MCP Server（stdio JSON-RPC 2.0），Claude Code / Codex 直接挂载：知识库检索、问答、分块预览与 Chat Memory 读写。 |
| 📦 **增量同步 CLI** | 按 `(库, 相对路径)` + 内容哈希对比，未变化的文件零 embedding；支持 `--dry-run` / `--prune` / `--json`。 |
| 🧠 **Chat Memory** | L0 原始 / L1 事实 / L2 偏好·决策分层记忆，带 scope、tags、source_ref，复用同一套混合检索。 |
| 📊 **检索评测 CLI (M4)** | 黄金数据集上计算 Recall@K / HitRate@K / MRR@K / NDCG@K，支持直连 PostgreSQL 或对运行中的 API 复评。 |
| 🖥️ **企业级控制台** | Vue 3 + Tailwind 4 控制台：Wiki 工作台、Chat_Memory、API Key 三大页面，导入 / 检索 / 问答 / 分块预览全流程可视。 |
| 🇨🇳 **中文优先 & 私有化** | 文档、界面与错误语义均为中文；可选接入任意 OpenAI 兼容 LLM / Ollama，未配置时优雅降级为纯检索模式。 |

## 架构简图

```text
┌─────────────────────────────── 浏览器 / Claude Code / Codex ───────────────────────────────┐
│  Vue 3 控制台 (web/)            MCP Server (mcp_server.py)        sync_cli.py / eval_cli.py    │
└───────────────┬───────────────────────────┬───────────────────────────────┬─────────────────┘
                │ HTTP /api (JWT)           │ HTTP + API Key                │ HTTP + API Key
┌───────────────▼───────────────────────────▼───────────────────────────────▼─────────────────┐
│                          FastAPI (src/app) · 垂直切片分层模块                                │
│   auth · user · library · document · query · api_key · memory                                │
│   application(用例/DTO) ─ domain(实体/仓储契约) ─ infrastructure(SQL/HTTP 适配) · api(路由)    │
└───────────────┬─────────────────────────────────────────────┬───────────────────────────────┘
                │ async SQLAlchemy                            │ OpenAI 兼容 HTTP
┌───────────────▼──────────────────────────┐   ┌──────────────▼──────────────────────────────┐
│ PostgreSQL 17 + pgvector（向量 / 关键词 / 记忆）│   │ Embedding（hash / openai / ollama）· LLM 可选 │
└──────────────────────────────────────────┘   └─────────────────────────────────────────────┘
```

## 快速开始

前置条件：`git`、`uv`（自动管理 Python 3.11）、Node.js + `pnpm`，以及 PostgreSQL 17 + pgvector（有 Docker 时 `make db` 自动拉起容器）。

```bash
git submodule update --init   # package/ 是 fastgen-cli 子模块
make setup                    # .env / web/.env + Postgres + pnpm install + uv sync
make dev                      # API http://localhost:8000 · Web http://localhost:5173
```

常用命令：`make test`（后端测试）· `make lint` / `make format`（ruff）· `make typecheck` / `make build`（前端），完整列表见下方表格与 `Makefile`。

## 开源说明

- 许可证：[MIT](LICENSE) © YIbaikaishui。
- 仓库内所有示例密钥、邮箱、路径均为占位符；请复制 `.env.example` 到本地 `.env` 并填入你自己的凭据，**不要提交 `.env`**。
- 欢迎 Issue / PR；提交前请跑 `make test`、`make lint`、`make typecheck`。

## 功能概览

- **混合检索（Hybrid Search + RRF）**：`hybrid`（默认）、`vector`、`keyword` 三种检索模式。`hybrid` 同时走 pgvector 余弦语义召回与 PostgreSQL 关键词召回，按 RRF（k=60）融合名次；每条命中带 `matched_by`（`vector` / `keyword` / 两者）、`vector_rank`、`keyword_rank`、`rrf_score` 等可解释字段，前端展示「向量+关键词」来源标记。
- **API Key**（`/api-keys`）：创建时展示一次完整 `kb_...` Key，服务端只保存 SHA-256 摘要与 8 位前缀；支持 `X-API-Key` 或 `Authorization: Bearer kb_...` 访问知识库、文档、检索接口，吊销后立即 401；页面展示前缀、创建时间、最后使用时间并可确认吊销。
- **MCP Server**：`src/app/mcp_server.py` 用纯标准库 JSON-RPC 2.0 over stdio 实现 MCP 协议，通过 HTTP 代理后端 API，暴露 7 个工具：知识库 `list_libraries`、`search_knowledge`、`ask_knowledge`、`get_document_chunks`，以及 Chat Memory `save_memory`、`search_memory`、`list_memories`；Claude Code / Codex 可直接挂载。
- **Chat Memory（M3 分层事实记忆）**：`/memories` 接口与 `memories` 表按用户隔离保存分层记忆——L0 原始 `raw`、L1 原子事实 `fact`（默认）、L2 稳定 `preference` / `decision`，带 `scope`（如项目名或 `global`）、`tags` 与可溯源 `source_ref`。`POST /memories/search` 复用 M1 的关键词打分与 RRF（k=60）融合，支持 `hybrid` / `vector` / `keyword` 并返回 `matched_by` 等可解释字段；前端「资产管理 → Chat_Memory」（`/chat-memory`）支持按 scope / layer 筛选、卡片式新建 / 编辑 / 删除与带「向量+关键词」来源标记的检索弹窗。本轮只做手工 / HTTP / MCP 写入与检索，不做 LLM 自动抽取。
- **项目文档增量同步（M2）**：`POST /documents/sync` 按 `(library_id, source_path)` 与 `content_hash`（SHA-256）对比仓库文件清单，新增 / 变更才切块与 embedding，未变化零开销；`src/app/sync_cli.py` 纯标准库扫描目录、只上传 POSIX 相对路径，支持 `--dry-run`、`--prune`、`--json`、`--library`、`--ignore`、`--include-ext`。
- **架构文档**：路线图（对标 WeKnora / TencentDB-Agent-Memory，M1–M4）见 [`docs/specs/ROADMAP.md`](docs/specs/ROADMAP.md)，M1 接口契约与验收标准见 [`docs/specs/M1-hybrid-apikey-mcp.md`](docs/specs/M1-hybrid-apikey-mcp.md)，M2 增量同步规范见 [`docs/specs/M2-doc-sync-cli.md`](docs/specs/M2-doc-sync-cli.md)，M3 Chat Memory 规范见 [`docs/specs/M3-chat-memory.md`](docs/specs/M3-chat-memory.md)，M4 评测基准规范见 [`docs/specs/M4-eval-benchmark.md`](docs/specs/M4-eval-benchmark.md)；面试向架构总览（模块职责、技术取舍、实测数字、已知局限）见 [`docs/INTERVIEW.md`](docs/INTERVIEW.md)。
- **检索评测（M4）**：`eval/dataset.json` 是 17 篇短文档 + 30 条分层查询（`exact_code` / `keyword_cn` / `paraphrase` / `cross_doc`）的黄金数据集；`src/app/eval_cli.py`（零新增依赖）计算文档级 `Recall@K` / `HitRate@K` / `MRR@K` / `NDCG@K`，支持 `--mode direct`（临时 PostgreSQL schema 内走真实入库与检索链路，跑完即删，不碰业务数据）与 `--mode http`（对运行中的 API 用临时知识库复评），输出 Markdown 表格或 `--json`。本机 hash 演示模式基线（含"为什么 hybrid 反而更低"的分析）见 [`docs/benchmarks/retrieval-baseline.md`](docs/benchmarks/retrieval-baseline.md)。
- **Wiki 知识库工作台**（`/wiki`）
  - 导入文档：粘贴文本，或拖拽/选择 `.txt` / `.md` / `.markdown` / `.json` / `.csv` 文件直传（UTF-8，≤ 2 MB，默认标题取文件名去扩展名）。
  - 知识库管理：新建、重命名、删除非默认知识库（删除带二次确认，会级联删除其中的文档与切片）；默认知识库受保护，不可重命名或删除。
  - 文档表格：查看详情（原文 / 分块预览 Tab 切换，展示分块序号、字数和内容）、编辑标题与正文（保存后自动重新切块并重算向量）、按当前 embedding 模型「重建向量」、按当前知识库「全部重建向量」、单条或批量删除。
  - 检索与问答弹窗：「片段检索 / AI 问答」两种模式。片段检索返回命中切片、来源文档标题与相似度分数，并对命中片段中的查询关键词做纯前端安全高亮（文本节点渲染，不使用 `v-html`）；AI 问答配置 LLM 后展示回答正文与可点击的引用来源卡片（点击可直接打开对应文档的分块预览并定位高亮该分块），未配置时提示当前处于纯检索模式并只返回检索片段。
- **RAG 问答闭环**：`POST /queries/ask` 先做向量检索，再由可选的 OpenAI 兼容 LLM 基于检索片段生成回答并标注 `[1]` / `[2]` 引用；无命中、无 key、LLM 故障都有明确降级或错误语义。
- **账户安全**：`/users` 仅允许操作自己的账号，跨用户读写删返回 403；公开注册走 `/auth/register`。
- **检索模式提示**：`GET /health` 返回当前 embedding 与 LLM 配置，前端据此提示是否处于演示模式 / 纯检索模式。

## 快速开始

前置条件：

- git、Python 3.11（由 `uv` 自动管理）、Node.js + pnpm
- PostgreSQL + pgvector：有 Docker 时 `make db` 会自动启动 `pgvector/pgvector` 容器；没有 Docker 时使用本机 5432 上已安装 pgvector 的 Postgres，并提前准备 `knowledge` 库和 `knowledge/knowledge` 账号（默认 `DATABASE_URL` 见 `.env.example`）

```bash
git submodule update --init   # package/ 是 fastgen-cli 子模块，未初始化时 uv sync 会失败
make setup                    # 生成 .env / web/.env、准备 Postgres、pnpm install、uv sync
make dev                      # 同时启动 API (http://localhost:8000) 与 Web (http://localhost:5173)
```

常用命令（完整列表见 `Makefile`）：

| 命令 | 作用 |
| --- | --- |
| `make api` / `make web` | 只启动后端 / 前端 |
| `make test` | 后端 pytest（需要 Postgres） |
| `make lint` / `make format` | 后端 ruff 检查 / 格式化 |
| `make typecheck` / `make build` | 前端 vue-tsc 类型检查 / 生产构建 |

## 接口一览

除 `/health`、`/auth/register`、`/auth/login` 外均需要认证：`Authorization: Bearer <JWT>`，或 API Key（`X-API-Key: kb_...` 或 `Authorization: Bearer kb_...`）。`/api-keys` 管理接口只接受 JWT，API Key 不能签发或吊销 Key。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | 服务、embedding 与 LLM 配置：`embedding_provider` / `embedding_model` / `embedding_dimension` / `llm_configured` / `llm_model`（未配置时为 `null`） |
| POST | `/auth/register` / `/auth/login` | 注册 / 登录，登录返回 `{ access_token, token_type }` |
| GET | `/auth/me` | 当前登录用户 |
| GET | `/users` | 仅返回当前用户自己（不泄露其他用户列表） |
| GET/PATCH/DELETE | `/users/{id}` | 仅本人可读写删；操作他人账号返回 403，用户不存在返回 404 |
| POST | `/users` | 已禁用，固定返回 403；创建账号请使用 `/auth/register` |
| GET/POST | `/libraries` | 列出（首次访问自动创建默认库）/ 新建知识库 |
| GET/PATCH/DELETE | `/libraries/{id}` | 详情 / 重命名 / 删除；只能访问自己的库，默认库不可删除（409） |
| POST | `/documents` | 以 JSON `{ title, content, library_id? }` 导入文档 |
| POST | `/documents/upload` | 以 `multipart/form-data` 上传 UTF-8 文本文件（见下文） |
| GET | `/documents` | 列出文档，可带 `library_id`、`limit`（默认 100，最大 500）、`offset`（默认 0），见「文档列表分页」 |
| POST | `/documents/reindex` | 批量重建向量，可选 `library_id` 限定知识库；返回 `{ reindexed_documents, reindexed_chunks }` |
| POST | `/documents/sync` | 增量同步仓库文件 `{ library_id?, files: [{ source_path, title?, content }], prune?, dry_run? }`，按 `source_path` + `content_hash` 判定 added / updated / skipped / pruned，见「项目文档增量同步」 |
| GET | `/documents/{id}` | 文档详情（含完整正文），仅限自己的文档，否则 404 |
| GET | `/documents/{id}/chunks` | 分块预览：按序号升序返回 `[{ chunk_index, char_count, content }]`，不含 embedding 向量 |
| PATCH | `/documents/{id}` | 编辑 `title` 和/或 `content`（见下文） |
| POST | `/documents/{id}/reindex` | 按当前 embedding 模型重算该文档已有切片的向量 |
| DELETE | `/documents/{id}` | 删除文档及其切片 |
| POST | `/queries` | 检索 `{ q, library_id?, top_k?, mode? }`，`mode` 为 `hybrid`（默认）/ `vector` / `keyword`，返回 `{ library_id, mode, items }`（见「混合检索」） |
| POST | `/queries/ask` | 检索增强问答 `{ q, library_id?, top_k?, mode? }`，返回 `mode` / `retrieval_mode` / `answer` / `citations` / `hits` / `notice`（见「AI 问答」） |
| POST | `/api-keys` | 创建 API Key（仅 JWT），`{ name }` → 201，响应中的完整 `key` **只返回这一次** |
| GET | `/api-keys` | 当前用户未吊销的 Key 列表（仅 JWT，脱敏：只有 `key_prefix`，不含 `key` / `key_hash`） |
| DELETE | `/api-keys/{id}` | 吊销 API Key（仅 JWT；软吊销、幂等 204；不存在或非本人 404） |
| POST | `/memories` | 写入一条分层记忆 `{ content, scope?, layer?, title?, tags?, source_ref? }` → 201，对 `content` 计算 embedding；维度不符 409、embedding 失败 502；响应不含向量 |
| GET | `/memories` | 列出当前用户的记忆，`scope?`、`layer?`（`raw`/`fact`/`preference`/`decision`）、`limit?`（默认 100，最大 500）、`offset?`；按 `updated_at` 倒序 |
| POST | `/memories/search` | 检索记忆 `{ q, scope?, layer?, mode?, top_k? }`，`mode` 为 `hybrid`（默认）/ `vector` / `keyword`，返回 `{ mode, items }`，命中带 `matched_by` / 名次 / `rrf_score`（见「Chat Memory」） |
| GET/PATCH/DELETE | `/memories/{id}` | 详情 / 编辑（仅 `content` 变更时重算 embedding；`source_ref: null` 清空）/ 删除（204）；仅限本人，他人或不存在 404 |

### 文件上传导入

`POST /documents/upload`，`multipart/form-data`：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | UTF-8 文本文件，后缀支持 `.txt` / `.md` / `.markdown` / `.json` / `.csv`，大小上限 2 MB |
| `title` | 否 | 文档标题；留空时取文件名去掉扩展名 |
| `library_id` | 否 | 目标知识库；省略时写入默认库 |

```bash
curl -X POST http://localhost:8000/documents/upload \
  -H "Authorization: Bearer <token>" \
  -F "file=@notes.md;type=text/markdown"
```

错误约定：

| 情况 | 状态码 | 说明 |
| --- | --- | --- |
| 后缀不支持或缺失 | 415 | 响应 `detail` 列出允许的后缀 |
| 文件超过 2 MB | 413 | 不读取超出上限的内容 |
| 非 UTF-8 / 含 NUL 字节的二进制内容 | 400 | 提示仅接受 UTF-8 纯文本 |
| 空文件或纯空白内容 | 400 | 无可入库文本 |
| `title` 超过 500 字符 | 422 | 与 `documents.title` 列宽一致 |
| 目标 `library_id` 不存在或不属于当前用户 | 404 | 不泄露他人知识库 |
| embedding 维度与已建表结构不符 | 409 | 需按「切换模型与维度」重建 schema |
| embedding 服务调用失败 | 502 | 透传上游失败原因 |

### 文档详情与编辑

- `GET /documents/{id}` 返回完整正文；文档不存在或不属于当前用户时返回 404。
- `PATCH /documents/{id}` 接受 `{ "title"?: string, "content"?: string }`，省略的字段保持不变：
  - 只改 `title`：不触发切块与 embedding，切片保持原样。
  - 修改 `content`：校验非空后重新切块并重算全部切片向量，新切片整体替换旧切片；正文空白返回 400，空字符串由 schema 校验返回 422。
  - embedding 维度与存储列不一致时返回 409，且原文档标题、正文与切片保持不变（先完成校验与向量计算，再落库）。
  - 跨用户或文档不存在返回 404。

### 分块预览

`GET /documents/{id}/chunks` 返回该文档的分块列表（仅本人文档，不存在或非本人返回 404），按 `chunk_index` 升序：

```json
[
  { "chunk_index": 0, "char_count": 500, "content": "第一块正文……" },
  { "chunk_index": 1, "char_count": 412, "content": "第二块正文……" }
]
```

- `chunk_index` 即切片序号 `ordinal`（从 0 开始），`char_count` 为该分块字符数。
- 不返回 embedding 向量，避免响应过大。前端文档详情弹窗的「分块预览」Tab 调用该接口排查切块效果。

### 文档列表分页

`GET /documents` 支持可选查询参数，响应仍是文档数组（结构不变，向后兼容）：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `library_id` | 默认库 | 只列出指定知识库（必须是自己的库，否则 404） |
| `limit` | `100` | 每页数量，取值 1–500；超出范围返回 422 |
| `offset` | `0` | 跳过的文档数，按文档 id 升序；超出总数返回 `[]` |

不传 `limit` 时最多返回 100 条；需要更多请显式分页拉取。

### 批量重建向量

`POST /documents/reindex` 按当前 embedding 配置重算分块向量（只重算已有切片的向量，不重新切块）：

- 可选查询参数 `library_id`：只重建该知识库（必须是自己的库，否则 404）；省略时重建当前用户**全部知识库**下的全部文档。
- 成功返回 `{ "reindexed_documents": 3, "reindexed_chunks": 14 }`（无文档时为 `0 / 0`，无分块的文档会被跳过）。
- 先完成全部向量计算再一次性落库：embedding 维度与存储列不一致返回 409，上游 embedding 调用失败返回 502，两种情况都不会改动任何旧向量。
- 需要登录，且作用范围始终限定在当前用户自己的文档内。

### 项目文档增量同步（M2）

`POST /documents/sync` 把一组仓库文件同步进一个知识库（JWT 或 API Key 均可）。文档按 `(library_id, source_path)` 识别，服务端计算 `content_hash = sha256(content.strip())` 并与已存值比对：

| 情况 | 动作 | 是否调 embedding |
| --- | --- | --- |
| 该库内没有同 `source_path` 的文档 | `added`：新增文档并切块向量化 | 是 |
| 已存在且 `content_hash` 变化 | `updated`：原子替换正文、标题、哈希与全部切片 | 是 |
| 已存在、哈希相同但标题不同 | `updated`：仅更新标题 | 否 |
| 已存在且哈希与标题都相同 | `skipped`：零写入 | 否 |
| `prune=true` 且库内已同步文档的 `source_path` 不在本次清单中 | `pruned`：删除该文档及切片 | 否 |

- 请求体：`{ "library_id"?: int, "files": [{ "source_path": "docs/guide.md", "title"?: "...", "content": "..." }], "prune"?: false, "dry_run"?: false, "manifest"?: ["docs/guide.md", ...] }`；`title` 省略时取 `source_path`。`manifest` 是可选的本次全量路径清单（≤ 10000 条），只影响 `prune` 的保留集合（保留 = `files` 路径 ∪ `manifest`），供分批上传的客户端使用。
- 返回：`{ library_id, dry_run, added, updated, skipped, pruned, results: [{ source_path, action, document_id, title, content_hash }] }`，四个计数为整数，`results` 先按请求顺序列出文件结果、再按路径列出被 prune 的文档。
- `dry_run=true` 只返回同样的计划（`added` 的 `document_id` 为 `null`），不写库、不调用 embedding。
- `prune` 只作用于目标库内带 `source_path` 的同步文档，**手工粘贴 / 上传的文档永不被删除**；其他知识库不受影响。
- `source_path` 必须是 POSIX 相对路径：服务端拒绝绝对路径、盘符、`..`，并把 `\` 规范为 `/`；批内重复（规范化后）返回 422。
- 校验：单文件 UTF-8 正文 ≤ 2 MiB、批次 ≤ 200 个文件且总量 ≤ 8 MiB（超限 413）；空正文 / 含 NUL 返回 400；库不存在或非本人 404；embedding 维度不符 409、上游失败 502 —— 整批先校验并算完全部向量再单事务写入，失败时不改动任何旧数据。
- 文档列表 / 详情（`DocumentRead`）新增可选字段 `source_path`、`content_hash`（手工文档的 `source_path` 为 `null`）；Wiki 文档列表会在标题下方显示同步来源路径。

**增量同步 CLI**（`src/app/sync_cli.py`，纯标准库，无新增依赖）：

```bash
# 先看计划（不写库、不调 embedding）
KNOWLEDGE_API_KEY=kb_your_api_key_here \
  uv run python src/app/sync_cli.py ./docs --library "My Project" --dry-run

# 首次同步 / 之后重复执行：未变化的文件自动 skipped
KNOWLEDGE_API_URL=http://localhost:8000 KNOWLEDGE_API_KEY=kb_your_api_key_here \
  uv run python src/app/sync_cli.py ./docs --library "My Project"

# 删除仓库里已删掉的文件对应的知识库文档；JSON 输出便于脚本消费
uv run python src/app/sync_cli.py ./docs --library "My Project" --prune --json

# 指定扩展名与忽略规则
uv run python src/app/sync_cli.py ./repo --include-ext md,txt --ignore drafts --ignore "*.log"
```

| 参数 / 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `DIR`（位置参数） | 必填 | 要同步的目录 |
| `--url` / `KNOWLEDGE_API_URL` | `http://localhost:8000` | 后端根地址 |
| `--api-key` / `KNOWLEDGE_API_KEY` | 空 | `kb_...` 以 `X-API-Key` 发送，其他值以 `Authorization: Bearer` 发送 |
| `--library <id\|name>` | 默认库 | 纯数字按 id；否则按知识库名称精确匹配 |
| `--dry-run` / `--prune` | 关 | 透传给服务端；`--prune` 在所有文件批次之后以最后一个 `files: []` + 全量 `manifest` 请求计算，不会误删其他批次的文件 |
| `--json` | 关 | stdout 只输出一份 JSON 汇总（含 `warnings`），警告与日志走 stderr |
| `--ignore PATTERN` | 空 | 可重复的 glob 规则；不含 `/` 匹配任意层级的名称，含 `/` 匹配相对路径 |
| `--include-ext EXT` | `.txt,.md,.markdown,.json,.csv` | 可重复 / 逗号分隔，大小写不敏感 |
| `KNOWLEDGE_TIMEOUT_SECONDS` | `120` | HTTP 超时（秒） |

- 自动跳过目录：`.git`、`node_modules`、`.venv`、`dist`、`build`、`__pycache__` 以及任意隐藏目录；同时跳过隐藏文件、指向根目录之外的符号链接和超过 2 MB 的文件；非 UTF-8 / 二进制 / 空文件会给出警告并跳过。
- **只上传相对 POSIX 路径**（`docs/guide.md`），绝不包含本机绝对路径、盘符或用户名；`title` 默认用该相对路径。
- 自动分批（每批 ≤ 200 文件、正文总量 ≤ 8 MiB），汇总各批计数与 `results`。
- 退出码：`0` 成功；`1` API 错误 / 网络不可达 / 非 JSON 响应；`2` 用法或配置错误（缺 Key、目录不存在、库名找不到、非法扩展名）。
- 完整契约与验收标准见 [`docs/specs/M2-doc-sync-cli.md`](docs/specs/M2-doc-sync-cli.md)。

### AI 问答（RAG）

`POST /queries/ask`，请求体与 `POST /queries` 相同：`{ "q": "...", "library_id"?: number, "top_k"?: number, "mode"?: "hybrid" | "vector" | "keyword" }`（`top_k` 默认 5，范围 1–50，`mode` 默认 `hybrid`）。流程：先按 `mode` 检索取 top_k 个命中，再视配置决定是否调用 LLM。响应里的 `mode` 表示回答模式（`llm` / `retrieval_only`），`retrieval_mode` 回显本次使用的检索模式。

| 场景 | `mode` | `answer` | `hits` | `citations` | HTTP |
| --- | --- | --- | --- | --- | --- |
| 未配置 `LLM_API_KEY` | `retrieval_only` | `null` | 检索命中 | `[]` | 200 |
| 检索无命中（知识库为空） | `retrieval_only` | `null` | `[]` | `[]` | 200 |
| 已配置 LLM 且生成成功 | `llm` | 回答正文 | 检索命中 | 引用来源 | 200 |
| 已配置 LLM 但调用失败 / 返回异常 | — | — | — | — | 502 |
| `library_id` 不存在或不属于当前用户 | — | — | — | — | 404 |

响应示例（已配置 LLM）：

```json
{
  "library_id": 1,
  "mode": "llm",
  "retrieval_mode": "hybrid",
  "answer": "猫喜欢在阳光下睡觉 [1]，而狗在夜里吠叫 [2]。",
  "citations": [
    { "ref": 1, "document_id": 10, "title": "Cats", "chunk_index": 0, "score": 0.93 },
    { "ref": 2, "document_id": 11, "title": "Dogs", "chunk_index": 0, "score": 0.51 }
  ],
  "hits": [
    {
      "chunk_id": 21,
      "document_id": 10,
      "document_title": "Cats",
      "ordinal": 0,
      "content": "Cats sleep in sunbeams.",
      "score": 0.93
    }
  ],
  "notice": null
}
```

- **严格基于片段**：系统提示词要求模型只使用本次检索传入的片段作答，用 `[1]`、`[2]` 标注引用，信息不足时明确说明，不用外部知识。
- **引用编号**：`citations[].ref` 从 1 开始，与回答中的 `[ref]` 及传给模型的片段编号一一对应；`chunk_index` 与分块预览的 `chunk_index` 相同（从 0 开始），前端据此直接打开对应文档的分块预览并定位高亮。
- **降级提示**：`retrieval_only` 时 `notice` 给出清晰提示（未配置 LLM / 未检索到内容）；未配置 key 时仍会返回检索到的 `hits`，不会 500。
- 前端检索弹窗的「AI 问答」Tab 在未配置 LLM 时展示纯检索模式提示与命中片段；配置后展示回答正文与可点击的引用来源卡片。

### 混合检索（Hybrid Search + RRF）

`POST /queries` 与 `POST /queries/ask` 都支持 `mode`：

| mode | 召回方式 | `score` 含义 | 调用 embedding |
| --- | --- | --- | --- |
| `hybrid`（默认） | 向量路与关键词路各取候选池 `min(max(top_k * 4, 20), 100)` 条，按 RRF（k=60）融合后取 `top_k` | RRF 分 `Σ 1/(60 + rank)` | 是 |
| `vector` | 仅 pgvector 余弦近邻（HNSW 索引） | 余弦相似度 | 是 |
| `keyword` | 仅 PostgreSQL 关键词打分：英文整词/子串 + 中文整段/2-gram 子串，覆盖率 0.8 + 词频 0.2 | 关键词分 `[0, 1]` | 否 |

每条命中（`items[]` / `hits[]`）除原有字段外还带可解释字段：

| 字段 | 说明 |
| --- | --- |
| `rrf_score` | hybrid 下的 RRF 分（与 `score` 相等）；其它模式为 `null` |
| `vector_rank` / `keyword_rank` | 在对应路径候选池中的 1 起名次；未被该路召回为 `null` |
| `vector_score` / `keyword_score` | 两路各自的原始分 |
| `matched_by` | 命中来源：`["vector","keyword"]` / `["vector"]` / `["keyword"]` |

```bash
curl -X POST http://localhost:8000/queries \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"q": "ERR_QUOTA_EXCEEDED", "top_k": 5, "mode": "hybrid"}'
```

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
      "keyword_score": 0.82,
      "matched_by": ["vector", "keyword"]
    }
  ]
}
```

- 关键词路完全基于现有 PostgreSQL 的参数化 SQLAlchemy 表达式，不引入外部搜索引擎，也不需要 `pg_trgm` 扩展（本机 PG17 可创建 `pg_trgm 1.6`，留作规模化优化）；`keyword` 模式不调用 embedding，适合精确错误码、函数名、配置键与中文专有名词。
- 默认模式为 `hybrid`，因此不传 `mode` 时 `score` 是 RRF 分（约 `0.016–0.033`）；需要余弦分请显式传 `mode: "vector"` 或读取 `vector_score`。
- 前端检索弹窗提供「混合 / 语义 / 关键词」切换，命中卡片显示「向量+关键词」「向量」「关键词」来源标记，分数按模式显示为 `RRF 0.0328` / `余弦 0.812` / `关键词 0.960`，悬停可看两路名次与原始分。

### API Key

在控制台「组织与权限 → API Key」（`/api-keys`）创建：输入用途名后，弹窗会展示一次完整 Key（`kb_` + 43 位随机字符），关闭后只能看到前 8 位前缀。

```bash
# 创建（仅 JWT；响应中的 key 只返回这一次）
curl -X POST http://localhost:8000/api-keys \
  -H "Authorization: Bearer <jwt>" -H "Content-Type: application/json" \
  -d '{"name": "Claude Code"}'

# 用 API Key 访问知识库 / 文档 / 检索（两种头任选其一）
curl http://localhost:8000/libraries -H "X-API-Key: kb_your_api_key_here"
curl -X POST http://localhost:8000/queries \
  -H "Authorization: Bearer kb_your_api_key_here" -H "Content-Type: application/json" \
  -d '{"q": "配额用尽", "mode": "hybrid"}'

# 吊销（仅 JWT；吊销后下一次请求立即 401）
curl -X DELETE http://localhost:8000/api-keys/<id> -H "Authorization: Bearer <jwt>"
```

- 服务端只保存 SHA-256 摘要（`key_hash`）与前 8 位 `key_prefix`，数据库与列表接口都不含明文 Key；`last_used_at` 在每次成功鉴权时更新。
- 使用 API Key 的请求完全等价于 Key 所属用户：数据按该用户隔离，访问他人知识库 / 文档 / Key 一律 404。
- API Key 管理接口（`/api-keys`）只接受 JWT，泄露的 Key 不能自助签发或吊销 Key。

### Chat Memory（M3 分层事实记忆）

在控制台「资产管理 → Chat_Memory」（`/chat-memory`）管理记忆，或通过 HTTP / MCP 读写。每条记忆归属一个用户，带 `scope`（如项目名或 `global`）与 `layer`：

| 层 | `layer` | 含义 |
| --- | --- | --- |
| L0 原始层 | `raw` | 会话原文片段、引用、未加工记录 |
| L1 事实层 | `fact`（默认） | 原子事实，一条只讲一件事 |
| L2 稳定层 | `preference` / `decision` | 跨会话稳定的偏好、已拍板的决策 |

```bash
# 写入（JWT 或 API Key 均可；title 省略时取正文首行，tags 为字符串数组）
curl -X POST http://localhost:8000/memories \
  -H "X-API-Key: kb_your_api_key_here" -H "Content-Type: application/json" \
  -d '{"content": "向量库用 pgvector，不引入独立向量库。", "scope": "knowledge", "layer": "decision", "tags": ["architecture", "pgvector"], "source_ref": "codex/session-42"}'

# 列表（scope / layer 过滤 + limit / offset 分页，按 updated_at 倒序）
curl "http://localhost:8000/memories?scope=knowledge&layer=decision&limit=50" -H "X-API-Key: kb_your_api_key_here"

# 检索：mode = hybrid（默认，向量 + 关键词 RRF 融合）/ vector / keyword（不调用 embedding）
curl -X POST http://localhost:8000/memories/search \
  -H "X-API-Key: kb_your_api_key_here" -H "Content-Type: application/json" \
  -d '{"q": "向量库选型", "scope": "knowledge", "mode": "hybrid", "top_k": 5}'
```

- **检索**：`hybrid` 复用 M1 的关键词打分（`keyword_sql.py`，覆盖率 0.8 + 词频 0.2，haystack 为 `title + content + tags`）与 RRF（k=60，`fusion.py` 的 `fuse_rankings`）；命中带 `score`、`rrf_score`、`vector_rank`、`keyword_rank`、`vector_score`、`keyword_score`、`matched_by`（`["vector","keyword"]` / `["vector"]` / `["keyword"]`）。`scope` / `layer` 过滤在两路召回前生效；`keyword` 模式永不调用 embedding。
- **向量**：只对 `content` 计算 embedding；`PATCH /memories/{id}` 仅在 `content` 变化时重算，维度不符返回 409、embedding 失败返回 502，旧内容与旧向量保持不变；检索时 embedding 失败返回 502。响应永不返回 `embedding` 字段。
- **校验**：`content` 去空白后 1–8000 字符；`scope` 1–100 字符（默认 `global`）；`title` ≤ 200 字符（省略时取正文首行）；`tags` 按逗号拆分、去重，最多 20 个、单个 ≤ 50 字符；`source_ref` 只接受相对 POSIX 引用（拒绝前导 `/`、盘符、`..`），空串视为 `null`。
- **隔离**：所有接口按 `user_id` 严格隔离，访问他人记忆与不存在一样返回 404。
- **页面**：`/chat-memory` 支持按 scope / layer 筛选、卡片式新建 / 编辑 / 删除（删除二次确认）、检索弹窗切换「混合 / 语义 / 关键词」并展示「向量+关键词」来源标记与 RRF 分数。
- **明确不做**：LLM 自动抽取对话记忆（L0→L1 蒸馏）、去重合并、访问衰减与过期清理；记忆不混入 `/queries` 的文档召回。完整契约见 [`docs/specs/M3-chat-memory.md`](docs/specs/M3-chat-memory.md)。

### MCP Server（Claude Code / Codex 挂载）

`src/app/mcp_server.py` 是一个独立的 stdio MCP Server：换行分隔 JSON-RPC 2.0（`initialize` / `notifications/initialized` / `ping` / `tools/list` / `tools/call`），只用标准库实现协议，HTTP 调用复用已有依赖 `httpx`；它只代理后端 REST API，不直连数据库，因此可以指向任意可达的 `KNOWLEDGE_API_URL`。stdout 只输出协议消息，日志走 stderr。

| 工具 | 参数 | 说明 |
| --- | --- | --- |
| `list_libraries` | 无 | 列出当前 Key 所属用户的知识库 |
| `search_knowledge` | `query`、`library_id?`、`mode?`（`hybrid` 默认 / `vector` / `keyword`）、`top_k?`（1–50，默认 5） | 调用 `POST /queries`，返回命中切片与 `matched_by` / 名次 / RRF 分 |
| `ask_knowledge` | 同上 | 调用 `POST /queries/ask`，返回回答、引用与命中；未配置 LLM 时降级为 `retrieval_only` |
| `get_document_chunks` | `document_id` | 调用 `GET /documents/{id}/chunks`，返回分块预览 |
| `save_memory` | `content`、`scope?`、`layer?`（`raw`/`fact`/`preference`/`decision`，默认 `fact`）、`title?`、`tags?`（字符串数组） | 调用 `POST /memories`，写入一条分层记忆并返回完整记录 |
| `search_memory` | `query`、`scope?`、`layer?`、`mode?`（`hybrid` 默认 / `vector` / `keyword`）、`top_k?`（1–50，默认 5） | 调用 `POST /memories/search`，返回命中记忆与 `matched_by` / 名次 / RRF 分 |
| `list_memories` | `scope?`、`layer?`、`limit?`（1–500，默认 100） | 调用 `GET /memories`，按最近更新排序列出记忆（不调用 embedding） |

工具返回体原样透传 API 的 JSON；非法参数（空 content、非法 layer / mode、越界 top_k / limit、未知参数等）返回 `isError: true` 且不发起 HTTP 请求。

MCP Server 的环境变量（在宿主配置里设置，不写入仓库）：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `KNOWLEDGE_API_URL` | `http://localhost:8000` | 后端地址（FastAPI 根地址，不带 `/api`） |
| `KNOWLEDGE_API_KEY` | 空 | 在 `/api-keys` 页面创建的 `kb_...` Key；为空时服务可启动、`tools/list` 正常，`tools/call` 返回 `isError` 并提示配置 |
| `KNOWLEDGE_TIMEOUT_SECONDS` | `60` | HTTP 超时（秒） |

**Claude Code** — 命令行添加（`/path/to/knowledge` 换成仓库所在目录，Key 换成自己创建的 Key）：

```bash
claude mcp add knowledge \
  -e KNOWLEDGE_API_URL=http://localhost:8000 \
  -e KNOWLEDGE_API_KEY=kb_your_api_key_here \
  -- uv run --directory /path/to/knowledge python src/app/mcp_server.py
```

或在项目根目录放置 `.mcp.json`（注意不要把真实 Key 提交到版本库）：

```json
{
  "mcpServers": {
    "knowledge": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/knowledge", "python", "src/app/mcp_server.py"],
      "env": {
        "KNOWLEDGE_API_URL": "http://localhost:8000",
        "KNOWLEDGE_API_KEY": "kb_your_api_key_here"
      }
    }
  }
}
```

**Codex** — 写入 `~/.codex/config.toml`：

```toml
[mcp_servers.knowledge]
command = "uv"
args = ["run", "--directory", "/path/to/knowledge", "python", "src/app/mcp_server.py"]
env = { KNOWLEDGE_API_URL = "http://localhost:8000", KNOWLEDGE_API_KEY = "kb_your_api_key_here" }
```

或使用 CLI：`codex mcp add knowledge --env KNOWLEDGE_API_URL=http://localhost:8000 --env KNOWLEDGE_API_KEY=kb_your_api_key_here -- uv run --directory /path/to/knowledge python src/app/mcp_server.py`。

手动验证协议（无需宿主）：

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | KNOWLEDGE_API_URL=http://localhost:8000 KNOWLEDGE_API_KEY=kb_your_api_key_here uv run python src/app/mcp_server.py
```

### 用户与权限

- 所有 `/users` 接口都是自助语义：`GET /users` 只返回当前登录用户；`GET/PATCH/DELETE /users/{id}` 只能操作自己，操作他人账号返回 403，用户不存在返回 404。
- `POST /users` 不再允许已登录用户代建账号，固定返回 403；账号统一通过公开的 `POST /auth/register` 创建。
- 文档、知识库、检索结果均按当前用户隔离，访问他人资源返回 404。

### 检索评测 CLI（M4）

`eval/dataset.json` 是黄金数据集：17 篇短文档（每篇 ≤ 500 字符，默认切块下正好一块）+ 30 条查询，按 `exact_code` / `keyword_cn` / `paraphrase` / `cross_doc` 四类分层标注。`src/app/eval_cli.py` 零新增依赖，指标粒度为**文档**（同一文档的多个切片只保留首次出现的名次）：

| 指标 | 定义 |
| --- | --- |
| `Recall@K` | 相关文档 ∩ top-K 的条数 ÷ 相关文档总数 |
| `HitRate@K` | top-K 命中至少一个相关文档为 `1`，否则 `0` |
| `MRR@K` | 第一个相关文档名次的倒数；未命中为 `0` |
| `NDCG@K` | 二元相关性简化版：`DCG / IDCG`，`IDCG` 按 `min(相关文档数, K)` 个理想名次 |

```bash
# 默认：本地临时 schema 内建表入库，走真实 DocumentService / QueryService，
# 结束自动 DROP SCHEMA，不写业务数据
uv run python src/app/eval_cli.py

# 只对比部分模式 / K，输出 JSON 到文件
uv run python src/app/eval_cli.py --modes keyword,hybrid --ks 1,5,10 --json --output eval/latest.json

# 对运行中的 API 复评（临时知识库，跑完删除；--keep-library 可保留排查）
KNOWLEDGE_API_URL=http://localhost:8000 KNOWLEDGE_API_KEY=kb_your_api_key_here \
  uv run python src/app/eval_cli.py --mode http
```

| 参数 / 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `--mode {direct,http}` | `direct` | `direct` 用本地 PostgreSQL 临时 schema；`http` 走 `KNOWLEDGE_API_URL` + `KNOWLEDGE_API_KEY` |
| `--dataset PATH` | `eval/dataset.json` | 黄金数据集；结构不合格退出码 2 |
| `--modes M[,M...]` | `vector,keyword,hybrid` | 要对比的检索模式 |
| `--ks K[,K...]` | `1,3,5,10` | 指标 K 值（最大同时作为检索深度，≤ 50） |
| `--json` / `--output PATH` | — | 输出 JSON / 同时写文件 |
| `--database-url` | `DATABASE_URL` | direct 模式的数据库连接串 |
| `--url` / `--api-key` | `KNOWLEDGE_API_URL` / `KNOWLEDGE_API_KEY` | http 模式的目标与凭据（`kb_` 走 `X-API-Key`，其他走 Bearer） |
| `--keep-library` | 关 | http 模式保留临时知识库 |

- **绝不污染业务数据**：direct 模式用 `m4_eval_<12 位十六进制>` 临时 schema + schema 限定建表（不调用 `prepare_schema`，避免未限定的 `ALTER TABLE` 落到 `public`），`finally` 中校验名字后 `DROP SCHEMA ... CASCADE`；报告记录运行前后 `public` 行数快照。http 模式只写临时知识库并在结束时删除。
- **诚实原则**：`EMBEDDING_PROVIDER=hash` 时报告强制标注"仅代表伪随机向量基线，真实语义优势需在配置真实 embedding 后重跑同一命令复现"，混合诊断标为"不具备判定意义（hash）"。
- 本机实测基线与分析见 [`docs/benchmarks/retrieval-baseline.md`](docs/benchmarks/retrieval-baseline.md)，完整契约见 [`docs/specs/M4-eval-benchmark.md`](docs/specs/M4-eval-benchmark.md)。

## 配置（`.env`）

`make env` 会从 `.env.example` 复制出 `.env`。与检索相关的配置：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge` | PostgreSQL + pgvector 连接串 |
| `EMBEDDING_PROVIDER` | `hash` | `hash`：本地演示模式，确定性伪随机向量，只有原文或几乎相同的文本才能命中；`openai`：调用 OpenAI 兼容的 `/embeddings` 接口，真正按语义检索 |
| `EMBEDDING_API_KEY` | 空 | `EMBEDDING_PROVIDER=openai` 时必填，为空时 API 启动即报错并点明该变量 |
| `EMBEDDING_BASE_URL` | `https://api.openai.com/v1` | OpenAI 兼容服务地址（OpenAI、Ollama、vLLM 等） |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | 模型名 |
| `EMBEDDING_DIMENSION` | `1536` | 必须等于模型实际输出维度，同时决定 `chunks.embedding` 的 `vector(n)` 列宽 |
| `LLM_API_KEY` | 空 | 可选的 OpenAI 兼容对话模型密钥；为空时 `POST /queries/ask` 走纯检索降级，不阻塞启动、不报错 |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI 兼容对话服务地址（OpenAI、Ollama、vLLM 等） |
| `LLM_MODEL` | `gpt-4o-mini` | 对话模型名；`LLM_API_KEY`、`LLM_MODEL`、`LLM_BASE_URL` 任一为空都视为未配置 |
| `LLM_TIMEOUT_SECONDS` | `60` | 调用对话模型的超时时间（秒） |
| `JWT_SECRET` | 模板默认值 | 部署前务必替换为随机值 |

`GET /health` 返回当前 `embedding_provider`、`embedding_model`、`embedding_dimension`，以及 `llm_configured`（bool）与 `llm_model`（已配置时为模型名，否则 `null`）。前端 Wiki 页和检索弹窗据此显示当前检索模式：`hash` 下会提示「演示模式：仅原文命中，配置真实 embedding 后生效」；未配置 LLM 时提示「纯检索模式：未配置 LLM（LLM_API_KEY）」。

### 接入可选 LLM 问答（OpenAI 兼容）

不配置 LLM 也能正常使用全部检索功能。需要 AI 问答时在 `.env` 补充（密钥只放本地 `.env`，不要提交到仓库）：

```dotenv
LLM_API_KEY=your-api-key
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
# LLM_TIMEOUT_SECONDS=60
```

使用本地 Ollama 示例（API key 填任意非空占位值即可）：

```dotenv
LLM_API_KEY=ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5:7b
```

重启 API 后 `GET /health` 的 `llm_configured` 变为 `true`，`POST /queries/ask` 会调用 `{LLM_BASE_URL}/chat/completions`。调用失败（上游 5xx、超时、返回体缺少 `choices[0].message.content` 等）返回 502 并透传原因；未配置 key、检索无命中时仍返回 200 的 `retrieval_only` 降级响应。

### 接入真实 embedding（Ollama 示例）

```bash
ollama pull nomic-embed-text
```

`.env`：

```dotenv
EMBEDDING_PROVIDER=openai
EMBEDDING_API_KEY=ollama          # 任意非空值即可，Ollama 不校验
EMBEDDING_BASE_URL=http://localhost:11434/v1
EMBEDDING_MODEL=nomic-embed-text
EMBEDDING_DIMENSION=768
```

重启 API 后新导入的文档会直接使用真实向量；已有文档需要按当前 provider 重算切片向量：单篇用 `POST /documents/<document_id>/reindex`，当前知识库全部文档用 `POST /documents/reindex?library_id=<library_id>`（不传 `library_id` 则重算当前用户全部知识库）：

```bash
curl -X POST http://localhost:8000/documents/<document_id>/reindex \
  -H "Authorization: Bearer <token>"

curl -X POST "http://localhost:8000/documents/reindex?library_id=<library_id>" \
  -H "Authorization: Bearer <token>"
```

单篇 `reindex` 只重算该文档已有切片的 embedding（不重新切块），成功返回更新后的文档；文档不属于当前用户返回 404；embedding 服务失败返回 502。批量 `reindex` 返回重建的文档数与分块数，维度不符返回 409 且不改动任何旧向量。

### 切换模型与维度

- **维度不变**（例如 `hash` 1536 → `text-embedding-3-small` 1536）：对已有文档逐个调用 `POST /documents/{id}/reindex` 即可，无需清库。注意同一知识库内混用不同 provider 的向量没有检索意义，切换后应把该库的文档全部重索引。
- **维度改变**（例如 1536 → 768）：`chunks.embedding` 列在建表时固定为 `vector(EMBEDDING_DIMENSION)`，本项目没有迁移工具（无 Alembic），必须清库重建 schema 后重新导入文档。此时调用 `reindex`、编辑文档正文（`PATCH /documents/{id}`）或导入/上传都会返回 409 并提示重建。清库方式：
  - Docker：`docker compose down -v`
  - 本机 Postgres：删除 `knowledge` 数据库后重新创建，并执行 `CREATE EXTENSION vector`（表结构与 HNSW 索引会在下次启动 API 时由 `init_db()` 自动重建）
