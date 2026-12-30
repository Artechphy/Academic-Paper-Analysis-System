# V2.1-S2（Harness `S8` / `REQ-011@v1`）工作空间实时协作事件同步实测报告

> **已归档，不作为依据。** 属于[第 2 阶段：校园协作平台](../../README.md)。已推翻或失效：意见的自动更新已停用，版本和解析的保留。现在看[工程计划](../../../../../../PLAN.md)。

> 闭片日期：2026-12-14  
> 闭片构建：`build-e55be3669a1db0a815c414f8539e9aaa3c67cd3b1f7eb48a6bb84638da87a6b3`  
> 冻结规格：`REQ-011@v1`（`spec_rev: 3dd7050209e7f4252016be4e0ba023fddbed2a0accb94bdd1d101114aea80136`，零数据库迁移，迁移头保持 `0014_grace_and_task_audit`，零新增消息队列中间件）

---

## 1. 交付范围与架构实现

1. **零中间件事务广播代理（`MOD-SPACE@v1` / `ADR-005@v1`）**：
   - 新增 [events.py](../../../backend/app/modules/workspaces/events.py) 实现 `WorkspaceEventBroker` 与 `emit_workspace_event`：每个应用 worker 仅维护 1 条独立于 SQLAlchemy 连接池的专用 `psycopg` `LISTEN workspace_events` 连接，异常断连时指数退避自动重连并向现存订阅者下发 `resync_required(reason="listener_reconnected")`。
   - 按 `workspace_id` 维护有界内存环形缓冲（默认 128 条）与有界订阅队列（默认 64 条），支持 `Last-Event-ID` 精确增量补发、未知/过期游标下发 `resync_required(reason="cursor_expired")`，以及慢订阅队列溢出降级为 `resync_required(reason="subscriber_overflow")` 而不阻塞监听线程与其他工作空间。
   - 在全部变更写路径的数据库提交事务内调用 `pg_notify('workspace_events', payload)`：[issues/router.py](../../../backend/app/modules/issues/router.py)（`issue_created`、`issue_event`）、[workspaces/router.py](../../../backend/app/modules/workspaces/router.py)（`version_uploaded`）、[workspaces/analysis.py](../../../backend/app/modules/workspaces/analysis.py)（`analysis_completed`、`analysis_failed`、`rejudge_completed`，覆盖单篇与批量重判）。载荷严格限定为 8 项轻量元数据，不含论文正文或凭据，由 PostgreSQL 原生保证事务回滚零幽灵事件。
2. **受鉴权 SSE 实时事件流接口（`API-010@v1`）**：
   - 新增 `GET /api/v2/workspaces/{workspace_id}/events/stream`（[workspaces/router.py](../../../backend/app/modules/workspaces/router.py)），更新 MOD-SPACE.fastapi-routes.json（历史路径 `../../../harness/interface/MOD-SPACE.fastapi-routes.json`，当前树无此目标） 公共接口快照。
   - 严禁 URL 查询参数传 Token（含 `token`/`access_token`/`jwt`/`auth` 查询串直接返回 `401`）；未登录或失效令牌返回 `401`（带 `WWW-Authenticate: Bearer`），跨学生/非负责导师/教秘越权返回 `403`，不存在工作空间返回 `404`。
   - 鉴权通过后在进入 `StreamingResponse` 前即刻归还 SQLAlchemy 连接池槽位（长连接期间 `pool.checkedout() == 0`），固定返回 `Content-Type: text/event-stream; charset=utf-8`、`Cache-Control: no-cache, no-transform`、`X-Accel-Buffering: no`，首帧发送 `event: connected` 并按心跳周期发送 `: heartbeat <ISO-8601>`。
3. **前端工作空间实时同步（`saas-editorial-workspace` / `PR-UI-01@v1`）**：
   - 新增 [workspaceStream.ts](../../../frontend/src/api/workspaceStream.ts)，使用 `fetch` + `ReadableStream` + `TextDecoder({ stream: true })`（遵循 Modern Web Guidance 流式解码与中断控制实践）携带 `Authorization: Bearer` 与 `Last-Event-ID` 解析 SSE 帧，实现心跳看门狗、指数退避自动重连、`online` 快速重连以及 `401`/`403`/`404` 终态停重连。
   - 在 [App.tsx](../../../frontend/src/App.tsx) 与 [WorkspaceReaderView.tsx](../../../frontend/src/components/WorkspaceReaderView.tsx) 接入无刷新增量合并刷新（批注/评论变更实时刷新双轨列表与 PDF 坐标叠加层、版本/分析变更静默更新版本详情、`resync_required` 全量回源）及复用现有语义令牌的实时状态标识。

---

## 2. 闭片探针与隔离双库实测证据

### 2.1 Harness `S8` 固定分母（4 / 4 全部 `exit: 0`）

| 固定用例 | 条款 | Harness Run ID | 实测结果摘要 |
| :--- | :--- | :--- | :--- |
| `sse-auth-and-stream-headers` | `API-010@v1` | `run-ccc2841c38864b26b69a35d1a82c85fc` | 未登录/无效令牌/URL 查询串 Token 返回 `401`，跨学生/非负责导师/教秘返回 `403`，不存在工作空间返回 `404`；建流响应头、`connected` 首帧与流活跃期间 `pool.checkedout() == 0` 及断连归零全通过 |
| `pg-notify-transactional-and-multiworker` | `ADR-005@v1` | `run-2dd366f53e214d428bae4770210219bd` | 真实 PostgreSQL 18 挂载 2 个独立 `WorkspaceEventBroker` 实例，验证上传/分析完成/`pdf_bbox` 建 Issue/评论/关闭/重开双 worker 实时等序扇出、8 字段轻量载荷零泄密，以及事务回滚零幽灵事件 |
| `sse-reconnect-last-event-id` | `PR-08@v1` | `run-0c85a7ea11f640a9afc2e74cfb4ed6ae` | 断线期间 3 笔顺序变更重连携带 `Last-Event-ID` 无遗漏按序补发；过期/未知游标返回 `resync_required(cursor_expired)`；慢订阅溢出返回 `resync_required(subscriber_overflow)` 且不阻塞其他工作空间 |
| `ui-dual-session-realtime-sync` | `PR-UI-01@v1` | `run-a763b98a6bde49f7b3e857ddf554090c` | 2-worker uvicorn + 隔离 PG 18/Mongo 7 + 真实 Chromium 双浏览器会话实时同步全通过；`standard_cli.py prescreen`（21 文件：**0 hard / 0 slop / 0 advisory**）、`tsc`、`vite build` 与三档视口零溢出全通过 |

### 2.2 真实双浏览器会话（2-Worker Uvicorn）同步耗时与视口实测（见 [e2e-metrics.json](e2e-metrics.json)）

- **运行拓扑**：`uvicorn --workers 2`（跨进程验证 PostgreSQL `LISTEN/NOTIFY`）+ Vite 代理 + 隔离 PostgreSQL 18.7 / MongoDB 7.0 + Google Chrome 双独立浏览器上下文（导师 `mentor_chen` + 学生 `stu_zhang` 同时打开同一工作空间原生 PDF 视图）。
- **无刷新同步耗时（闭片运行 `run-a763b98a…`）**：
  - 导师第 1 页框选建 `pdf_bbox` 人工 Issue → 学生端画布黛青高亮框与右栏卡片出现：**`148.1 ms`**
  - 学生端右栏回复评论 → 导师端右栏实时显示学生回复正文：**`48.1 ms`**
  - 导师端点击「确认关闭」 → 学生端右栏状态实时切换为「已关闭」：**`114.4 ms`**
- **三档视口零横向溢出**：学生端（[1440](screenshots/student-realtime-pdf-1440.png) / [768](screenshots/student-realtime-pdf-768.png) / [390](screenshots/student-realtime-pdf-390.png)）与导师端（[1440](screenshots/mentor-realtime-pdf-1440.png) / [768](screenshots/mentor-realtime-pdf-768.png) / [390](screenshots/mentor-realtime-pdf-390.png)）全部实测 `overflow_px = 0`。

### 2.3 全量回归

- **隔离 PostgreSQL 18.7 + MongoDB 7.0 全量后端回归**（`TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1`）：**275 passed / 0 failed / 0 skipped**（原 272 项 + 新增 3 项 V2.1-S2 用例）。
- **门禁校验**：`harness lint --strict` 通过（`0 errors / 0 warnings`），`standard_cli.py lint` 通过，`frontend build` 通过。
