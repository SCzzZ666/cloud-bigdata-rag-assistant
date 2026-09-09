# P1 验收记录：PostgreSQL + Redis 真接入

Date: 2026-09-05

## 范围

按 `docs/internship-gap-analysis.md` 的 P1 第 1 项执行：把 PostgreSQL / Redis 从「依赖里躺着」变成「Docker 环境真接入」，同时保持本地 SQLite 零依赖开发不受影响。

## 交付内容

| 模块 | 说明 |
|---|---|
| `backend/app/core/redis_client.py` | `get_redis()` 惰性连接 Redis，失败降级返回 None；`reset_redis()` 供测试 |
| `backend/app/core/cache.py` | `cache_get_json` / `cache_set_json`，Redis 不可用时 no-op |
| `backend/app/services/agent_service.py` | 检索路径接入 Redis 缓存（`rag:retrieve:{sha256}:{top_k}`，TTL 300s） |
| `docker-compose.yml` | 新增 `postgres`（16-alpine，healthcheck）与 `redis`（7-alpine）服务；backend `DATABASE_URL` 切 PG、`REDIS_URL` 切 Redis、`depends_on` 健康等待 |
| `backend/Dockerfile` + `backend/entrypoint.sh` | 镜像 COPY alembic.ini + migrations；启动前 `alembic upgrade head` 再起 uvicorn |
| `backend/tests/test_redis_cache.py` | 缓存降级 / 往返 / 坏 JSON 三个用例 |

## 关键决策

- **本地开发保持 SQLite**：`settings.database_url` 默认不变，`python -m uvicorn` 零依赖可跑；Docker 用 PostgreSQL（canonical）。
- **Redis 优雅降级**：`get_redis()` 返回 None 时所有缓存 no-op，无 Redis 环境（本地 / 测试）不受影响。
- **代码层 PG 已就绪**：`app/database/session.py` 的 `_build_pool_args` 对 PG 返回 `pool_pre_ping=True`；`migrations/env.py` 支持 `DATABASE_URL` 覆盖。

## 测试

```text
test_redis_cache.py  3 tests OK
（P0+P1 新增用例合计 17 个全绿）
```

## 待办（Sprint 5 后续）

- 异步文档处理（Celery/RQ + `get_task_status` 真实现）。
- 索引重建分布式锁（复用 `get_redis()`）。
- 限流中间件。
