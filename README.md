# Knowledge

个人知识库应用：用户把文档导入自己的知识库（Library），系统自动切块并向量化，检索时按语义召回相关切片。v1 只做入库 + 向量检索，不生成回答。领域术语见 `CONTEXT.md`，开发约定见 `AGENTS.md`。

## 功能概览

- **Wiki 知识库工作台**（`/wiki`）
  - 导入文档：粘贴文本，或拖拽/选择 `.txt` / `.md` / `.markdown` / `.json` / `.csv` 文件直传（UTF-8，≤ 2 MB，默认标题取文件名去扩展名）。
  - 知识库管理：新建、重命名、删除非默认知识库（删除带二次确认，会级联删除其中的文档与切片）；默认知识库受保护，不可重命名或删除。
  - 文档表格：查看详情、编辑标题与正文（保存后自动重新切块并重算向量）、按当前 embedding 模型「重建向量」、单条或批量删除。
  - 检索弹窗：返回命中切片、来源文档标题与相似度分数，并对命中片段中的查询关键词做纯前端安全高亮（文本节点渲染，不使用 `v-html`）。
- **账户安全**：`/users` 仅允许操作自己的账号，跨用户读写删返回 403；公开注册走 `/auth/register`。
- **检索模式提示**：`GET /health` 返回当前 embedding 配置，前端在 `hash` 演示模式下给出提示。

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

除 `/health`、`/auth/register`、`/auth/login` 外均需要 `Authorization: Bearer <token>`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | 服务与 embedding 配置 |
| POST | `/auth/register` / `/auth/login` | 注册 / 登录，登录返回 `{ access_token, token_type }` |
| GET | `/auth/me` | 当前登录用户 |
| GET | `/users` | 仅返回当前用户自己（不泄露其他用户列表） |
| GET/PATCH/DELETE | `/users/{id}` | 仅本人可读写删；操作他人账号返回 403，用户不存在返回 404 |
| POST | `/users` | 已禁用，固定返回 403；创建账号请使用 `/auth/register` |
| GET/POST | `/libraries` | 列出（首次访问自动创建默认库）/ 新建知识库 |
| GET/PATCH/DELETE | `/libraries/{id}` | 详情 / 重命名 / 删除；只能访问自己的库，默认库不可删除（409） |
| POST | `/documents` | 以 JSON `{ title, content, library_id? }` 导入文档 |
| POST | `/documents/upload` | 以 `multipart/form-data` 上传 UTF-8 文本文件（见下文） |
| GET | `/documents` | 列出当前库文档，可带 `library_id` |
| GET | `/documents/{id}` | 文档详情（含完整正文），仅限自己的文档，否则 404 |
| PATCH | `/documents/{id}` | 编辑 `title` 和/或 `content`（见下文） |
| POST | `/documents/{id}/reindex` | 按当前 embedding 模型重算该文档已有切片的向量 |
| DELETE | `/documents/{id}` | 删除文档及其切片 |
| POST | `/queries` | 语义检索 `{ q, library_id?, top_k? }`，返回带来源标题与分数的切片 |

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

### 用户与权限

- 所有 `/users` 接口都是自助语义：`GET /users` 只返回当前登录用户；`GET/PATCH/DELETE /users/{id}` 只能操作自己，操作他人账号返回 403，用户不存在返回 404。
- `POST /users` 不再允许已登录用户代建账号，固定返回 403；账号统一通过公开的 `POST /auth/register` 创建。
- 文档、知识库、检索结果均按当前用户隔离，访问他人资源返回 404。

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
| `JWT_SECRET` | 模板默认值 | 部署前务必替换为随机值 |

`GET /health` 返回当前 `embedding_provider`、`embedding_model`、`embedding_dimension`。前端 Wiki 页和检索弹窗据此显示当前检索模式：`hash` 下会提示「演示模式：仅原文命中，配置真实 embedding 后生效」。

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

重启 API 后新导入的文档会直接使用真实向量；已有文档需要按当前 provider 重算切片向量：

```bash
curl -X POST http://localhost:8000/documents/<document_id>/reindex \
  -H "Authorization: Bearer <token>"
```

`reindex` 只重算该文档已有切片的 embedding（不重新切块），成功返回更新后的文档；文档不属于当前用户返回 404；embedding 服务失败返回 502。

### 切换模型与维度

- **维度不变**（例如 `hash` 1536 → `text-embedding-3-small` 1536）：对已有文档逐个调用 `POST /documents/{id}/reindex` 即可，无需清库。注意同一知识库内混用不同 provider 的向量没有检索意义，切换后应把该库的文档全部重索引。
- **维度改变**（例如 1536 → 768）：`chunks.embedding` 列在建表时固定为 `vector(EMBEDDING_DIMENSION)`，本项目没有迁移工具（无 Alembic），必须清库重建 schema 后重新导入文档。此时调用 `reindex`、编辑文档正文（`PATCH /documents/{id}`）或导入/上传都会返回 409 并提示重建。清库方式：
  - Docker：`docker compose down -v`
  - 本机 Postgres：删除 `knowledge` 数据库后重新创建，并执行 `CREATE EXTENSION vector`（表结构与 HNSW 索引会在下次启动 API 时由 `init_db()` 自动重建）
