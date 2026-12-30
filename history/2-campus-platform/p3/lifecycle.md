# 规范升版重判、宽限审计与三角色待办首页 · 2026-12-12

> **已归档，不作为依据。** 属于[第 2 阶段：校园协作平台](../../README.md)。已推翻或失效：规范升版后重新判定。现在看[工程计划](../../../../../../PLAN.md)。

本地 S3（`GAP-04` / `REQ-008@v1`）与关联验收 S6（`GAP-07` / `REQ-002@v1`）已按冻结范围串行闭片，对应构建 `build-db3449ff3be3a1e29c93af0619708fcb9b294e7f3f2dffbffe14318d61600203`。Harness 严格检查与 UI 语义 Token 预筛均通过。未推送、未部署、未代签，未验证远程 CI。

| 范围 | 检查 | 运行 |
| --- | --- | --- |
| S3 / REQ-008 | secretary-realtime-export | run-9a742ef3cab44cee897de4e5bfc51dca |
| S6 / REQ-002 | spec-upgrade-rejudge | run-be8e81e56ac14d4b9e05e1dbd2a7a6a9 |

## 复跑条件及证据

- 使用一次性隔离 PostgreSQL 18.4（`127.0.0.1:55439`，`paper_s3_test` / `paper_s3_app` 分库）与 MongoDB 7.0.43（`127.0.0.1:57019`），设置 `TEST_REQUIRE_MONGO=1`。
- 后端全量 `backend/.venv/bin/python -m pytest -q -ra backend/tests`：**268 passed, 0 failed, 0 skipped**（含 `backend/tests/test_s3_lifecycle.py` 新增 5 项：`test_spec_upgrade_rejudge`、`test_grace_grant_deadline_extension_archive_and_audit`、`test_return_resubmit_and_mentor_transfer_permissions`、`test_role_todos_derived_from_real_records`、`test_docx_assistant_isolated_student_only`）。
- 迁移 `0013_spec_upgrades` 与 `0014_grace_and_task_audit` 已验证 `alembic upgrade head`、`alembic check`（无漂移）及空库 `downgrade 0012_reviews` 后重新升级至 `head`。
- 前端 `pnpm --dir frontend build` 通过；`standard_cli.py prescreen --style saas-editorial-workspace --scan-root frontend/src` 扫描 20 个文件返回 **0 hard_violations, 0 slop_violations, 0 advisory_notes**。
- 真实浏览器端到端验证：使用临时隔离演示库运行 `python3 scripts/check_s3_lifecycle.py report/p3/screenshots`，四个独立 Chromium 会话（教秘、导师、张明、李华）完整走通：
  - 三角色登录直达统一待办首页（学生「今日待办事项」、导师「指导与终评事项」、教秘「任务运行与待办概览」）；
  - 教秘发布规范升版 `v1.1.0`（放宽 `FILE_NAME_PATTERN`）与结构化差异展示，学生二在待办与工作空间查看变更并免重传重判（版本数维持 `共 1 版`），学生一已终评的正式交付 `#1` 仍保留旧规范 `v1.0.0`；
  - 学生二对 `.docx` 版本打开学生端独立 DOCX 辅助修订工具执行一键格式微调并显式导入为 `v2`，导师侧无该入口且 `v1` 原件不被修改；
  - 过期任务默认拒绝提交（`已超过提交截止时间`），教秘在实时看板按学生授予宽限权限并记录审计，学生二凭宽限正式提交强制标「逾期提交」，教秘查看审计日志并归档任务。
- 三档视口（1440×900 / 768×1024 / 390×844）均断言零横向溢出并留存截图：
  - 学生待办首页：[1440](screenshots/student-home-1440.png)、[768](screenshots/student-home-768.png)、[390](screenshots/student-home-390.png)
  - 导师待办首页：[1440](screenshots/mentor-home-1440.png)、[768](screenshots/mentor-home-768.png)、[390](screenshots/mentor-home-390.png)
  - 教秘任务概览：[1440](screenshots/secretary-home-1440.png)、[768](screenshots/secretary-home-768.png)、[390](screenshots/secretary-home-390.png)
  - 教秘宽限看板：[1440](screenshots/secretary-grace-board-1440.png)、[768](screenshots/secretary-grace-board-768.png)、[390](screenshots/secretary-grace-board-390.png)

## 关键实现与实测修复

- **P3.1 规范升版**：新增 `0013_spec_upgrades`（不可变 `task_spec_upgrades` 触发器防改删）与 `backend/app/modules/tasks/upgrades.py`（`POST/GET /spec-upgrades`、`POST /rejudge`），删除磁盘原件后仍可复用 MongoDB IR 免重传重判；扩展 `GET /spec-snapshots/{id}` 鉴权，使历史交付与历史运行所引用的旧规范快照对有权师生可读、对外部用户保持 403。
- **P3.2 宽限与审计**：新增 `0014_grace_and_task_audit`（防删 `submission_grace_grants` + 不可变 `task_audit_logs`）与 `backend/app/modules/tasks/lifecycle.py`（延期/状态变更/归档、按人宽限授与/撤销、审计查询）；正式提交强制按学生校验宽限并写入 `is_overdue=true` 与快照审计信息；修复 `guidance.py` 中 `pending_guidance()` 遗漏已提交/退回状态工作空间的问题，使换导师后新导师立即接管现行工作空间与终评队列、原导师失去现行访问权（403）且历史评审与 `guidance_history` 完整保留。
- **P3.3 统一待办与独立 DOCX 工具**：新增 `GET /api/v2/todos` 按真实业务表动态派生三角色待办；新增 `backend/app/modules/workspaces/docx_assistant.py` 严格限定仅本人学生可访问 `.docx` 独立辅助副本（读取 MongoDB Split IR 而不依赖已置空的 PG `parsed_ir`），支持一键微调、段落修订、下载与显式导入为新版本；E2E 实测暴露并修复了从待办打开已缓存工作空间未即时刷新 `active_spec_snapshot_id` 与前端字段 `current_paragraphs` 映射两处真实缺陷。
- `harness interface-diff --base a31fa08 --apply` 已登记 `MOD-TASK` 新增 8 项、`MOD-SPACE` 新增 5 项、`MOD-REVIEW` 新增 1 项公开接口，既有接口零破坏性变更。
