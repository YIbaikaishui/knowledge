# M2 规范：项目文档增量同步 CLI

> 状态：已实施（SDD：本规范先于代码定稿，代码按本规范落地）。
> 关联：[ROADMAP.md](./ROADMAP.md) · [M1 规范](./M1-hybrid-apikey-mcp.md) · [README.md](../../README.md)
> 基线：commit `b5a8d44`（main）

## 1. 背景与目标

M1 让外部 Agent 能通过 MCP 实时检索知识库，但"把仓库里的项目文档放进知识库"仍然靠手工粘贴或上传。M2 把它变成一条可重复执行的命令：

1. **后端增量同步接口** `POST /documents/sync`：按 `(library_id, source_path)` 识别文档，用服务端计算的 `content_hash`（SHA-256）判断新增 / 变更 / 未变；未变的文件**零 embedding 调用**；`prune=true` 清理已删除的文件，但不碰手工导入的文档；`dry_run=true` 只返回计划。
2. **零依赖 CLI** `src/app/sync_cli.py`：纯标准库扫描目录、生成 POSIX 相对路径、分批调用 `POST /documents/sync`，支持 `--library`、`--dry-run`、`--prune`、`--json`、`--ignore`、`--include-ext`。
3. **可追溯**：文档列表 / 详情通过既有 `DocumentRead` 透出可选的 `source_path` 与 `content_hash`，不破坏现有字段与调用方。

## 2. 非目标（明确不做）

- 不做 Alembic 迁移；新列由 `prepare_schema` 幂等补齐（`ADD COLUMN IF NOT EXISTS`）。
- 不落地客户端 manifest 文件（`.knowledge-sync.json`）：服务端 `documents` 表即事实来源；不实现 `PATCH`/`DELETE` 的逐文件编排。
- 不实现 M3 Chat Memory、M4 评测集；不改前端大页面（仅在文档列表对 `source_path` 做极简展示，可省略）。
- 不做文件监听 / 后台定时同步 / 并发上传；不做跨库移动、重命名检测（改名 = 旧路径 prune + 新路径 added）。
- 不做逐文件部分成功：一个批次要么全部生效，要么全部不生效。
- 不做 Git 感知（不读 git index，只看文件系统）；不读取隐藏目录与依赖/构建目录。
- 不改变现有 `POST /documents`、`POST /documents/upload`、`PATCH /documents/{id}` 的语义；手工文档的 `source_path` / `content_hash` 仍可为 `null`（`content_hash` 在手工内容写入/修改时同步计算，便于追溯）。

## 3. 数据模型

### 3.1 `documents` 新增列

| 列 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `source_path` | `varchar(500)` | NULL | 同步来源文件相对路径，**POSIX 形式**（`/` 分隔、无前导 `/`、无盘符、无 `..`）；手工文档为 `null` |
| `content_hash` | `varchar(64)` | NULL | 已存正文（去除首尾空白后）UTF-8 字节的 SHA-256 小写十六进制摘要 |

- 复合索引 `ix_documents_library_source_path ON documents (library_id, source_path)`，用于按库加载同步文档。
- 不建唯一约束：写入路径串行化由单请求单事务保证；同一批次内重复 `source_path` 直接 422。
- **哈希定义**：`content_hash = sha256(content.strip().encode("utf-8")).hexdigest()`。与入库时 `content.strip()` 的既有行为一致；客户端不提交哈希，全部由服务端计算与比对，避免客户端伪造 / 算法漂移。
- **老库兼容**：`prepare_schema(conn)` 在 `Base.metadata.create_all` 之后执行幂等 DDL：
  - `ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_path VARCHAR(500)`
  - `ALTER TABLE documents ADD COLUMN IF NOT EXISTS content_hash VARCHAR(64)`
  - `CREATE INDEX IF NOT EXISTS ix_documents_library_source_path ON documents (library_id, source_path)`
  新库由 `create_all` 建全列，老库补列不丢数据，重复执行无副作用。

### 3.2 路径规范化（服务端校验）

`source_path` 先 `strip()`、把 `\` 统一成 `/`，然后：

- 拒绝空串、含 NUL、以 `/` 开头（绝对路径 / UNC）、匹配 `^[A-Za-z]:`（Windows 盘符）；
- 拒绝任何 `..` 段；丢弃空段与 `.` 段（`./docs/a.md` → `docs/a.md`，`docs//a.md` → `docs/a.md`）；
- 规范化后长度须为 1–500 字符；同一请求内规范化后重复 → 422。

违反以上任一条：`422`（`DocumentInvalidSourcePath`）。

### 3.3 `DocumentRead` 扩展（向后兼容）

`DocumentRead` 新增两个可空字段：`source_path: str | null`、`content_hash: str | null`。既有字段与类型不变；手工导入的文档两者为 `null`（`content_hash` 在新写入时计算，老数据保持 `null` 直到被修改）。`PATCH /documents/{id}` 修改正文时同步刷新 `content_hash`，保留 `source_path`；只改标题不改哈希。

## 4. 接口契约：`POST /documents/sync`

鉴权：`CurrentUser`（JWT 或 API Key，`X-API-Key: kb_...` / `Authorization: Bearer kb_...` 均可）。未认证 → 401。

### 4.1 请求体

```json
{
  "library_id": 1,
  "files": [
    { "source_path": "docs/architecture.md", "title": "docs/architecture.md", "content": "# 架构\n..." }
  ],
  "prune": false,
  "dry_run": false
}
```

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `library_id` | int \| null | `null` | 目标知识库；省略用当前用户默认库；不存在或非本人 → 404 |
| `files` | array | `[]` | 本次仓库全量文件清单（增量由服务端比对得出）；空数组合法 |
| `files[].source_path` | string | 必填 | 1–500 字符，规范化见 3.2 |
| `files[].title` | string \| null | `null` | ≤ 500 字符；省略或纯空白时取规范化后的 `source_path` |
| `files[].content` | string | 必填 | UTF-8 文本；`strip()` 后非空、无 NUL |
| `prune` | bool | `false` | 为 `true` 时删除库内"有 `source_path` 但不在保留集合中"的文档；保留集合 = 本次 `files` 的路径 ∪ `manifest`（省略时为本次 `files` 的路径） |
| `dry_run` | bool | `false` | 为 `true` 时只返回计划，不写库、不调 embedding |
| `manifest` | string[] \| null | `null` | 可选，≤ 10000 条；**本次同步全量清单**的路径列表（客户端分批上传时使用）。每条按 3.2 规范化，非法路径 422；只影响 `prune` 的保留集合，重复项自动去重 |

**批次上限**（服务端强制，先整体校验再执行）：

| 限制 | 值 | 违反时 |
| --- | --- | --- |
| 单文件正文字节数（UTF-8） | ≤ 2 MiB（2,097,152） | 413 |
| 单批次文件数 | ≤ 200 | 413 |
| 单批次正文总字节数 | ≤ 8 MiB（8,388,608） | 413 |
| 正文去空白后为空 | — | 400 |
| 正文含 NUL 字节 / 非 UTF-8 | — | 400（JSON 解析阶段非法 UTF-8 由框架返回 422） |

### 4.2 动作判定

对 `files` 中每个文件（按请求顺序），在目标库内按 `source_path` 查找**已同步文档**（`source_path IS NOT NULL`）：

| 条件 | 动作 | 行为 | 是否调 embedding |
| --- | --- | --- | --- |
| 无同路径文档 | `added` | 新建文档 + 切块 + 向量 | 是 |
| 有同路径文档，`content_hash` 不同（或旧值为 `null`） | `updated` | 原子替换标题、正文、`content_hash` 与全部切片 | 是 |
| 有同路径文档，`content_hash` 相同但标题不同 | `updated` | 仅更新标题（不切块、不重算向量） | 否 |
| 有同路径文档，`content_hash` 与标题都相同 | `skipped` | 不做任何写入 | **否** |
| `prune=true` 且库内已同步文档的 `source_path` 不在本次请求中 | `pruned` | 删除该文档及其切片 | 否 |

**冲突语义**：

- 同一 `source_path` 以请求体为准（last-writer-wins，无版本号 / ETag）；服务端不保留历史版本。
- 手工 `PATCH` 过的同步文档如果正文变化，`content_hash` 随之刷新；下次同步若仓库内容不同则判定为 `updated` 覆盖回仓库版本，若相同则 `skipped` 保留手工正文。
- 同一批次内重复 `source_path`（规范化后）→ 422，不执行任何写入。

**prune 语义**：

- 保留集合 `keep = 本次 files 的规范化路径 ∪ 规范化后的 manifest`（`manifest` 省略时即只有 `files`）；删除目标库内 `source_path IS NOT NULL` 且不在 `keep` 中的文档。
- **只作用于目标库内带 `source_path` 的文档；手工粘贴 / 上传的文档（`source_path IS NULL`）永不被 prune**。
- 只作用于 `library_id` 指定的那一个库；其他库不受影响。
- 空 `files` + `prune=true` 且不传 `manifest` 合法：清理该库全部已同步文档；传 `manifest` 时只清理不在 manifest 中的那些（CLI 分批上传时即用此方式，避免把前面批次的文件误判为已删除）。
- `files` 中出现的路径永远不会被 prune。

**dry_run 语义**：

- 不写数据库、不调用 embedding（embedding 调用计数为 0）；仍校验鉴权、知识库归属、路径与上限。
- 返回与真实执行相同的动作判定；`added` 结果的 `document_id` 为 `null`，`updated` / `skipped` / `pruned` 为已有文档 id。
- 若 `library_id` 省略且用户尚无默认库，dry-run 可能触发既有的"首次访问创建默认库"逻辑（与 `GET /documents` 一致）。

**原子性与失败回滚**：

- 先完成全部校验并计算所有 `added` / 需要 `updated` 文档的分块与向量，再在**单个事务**中写入（新增、替换切片、仅改标题、删除 prune 文档一次提交）。
- 任意文件 embedding 维度与存储列不一致 → 409（`DocumentDimensionMismatch`），旧文档、旧切片、旧哈希全部保持不变。
- embedding 上游失败 → 502（`DocumentEmbedFailed`），同样不产生任何写入。
- 未变化的文件不参与 embedding 批次。

### 4.3 响应（200）

```json
{
  "library_id": 1,
  "dry_run": false,
  "added": 1,
  "updated": 1,
  "skipped": 2,
  "pruned": 1,
  "results": [
    { "source_path": "docs/new.md", "action": "added", "document_id": 12, "title": "docs/new.md", "content_hash": "9f2c..." },
    { "source_path": "docs/changed.md", "action": "updated", "document_id": 7, "title": "docs/changed.md", "content_hash": "1a4b..." },
    { "source_path": "docs/same.md", "action": "skipped", "document_id": 8, "title": "docs/same.md", "content_hash": "77e0..." },
    { "source_path": "docs/other.md", "action": "skipped", "document_id": 9, "title": "docs/other.md", "content_hash": "c0de..." },
    { "source_path": "docs/removed.md", "action": "pruned", "document_id": 3, "title": "docs/removed.md", "content_hash": "babe..." }
  ]
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `library_id` | int | 实际目标库 id（省略时解析出的默认库） |
| `dry_run` | bool | 回显 |
| `added` / `updated` / `skipped` / `pruned` | int | 各动作计数，满足 `added + updated + skipped == len(files)`、`pruned == results 中 pruned 条数` |
| `results` | array | 逐文件结果：请求顺序的 `added` / `updated` / `skipped`，随后按 `source_path` 升序排列的 `pruned` |
| `results[].source_path` | string | 规范化后的 POSIX 相对路径 |
| `results[].action` | `"added" \| "updated" \| "skipped" \| "pruned"` | 动作 |
| `results[].document_id` | int \| null | 新增且非 dry-run 时为新 id；dry-run 的计划新增为 `null`；其余为已有 id |
| `results[].title` | string | 动作完成后的文档标题（pruned 为被删文档原标题） |
| `results[].content_hash` | string \| null | 本次内容的 SHA-256（pruned 为被删文档原哈希；仅历史遗留的无哈希同步文档可能为 `null`） |

### 4.4 错误码

| 情况 | HTTP |
| --- | --- |
| 未认证 / API Key 失效 | 401 |
| 请求体形状错误（缺字段、超长、类型错） | 422 |
| `source_path` 非法（绝对路径、盘符、`..`、空）或批内重复 | 422 |
| 正文为空 / 仅空白 / 含 NUL | 400 |
| 单文件 > 2 MiB、批次 > 200 文件、批次总量 > 8 MiB | 413 |
| `library_id` 不存在或非本人 | 404 |
| embedding 维度与存储列不一致 | 409（无写入） |
| embedding 调用失败 | 502（无写入） |

## 5. CLI 契约：`src/app/sync_cli.py`

零新增依赖，仅标准库（`urllib.request`、`argparse`、`os`、`hashlib` 等）；像 `mcp_server.py` 一样不 import `app.*`，可直接 `uv run python src/app/sync_cli.py` 或 `uv run python -m app.sync_cli`。

### 5.1 用法

```text
python src/app/sync_cli.py <DIR> [--url URL] [--api-key KEY] [--library <id|name>]
                           [--dry-run] [--prune] [--json]
                           [--ignore PATTERN]... [--include-ext EXT[,EXT...]]...
```

| 参数 / 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `DIR` | 必填 | 要同步的仓库 / 文档根目录；不存在或不是目录 → 退出码 2 |
| `--url` / `KNOWLEDGE_API_URL` | `http://localhost:8000` | 后端根地址 |
| `--api-key` / `KNOWLEDGE_API_KEY` | 空 | `kb_...` 以 `X-API-Key` 发送；其他非空值以 `Authorization: Bearer` 发送；为空 → 退出码 2 |
| `--library <id\|name>` | 默认库 | 纯数字按 id；否则调用 `GET /libraries` 按名称精确匹配，找不到 → 退出码 2 |
| `--dry-run` | 关 | 透传 `dry_run=true` |
| `--prune` | 关 | 透传 `prune=true`；同时删除库内已不存在的已同步文档 |
| `--json` | 关 | stdout 只输出一份 JSON 汇总；人类日志 / 警告走 stderr |
| `--ignore PATTERN` | 空 | 可重复；glob 忽略规则（见 5.2） |
| `--include-ext EXT` | `.txt,.md,.markdown,.json,.csv` | 可重复 / 逗号分隔；大小写不敏感，自动补前导 `.` |
| `KNOWLEDGE_TIMEOUT_SECONDS` | `120` | 单次 HTTP 超时秒数 |

### 5.2 目录扫描规则

- 递归遍历，只收集扩展名在 `--include-ext` 中的普通文件（大小写不敏感）。
- **自动跳过目录**：`.git`、`node_modules`、`.venv`、`dist`、`build`、`__pycache__`，以及任意以 `.` 开头的隐藏目录（如 `.idea`、`.github`）。
- **自动跳过文件**：以 `.` 开头的隐藏文件；符号链接指向根目录之外的文件；读取时大小 > 2 MiB 的文件。
- **警告并跳过（不中断整次同步）**：超过 2 MiB、含 NUL 字节、非合法 UTF-8、去空白后为空、读取失败的文件。警告写到 stderr；`--json` 时同时进入汇总的 `warnings` 数组。
- **`--ignore` 语义**：规则里的 `\` 规范为 `/`；不含 `/` 的规则匹配任意层级的文件或目录**名称**（如 `*.log`、`drafts`）；含 `/` 的规则匹配相对根目录的 POSIX 路径（目录前缀也生效，如 `docs/drafts` 跳过整棵子树）。匹配用 `fnmatchcase`。
- **`source_path`**：相对根目录的 POSIX 路径（`rel.as_posix()`），无前导 `/`、无盘符、无 `..`；**绝不上传根目录的绝对路径**（本地用户名等隐私信息不出本机）。服务端 3.2 再次校验兜底。
- 输出顺序按 `source_path` 字典序升序，保证确定性。
- `title` 显式传 `source_path`（与 ROADMAP "标题使用仓库相对路径" 一致）。

### 5.3 分批与请求组装

- 按扫描结果顺序装入批次：每批 ≤ 200 个文件且正文 UTF-8 总字节 ≤ 8 MiB（与后端上限一致，留足余量；单文件 ≤ 2 MiB）。
- 每个批次 `POST /documents/sync`，`files` 只含 `{source_path, title, content}`，带 `library_id`（若解析到）与 `dry_run`，**`prune` 恒为 `false`**、不带 `manifest`。
- 若指定 `--prune`：所有文件批次发送完后，追加一次 `{library_id?, files: [], prune: true, manifest: [本次扫描到的全部 source_path], dry_run}` 请求；`manifest` 让服务端按全量清单计算孤儿，前面批次上传 / 保留的文件绝不会被误删。扫描结果为空时发送 `manifest: []`（清理该库全部已同步文档）。
- 未指定 `--prune` 且扫描结果为空时，发一次 `files: []` 的空请求以返回零计数，不产生副作用。
- 汇总各批次响应：`added` / `updated` / `skipped` / `pruned` 求和，`results` 拼接；遇到任一非 2xx 或网络错误立即停止并以退出码 1 结束（服务端批次原子，已成功的批次保留）。

### 5.4 输出与退出码

- 人类可读（默认）：逐条 `+ path`（added）/ `~ path`（updated）/ `= path`（skipped）/ `- path`（pruned），最后一行摘要，例如
  `library 1: added=2 updated=1 skipped=3 pruned=1` 或 dry-run 时 `library 1 (dry-run): added=2 updated=1 skipped=3 pruned=1`。
- `--json`：stdout 输出单个 JSON 对象：

```json
{
  "library_id": 1,
  "dry_run": false,
  "added": 2, "updated": 1, "skipped": 3, "pruned": 1,
  "results": [ { "source_path": "docs/a.md", "action": "added", "document_id": 12, "title": "docs/a.md", "content_hash": "..." } ],
  "warnings": [ "skipped docs/big.md: exceeds 2 MB limit" ]
}
```

- 退出码：`0` 成功；`1` API 返回 ≥ 400、网络不可达或响应非 JSON；`2` 用法 / 配置错误（缺 API Key、目录不存在、库名找不到、非法 `--include-ext`）。错误信息写 stderr；`--json` 模式下错误以 JSON `{ "error": "..." }` 写到 stderr。

## 6. 验收标准

后端（DB 测试 `src/app/tests/test_document_sync.py`）：

1. 首次同步多个文件 → 全部 `added`，文档带 `source_path` / `content_hash`，`GET /documents` 透出两字段，可通过 `/queries` 检索到同步内容。
2. 相同内容再次同步 → 全部 `skipped`，**embedding 调用次数为 0**，文档 id、切片 id 与内容不变。
3. 单文件内容变更 → 仅该文件 `updated`，其余 `skipped`；embedding 只为该文件的新切片调用；旧切片被整体替换。
4. `prune=true` 只删除库内不在保留集合（本次 `files` ∪ `manifest`）且带 `source_path` 的文档；手工文档（`POST /documents`）不受影响；其他库不受影响；被 prune 的文档检索不到；`prune=false` 不删除；携带 `manifest` 的最终 prune 请求不会删除前面批次的文件。
5. `dry_run=true` 返回与实际执行一致的计划与计数，不写库、embedding 调用次数为 0。
6. 跨用户隔离：他人的库 404；同步 / prune 不影响他人文档。
7. API Key（`X-API-Key: kb_...`）可调用 `/documents/sync`，文档归属 Key 所属用户；吊销后 401；未认证 401。
8. embedding 维度不符 → 409 且旧正文、旧标题、旧切片、旧哈希完整保留；embedding 失败 → 502 且无写入。
9. 校验：绝对路径 / `..` / 盘符 / 重复路径 → 422；空正文 / NUL → 400；单文件 > 2 MiB、> 200 文件、总量 > 8 MiB → 413；不存在或他人的库 → 404。
10. 老库兼容：删除 `documents` 新列后重复调用 `prepare_schema` 能幂等补列并建索引。
11. 标题仅变化 → `updated` 且零 embedding；标题省略时默认等于 `source_path`。

CLI（离线测试 `src/app/tests/test_sync_cli.py`，假 transport，不联网）：

1. 目录扫描：递归、扩展名过滤、大小写不敏感、确定性排序；跳过 `.git` / `node_modules` / `.venv` / `dist` / `build` / `__pycache__` / 隐藏目录 / 隐藏文件 / 超 2 MiB 文件；非 UTF-8、NUL、空文件产生警告并跳过。
2. `--ignore` 与 `--include-ext` 生效。
3. 上传的 `source_path` 全是 POSIX 相对路径；请求体 JSON 中不出现根目录绝对路径、盘符或反斜杠路径。
4. 请求体组装：`dry_run` / `prune` 标志正确；prune 通过最后一个 `files: []` 且带全量 `manifest` 的请求发送；超过 200 文件或 8 MiB 时自动分批且中间批次不带 `manifest`；`--library` 数字直接用 id、名称经 `GET /libraries` 解析。
5. 鉴权头：`kb_...` → `X-API-Key`，其他 → `Authorization: Bearer`。
6. 错误码：401/404/409/413/502 → 退出码 1 且 stderr 含服务端 `detail`；缺 Key / 目录不存在 / 库名未知 / 非法扩展名 → 退出码 2；`--json` 输出可解析 JSON 含计数与 `warnings`。
7. 汇总多批次计数与 results。

端到端（真实 `sync_cli.py` + 运行中的 API + 临时目录）：`--dry-run` → 首次同步全 `added` → 二次同步全 `skipped` → 修改一个文件仅 `updated` 该文件 → `--prune` 清理已删除文件，结束后清理临时数据。

## 7. 风险与缓解

| 风险 | 缓解 |
| --- | --- |
| 大仓库单批 JSON 过大 / 超时 | CLI 按 200 文件、8 MiB 分批；单批 embedding 失败整批回滚；超时可用 `KNOWLEDGE_TIMEOUT_SECONDS` 调整 |
| 误删 | prune 默认关闭；只删带 `source_path` 的文档且限定在目标库；`--dry-run` 可先预览 |
| 同步与手工编辑冲突 | 服务端 last-writer-wins；手工改正文会刷新 `content_hash`，下次同步如实判定 updated/skipped；prune 永不触碰手工文档 |
| 本地路径 / 隐私泄露 | CLI 只上传相对 POSIX 路径，服务端拒绝绝对路径 / 盘符 / `..` |
| 老库缺列导致启动或查询失败 | `prepare_schema` 幂等 `ADD COLUMN IF NOT EXISTS` + 索引；DB 测试覆盖 |
| 老客户端兼容 | `DocumentRead` 仅新增可空字段；既有接口与字段不变 |
