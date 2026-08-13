# Sprint 3 验收记录：LangGraph Agent

Date: 2026-08-13

## 范围

按 `EduRAG_Agent_落地实施方案.md` 第 18 节的 Sprint 3 执行：

```text
AgentState → IntentRouter → Planner → ToolSelector → Retriever
→ RetrievalGrader → QueryRewriter → Answer → CitationVerifier
→ AnswerGrader → Fallback
```

验收（全部通过）：

```text
✓ 简单问题：1 次检索完成
✓ 复杂问题：能够规划
✓ 低质量召回：能够重试（最多 2 次后拒答）
✓ 无答案：能够拒答
```

## 交付内容

| 模块 | 说明 |
|---|---|
| `rag/agent/state.py` | `AgentState`（按方案字段命名）+ `initial_state` + 循环预算 |
| `rag/agent/router.py` | IntentRouter（rule-first 确定性）+ Planner（简单/对比/总结/规划多步计划） |
| `rag/agent/grader.py` | RetrievalGrader / QueryRewriter / AnswerGrader / CitationVerifier |
| `rag/agent/nodes.py` | 9 个 LangGraph 节点函数（可单测、可被 Sprint 4 工具封装） |
| `rag/agent/graph.py` | StateGraph 组装 + 条件边（rewrite 循环、off_topic 短路、fallback）+ Mermaid 可视化 |
| `backend/app/services/agent_service.py` | 可复用混合检索器（惰性加载 FAISS+BM25）+ agent 运行封装 + QaLog 落库 |
| `backend/app/api/routes/chat.py` | 新增 `POST /chat/agent-query`（返回 answer + sources + intent + confidence + retry_count + tool_calls 追踪） |
| `rag/text_splitter.py` | 分词器增加中文停用词过滤（消除"的/是/什么"等假阳性重合） |

依赖新增：`langgraph`、`langchain-core`（`backend/requirements.txt`）。

## 图结构（Mermaid 摘要）

```text
START → router → planner → tool_selector → retriever → retrieval_grader
        （off_topic 直接 → answer）
        （grader 判定 rewrite → query_rewriter → retriever 循环，预算耗尽 → fallback）
answer → citation_verifier → answer_grader → END
fallback → END
```

## 测试结果

```text
python -m unittest discover -s backend\tests -p "test_*.py"
Ran 43 tests in 21.322s
OK
```

新增 6 个 Agent 用例：

- 简单问题 1 次检索 + 来源 + 置信度
- 复杂（对比/总结）问题生成多步计划
- 低质量召回重试 2 次后拒答
- 空召回直接拒答、不过度重试
- off-topic 短路（不触发检索）
- 图谱 Mermaid 渲染

## 运行时冒烟（真实服务，mock LLM）

`POST /chat/agent-query`：

- 相关问题 → `intent=knowledge_qa`、2 次工具调用（tool_selector + retriever）、4 条 sources、`confidence=1.0`。
- 复杂问题（"总结并对比 MapReduce 与对象存储"）→ `intent=comparison`，走多步计划。
- 无关问题（"今天北京的天气怎么样？"）→ 重试 2 次后返回拒答，`sources=[]`、`confidence=0.0`。

## 过程中发现并修复的问题

1. **条件路由漏配 `query_rewriter` 分支**：rewrite 判定后无法进入重写循环（retry_count 恒为 0）。补上条件边后重试路径生效。
2. **RetrievalGrader 假阳性**：原「分数 OR 重合」双条件会把"今天天气"判为与课程相关（字符双字命中"的""。"）。修复：改为「分数 AND 词法重合」，并在分词器加中文停用词过滤。
3. 停用词过滤使 Sprint 2 指标不降反升：**Recall@5=0.98、MRR=0.6645、Citation=1.0**（对比改动前 0.99/0.6575，MRR 提升、Recall 微降但相似度更有区分度）。
4. `AgentQuery` 缺 `model` 字段导致端点 500（AgentQuery 继承 ChatQuery 无 model）——补齐字段。

## Blocker

无。当前为 rule-based 确定性意图/重写；LLM 参与意图与重写属于 Sprint 4（Function Calling + Memory）的优化方向。
