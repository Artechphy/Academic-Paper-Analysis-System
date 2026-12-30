# V2.1-S3（Harness `S9` / `REQ-012@v1`）多轮盲审抽签与双盲脱敏连续终评实测报告

> **已归档，不作为依据。** 属于[第 2 阶段：校园协作平台](../../README.md)。已推翻或失效：盲审已停用。现在看[工程计划](../../../../../../PLAN.md)。

> 闭片日期：2026-12-14  
> 闭片构建：`build-91e24253dd91e7719db77846cb92dfd5466cf216a282c3fd3cc2ffaa3fd3bddd`（后续窄屏样式细节修整并复跑 `build`/`prescreen`/Chromium E2E 确认零回归）  
> 冻结规格：`REQ-012@v1`（`spec_rev: 5adcdeb97972f664d9ef640ce010d7e2c346be6194702e989d9180a8473bdf0d`，迁移头升级至 `0015_blind_review_rounds`）

---

## 1. 交付范围与架构实现

1. **多轮盲审数据模型与防改删审计（`DB-007@v1` / `0015_blind_review_rounds`）**：
   - 新增迁移 [0015_blind_review_rounds.py](../../../backend/alembic/versions/0015_blind_review_rounds.py) 与 ORM 模型 [models.py](../../../backend/app/db/models.py)：新建 `review_rounds`、`review_assignments` 与携带 `BEFORE UPDATE OR DELETE` 不可变触发器（`ERRCODE 23514`）的 `review_draw_audit_logs`。
   - 平滑扩展 `final_reviews`（`round_no INT NOT NULL DEFAULT 1`、`assignment_id UUID NULL`），将唯一约束由 `uq_final_review_submission(submission_id)` 演进为 `uq_final_review_submission_round_reviewer(submission_id, round_no, reviewer_id)`，100% 保留 v2.0 历史终评记录及 `immutable_submitted_reviews` 防改删保护，支持 `0014 ↔ 0015` 安全往返。
2. **冲突回避确定性抽签与双盲严格脱敏（`ADR-006@v1` / `API-011@v1`）**：
   - 新增 [blind.py](../../../backend/app/modules/reviews/blind.py)（公开契约入口 `project_blind_assignment_dto`，遵守 blind-review-redaction-v1.json（历史路径 `../../../docs/contracts/dto/blind-review-redaction-v1.json`，当前树无此目标） 零越界导入约束）：执行 4 项硬回避约束（非本人、非现导师、非 `guidance_history` 历史指导导师、同提交不重复评审）与确定性负载均衡排序（本轮篇数 → 同任务历史篇数 → `sha256(seed:submission_id:reviewer_id)`）；无解时明确返回逐篇冲突清单并以 `409` 拒绝锁定。
   - 新增 [blind_router.py](../../../backend/app/modules/reviews/blind_router.py) 提供教秘轮次创建/预览/锁定/改派/审计、评委回避、双盲连续终评队列/草稿/提交，以及经 PyMuPDF 剥离 Document Info 与 XMP 元数据并按 `sha256` 缓存的脱敏 PDF 分片流（`HEAD`/`GET` + `Range` `206`、`Cache-Control: private, no-store`、`Content-Disposition` 强制 `blind_code`），同步更新 MOD-REVIEW.fastapi-routes.json（历史路径 `../../../harness/interface/MOD-REVIEW.fastapi-routes.json`，当前树无此目标）。
   - 在 [reviews/router.py](../../../backend/app/modules/reviews/router.py) 扩展 `submissions/preview` 返回 `blind_review_mode` 与 `D-09` 学生提交前脱敏自查清单，并在 `workspaces/{id}/reviews` 对学生隐藏盲审轮次评委身份与实名（统一投影为「匿名评审专家 A/B」）；同步隔离 v2.0 常规导师队列与教秘看板读口（[queue.py](../../../backend/app/modules/reviews/queue.py)、[dashboard.py](../../../backend/app/modules/reviews/dashboard.py)）。
3. **前端教秘抽签、学生自查与双盲连续终评队列（`saas-editorial-workspace` / `PR-UI-01@v1`）**：
   - 新增 BlindRoundsDialog.tsx（历史路径 `../../../frontend/src/components/BlindRoundsDialog.tsx`，当前树无此目标） 与 BlindReviewQueuePanel.tsx（历史路径 `../../../frontend/src/components/BlindReviewQueuePanel.tsx`，当前树无此目标），并在 [SubmissionPanel.tsx](../../../frontend/src/components/SubmissionPanel.tsx)、ReviewQueueView.tsx（历史路径 `../../../frontend/src/components/ReviewQueueView.tsx`，当前树无此目标）、[RoleViews.tsx](../../../frontend/src/components/RoleViews.tsx) 与 [App.tsx](../../../frontend/src/App.tsx) 接入教秘轮次配置/预览锁定/改派审计、学生 D-09 自查强制勾选及评委「导师常规终评 ↔ 盲审指派队列」连续队列（自动暂存、刷新恢复与一键进入下一篇）。

---

## 2. 闭片探针与隔离双库实测证据

### 2.1 Harness `S9` 固定分母（4 / 4 全部 `exit: 0`）

| 固定用例 | 条款 | Harness Run ID | 实测结果摘要 |
| :--- | :--- | :--- | :--- |
| `blind-migration-and-v20-compat` | `DB-007@v1` | `run-526d3bc684344df199698bbe6ec5d6ee` | 真实 PG 18 实测 `0014 → 0015 → 0014 → 0015` 迁移往返且 100% 保留既有 v2.0 历史终评；支持同提交多评委终评写入；`review_draw_audit_logs` 与已提交 `final_reviews` 防改删触发器均返回 `23514` |
| `blind-draw-conflict-avoidance` | `ADR-006@v1` | `run-67eb9690a93745a88b90cc5caaa75455` | DTO 导入边界静态校验通过；4 项硬回避（含 `guidance_history` 历史原导师）与同种子 100% 确定性预览通过；无解显式返回冲突明细并 `409` 拦截锁定；评委回避与违规改派 `409`/合规改派写审计全通过 |
| `double-blind-redaction-and-isolation` | `API-011@v1` | `run-5a01831d78d34baca3174b9b177b9cd8` | 双盲队列与详情响应体递归零 12 类禁止键与零学生/导师/班级/原文件名/私密批注泄漏；脱敏 PDF 分片流（`206`/`416`）与原件下载剥离 Info/XMP 元数据且仅含 `blind_code`；盲审评委访问工作空间过程接口与 SSE 全部 `403`；学生端终评隐藏评委身份 |
| `ui-blind-review-queue-and-checklist` | `PR-UI-01@v1` | `run-bdafe57e4db04069a123c1a08e7b9512` | 真实 Chromium 全流程（教秘建双盲轮次 → 双学生勾选 D-09 自查清单提交 → 教秘预览/锁定派发 → 盲审评委零身份泄漏连续评审、草稿刷新恢复与一键切下一篇）；`prescreen`（23 文件：**0 hard / 0 slop / 0 advisory**）、`tsc`/`vite build` 与三档视口零溢出全通过 |

### 2.2 实测截图与全量回归（见 [e2e-metrics.json](e2e-metrics.json)）

- **三档视口零横向溢出**：教秘抽签弹窗（[1440](screenshots/secretary-blind-draw-1440.png) / [768](screenshots/secretary-blind-draw-768.png) / [390](screenshots/secretary-blind-draw-390.png)）与双盲连续终评队列（[1440](screenshots/reviewer-blind-queue-1440.png) / [768](screenshots/reviewer-blind-queue-768.png) / [390](screenshots/reviewer-blind-queue-390.png)）全部实测 `overflow_px = 0`。
- **隔离 PostgreSQL 18.7 + MongoDB 7.0 全量后端回归**（`TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1`）：**278 passed / 0 failed / 0 skipped**（原 275 项 + 新增 3 项 V2.1-S3 用例）。
- **门禁校验**：`harness lint --strict`、`standard_cli.py lint`、`standard_cli.py prescreen` 与 `frontend build` 全绿。
