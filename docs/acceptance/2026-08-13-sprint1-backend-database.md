# Sprint 1 验收记录：后端基础 + 数据库

Date: 2026-08-13

## 范围

按 `EduRAG_Agent_落地实施方案.md` 第 18 节的第一个 Sprint 执行：

- FastAPI + PostgreSQL 支持（SQLAlchemy，SQLite 仍为本地开发默认）
- Alembic 迁移体系（`alembic.ini` + `migrations/`，首个迁移 `0001_initial_tables`）
- Repository 层（BaseRepository 泛型 CRUD + User/Session/Document/Profile/Memory 仓库）
- 统一异常与响应（`AppError` 体系 + 全局异常处理器，保持 `{success,data,message,error_code}` 信封契约）
- 用户/会话/文档表：`users` / `sessions` / `session_summaries` / `user_profiles` / `memory_items`
- 用户与会话 CRUD API；`X-Trace-ID` 请求追踪头
- Settings 升级为 Pydantic Settings（兼容原全部环境变量名）

## 交付内容

| 模块 | 说明 |
|---|---|
| `backend/app/core/settings.py` | Pydantic Settings；新增 PostgreSQL/Redis/trace/Agent 循环参数 |
| `backend/app/database/session.py` | 跨方言连接参数（SQLite check_same_thread / PG pool_pre_ping） |
| `backend/app/database/init_db.py` | 同时建旧 Base 与新 BaseModel 两套 metadata 的表 |
| `backend/app/models/{base,user,session,profile}.py` | 命名约定、时间戳 Mixin、跨方言 JSONB/JSON 类型、5 张新表 |
| `backend/app/repositories/` | 泛型 CRUD 仓库 + 具体仓库 |
| `backend/app/core/{exceptions,error_handlers}.py` | AppError 体系 + 全局异常处理 |
| `backend/app/middleware/trace_id.py` | X-Trace-ID 中间件 |
| `backend/app/api/routes/{users,sessions}.py` | 用户/会话 CRUD（信封内嵌 data） |
| `backend/app/services/user_service.py` | UserService / SessionService |
| `alembic.ini` + `migrations/` | 迁移配置、env、初始迁移 |
| `backend/requirements.txt` | 新增 `pydantic-settings`、`psycopg2-binary`、`redis` |

## 测试结果

```text
python -m unittest discover -s backend\tests -p "test_*.py"
Ran 31 tests in 16.596s
OK
```

覆盖：

- 原有 16 个 RAG 冒烟用例全部通过（未破坏旧链路）
- Repository CRUD（用户/会话/摘要/偏好/记忆/文档）
- 用户与会话 API CRUD、统一错误信封、trace 头
- Alembic 迁移 upgrade head / downgrade base、迁移列与 ORM 元数据一致

## 运行时冒烟

本机 `uvicorn app.main:app` 启动正常：

```text
GET  /health            -> {"success":true,"data":{"status":"ok"}}
POST /users             -> 创建用户成功（usr_ 前缀 id）
GET  /sessions          -> 空列表信封
DELETE /users/{id}      -> 删除成功信封
```

## PostgreSQL 说明

- 代码按 `postgresql+psycopg2://` URL 开箱支持；迁移脚本对 SQLite/PostgreSQL 双方言编写。
- 本机未安装 PostgreSQL，真实 PG 迁移与 Docker Compose 联调留待后续 Sprint（部署阶段）执行。
- 迁移测试通过独立 `sqlite:///` 临时库 + `EDURAG_MIGRATION_DATABASE_URL` 覆盖完成，不污染测试库。

## 已知限制 / 后续

- 本机系统 `python.exe`（Anaconda shim）损坏，测试使用项目 `.venv`（基于 D:\py3.10.11）。
- 用户与会话暂为最小 CRUD，认证/鉴权是后续 Sprint。
- `init_db()` 的 `create_all` 仅作为本地开发兜底；PostgreSQL 环境以 `alembic upgrade head` 为唯一迁移路径。

## Blocker

无。
