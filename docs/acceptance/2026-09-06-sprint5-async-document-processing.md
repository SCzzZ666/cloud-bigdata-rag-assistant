# Sprint 5 验收记录：异步文档处理

Date: 2026-09-06

## 范围

按方案 §7 执行：把文档「解析 → 切片 → Embedding → 索引」从同步阻塞改成后台任务，上传/重建接口立即返回 `task_id`，前端可轮询进度。

## 状态机

```text
PENDING → PARSING → CHUNKING → EMBEDDING → INDEXING → COMPLETED
                                              ↘ FAILED
```

## 交付内容

| 模块 | 说明 |
|---|---|
| `backend/app/models/task.py` | `TaskModel`（`tasks` 表：task_id / document_id / status / current_step / progress / retry_count / result / error / 时间戳） |
| `migrations/versions/0003_tasks.py` | 第 3 次迁移，建 `tasks` 表（cross-dialect） |
| `backend/app/repositories/task_repository.py` | `TaskRepository` + `task_to_dict` 序列化 |
| `backend/app/tasks/runner.py` | 线程池执行器：`create_task` / `enqueue_document_processing` / `process_document_task`（逐步更新状态，失败标记 document failed） |
| `backend/app/services/document_service.py` | 抽出 `process_document(document_id, on_progress)`；保留同步 `rebuild_document` 兼容；新增 `enqueue_document_processing` |
| `backend/app/api/routes/documents.py` | 新增 `POST /documents/{id}/process`（异步）与 `GET /tasks/{task_id}`（查询状态） |
| `backend/app/tools/task_tools.py` | `get_task_status` 真实现（从 `tasks` 表读取，未知任务返回 `TASK_NOT_FOUND`） |
| `backend/app/api/schemas/documents.py` | `Task` schema |

## 关键决策

- **线程池而非 Celery**：单 worker（`max_workers=1`）串行化文档处理，避免并发重建 FAISS 索引竞争；`tasks` 表契约不变，后续可无缝换 Redis/Celery Worker。
- **保留同步 `rebuild_document`**：向后兼容现有测试与调用方；异步入口是新的 `/documents/{id}/process`。
- **状态可查可恢复**：任务行持久化到 DB，服务重启后未完成任务仍可见（可据此补「重启后标记 FAILED / 重试」）。

## 测试

```text
python -m unittest discover -s backend/tests -p "test_*.py"
Ran 33 tests in 8.796s
OK
```

新增覆盖：任务状态机、enqueue 后轮询至 COMPLETED、document 状态与 chunk 落库、`get_task_status` 工具（命中 / 未命中）。

## 待办（Sprint 5 后续）

- 索引原子替换 + 版本号（方案 §8）。
- 索引重建分布式锁（复用 `get_redis()`）。
- 任务失败重试与重启恢复策略。
