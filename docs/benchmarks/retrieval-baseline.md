# 检索基线：keyword vs vector vs hybrid（M4 实测）

> 规范：[M4-eval-benchmark.md](../specs/M4-eval-benchmark.md) · 数据集：[`eval/dataset.json`](../../eval/dataset.json)
> 采集命令：`uv run python src/app/eval_cli.py --mode direct`
> 采集环境：本机 PostgreSQL 17 + pgvector，`EMBEDDING_PROVIDER=hash`、`EMBEDDING_DIMENSION=1536`
> 复现性：数据集 sha256 `8700a2cd89ef`；hash 模式确定性，连续两次运行数字完全一致。
> 真实模型联调记录（2026-12-26）：LLM 带引用作答已用真实模型端到端实测；本机暂无可用 embedding 模型，真实语义对比见文末「真实模型联调记录」。

## ⚠️ 先读这一段：这份数字能说明什么、不能说明什么

当前环境是 **`hash` 演示模式**。这个 provider 用 SHA-256 把文本映射成归一化随机向量，**没有任何语义**：两段意思相近但字面不同的文本，向量几乎正交；只有原文或几乎相同的文本才会高度相似。

所以：

- **能说明**：在"字面可命中"的查询上，关键词路的真实能力；三种模式的指标管线、去重规则、报告渲染是通的；重建一次基线只要一条命令。
- **不能说明**："混合检索比单路强多少"、"语义检索有用"。本机 `hash` 下向量路基本等价于**伪随机排序**，hybrid 的数字被这股噪声拖低（见下文分析），这与真实 embedding 下的预期相反。
- **结论怎么用**：把本文当作**管线基线 + 反面教材**。真实 embedding（例如 Ollama `nomic-embed-text`）配好后，跑同一条命令即可得到有意义的对比，数字会整体变化，**本文的数值不应被引用为语义能力证据**。

## 实测结果（hash 演示模式）

数据集：17 篇文档（每篇 ≤ 500 字符，正好一块）、30 条查询，分四类：exact_code 5 / keyword_cn 6 / paraphrase 13 / cross_doc 6。

### 总体指标

| K | 模式 | Recall@K | HitRate@K | MRR@K | NDCG@K |
| --- | --- | --- | --- | --- | --- |
| 1 | vector | 0.2000 | 0.2333 | 0.2333 | 0.2333 |
| 1 | keyword | 0.5833 | 0.7000 | 0.7000 | 0.7000 |
| 1 | hybrid | 0.4167 | 0.5333 | 0.5333 | 0.5333 |
| 3 | vector | 0.3000 | 0.3667 | 0.3000 | 0.2754 |
| 3 | keyword | 0.7833 | 0.9000 | 0.7944 | 0.7570 |
| 3 | hybrid | 0.6333 | 0.7333 | 0.6222 | 0.5932 |
| 5 | vector | 0.3667 | 0.4333 | 0.3150 | 0.3059 |
| 5 | keyword | 0.8333 | 0.9000 | 0.7944 | 0.7817 |
| 5 | hybrid | 0.7833 | 0.8667 | 0.6556 | 0.6617 |
| 10 | vector | 0.6000 | 0.6667 | 0.3450 | 0.3910 |
| 10 | keyword | 0.9167 | 0.9667 | 0.8042 | 0.8113 |
| 10 | hybrid | 0.9667 | 1.0000 | 0.6756 | 0.7274 |

### 分类指标（K=5，宏平均）

| 类别 | 查询数 | 模式 | Recall@5 | MRR@5 |
| --- | --- | --- | --- | --- |
| exact_code | 5 | vector | 0.5000 | 0.4000 |
| exact_code | 5 | keyword | **1.0000** | 0.8667 |
| exact_code | 5 | hybrid | **1.0000** | **0.9000** |
| keyword_cn | 6 | vector | 0.5000 | 0.4167 |
| keyword_cn | 6 | keyword | 0.9167 | 0.9167 |
| keyword_cn | 6 | hybrid | 0.9167 | **1.0000** |
| paraphrase | 13 | vector | 0.3462 | 0.2846 |
| paraphrase | 13 | keyword | **0.6923** | **0.6538** |
| paraphrase | 13 | hybrid | 0.6154 | 0.3782 |
| cross_doc | 6 | vector | 0.1667 | 0.2083 |
| cross_doc | 6 | keyword | **0.9167** | **0.9167** |
| cross_doc | 6 | hybrid | 0.8333 | 0.7083 |

### 混合诊断（hybrid MRR vs 单路最优）

| K | hybrid MRR@K | 单路最优 | 最优模式 | 差值 | 诊断结论 |
| --- | --- | --- | --- | --- | --- |
| 1 | 0.5333 | 0.7000 | keyword | -0.1667 | 不具备判定意义（hash） |
| 3 | 0.6222 | 0.7944 | keyword | -0.1722 | 不具备判定意义（hash） |
| 5 | 0.6556 | 0.7944 | keyword | -0.1389 | 不具备判定意义（hash） |
| 10 | 0.6756 | 0.8042 | keyword | -0.1286 | 不具备判定意义（hash） |

## 怎么读这些数字

**1. 关键词路在字面可命中的类别上确实强。** exact_code / keyword_cn / cross_doc 三类 Recall@5 都在 0.92–1.00，`ERR_QUOTA_EXCEEDED`、`nomic-embed-text`、`灰度发布`、`幂等补列` 这类"字面就是答案"的查询，关键词打分（覆盖率 0.8 + 词频 0.2）几乎不会漏。这是 M1 引入关键词路的直接动机。

**2. 向量路在 hash 模式下基本是噪声。** 30 条查询里命中 7 条，MRR@5 只有 0.315，`cross_doc` 的 Recall@5 掉到 0.17。注意这并不是"向量检索不行"，而是**这个 provider 没有语义**；换成真实 embedding 后，paraphrase 与 cross_doc 期望明显改善，但那是待验证的假设，不是本文的结论。

**3. hybrid 在 hash 下反而低于 keyword，原因可以精确解释，不是实现 bug。**

- 关键词路的分数是 `[0, 1]` 的连续值，同一篇文档命中多个词时排位很稳；
- 向量路在 hash 下给出伪随机名次，几乎是均匀打散的；
- RRF 只看名次，任何被向量路"随机"排进候选池（20 条）的无关文档都能拿到 `1/(60+rank)` 的底分，而一条在关键词路只排第 2、没被向量路召回的**正确**文档只有 `1/62`——两者几乎打平，随机文档经常靠向量名次挤到前面。

换句话说：**RRF 的鲁棒性建立在"每一路的名次都有信息量"这个前提上**。hash 模式破坏了这个前提，融合就把噪声也平均了进来。这条现象本身是评测管线的价值证明：它把"混合一定比单路好"这种想当然，变成了可量化、可解释的反例。

**4. 向量路在 K=10 时 Recall 明显回升（0.60），但 MRR 只到 0.345。** 说明伪随机候选里确实偶尔包含正确文档，只是名次靠后——与"随机排序"的预期一致。

## 用真实 embedding 一键重跑

```dotenv
# .env
EMBEDDING_PROVIDER=openai
EMBEDDING_API_KEY=ollama
EMBEDDING_BASE_URL=http://localhost:11434/v1
EMBEDDING_MODEL=nomic-embed-text
EMBEDDING_DIMENSION=768
```

```bash
ollama pull nomic-embed-text
uv run python src/app/eval_cli.py --mode direct
uv run python src/app/eval_cli.py --mode direct --json --output eval/latest.json
```

`--mode direct` 每轮都在**全新临时 schema** 里建表入库，因此维度从 1536 改成 768 也不需要清业务库；跑完自动 `DROP SCHEMA ... CASCADE`。真实模型下应重点看 paraphrase / cross_doc 两类的 Recall@5 与 MRR@5，以及混合诊断是否从"不具备判定意义"变成 PASS / FAIL。

对运行中的服务复评（同一份数据集、临时知识库、跑完即删）：

```bash
KNOWLEDGE_API_URL=http://localhost:8000 KNOWLEDGE_API_KEY=kb_your_api_key_here \
  uv run python src/app/eval_cli.py --mode http
```

## 采集完整性

- 临时 schema 名形如 `m4_eval_<12 位十六进制>`，运行前后 `public` 行数快照一致，运行结束无 `m4_eval_*` 残留（报告"运行环境"一节记录了这两项）。
- `--mode http` 也已对本机 API 实跑通过：17 篇文档经 `POST /documents/sync` 一条请求 added=17，跑完删除临时知识库，默认知识库未被写入。
- 数据集与评分口径：文档级去重（同一文档多块只算一次），`K ∈ {1,3,5,10}`，检索深度 10，跨查询宏平均。

## 已知局限

- 数据规模小（17 篇 / 30 条），置信区间宽，只适合回归与讲解，不适合下"模型 A 比模型 B 好 x%" 的结论。
- 标注是文档级二元相关，不区分"部分相关"；NDCG 因此是二元简化版。
- 查询是单人标注的，存在主观偏差；`note` 字段记录了每条的标注理由，改标注需要同步更新数据集 sha256。
- 只在单一 embedding 维度、单一 RRF `k=60` 下测过；调整候选池与 `k` 后应重跑本命令对比。

## 真实模型联调记录（2026-12-26）

> 目的：把「真实 LLM 带引用作答」与「真实 embedding 语义检索」两条链路分别落到可复现的实测上。结论先行：**LLM 问答已用真实模型端到端跑通；embedding 在本机核查后没有可用模型，M4 真实语义对比仍缺数据，不编造数字。**
> 安全：本文不记录任何 API Key、凭据或带密钥的 URL；本地凭据只存在于未提交的 `.env`。

### 1. 模型来源探测（本机 Magpie 网关 + 本机 Ollama）

- **Chat/LLM（可用）**：本机 Magpie 的 OpenAI 兼容网关（`/v1`，回环地址）`GET /v1/models` 暴露 19 个 chat 模型。用与应用一致的请求体（system + user、`temperature=0.2`、不设 `max_tokens`）实测，以下模型返回 200 且 `choices[0].message.content` 为非空字符串：

  | 模型 ID | 首包耗时（短问答） | 备注 |
  | --- | --- | --- |
  | `opendesign/deepseek-v4.1-flash` | ~1.8s，`finish_reason=stop` | **本次联调选用**；同时返回 `reasoning_content` 字段 |
  | `opendesign/deepseek-v4.1-flash-eco` | ~2.1s，`finish_reason=stop` | 同样带 `reasoning_content` |
  | `macmini-8788/sn-deepseek-v4-1-flash-1214` | ~1.8s，`finish_reason=stop` | 无推理字段 |
  | `workbuddy-ai/kimi-k3.2-flash` | ~1.5s，`finish_reason=stop` | 带 `reasoning_content` |

  `opencode-go/*` 的两个 chat 模型返回 403（账户订阅失效 / 该账户不服务该模型），未采用。

- **Embedding（不可用）**：逐项核查结果如下，均不可用：
  - Magpie 网关 `GET /v1/models?kind=embedding` 只列出 3 个 embedding 模型，全部属于 `opencode-go`：`text-embedding-3-small`、`qwen3-embedding-8b`、`gemini-embedding-2`；调用 `POST /v1/embeddings` 均返回 403（该账户当前不服务这些模型，订阅失效）。
  - Magpie 已配置的其余供应商模型目录里没有 embedding 模型；对持有凭据且可能提供 embedding 的上游逐一探测：某 OpenAI 兼容中转站返回 503 `model_not_found`（无可用通道）；百度千帆返回 401（Token Plan key 不允许该请求）；火山方舟返回 401（key 未激活）；月之暗面返回 429（账户欠费挂起）；局域网 Mac mini 节点返回 403（`embeddings is disabled`）；MacBook Air 的 Ollama 风格端点返回 502（不可达）。
  - 本机 Ollama：未安装（无 `ollama` 可执行文件、`127.0.0.1:11434` 无监听、本地模型目录为空）。

  因此本机当前**没有可用的 OpenAI 兼容 embedding 模型**；`EMBEDDING_PROVIDER` 保持 `hash`，上文的 hash 基线仍是唯一实测的检索数据。拿到可用 embedding 后，按「用真实 embedding 一键重跑」一节的命令即可补齐三路对比。

### 2. 真实 LLM 问答实测（POST /queries/ask）

配置：`LLM_BASE_URL` 指向本机 Magpie 网关 `/v1`，`LLM_MODEL=opendesign/deepseek-v4.1-flash`，`LLM_TIMEOUT_SECONDS` 保持默认 60s；`EMBEDDING_PROVIDER=hash`。使用真实运行的 API 进程 + 临时注册用户/知识库（测完删除，数据库无残留）。

| 用例 | 请求 | 结果 |
| --- | --- | --- |
| 两篇文档联合作答 | `POST /queries/ask`，默认 `mode=hybrid`，`top_k=5`，问「灰度发布第一步把流量切到多少，观察多久？如果错误率超过阈值应该怎么处理？」 | 200，**4.36s**，`mode="llm"`、`retrieval_mode="hybrid"`、`notice=null`；回答同时引用 `[1]`（灰度 SOP）与 `[2]`（错误率与回滚阈值），要点（5%、10 分钟、1%、30 秒内回滚）均能在被引用分块原文中找到 |
| 同一问题走 `mode=keyword` | 同上，`mode="keyword"` | 200，**2.15s**，`mode="llm"`、`retrieval_mode="keyword"`，引用 `[1]`、`[2]` |
| 多分块文档的 `chunk_index` 映射 | 1352 字符文档切成 3 块（500 / 500 / 452），关键事实「蓝绿切换冷却期 45 分钟」位于第 2 块；问「蓝绿切换的冷却期是多久？」 | 200，`mode="llm"`；`citations[0]` 为 `chunk_index=1`（非 0），与 `hits[0].ordinal` 一致，且 `GET /documents/{id}/chunks` 中 `chunk_index=1` 的原文包含该事实 |

校验口径：

- `citations` 与 `hits` 一一对应：`ref` 从 1 连续递增，`document_id / title / chunk_index / score` 逐项相等；回答中出现的每个 `[n]` 都在 `citations` 范围内。
- 把每个被引用编号回查到 `GET /documents/{document_id}/chunks`，对应 `chunk_index` 的分块原文与命中片段 `content` 完全一致。
- 兼容字段观察：推理型模型会在 `message` 中附带 `reasoning_content`，`content` 仍为字符串，现有客户端只读取 `content`，无需改动；若调用方人为把 `max_tokens` 压得很小，推理 token 会先耗尽预算导致 `content=null`（`finish_reason=length`）。本应用不发送 `max_tokens`（默认 60s 超时），未触发该情况。

### 3. 前端 QueryDialog 真实 AI 问答冒烟

真实浏览器（ego-browser）对运行中的前端 + 后端走了一遍：临时账号登录 → Wiki 页打开「检索知识库」→ 切到「AI 问答」Tab（弹窗显示「AI 问答已启用：opendesign/deepseek-v4.1-flash」）→ 输入问题 → 收到带 `[1]`/`[2]` 的真实回答与两张引用卡片 → 点击「查看《错误率与回滚阈值》分块 #1」后弹出文档查看器并停留在「分块预览」Tab，对应分块高亮。多分块场景下，点击「查看《多分块运维手册》分块 #2」后高亮的是 `data-chunk-index=1` 的分块（内容含「45 分钟」），分块 #1 / #3 未高亮。测试数据（临时用户、文档、知识库）已删除。

### 4. 结论与遗留

- ✅ 真实 LLM 带引用作答：API 层与前端弹窗均实测通过，引用编号与 `citations` / `chunk_index` 能准确回查原文档分块。
- ⛔ 真实 embedding / M4 三路对比：本机当前无可用 embedding 模型，**未采集**真实语义数据；hash 基线仅作管线对照，不作为语义能力证据。
- 下一步：任一可用的 OpenAI 兼容 embedding 端点（云端或本机 Ollama）就绪后，配置 `EMBEDDING_PROVIDER=openai` 并重跑 `--mode direct`，把真实数字补进本文，再决定是否需要调 RRF `k`、候选池或中文关键词打分。
