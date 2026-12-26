# Knowledge

个人知识库应用：用户把文档导入自己的知识库（Library），系统自动切块并向量化，检索时按语义召回相关切片。v1 只做入库 + 向量检索，不生成回答。领域术语见 `CONTEXT.md`，开发约定见 `AGENTS.md`。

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
- **维度改变**（例如 1536 → 768）：`chunks.embedding` 列在建表时固定为 `vector(EMBEDDING_DIMENSION)`，本项目没有迁移工具（无 Alembic），必须清库重建 schema 后重新导入文档。此时调用 `reindex` 或导入会返回 409 并提示重建。清库方式：
  - Docker：`docker compose down -v`
  - 本机 Postgres：删除 `knowledge` 数据库后重新创建，并执行 `CREATE EXTENSION vector`（表结构与 HNSW 索引会在下次启动 API 时由 `init_db()` 自动重建）
