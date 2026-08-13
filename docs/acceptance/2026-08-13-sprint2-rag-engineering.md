# Sprint 2 验收记录：RAG 工程化（混合检索）

Date: 2026-08-13

## 范围

按 `EduRAG_Agent_落地实施方案.md` 第 18 节的 Sprint 2 执行：

```text
现有 FAISS → Chunk 元数据 → BM25 → 混合检索 → Reranker → Citation
```

验收：

```text
✓ 100 条基础问题
✓ Recall@K / MRR 可计算
✓ 引用可定位原文
```

## 交付内容

| 模块 | 说明 |
|---|---|
| `rag/text_splitter.py` | 新增中文分词 `tokenize_for_bm25`（jieba，回退字符双字）；每个 chunk 元数据补充 `char_count` / `token_count` |
| `rag/hybrid_store.py` | 自实现 Okapi BM25 索引；RRF 融合；词法重合度启发式 Rerank；BM25 索引 JSON 持久化/加载 |
| `rag/retriever.py` | 检索改为 dense(FAISS) + lexical(BM25) + RRF(v1.5/0.75) 混合，保持 `RetrievedChunk[]` 契约 |
| `rag/vector_store.py` | 修复 Windows 非 ASCII 路径下 faiss C 层无法打开文件的问题：保存/加载走 `serialize_index`/`deserialize_index` 字节回退（`index.faiss` 文件名不变） |
| `backend/app/services/document_service.py` | 重建/删除时同步维护 `bm25_index.json` |
| `backend/app/core/settings.py` | 修复 pydantic v2 `mode="before"` 下默认路径未解析的缺陷（改为 `model_validator(after)`） |
| `scripts/generate_base_questions.py` | 从课程测试材料确定性生成 100 条基础问题并标注 `relevant_chunk_ids` |
| `scripts/rag_eval.py` | Recall@K / MRR / Citation 计算与报告输出 |
| `scripts/run_sprint2_eval.py` | 运行评测，产出 `docs/evaluation/sprint2_hybrid_metrics.json` |

## 评测结果（mock embedding，确定性）

```json
{
  "engine": "hybrid_bm25+faiss+rrf",
  "embedding_mode": "mock",
  "base_questions": 100,
  "metrics": { "count": 100, "k": 5, "recall_at_k": 0.99, "mrr": 0.6575 },
  "citation_rate": 1.0
}
```

- **Recall@5 = 0.99**：100 条问题中 99 条命中来源 chunk。
- **MRR = 0.6575**：命中答案的平均倒数排名。
- **Citation = 1.0**：所有相关命中均可通过 `filename + page + chunk_index` 反查回 `uploads/processed/{document_id}.json` 的原始片段。

复现命令：

```powershell
python scripts/generate_base_questions.py
python scripts/run_sprint2_eval.py --k 5 --mode mock
# --mode real 需先就绪 models/bge-small-zh-v1.5
```

## 测试结果

```text
python -m unittest discover -s backend\tests -p "test_*.py"
Ran 37 tests in 20.018s
OK
```

新增 6 个 Sprint 2 用例：BM25 词法 top、RRF 融合确定性、混合检索结果契约、引用反查、Recall/MRR 计算、`bm25_index.json` 持久化。

## 运行时冒烟（真实服务）

`POST /upload + /documents/{id}/rebuild` 后：

- 目录生成 `index.faiss` + `metadata.json` + `bm25_index.json`（新）。
- `POST /chat/query` 返回 answer + sources（filename/page/chunk_index/score/preview），命中云特性相关片段并给出正确引用。

## 已知限制

- 本机 `RAG_EMBEDDING_MODE=mock`；`real` 模式需本地 bge 模型（评测脚本已支持，未编造真实模型指标）。
- 基准问题集为脚本生成（确定性、带标注），非人工裁判集；`rag_eval_results.md` 中旧的人工评估报告未改动。
- faiss 非 ASCII 路径回退依赖 `serialize_index`/`deserialize_index` 字节往返，已在中文目录实测通过。

## Blocker

无。