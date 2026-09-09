# EduRAG 岗位匹配度分析与优化方案

> 目标：面向「AI 应用开发实习生」岗位，评估 EduRAG 当前技术栈与工程能力的匹配度，定位不足，并给出可执行的优化顺序。
>
> 生成日期：2026-09-05。本文是分析结论，不包含代码改动；实现项在文末单独列出。

---

## 1. 项目重点

EduRAG 是面向「云计算与大数据」课程资料的 **RAG Agent 问答系统**，已从早期「固定 RAG 流水线」演进为带 **LangGraph 编排 + 工具调用 + 记忆系统** 的 Agent 工程。

核心链路：

```text
React 前端 → Nginx → FastAPI → LangGraph Agent(路由→规划→工具选择→检索→校验)
  → FAISS(向量) + BM25(关键词) 混合检索 + RRF 融合 → DeepSeek/Qwen → 答案 + 引用溯源
```

已落地能力（Sprint 1–4）：

| 能力 | 状态 | 位置 |
|---|---|---|
| 后端工程化（api/services/repositories/models 分层、统一异常与响应、trace_id 中间件） | ✅ 完整 | [backend/app/](../backend/app/) |
| LangGraph 状态机（9 节点 + 条件路由） | ✅ 完整 | [rag/agent/graph.py](../rag/agent/graph.py) |
| 混合检索（FAISS + 手写 Okapi BM25 + RRF + 启发式重排） | ✅ 完整 | [rag/hybrid_store.py](../rag/hybrid_store.py) |
| 工具系统（Registry + Pydantic Schema + 超时/权限/结果截断/调用日志，11 个工具） | ✅ 基础版 | [backend/app/tools/base.py](../backend/app/tools/base.py) |
| 记忆系统（短期滑窗 + token budget、长期 memory_items + 画像、会话摘要） | ✅ 基础版 | [backend/app/memory/memory.py](../backend/app/memory/memory.py) |
| LLM 适配（DeepSeek / Qwen / Mock 三态） | ✅ 可用 | [rag/llm_client.py](../rag/llm_client.py) |
| 检索评测脚本（Recall@K / MRR / Citation，100 条自动生成问题） | ⚠️ 半成品 | [scripts/rag_eval.py](../scripts/rag_eval.py) |
| Docker Compose + Nginx 部署 | ✅ 可用 | [docker-compose.yml](../docker-compose.yml) |

---

## 2. 岗位技术匹配度

### 2.1 强匹配（已具备，可直接写进简历）

| JD 关键词 | 项目对应 |
|---|---|
| Python / FastAPI 后端 | 完整分层架构、Pydantic v2、SQLAlchemy、Alembic |
| RAG（检索增强生成） | 「解析→切片→Embedding→混合检索→溯源」完整链路 |
| 向量检索 / 向量库 | FAISS + 手写 BM25 + RRF 融合，含检索评估指标 |
| Embedding | bge-small-zh-v1.5 + sentence-transformers，mock/real 双模式 |
| LangChain / LangGraph / Agent 编排 | LangGraph StateGraph、条件路由、多节点 Pipeline |
| Prompt Engineering | 拒答提示词、system prompt、上下文组装、来源标注 |
| 工具调用 / Function Calling | Tool Registry + Schema + 超时 + 权限 + 日志 |
| 记忆 / 上下文管理 | 短期滑窗 + 长期记忆 + 会话摘要 |
| SQLAlchemy + 数据库迁移 | Alembic 两版迁移、Repository 模式 |
| Docker 部署 | Docker Compose + Nginx 反代，多服务编排 |
| Git 协作 / 分支 / PR | 清晰 commit 历史、Issue/PR 模板 |

### 2.2 部分匹配（有雏形，但达不到面试要求的深度）

| JD 关键词 | 现状 | 缺口 |
|---|---|---|
| Function Calling（LLM 自主选工具） | 工具选择是规则/关键词匹配（[_select_tools](../rag/agent/nodes.py#L13)），未把 tool schema 交给 LLM 决策 | 缺「真·函数调用」闭环 |
| 评测体系 | 只有检索层 Recall@K/MRR，且用 mock embedding 计算（[sprint2_hybrid_metrics.json](../docs/evaluation/sprint2_hybrid_metrics.json)） | 缺 Faithfulness / Answer Relevance / 拒答准确率 / Agent 指标 |
| 流式输出 | `stream_chat` 为占位（[llm_client.py](../rag/llm_client.py#L30) 直接 yield 整段） | 前端无 SSE 流式 |
| TypeScript | 前端是 JSX，无 tsconfig、无 TS 依赖（[package.json](../frontend/package.json)） | 多数 AI 应用岗要求 TS |
| 异步任务 | `get_task_status` 是 stub，直接抛 `TASK_NOT_FOUND`（[task_tools.py](../backend/app/tools/task_tools.py#L20)） | 无 Redis/Celery、无任务恢复 |

### 2.3 当前缺失（JD 常见、项目为零）

| 能力 | 说明 |
|---|---|
| PostgreSQL / Redis 真实接入 | 依赖在 [requirements.txt](../backend/requirements.txt)、占位字段在 [settings.py](../backend/app/core/settings.py)，但 docker-compose 仍用 SQLite，Redis 未接线 |
| MCP Server | 方案中 Sprint 6，`mcp_server/` 目录不存在 |
| Reranker（真实重排） | 只有启发式 overlap 重排，无 cross-encoder reranker |
| CI / 自动化测试 | 无 `.github/workflows`，用 unittest 而非 pytest，测试文件几乎全部丢失（仓库仅剩 [test_api_smoke.py](../backend/tests/test_api_smoke.py)） |
| 可观测性 | 无 OpenTelemetry / Prometheus / Grafana，结构化日志不完整 |
| 前端 Agent 轨迹 / 评测页 / 记忆管理页 | 前端只有 Chat / Dashboard / KnowledgeBase / Logs / Upload 五页 |

---

## 3. 现状不足（按严重度排序）

### 🔴 不足 1：评测体系是「纸面指标」，撑不起面试

- 检索指标 `Recall@5=0.98 / MRR=0.6645` 在 **`embedding_mode: "mock"`** 下测得（[sprint2_hybrid_metrics.json](../docs/evaluation/sprint2_hybrid_metrics.json)），真实 bge 模型下无可复现结果。
- 100 条问题自动从 3 个测试文件采样，未覆盖「无答案 / 对抗 / 多轮 / 工具调用」等边界 case。
- 完全缺失 Faithfulness / Answer Relevance / 拒答准确率 / 工具选择准确率 / 延迟 / Token 成本等 Agent 指标。

> 影响：面试官追问「效果怎么证明」时，只能给出 mock 下的检索数字。

### 🔴 不足 2：Function Calling 是「假编排」

[agent_service.py](../backend/app/services/agent_service.py) 里工具选择靠关键词，`tool_selector_node` 只记录工具名，图中真正执行的只有 `retriever_node`。工具没有由 LLM 按 schema 决策调用，也没有多轮 tool loop。

### 🟠 不足 3：Query Rewrite 是「空重试」

[grader.py](../rag/agent/grader.py#L51-L57) 的 `rewrite_query` 三个分支都 `return question.strip()`，重写后仍是原问题，「低质量召回→改写→再检索」只是原地重试两次后拒答。

### 🟠 不足 4：PostgreSQL / Redis 只在依赖里「躺着」

`psycopg2-binary`、`redis` 进入依赖，但无代码真正连接 PG/Redis，存在「简历关键词堆砌」风险。

### 🟠 不足 5：测试与 CI 是「口头承诺」

仓库实际只剩一个 smoke test；验收文档写「43 / 12 tests OK」，但对应测试文件已不在工作区。用 unittest 而非 pytest，无覆盖率、无 CI、无 Ruff/Black/ESLint 配置。

### 🟡 不足 6：前端与「AI 应用」体验脱节

JSX 非 TS、无流式、无 Agent 轨迹可视化、无评测页。

---

## 4. 优化方案（按投入产出比排序）

### P0 —— 先补「能被验证」的三块（1–2 周）

1. **把评测从 mock 拉到真实，补齐 Agent 指标**
   - 用真实 bge-small-zh-v1.5 重跑 [scripts/rag_eval.py](../scripts/rag_eval.py)，产出真实 Recall@K/MRR；把 mock 分支单独标记为「离线快速自检」。
   - 扩充评测集到方案要求的 12 类（事实 / 对比 / 跨文档 / 无答案 / 多轮 / 工具调用…），手工标注 ground-truth chunk_id。
   - 新增 Faithfulness / Answer Relevance / 拒答 Precision、Recall / 平均与 P95 延迟 / 单问 Token 成本。

2. **真 Function Calling 闭环**
   - 在 `answer_node`/`tool_selector` 之间接真正的 tool-calling：把 [registry.py](../backend/app/tools/registry.py) 的 `schemas()` 序列化成 DeepSeek `tools` 参数，LLM 返回 `tool_calls` 后执行并回填下一轮 message，做最小 tool loop（上限用 `agent_max_tool_calls`）。

3. **修复 Query Rewrite + 补真实测试与 CI**
   - `rewrite_query` 改为真实 LLM 改写（失败降级为关键词抽取），让「场景 3 错误召回」闭环。
   - 测试迁移到 pytest + 覆盖率，加最小 GitHub Actions（ruff + pytest）。

### P1 —— 补齐 JD 高频项（2–3 周）

| 项 | 做法 | 面试价值 |
|---|---|---|
| PostgreSQL + Redis 真接入 | docker-compose 加 postgres/redis，`database_url` 切 PG，Alembic 跑通；Redis 先做缓存 + 限流 + 分布式锁 | 让 PG/Redis 变成「真用过」 |
| 异步文档处理（Sprint 5） | Celery/RQ 把解析→切片→Embedding→索引改 worker，实现 `get_task_status`，上传立即返回 task_id | 覆盖「异步任务/消息队列」JD 词 |
| 流式输出（SSE） | 后端 `StreamingResponse` + 前端逐 token 渲染，`stream_chat` 真正流式 | 几乎所有 AI 应用岗都要求流式 |
| 前端转 TypeScript | 先加 tsconfig + API 类型，页面逐步 `.jsx→.tsx` | 补 TS 缺口 |
| 真实 Reranker | 接 bge-reranker 或 cross-encoder，做成可配置项 | RAG 进阶题常考点 |

### P2 —— 差异化加分（有时间再做）

- **MCP Server**（Sprint 6）：把 Tool Registry 复用成 MCP tools/resources，供 MCP client 发现并调用。
- **前端 Agent 轨迹页**：可视化 LangGraph 节点轨迹 / AgentState / 工具参数与结果。
- **可观测性**：OpenTelemetry + Prometheus/Grafana（或至少结构化 JSON 日志 + trace_id 贯通全链路）。
- **DeepSeek→Qwen 故障切换 + 熔断降级**、**索引原子替换与版本号**。

---

## 5. 结论

项目地基（分层、LangGraph、混合检索、工具框架、记忆）打得很好，超过大多数课程项目；但目前停在「能跑 + 有骨架」阶段。AI 应用开发实习真正刷人的是 **可验证的评测数据、真正的 LLM 工具调用、流式体验、以及 PG/Redis/CI 这些「真的用过」的工程细节**。

推进顺序：**P0（真实评测 + 真 Function Calling + 测试/CI）→ P1（PG/Redis + 异步 + 流式 + TS）→ P2（MCP + 轨迹可视化）**。P0 三件事做完，即可在面试中完整回答「检索为什么可信 / 工具为什么选这个 / 效果怎么证明」。
