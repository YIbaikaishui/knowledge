# 检索基线：keyword vs vector vs hybrid（M4 实测）

> 规范：[M4-eval-benchmark.md](../specs/M4-eval-benchmark.md) · 数据集：[`eval/dataset.json`](../../eval/dataset.json)
> 采集命令：`uv run python src/app/eval_cli.py --mode direct`
> 采集环境：本机 PostgreSQL 17 + pgvector，`EMBEDDING_PROVIDER=hash`、`EMBEDDING_DIMENSION=1536`
> 复现性：数据集 sha256 `8700a2cd89ef`；hash 模式确定性，连续两次运行数字完全一致。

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
