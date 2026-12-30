# 正式交付、连续终评与实时汇总 · 2026-12-12

> **已归档，不作为依据。** 属于[第 2 阶段：校园协作平台](../../README.md)。已推翻或失效：终评已停用。现在看[工程计划](../../../../../../PLAN.md)。

本地 S2（`GAP-03` / `REQ-007@v1`）已按冻结范围闭片，对应构建 `build-9b129184ca32eae2d36a7d82ca1ba2de2d12370a6b39c33218396d67e9586520`，规格版本 `d39e39cdeba183aa74910778748ccace7ba3c64c915f1117c3613e596837c4b7`。Harness 严格检查与 UI 语义 Token 预筛均通过。未推送、部署或代签，未验证远程 CI。

| 范围 | 检查 | 运行 |
| --- | --- | --- |
| S2 / REQ-007 | formal-submission-snapshot | run-1a976b2d1d314a7b8f969165068cd7da |
| S2 / REQ-007 | continuous-review-queue | run-fb9bfbf81f4e4899a104e3cb5e864bae |

## 复跑条件及证据

- 使用一次性隔离 PostgreSQL 18 与 MongoDB 7.0 实例（应用库与测试库分离），设置 `TEST_REQUIRE_MONGO=1`。
- 后端全量 `backend/.venv/bin/python -m pytest -q --tb=short backend/tests`：**263 passed, 0 failed, 0 skipped**（含 `backend/tests/test_reviews.py` 的 4 项：不可变正式交付与并发幂等、截止窗口与重交策略、连续终评队列与 EX-05/D-02/D-04/BR-001、教秘实时看板与 CSV/XLSX 同口径导出）。
- 迁移 `0012_reviews` 已验证 `alembic upgrade head`、`alembic check` 无漂移，以及空库 `downgrade 0011_issues` 与重新升级。
- 前端 `pnpm --dir frontend build` 通过；`standard_cli.py prescreen --style saas-editorial-workspace --scan-root frontend/src` 返回 **0 hard_violations, 0 slop_violations**（并顺带清理了 `workspace.css` 遗留的一处 `#936020` 裸色回退）。
- 真实浏览器端到端验证：使用临时隔离演示库运行 `python3 scripts/check_reviews.py report/p2/screenshots`，四个独立 Chromium 会话（教秘、导师、张明、李华）走通建班、发任务、上传草稿、正式提交 `#1`、后续上传 `v2` 保持 `#1` 不可变、导师引用原文与四维打分暂存草稿、刷新页面恢复队列位置与草稿、一键「保存并进入下一篇」、退回修改解锁学生重交、教秘实时看板刷新与 CSV/Excel 导出逐行核对。
- 三档视口（1440×900 / 768×1024 / 390×844）均断言零横向溢出并留存截图：
  - 学生交付：[1440](screenshots/student-submission-1440.png)、[768](screenshots/student-submission-768.png)、[390](screenshots/student-submission-390.png)
  - 导师终评队列：[1440](screenshots/mentor-review-queue-1440.png)、[768](screenshots/mentor-review-queue-768.png)、[390](screenshots/mentor-review-queue-390.png)
  - 教秘实时看板：[1440](screenshots/secretary-dashboard-1440.png)、[768](screenshots/secretary-dashboard-768.png)、[390](screenshots/secretary-dashboard-390.png)

## 关键实现与边界说明

- `0012_reviews` 新增 `formal_submissions`（触发器禁止一切 `UPDATE`/`DELETE`）与 `final_reviews`（触发器禁止修改或删除 `status='submitted'` 终评记录）。正式交付原件独立落盘至 `storage_dir/formal-submissions/<sha256>`，删除过程草稿原件不影响正式原件回读。
- 正式提交采用工作空间行锁串行分配序号与 `(workspace_id, version_id, confirmation)` 幂等复用；截止边界按 `now() <= submit_deadline` 允许、超时拒绝（409）。
- EX-05：学生重交新序号时保留导师旧交付的未提交草稿，在最新交付上下文中提示版本更新并回填原草稿；试图向被取代的旧交付写入草稿或提交返回 409。
- D-04：评审权按 `workspace.reviewer_id or workspace.mentor_id` 校验，独立指定评审人后原指导导师无权终评。
- CON-001 / A-04：未提交草稿的文件名与自动检测结论不向教秘单行明细泄露；导师评审草稿不向学生展示，教秘看板仅显示「评审中(草稿)」而不暴露草稿结论与评语。
- `interface-diff --base cc6c073 --apply` 已登记 `MOD-REVIEW` 的 11 个公开接口，既有模块无变更。教秘汇总导出 `secretary-realtime-export` 的 Harness 闭片验收归属 `REQ-008@v1`，随 S3 统一闭片。
