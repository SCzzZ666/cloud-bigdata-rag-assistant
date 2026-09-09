# Sprint 4 验收记录：Function Calling + Memory

Date: 2026-08-13

## 范围

按 `EduRAG_Agent_落地实施方案.md` 的 Sprint 4 执行：

```text
Tool Registry
→ Tool Schema
→ Tool Timeout
→ Tool Log
→ Short-term Memory
→ Session Summary
→ Long-term Memory
```

验收目标：

```text
✓ Agent 可以自主选择工具
✓ 跨轮问题能够利用上下文
✓ 跨会话可以读取相关记忆
```

## 交付内容

| 模块 | 说明 |
|---|---|
| `backend/app/models/message.py` | 短期记忆消息表 `messages` |
| `backend/app/models/tool_log.py` | 工具调用日志表 `tool_calls` |
| `migrations/versions/0002_messages_tool_calls.py` | 第 2 次迁移，消息 + 工具日志表 |
| `backend/app/tools/base.py` | Tool Registry 基础设施：Schema / 权限 / 超时 / 结果限制 / 调用日志 / ToolResult |
| `backend/app/tools/knowledge_tools.py` | `search_course_knowledge` / `get_document_list` / `get_document_detail` / `get_chunk_content` / `get_knowledge_base_stats` / `get_qa_logs` |
| `backend/app/tools/llm_tools.py` | `summarize_document` / `compare_course_concepts` |
| `backend/app/tools/memory_tools.py` | `get_learning_history` / `save_learning_note` |
| `backend/app/tools/task_tools.py` | `get_task_status` 占位工具（Sprint 5 再接 Worker）|
| `backend/app/tools/registry.py` | 默认 Registry 注册全部 P0/P1 工具 |
| `backend/app/memory/memory.py` | 短期记忆滑窗 + token budget；长期记忆相关检索；session summary |
| `backend/app/api/routes/memory.py` | 记忆 CRUD + profile 开关 + summary 查看 |
| `backend/app/services/memory_service.py` | 记忆 CRUD 服务 |
| `backend/app/services/agent_service.py` | 传入短长期记忆到 Agent；写入 message/session_summary；暴露 `get_tool_registry()` |
| `rag/agent/nodes.py` | ToolSelector 改为 registry-aware + intent-aware 选择 |
| `backend/app/api/routes/chat.py` | 保留 `/chat/agent-query`，补齐 `model` 字段 |

## 重要实现点

### 1) Tool Registry

- 所有工具都有 Pydantic 参数 Schema。
- 每个工具可定义 timeout、权限角色、最大结果长度。
- `BaseTool.execute()` 自动完成：参数校验、权限检查、超时、结果截断、日志持久化。
- 调用日志写入 `tool_calls` 表。

### 2) 记忆系统

- 短期记忆：最近 N 轮消息 + token budget 裁剪。
- 长期记忆：`memory_items` + `user_profiles` + `session_summaries`。
- Agent 上下文只注入相关长记忆，不把全部历史全部塞进 Prompt。

### 3) Agent 接入

- ToolSelector 已能基于意图 + 问题关键词 + Registry 可用工具做选择。
- Agent 运行时会将短期消息与相关长期记忆合并进上下文。
- 每次问答后写入短期消息与 session summary。

## 测试结果

```text
python -m unittest discover -s backend\tests -p "test_*.py"
Ran 12 tests in 6.545s
OK
```

新增覆盖：

- `messages` / `tool_calls` 迁移升级与降级
- Tool Registry 基础注册
- Memory CRUD 与跨会话 memory profile
- 短期消息滑窗与 session summary
- Agent Graph 现有路径不回归

## 当前已知限制

- P0 工具中 `compare_course_concepts` / `summarize_document` 仍偏确定性摘要，真实能力会在后续 Sprint 用更强 LLM 调优。
- `get_task_status` 为 Sprint 5 占位实现。
- `agent-query` 已支持 `memory_context`，但真正把 Tool Registry 交给 LLM 做函数调用编排仍可继续增强（后续 Sprint）。

## Sprint 4 增补：真 Function Calling + Query Rewrite + Agent 评测

Date: 2026-09-05

在原 Sprint 4（关键词工具选择）基础上补上「真·函数调用」闭环与评测体系：

- `rag/llm_client.py`：三个客户端新增 `chat_with_tools()`（DeepSeek 走 OpenAI 兼容、Qwen 走 DashScope、Mock 确定性），抽出 `parse_openai_completion` / `parse_dashscope_completion` 便于离线单测。
- `rag/agent/function_calling.py`（新增）：`build_tool_schemas()` + `run_tool_calling_loop()`，把 Registry schema 交给 LLM 自主决策，执行工具后回填结果，受 `agent_max_tool_calls` 限制；`search_course_knowledge` 结果自动映射为 sources。
- `backend/app/services/agent_service.py`：新增 `run_function_calling_query()`；`run_agent_query()` 检测到真实 API Key 时自动走函数调用路径，否则回退确定性 LangGraph。
- `rag/agent/grader.py` + `rag/agent/nodes.py`：`rewrite_query_with_llm()` 真实改写查询，mock 环境降级为原问题，避免空重试。
- `docs/evaluation/agent_eval_cases.json` + `scripts/agent_eval.py`：Agent 层指标（Faithfulness / Answer Relevance / 拒答 Precision·Recall / 工具选择准确率）确定性基线，可离线复现。
- 测试：新增 `test_function_calling.py`、`test_agent_eval.py`、`test_query_rewrite.py`，共 14 个用例全部通过。

## Blocker

无。