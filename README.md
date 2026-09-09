# Cloud BigData RAG Assistant / EduRAG

EduRAG 是一个面向“云计算与大数据”课程资料的 **RAG Agent 问答系统**。系统支持上传课程资料，完成文档解析、文本切片、向量化检索与混合检索，并通过 **LangGraph Agent** 编排（意图路由 → 规划 → 工具选择 → 检索 → 校验 → 溯源）生成可追溯来源的答案。

项目已经从早期的“固定 RAG 流水线”演进为“有状态、可调用工具、可校验、可恢复、可评测”的 Agent 工程：

```text
React 前端 → Nginx → FastAPI → LangGraph Agent（路由 → 规划 → 工具选择 → 检索 → 校验）
  → FAISS(向量) + BM25(关键词) 混合检索 + RRF 融合
  → Function Calling（LLM 自主选择工具）
  → 短期 / 长期记忆 + 异步文档处理
  → DeepSeek / Qwen → 答案 + 引用溯源（sources）
```

## 1. 小组成员分工

下图展示项目成员和模块之间的交接关系。

![成员分工与模块协作图](<photo/图 4：成员分工与模块协作图.png>)

| 成员 | 角色 | 主要工作 |
|---|---|---|
| A：邓博文 | 项目统筹、后端 API、PostgreSQL/Redis、部署、GitHub 协作 | 项目整体规划；GitHub Issue / Project 管理；FastAPI 后端骨架与分层架构；统一异常与响应、trace_id 中间件；Alembic 迁移体系；PostgreSQL / Redis 接入；Docker Compose + Nginx 部署验收。 |
| B：李嘉杰 | 文档处理、异步文档处理 | PDF / DOCX / TXT 文档解析；文本清洗与切片；`Chunk[]` 入库；异步文档处理与任务状态机（PENDING → … → COMPLETED）；部分 Markdown 文档整理与说明。 |
| C：张乔文 | Embedding、混合检索、RAG 评测 | 接入 `bge-small-zh-v1.5`；向量生成；FAISS 索引构建；手写 Okapi BM25 + RRF 混合检索；Top-K 检索；`RetrievedChunk[]` 契约；检索评测（Recall@K / MRR / Citation）。 |
| D：张周伟 | LangGraph Agent、Function Calling、工具 / 记忆系统、LLM 适配 | DeepSeek / Qwen / Mock 三态 LLM 调用；LangGraph 状态机与节点；Tool Registry + 真 Function Calling；短期 / 长期记忆与会话摘要；`ChatAnswer` 输出；无可靠来源时拒答；问答日志写入。 |
| E：柴成员 | 前端页面与接口联调 | React + Vite + Ant Design 前端；上传页面；知识库页面；智能问答页面；日志与统计页面；前后端接口联调；页面展示优化。 |

## 2. Docker Compose 本机部署

下图展示本机 Docker Compose 部署结构。浏览器统一访问 Nginx，前端静态文件由 Nginx 托管，`/api` 请求转发到 FastAPI 后端；后端连接 PostgreSQL 与 Redis。

![Docker Compose 部署架构图](<photo/图 3：Docker Compose 部署架构图.png>)

Docker Compose 编排的服务：

| 服务 | 说明 |
|---|---|
| `backend` | FastAPI 后端；启动时先执行 `alembic upgrade head` 再起 uvicorn |
| `postgres` | PostgreSQL 16（canonical 数据库，healthcheck 等待就绪） |
| `redis` | Redis 7（缓存 / 异步任务 / 短期状态） |
| `frontend-build` | Vite 构建前端静态文件到共享卷 `frontend_dist` |
| `nginx` | 托管前端静态文件，`/api` 反代到 backend |

### 2.1 前置条件

需要准备：

- Docker Desktop
- Docker Compose
- DeepSeek 或 Qwen API Key
- 本地 Embedding 模型目录：`models/bge-small-zh-v1.5`

### 2.2 配置 `.env`

复制环境变量示例：

```powershell
copy .env.example .env
```

在 `.env` 中填写（Docker Compose 会自动覆盖数据库 / Redis 指向容器内服务）：

```text
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=你的 API Key
QWEN_API_KEY=
RAG_EMBEDDING_MODEL_PATH=/app/models/bge-small-zh-v1.5
```

注意：

- 不要提交 `.env`。
- 不要把 API Key 写进 Github、Issue、PR、README 或其他文档。

### 2.3 模型目录

宿主机需要存在：

```text
models/bge-small-zh-v1.5
```

Docker Compose 会挂载：

```text
./models -> /app/models
```

模型文件不复制进镜像，也不提交到 GitHub。

### 2.4 启动和访问

前台启动：

```powershell
docker compose up --build
```

后台启动：

```powershell
docker compose up -d --build
```

停止：

```powershell
docker compose down
```

访问地址：

```text
前端：http://127.0.0.1
后端 health：http://127.0.0.1/api/health
Swagger：http://127.0.0.1/api/docs
```

部署已验证：前端页面可打开、后端 health 正常、Swagger 正常、上传文件正常、异步处理 / 任务查询正常、重建索引正常、智能问答（`/chat/query` 与 `/chat/agent-query`）正常、sources 溯源正常、删除文档正常、Nginx `/api` 代理正常、PostgreSQL 迁移与 Redis 连接正常。

详细记录见：`docs/acceptance/2026-09-05-p1-postgres-redis.md`、`docs/acceptance/2026-09-06-sprint5-async-document-processing.md`、`docs/acceptance/2026-06-20-docker-compose-local.md`。

## 3. 系统总体架构

下图展示系统的主要组成：前端、后端、LangGraph Agent、文档处理、混合检索、工具 / 记忆系统、大模型接口、数据库、缓存和本地文件存储。

![系统总体架构图](<photo/图 1：系统总体架构图.png>)

技术栈：

| 层级 | 技术 |
|---|---|
| 前端 | React + Vite + Ant Design（+ ECharts） |
| 后端 | FastAPI + SQLAlchemy + Pydantic Settings |
| 数据库迁移 | Alembic |
| Agent 编排 | LangGraph（StateGraph + 条件路由） |
| 工具调用 | Tool Registry + Function Calling（LLM 自主选工具） |
| 记忆系统 | 短期消息滑窗 + 会话摘要 + 长期记忆 / 用户画像 |
| 异步任务 | 线程池 worker（`backend/app/tasks/`），任务状态机 |
| 向量数据库 | FAISS |
| 关键词检索 | 自实现 Okapi BM25 + RRF 融合 |
| Embedding | bge-small-zh-v1.5（sentence-transformers，mock/real 双模式） |
| 大模型接口 | DeepSeek API / Qwen API / Mock 三态 |
| 数据库 | PostgreSQL（Docker / 生产）；本地开发默认 SQLite |
| 缓存 / 异步 | Redis（不可用时优雅降级） |
| 部署 | Docker Compose + Nginx |

核心链路：

```text
React 前端
  -> Nginx /api
  -> FastAPI
  -> LangGraph Agent（router → planner → tool_selector → retriever → grader → answer）
  -> FAISS + BM25 混合检索（RRF 融合）
  -> RetrievedChunk[]
  -> Function Calling / Tool Registry
  -> DeepSeek / Qwen
  -> ChatAnswer + sources
  -> 前端展示 answer + sources + intent + confidence
```

## 4. Agent 问答流程

下图展示 RAG 的两条链路：资料入库链路和用户问答链路。问答链路已升级为由 LangGraph 编排的 Agent 工作流。

![RAG 检索问答流程图](<photo/图 2：RAG 检索问答流程图.png>)

资料入库链路：

```text
上传课程资料 PDF / DOCX / TXT
  -> 异步任务（PENDING → PARSING → CHUNKING → EMBEDDING → INDEXING → COMPLETED）
  -> 文档解析与文本清洗
  -> 切片 Chunk[]
  -> bge-small-zh-v1.5 Embedding
  -> FAISS 向量索引 + BM25 关键词索引
```

用户问答链路（Agent）：

```text
用户问题
  -> IntentRouter（意图识别：知识问答 / 总结 / 对比 / 学习计划 / off-topic）
  -> Planner（复杂任务拆步）
  -> ToolSelector（按意图与可用工具选择）
  -> Retriever（FAISS dense + BM25 lexical + RRF 混合检索）
  -> RetrievalGrader（相关性判定）
       ├─ 不达标 -> QueryRewriter 改写 -> 重新检索（最多 2 次）
  -> AnswerGenerator（基于可靠上下文生成答案）
  -> CitationVerifier（引用 / 来源校验）
  -> AnswerGrader（完整性 / 忠实度）
  -> Memory 更新（短期消息 + 会话摘要 + 长期记忆）
  -> 返回 answer + sources + intent + confidence
```

当配置真实 API Key 时，`/chat/agent-query` 会走**真 Function Calling**：把 Tool Registry 的 schema 交给 LLM，由 LLM 自主决策调用 `search_course_knowledge` 等工具并回填结果，受 `agent_max_tool_calls` 限制。

`sources` 用于说明答案来源，核心字段包括：

```text
filename
page
chunk_index
score
preview
```

当没有可靠来源、问题 off-topic 或重试预算耗尽时，系统会拒答，避免生成没有依据的答案。

## 5. 核心功能

| 功能 | 说明 |
|---|---|
| 文档上传 | 上传 PDF / DOCX / TXT 课程资料，返回 `document_id`。 |
| 异步文档处理 | 解析 → 切片 → Embedding → 索引 后台执行，返回 `task_id`，前端轮询进度（`GET /tasks/{task_id}`）。 |
| 文档解析 | 后端解析文档文本，生成可切分内容。 |
| 文本切片 | 将文档切分为符合契约的 `Chunk[]`，含中文分词 token 与元数据。 |
| 向量化 | 使用 `bge-small-zh-v1.5` 生成 embedding（mock/real 双模式）。 |
| 混合检索 | FAISS（向量）+ BM25（关键词）+ RRF 融合，Top-K 检索。 |
| LangGraph Agent | 路由 → 规划 → 工具选择 → 检索 → 校验 → 溯源的多节点状态机。 |
| Function Calling | Tool Registry 注册 11+ 工具，LLM 自主选择并调用。 |
| 记忆系统 | 短期消息滑窗 + token budget；长期记忆 / 用户画像 / 会话摘要。 |
| RAG 问答 | 将 `RetrievedChunk[]` 作为上下文，调用 DeepSeek/Qwen 生成答案。 |
| sources 溯源 | 前端展示 filename、page、chunk_index、score、preview。 |
| 问答日志 | 保存问题、答案、来源数量、模型和时间。 |
| 数据统计 | 展示文档数、chunk 数、问题数和最新提问时间。 |
| 文档删除 | 删除文档后同步清理 chunks、上传文件、processed JSON，并重建索引。 |
| 用户 / 会话 | 用户与会话 CRUD，`X-Trace-ID` 请求追踪。 |
| Docker 部署 | Docker Compose + Nginx + PostgreSQL + Redis 在本机启动。 |

主要接口：

| 接口 | 说明 |
|---|---|
| `POST /upload` | 上传文档 |
| `GET /documents` / `DELETE /documents/{id}` | 文档列表 / 删除 |
| `POST /documents/{id}/rebuild` | 同步重建索引（兼容旧接口） |
| `POST /documents/{id}/process` | 异步处理文档（返回 task_id） |
| `GET /tasks/{task_id}` | 查询任务状态 |
| `POST /chat/query` | 基础 RAG 问答 |
| `POST /chat/agent-query` | Agent 问答（返回 intent / confidence / tool_calls 追踪） |
| `GET /logs` / `GET /stats` | 日志 / 统计 |
| `POST /users` / `POST /sessions` | 用户 / 会话管理 |
| `GET /memory/*` | 记忆 / 画像 / 会话摘要查询 |

## 6. 本地开发启动

本地开发默认使用 **SQLite**（零依赖）与真实 Embedding 模型；Redis / PostgreSQL 可选（Redis 不可用时缓存自动降级为 no-op）。

后端：

```powershell
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

前端：

```powershell
cd frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

访问地址：

```text
前端：http://127.0.0.1:5173
后端：http://127.0.0.1:8000/health
Swagger：http://127.0.0.1:8000/docs
```

本地开发前端 `.env` 示例：

```text
VITE_USE_MOCK=false
VITE_API_BASE_URL=http://127.0.0.1:8000
```

如需切换到 PostgreSQL / Redis，在 `.env` 中设置 `DATABASE_URL`（`postgresql+psycopg2://`）与 `REDIS_URL`，并执行 `alembic upgrade head`。

## 7. 开发阶段与验收

项目按 `EduRAG_Agent_落地实施方案.md` 分期交付，各阶段验收记录如下：

| 阶段 | 内容 | 验收记录 |
|---|---|---|
| Sprint 1 | 后端分层 + PostgreSQL/SQLite + Alembic + Repository + 统一异常/响应 | `docs/acceptance/2026-08-13-sprint1-backend-database.md` |
| Sprint 2 | RAG 工程化：BM25 + FAISS 混合检索 + RRF + citation | `docs/acceptance/2026-08-13-sprint2-rag-engineering.md` |
| Sprint 3 | LangGraph Agent：路由 / 规划 / 检索 / 改写 / 校验 / 拒答 | `docs/acceptance/2026-08-13-sprint3-langgraph-agent.md` |
| Sprint 4 | Function Calling + Memory：Tool Registry + 真函数调用 + 短期/长期记忆 | `docs/acceptance/2026-08-13-sprint4-function-calling-memory.md` |
| P1 | PostgreSQL + Redis 真接入（Docker Compose） | `docs/acceptance/2026-09-05-p1-postgres-redis.md` |
| Sprint 5 | 异步文档处理（任务状态机 + 进度查询） | `docs/acceptance/2026-09-06-sprint5-async-document-processing.md` |

后续规划（见 `docs/internship-gap-analysis.md` 与方案 §17/§18）：Sprint 6（MCP Server）、Sprint 7（完整评测体系）、Sprint 8（前端 TS + 部署交付），以及真实 Reranker、流式输出（SSE）、CI、前端转 TypeScript 等。

## 8. 检索 / Agent 评估与证据

### 8.1 检索评估（混合检索，mock embedding 离线自检）

```json
{
  "engine": "hybrid_bm25+faiss+rrf",
  "embedding_mode": "mock",
  "base_questions": 100,
  "metrics": { "count": 100, "k": 5, "recall_at_k": 0.98, "mrr": 0.6645 },
  "citation_rate": 1.0
}
```

- **Recall@5 = 0.98**、**MRR = 0.6645**、**Citation = 1.0**。
- 真实 `bge-small-zh-v1.5` 指标需本地就绪模型后复现（`--mode real`）。

复现命令：

```powershell
python scripts/generate_base_questions.py
python scripts/run_sprint2_eval.py --k 5 --mode mock
# --mode real 需先就绪 models/bge-small-zh-v1.5
```

### 8.2 Agent 评估

Agent 层指标（Faithfulness / Answer Relevance / 拒答 Precision·Recall / 工具选择准确率）使用确定性基线离线复现：

- 用例：`docs/evaluation/agent_eval_cases.json`
- 结果：`docs/evaluation/agent_eval_results.json`
- 脚本：`scripts/agent_eval.py`

相关文档：

- `docs/report/rag_evaluation_report.md`
- `docs/evaluation/rag_eval_results.md`
- `docs/evaluation/sprint2_hybrid_metrics.json`
- `docs/report/demo_screenshot_checklist.md`
- `docs/acceptance/2026-06-20-final-dev-smoke.md`

评估说明：

- sources 可以追溯到上传资料。
- 已记录成功案例和失败 / 限制案例。
- 失败案例用于说明当前检索和解析能力边界。

## 9. 已知限制

- 本地开发默认 SQLite；生产 / Docker 使用 PostgreSQL。
- 混合检索的重排目前是「词法重合度启发式」，尚未接入真实 cross-encoder Reranker。
- LLM 流式输出（SSE）尚未接入，`stream_chat` 为占位。
- 前端仍为 JSX，TypeScript 迁移为后续阶段。
- MCP Server 为后续 Sprint 6 规划，`mcp_server/` 尚未实现。
- 当前无 CI（GitHub Actions）、无覆盖率测试，测试使用 unittest。
- 当前 PDF 解析不包含 OCR；扫描版 / 图片版 / 无文本层 PDF 可能返回 `DOCUMENT_PROCESSING_FAILED`。
- `models/` 不提交，需要本地准备；API Key 不提交，需要本地配置。
- 真实 embedding / LLM 效果指标需本地模型与 API Key 就绪后测得，现有离线指标为 mock / 确定性基线。

## 10. 目录说明

```text
backend/            FastAPI 后端（api / services / repositories / models / tools / memory / tasks / middleware / core）
rag/                RAG 与 Agent（解析 / 切片 / Embedding / 混合检索 / LLM 调用）
rag/agent/          LangGraph 状态机（graph / nodes / router / grader / state / function_calling）
migrations/         Alembic 数据库迁移
frontend/           React + Vite + Ant Design 前端
docs/               文档、验收、报告、评测
scripts/            评测与数据处理脚本
photo/              架构说明图片
nginx/              Nginx 反向代理配置
data/               SQLite 数据目录（开发）
uploads/            上传文件与 processed 目录
vector_store/       FAISS 索引目录
models/             本地 embedding 模型目录，不提交
```

## 11. 不要提交的运行产物

```text
.env
frontend/.env
data/*.db
uploads/
vector_store/faiss_index/
models/
frontend/node_modules/
frontend/dist/
data/raw/cloud_course_test_files/test_course.*
```

> 特别提醒：`.env.example` 只放占位符（如 `DEEPSEEK_API_KEY=`），**不要**把真实 API Key 写入并提交到 GitHub。

## 12. 关键文档索引

- 实施规划：`EduRAG_Agent_落地实施方案.md`
- 岗位差距分析：`docs/internship-gap-analysis.md`
- API 契约：`docs/module_contracts.md`
- API 设计：`docs/api_design.md`
- 本地启动：`docs/local_startup.md`
- Docker 部署：`docs/deployment_guide.md`
- 前端约束：`docs/frontend_guidelines.md`
- RAG 设计：`docs/rag_design.md`
- 向量库测试：`docs/vector_db_test.md`
- 数据处理说明：`docs/data_processing.md`
- 验收记录：`docs/acceptance/`（含 2026-08-13 Sprint 1–4、2026-09-05 P1、2026-09-06 Sprint 5）
- 评测与报告：`docs/evaluation/`、`docs/report/`