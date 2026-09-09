# EduRAG Agent 落地实施方案

> **项目名称**：EduRAG Agent——基于 LangGraph、MCP 与混合检索的课程知识智能体平台  
> **目标**：在保留现有 RAG 能力的基础上，将项目从“固定 RAG 流水线”升级为“有状态、可调用工具、可校验、可恢复、可评测”的 Agent 系统。  
> **原则**：不堆技术名词，不为了覆盖岗位关键词而强行加入无关框架；所有性能指标必须通过真实测试获得。

---

## 1. 最终技术路线

```text
                         ┌──────────────────────┐
                         │ React + TypeScript   │
                         │ Chat / 管理 / 评测   │
                         └──────────┬───────────┘
                                    │
                              Nginx / REST
                                    │
                         ┌──────────▼───────────┐
                         │      FastAPI          │
                         │ API / Auth / Stream   │
                         └──────────┬───────────┘
                                    │
                  ┌─────────────────▼─────────────────┐
                  │          LangGraph Agent          │
                  │ Router → Planner → Tool → Check   │
                  │ Rewrite → Answer → Citation      │
                  │ → Evaluate → Memory → Fallback   │
                  └───────┬──────────────┬────────────┘
                          │              │
                 Function Calling       │ MCP
                          │              │
             ┌────────────▼──────┐  ┌──▼─────────────┐
             │   Tool Registry    │  │  MCP Server    │
             │ RAG/文档/记忆/任务 │  │ Tools/Resources│
             └────────────┬──────┘  └────────────────┘
                          │
          ┌───────────────┼──────────────────────────┐
          │               │                          │
   ┌──────▼──────┐ ┌──────▼──────┐          ┌───────▼──────┐
   │ RAG Service │ │ Memory      │          │ Task Worker  │
   │ BM25+FAISS  │ │ 短期/长期   │          │ Redis/Celery  │
   │ +Reranker   │ │             │          │ 异步任务     │
   └──────┬──────┘ └──────┬──────┘          └───────┬──────┘
          │               │                          │
     ┌────▼────┐    ┌─────▼─────┐              ┌────▼────┐
     │  FAISS  │    │PostgreSQL │              │ Redis   │
     └─────────┘    └───────────┘              └─────────┘
```

### 核心技术

- Python + FastAPI
- LangGraph
- LLM API + Function Calling
- MCP
- PostgreSQL + SQLAlchemy + Alembic
- Redis + Celery（或 RQ/Dramatiq 三选一）
- FAISS + BM25 + 可选 Reranker
- React + TypeScript
- Docker Compose + Nginx
- pytest + CI
- 可选：OpenTelemetry / Prometheus / Grafana

**明确不做：**

- 不同时使用 LangGraph、AutoGen、CrewAI、OpenAI Agents SDK。
- 不为了简历改成 Go/C++。
- 不强行加入机器人、智能硬件、外贸/HS 编码等无关能力。
- 不为了“向量数据库关键词”同时堆 FAISS、Milvus、Chroma、pgvector；默认 FAISS，后续可增加 pgvector Adapter。
- 没有真实需求时不做多 Agent。

---

# 2. 核心 Agent 工作流

原流程：

```text
Question → Embedding → FAISS → LLM → Answer
```

升级为：

```text
用户请求
   ↓
IntentRouter
   ↓
Planner
   ↓
ToolSelector
   ↓
Retriever
   ↓
RetrievalGrader ── 不合格 ──→ QueryRewriter → Retriever
   │
   │ 合格
   ↓
AnswerGenerator
   ↓
CitationVerifier ── 不合格 ──→ 重生成 / Fallback
   │
   ↓
AnswerGrader
   ↓
MemoryUpdater
   ↓
返回答案 + Sources + Trace
```

### AgentState

```python
class AgentState(TypedDict):
    session_id: str
    user_id: str
    question: str
    intent: str
    task_plan: list
    messages: list
    retrieved_chunks: list
    tool_calls: list
    tool_results: list
    answer: str
    sources: list
    confidence: float
    retry_count: int
    error: str | None
    memory_context: list
    evaluation_result: dict
```

### 节点职责

| 节点 | 职责 |
|---|---|
| IntentRouter | 判断知识问答、总结、对比、学习计划等意图 |
| Planner | 将复杂任务拆成执行步骤 |
| ToolSelector | 决定是否调用检索、文档、记忆等工具 |
| Retriever | 执行 FAISS/BM25 检索 |
| RetrievalGrader | 判断召回内容是否相关 |
| QueryRewriter | 低质量召回时重写查询 |
| AnswerGenerator | 基于可靠上下文生成答案 |
| CitationVerifier | 验证答案引用是否真实、可支撑 |
| AnswerGrader | 检查完整性、忠实度、可读性 |
| MemoryUpdater | 更新会话摘要/长期记忆 |
| FallbackHandler | 统一处理异常、拒答和超时 |

### AgentLoop 限制

```text
最大工具调用：5 次
最大检索重试：2 次
单任务超时：30～60 秒
超过限制：立即停止并返回可解释错误
```

---

# 3. Function Calling 工具系统

将业务能力全部封装成结构化工具，Agent 根据状态动态调用。

## P0 工具

```text
search_course_knowledge(query, top_k, document_ids, score_threshold)
get_document_list(course_id)
get_document_detail(document_id)
get_chunk_content(chunk_id)
summarize_document(document_id)
compare_course_concepts(concepts, document_ids)
get_learning_history(user_id)
save_learning_note(user_id, content, sources)
get_qa_logs(session_id)
get_knowledge_base_stats(course_id)
get_task_status(task_id)
```

## P1 工具

```text
rebuild_vector_index(document_id)
```

> 删除文档、全量重建索引等高风险操作必须增加权限校验或人工确认。

每个 Tool 必须具备：

- Pydantic Schema
- 参数说明
- 统一返回结构
- 权限检查
- 超时
- 错误码
- 调用日志
- 单元测试
- 结果大小限制

统一响应：

```json
{
  "success": true,
  "data": {},
  "message": "success",
  "error_code": null,
  "trace_id": "xxx",
  "latency_ms": 120
}
```

---

# 4. MCP Server

在 Function Calling 稳定后增加独立 `mcp_server/`。

## MCP Tools

```text
search_course_materials
get_source_chunk
list_course_documents
summarize_course_document
query_course_knowledge
get_learning_statistics
```

## MCP Resources

```text
edurag://courses/{course_id}/documents
edurag://documents/{document_id}
edurag://chunks/{chunk_id}
edurag://sessions/{session_id}/summary
```

**关键原则：**

```text
MCP Server
     ↓
复用 Backend Service
     ↓
复用 RAG / Memory / Repository
```

不要为 MCP 再实现一套检索逻辑。

---

# 5. RAG 检索升级

## 5.1 混合检索

保留：

```text
bge-small-zh-v1.5 + FAISS
```

新增 BM25：

```text
Dense Score + Sparse Score
        ↓
      RRF
        ↓
   Top 20～30
```

主要解决：

- 专有名词
- 英文缩写
- 命令参数
- 公式名称
- 章节编号
- 技术关键词

## 5.2 Reranker

```text
FAISS + BM25
     ↓
召回 20～30 Chunk
     ↓
Reranker
     ↓
最终 3～8 Chunk
     ↓
LLM
```

机器资源不足时，Reranker 做成可配置项。

## 5.3 Chunk

必须保留：

```text
chunk_id
document_id
course_id
filename
page
section_title
chunk_index
content
content_hash
embedding_model
created_at
```

切分策略：

- 标题层级
- 段落
- overlap
- 页码
- 表格
- 父子 Chunk
- 相邻 Chunk
- 去重
- 乱码清洗

## 5.4 引用校验

生成答案后检查：

```text
document_id 是否存在
chunk_id 是否存在
page 是否正确
引用内容是否来自 Chunk
主要结论是否有来源支持
引用文档是否已删除
```

前端 Source 必须能够定位到：

```text
文档 → 页码 → Chunk → 原文
```

---

# 6. 记忆系统

## 6.1 短期记忆

保存：

- 最近 N 轮消息
- 当前任务计划
- 已调用工具
- 检索结果
- 执行状态
- 失败次数

不要把全部聊天记录直接塞给 LLM。

采用：

```text
滑动窗口
+ Token Budget
+ 历史裁剪
+ 重要消息保留
+ 会话摘要
```

## 6.2 长期记忆

采用：

```text
结构化用户画像
+
会话摘要
+
可检索事件记忆
```

存储：

```text
users
sessions
messages
session_summaries
user_profiles
memory_items
tasks
task_steps
tool_calls
qa_logs
feedback
```

长期记忆必须支持：

- 查看
- 修改
- 删除
- 禁用跨会话记忆

**原则：只把与当前问题相关的记忆加入 Prompt。**

---

# 7. 异步任务与任务恢复

以下任务改为 Worker 异步执行：

```text
PDF/DOCX/TXT 解析
文本切片
Embedding
索引构建
文档总结
评测
索引重建
```

推荐：

```text
FastAPI
   ↓
Redis
   ↓
Celery Worker
```

上传接口立即返回：

```json
{
  "success": true,
  "data": {
    "document_id": "doc_xxx",
    "task_id": "task_xxx",
    "status": "PENDING"
  }
}
```

状态：

```text
PENDING
  ↓
PARSING
  ↓
CHUNKING
  ↓
EMBEDDING
  ↓
INDEXING
  ↓
COMPLETED
```

任务表：

```text
task_id
status
current_step
progress
retry_count
result
error
updated_at
```

服务重启后可以继续恢复任务。

---

# 8. FAISS 索引一致性

不要在服务运行时直接覆盖正在使用的索引。

采用：

```text
构建新索引
    ↓
临时文件
    ↓
校验成功
    ↓
原子替换
    ↓
更新 index_version
```

同时：

- Redis/进程锁
- 旧索引继续提供读取
- 保存 Chunk ↔ FAISS ID 映射
- 新索引失败保留旧索引
- 启动时检查数据库与索引版本

---

# 9. PostgreSQL + Redis

## PostgreSQL

负责：

```text
用户
会话
消息
文档元数据
任务
工具调用
问答日志
长期记忆
反馈
评测结果
```

推荐：

```text
SQLAlchemy 2.x
Alembic
Pydantic Settings
```

## Redis

负责：

```text
缓存
任务状态
分布式锁
短期状态
限流
```

## VectorStore 抽象

```text
VectorStoreAdapter
├── FaissVectorStore
└── PgVectorStore（P1）
```

---

# 10. 评测体系——必须落地

这是项目从“能跑”变成“可证明效果”的关键。

## 10.1 数据集

至少 100 条：

```text
事实型
概念解释
概念对比
跨 Chunk
跨文档
英文术语
模糊问题
无答案
对抗性问题
拒答问题
工具调用
多轮上下文
```

每条：

```json
{
  "question": "...",
  "expected_answer": "...",
  "expected_document_ids": [],
  "expected_chunk_ids": [],
  "answerable": true,
  "question_type": "fact",
  "difficulty": "medium"
}
```

## 10.2 RAG 指标

```text
Recall@K
Precision@K
MRR
Hit Rate
Context Relevance
Faithfulness
Answer Relevance
Citation Accuracy
Refusal Precision
Refusal Recall
平均延迟
P95 延迟
Token 消耗
单次成本
```

## 10.3 Agent 指标

```text
任务完成率
工具选择准确率
工具调用成功率
平均工具调用次数
AgentLoop 平均步数
超步数比例
失败恢复成功率
任务计划有效率
记忆检索准确率
跨会话任务恢复成功率
```

## 10.4 失败案例闭环

后台记录：

```text
未召回
错误召回
错误工具选择
模型幻觉
引用错误
错误拒答
未触发拒答
超时
索引未就绪
AgentLoop 超限
```

根据失败案例调：

```text
Chunk
Overlap
Top-K
检索阈值
Reranker
Prompt
Agent 最大步数
上下文长度
Tool Description
```

---

# 11. 性能与稳定性

P0 必须实现：

- Embedding Batch
- Query/Embedding Cache
- Content Hash 去重
- LLM Timeout
- 有限重试
- 指数退避
- LLM 限流
- 并发控制
- Streaming
- Tool Timeout
- Agent 最大步数
- Trace ID
- 结构化日志
- 数据库事务
- 索引版本检查
- 前端取消生成
- API 幂等

P1：

- 熔断/降级
- DeepSeek → Qwen 故障切换
- OpenTelemetry

错误码：

```text
AGENT_MAX_STEPS_EXCEEDED
TOOL_CALL_FAILED
TOOL_TIMEOUT
LLM_TIMEOUT
LLM_RATE_LIMITED
MEMORY_RETRIEVAL_FAILED
CITATION_VALIDATION_FAILED
INDEX_REBUILD_IN_PROGRESS
INDEX_VERSION_MISMATCH
TASK_NOT_FOUND
TASK_RECOVERY_FAILED
```

---

# 12. 前端最终页面

## 12.1 智能问答

必须展示：

- 流式答案
- Sources
- Agent 执行步骤
- Tool Call
- 检索耗时
- 模型耗时
- 总耗时
- 置信度
- 拒答原因
- 点赞/点踩
- 停止生成

## 12.2 文档管理

展示：

- 处理进度
- Chunk 数
- 索引版本
- Embedding 模型
- 失败原因
- 重试
- 删除确认
- 索引重建状态

## 12.3 Agent 调试

管理员可查看：

```text
LangGraph 节点轨迹
AgentState
Tool 参数/结果
Query Rewrite
Retrieval Grader
Citation Verifier
Token
耗时
```

## 12.4 评测页面

支持：

```text
上传评测集
离线评测
Prompt 对比
Top-K 对比
Chunk 策略对比
失败案例
导出报告
```

## 12.5 记忆管理

支持：

```text
会话摘要
长期记忆
用户偏好
删除记忆
清空会话
跨会话记忆开关
```

---

# 13. 后端目录

```text
backend/
├── api/
├── schemas/
├── services/
├── repositories/
├── models/
├── agents/
├── tools/
├── memory/
├── tasks/
├── middleware/
├── observability/
└── core/

rag/
├── parsers/
├── chunkers/
├── embeddings/
├── retrievers/
├── rerankers/
├── vector_stores/
├── prompts/
├── evaluators/
└── citation/

mcp_server/
├── server.py
├── tools/
└── resources/

frontend/
└── src/
    ├── api/
    ├── components/
    ├── pages/
    ├── types/
    ├── stores/
    └── hooks/
```

---

# 14. Docker Compose

最终服务：

```text
frontend
backend
worker
postgres
redis
nginx
mcp-server
```

可选：

```text
prometheus
grafana
```

必须具备：

- Health Check
- Volume
- 数据库迁移
- 模型目录挂载
- 环境变量
- 非 root
- API Key 不入库
- `.env` 不提交
- 模型不入 Git
- 资源限制
- 容器异常自动恢复

---

# 15. Git 与工程交付

必须形成真实协作记录：

```text
feature branch
      ↓
Pull Request
      ↓
Code Review
      ↓
CI
      ↓
Merge
```

要求：

- 每个模块独立提交
- Issue 管理任务
- PR 记录测试结果
- 至少一次 Code Review
- API 契约版本记录
- CI 自动测试
- Ruff/Black
- ESLint/TypeScript
- 禁止提交模型、索引、数据库、上传文件和密钥

最终材料：

```text
系统架构图
Agent 工作流图
RAG 流程图
记忆架构图
Function Calling 时序图
MCP 架构图
数据库 ER 图
Docker 部署图
评测结果
失败案例
API 文档
测试报告
演示视频/截图
```

---

# 16. 五人分工

| 成员 | 核心负责 |
|---|---|
| A | FastAPI、PostgreSQL、Redis、Docker、Nginx、CI |
| B | 文档解析、Chunk、Hash、异步任务、任务恢复 |
| C | Embedding、FAISS、BM25、Reranker、RAG 评测 |
| D | LangGraph、AgentState、Tools、Memory、MCP |
| E | React/TS、问答页、Agent 轨迹、文档/评测/记忆页面 |

**要求：每个人至少参与一次跨模块 Code Review。**

---

# 17. 实施优先级

## P0：第一阶段必须完成

```text
[ ] LangGraph Agent
[ ] AgentState
[ ] Function Calling
[ ] Retrieval Grader
[ ] Query Rewrite
[ ] Citation Verifier
[ ] 短期会话状态
[ ] PostgreSQL
[ ] Redis + Worker
[ ] 文档处理进度
[ ] 100+ 评测集
[ ] RAG 核心指标
[ ] 失败案例
[ ] React TypeScript
[ ] Docker Compose
[ ] pytest
[ ] Git PR / Review
```

## P1：第二阶段强烈建议

```text
[ ] MCP Server
[ ] 长期记忆
[ ] 会话摘要
[ ] FAISS + BM25
[ ] Reranker
[ ] Streaming
[ ] Agent 调试轨迹
[ ] 索引原子替换
[ ] 索引版本
[ ] DeepSeek/Qwen 故障切换
[ ] Trace
[ ] CI
```

## P2：有时间再做

```text
[ ] pgvector Adapter
[ ] 浏览器工具
[ ] 个性化学习计划
[ ] 跨文档复杂任务
[ ] Prompt/模型/检索 A/B Test
[ ] Prometheus + Grafana
[ ] 人工确认节点
[ ] 多 Agent
```

---

# 18. 建议的实际开发顺序

不要按照“技术名词”开发，而要按照系统闭环开发。

### Sprint 1：后端基础 + 数据库

```text
FastAPI
→ PostgreSQL
→ SQLAlchemy
→ Alembic
→ Repository
→ 统一异常/响应
→ 用户/会话/文档表
```

**验收：**

```text
API 可访问
数据库迁移正常
CRUD 测试通过
```

### Sprint 2：RAG 工程化

```text
现有 FAISS
→ Chunk 元数据
→ BM25
→ 混合检索
→ Reranker
→ Citation
```

**验收：**

```text
100 条基础问题
Recall@K / MRR 可计算
引用可定位原文
```

### Sprint 3：LangGraph Agent

```text
AgentState
→ IntentRouter
→ Planner
→ ToolSelector
→ Retriever
→ RetrievalGrader
→ QueryRewriter
→ Answer
→ CitationVerifier
→ Fallback
```

**验收：**

```text
简单问题：1 次检索完成
复杂问题：能够规划
低质量召回：能够重试
无答案：能够拒答
```

### Sprint 4：Function Calling + Memory

```text
Tool Registry
→ Tool Schema
→ Tool Timeout
→ Tool Log
→ Short-term Memory
→ Session Summary
→ Long-term Memory
```

**验收：**

```text
Agent 可以自主选择工具
跨轮问题能够利用上下文
跨会话可以读取相关记忆
```

### Sprint 5：异步任务 + 索引一致性

```text
Redis
→ Worker
→ Task State
→ Retry
→ Recovery
→ Atomic Index Swap
```

**验收：**

```text
上传不阻塞
可以看到处理进度
任务失败可重试
服务重启后任务状态可恢复
索引重建失败不破坏旧索引
```

### Sprint 6：MCP

```text
MCP Server
→ Tools
→ Resources
→ 复用 Backend Service
```

**验收：**

```text
外部 MCP Client 可以发现并调用 EduRAG 能力
```

### Sprint 7：评测 + 性能

```text
100+ 数据集
→ RAG Evaluation
→ Agent Evaluation
→ Failure Analysis
→ 参数调优
→ P95
→ Token
→ 并发
```

**验收：**

必须能够回答：

```text
为什么这个版本比上一个版本好？
哪个参数产生了提升？
失败主要发生在哪里？
Agent 平均调用几次工具？
P95 延迟是多少？
拒答是否准确？
引用是否可靠？
```

### Sprint 8：前端 + 部署 + 交付

```text
React/TS
→ Agent Trace
→ Source
→ Memory
→ Evaluation
→ Docker Compose
→ Nginx
→ CI
```

---

# 19. 最终验收标准

项目完成后，必须现场演示至少以下 8 个场景：

### 场景 1：普通知识问答

```text
用户提问
→ Agent 判断意图
→ 调用检索工具
→ 返回答案 + 引用
```

### 场景 2：复杂问题

```text
问题
→ Planner
→ 多步执行
→ 汇总答案
```

### 场景 3：错误召回

```text
第一次检索
→ RetrievalGrader 判定低相关
→ Query Rewrite
→ 第二次检索
→ 正常回答
```

### 场景 4：知识库没有答案

```text
检索失败
→ Citation 无法支持
→ Fallback
→ 明确拒答
```

### 场景 5：工具调用

```text
用户要求查询文档
→ Function Calling
→ get_document_detail
→ 返回结果
```

### 场景 6：长期记忆

```text
第一次会话记录学习偏好
→ 新会话
→ 检索相关记忆
→ 个性化回答
```

### 场景 7：异步任务

```text
上传 PDF
→ task_id
→ Worker
→ 解析
→ Embedding
→ Index
→ 前端显示进度
```

### 场景 8：失败恢复

```text
Worker/LLM/Tool 异常
→ Retry
→ 失败记录
→ Fallback
→ 不影响旧索引
```

---

# 20. 简历最终表述

> **EduRAG Agent——基于 LangGraph、MCP 与混合检索的课程知识智能体平台**  
> 面向课程资料设计并实现可追溯 RAG Agent 平台，采用 FastAPI、LangGraph、PostgreSQL、Redis、FAISS、React/TypeScript 与 Docker Compose，支持 PDF/DOCX/TXT 异步解析、结构化切片、混合检索、Function Calling、短期/跨会话记忆、检索校验、问题改写、引用验证及无可靠来源拒答；通过 AgentState 管理任务计划、工具结果、失败重试和执行状态，将知识检索、文档查询、学习记录等能力封装为结构化工具及 MCP 服务；构建覆盖事实型、跨文档、无答案、多轮问题的评测数据集，从 Recall@K、MRR、Faithfulness、Citation Accuracy、任务完成率和 P95 延迟等维度进行调优，并通过 Docker Compose + Nginx 完成完整部署。

**简历数据只能填写真实测量结果，不得编造百分比、并发量、延迟和提升幅度。**

---

# 21. 这次改造真正要证明的能力

最终不要把项目包装成“技术栈很多”，而要让面试官能够看到完整的工程闭环：

```text
Agent 为什么选择这个工具？
        ↓
上下文为什么这样组织？
        ↓
检索为什么可信？
        ↓
低质量结果如何重试？
        ↓
引用如何验证？
        ↓
记忆如何存取？
        ↓
任务失败如何恢复？
        ↓
并发和索引一致性如何保证？
        ↓
效果如何通过评测证明？
        ↓
如何通过日志定位问题？
        ↓
如何通过测试、CI、Docker 完成交付？
```

**最终目标：让 EduRAG 从“RAG Demo”变成一个真正能够被运行、测试、评估、调试、恢复和解释的 Agent 工程项目。**
