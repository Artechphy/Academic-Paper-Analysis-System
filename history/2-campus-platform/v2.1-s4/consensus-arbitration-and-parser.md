# V2.1-S4（`S10` / `GAP-11` / `REQ-013@v1`）多评委分歧仲裁、多轮汇总看板导出、自定义评分权重与 PDF 边角解析实测报告

> **已归档，不作为依据。** 属于[第 2 阶段：校园协作平台](../../README.md)。已推翻或失效：仲裁已停用。现在看[工程计划](../../../../../../PLAN.md)。

## 1. 目标与边界

- **冻结范围**：`REQ-013@v1`（`spec_rev`: `40dfcbd7f3ae3dff5b3ecc7fe1e2e2f94d421d0c56376f77c0b34ee90d95fcec`），绑定 Harness 切片 `S10` / `GAP-11`。
- **闭片构建**：`build-bde8370f61af80695a01d1e3d29c6ae4155680889b98d6278e704218e624de66`。
- **数据库迁移策略**：零新增 Alembic 迁移（保持 `0015_blind_review_rounds`），复用 `review_rounds.consensus_policy`、`mode='arbitration'` 与 `paper_tasks.rubric_config`；聚合状态由权威数据库记录确定性计算，分歧态工作空间维持 `submitted` 不提前定稿。

## 2. 核心实现

1. **多评委共识聚合与分歧仲裁（`D-10`）**：
   - 新增权威聚合模块 [consensus.py](../../../backend/app/modules/reviews/consensus.py)（公开入口 `evaluate_submission_consensus` 与批量 `evaluate_task_consensus`）。
   - 多评委全部提交后自动评估 `consensus_policy`（结论一致且分差 `<= max_score_spread` → `agreed` 自动定稿并经 `pg_notify('workspace_events', ...)` 发送脱敏 `review_finalized` 事件；结论分歧或分差超阈值 → `disputed` 且保持工作空间 `submitted`）。
   - 扩展 [blind.py](../../../backend/app/modules/reviews/blind.py) 与 [blind_router.py](../../../backend/app/modules/reviews/blind_router.py)：新增 `GET /api/v2/tasks/{task_id}/review-rounds/consensus`；`mode='arbitration'` 轮次默认仅抽取分歧未仲裁论文，严格执行 4 项硬回避（本人、现导师、`guidance_history` 历史导师、前置轮次全部评委）；仲裁提交后以仲裁结论定稿并自动完结已全员提交的轮次。
2. **教秘多轮汇总看板与 CSV/XLSX 同源导出**：
   - 扩展 [dashboard.py](../../../backend/app/modules/reviews/dashboard.py)：保持既有 18 列不变并追加 7 个多轮/仲裁列（评审轮次、评审模式、有效评委数、已提交评委数、聚合状态、仲裁标记、评委意见摘要），新增 `stage=disputed|arbitrated` 筛选、`summary.review_progress.disputed` 与 `summary.multi_round`，维持 UTF-8 BOM 与 CSV 公式注入中和以及 API / CSV / XLSX 逐行口径一致。
3. **自定义评分表权重（零迁移）**：
   - 放开 [tasks/router.py](../../../backend/app/modules/tasks/router.py) `validate_rubric_config`：支持 1–8 维度、唯一 `id`、正数权重且总和严格等于 100（缺省仍为四维 `25/30/30/15`，非法权重返回 422）。
4. **PDF 解析引擎 4 类边角修复**：
   - [base.py](../../../backend/app/parsers/base.py)：`CAPTION_MENTION` 纳入 `即可`，并拒绝非罗马/中文数字/单字母的汉字词首单字误判编号（消除 `sample_echarts.pdf` p.55 `图5-7 即可完成配置。` 误认图题与 `sample_stat.pdf` p.32 `表达、协作力和时间安排等多个方面。` 误认表题）。
   - [pdf_parser.py](../../../backend/app/parsers/pdf_parser.py)：下置表题规则线搜索增加 `+2.0pt` 贴合容差（恢复 `sample_table.pdf` p.33 三线表最末行 `第三类问题的示例`）；新增矢量图顶行短标签 `_top_label_gap` 归入 `in_figure=True`（消除 `sample_fl.pdf` p.10 `数据整理阶段：` 正文误检）。
5. **前端多轮仲裁看板与自定义评分表 UI**：
   - 更新 [SecretaryDashboardView.tsx](../../../frontend/src/components/SecretaryDashboardView.tsx)、BlindRoundsDialog.tsx（历史路径 `../../../frontend/src/components/BlindRoundsDialog.tsx`，当前树无此目标）、[RoleViews.tsx](../../../frontend/src/components/RoleViews.tsx)、[App.tsx](../../../frontend/src/App.tsx) 与 [workspace.css](../../../frontend/src/styles/workspace.css)，遵循 `tokens.css` 语义 Token 与响应式表单/数据表规范。

## 3. 实测证据

### 3.1 Harness 固定分母探针（4/4 闭片通过）

| 判据条款 | 用例 | Run ID | 结果 |
| --- | --- | --- | --- |
| `ADR-007@v1` | `consensus-dispute-and-arbitration` | `run-8f70b567b82145bbab1f84ad403e6562` | `exit: 0`（共识定稿 + PG NOTIFY `review_finalized` + 分歧挂起 + 仲裁硬回避含历史导师与前置评委 + 仲裁定稿 + 自定义权重校验） |
| `API-012@v1` | `multiround-dashboard-and-export-parity` | `run-8c5cca9cd6ad481f92a828fd8d1dae0c` | `exit: 0`（分差触发分歧 + `disputed`/`arbitrated` 筛选 + 看板 API / CSV / XLSX 25 列逐行一致与公式中和 + 403 越权拦截） |
| `PR-10@v1` | `pdf-parser-echarts-and-edge-cases` | `run-5cce742e6dab4495b07c9b6ace9f26d9` | `exit: 0`（`sample_echarts` 56/56 图零孤儿、`sample_stat` p.32 零误认表题、`sample_table` p.33 含最末行、`sample_fl` p.10 零正文泄漏） |
| `PR-UI-01@v1` | `ui-arbitration-dashboard-and-rubric` | `run-fd21cb3594d3466c9ec57fa23c7b7844` | `exit: 0`（`prescreen` 23 文件 0 hard / 0 slop / 0 advisory + TS/Vite 构建 + Chromium 全流程 E2E + 三档视口 0px 溢出） |

### 3.2 隔离双库全量回归

- 环境：隔离 PostgreSQL 18 (`postgres:18-alpine`) + MongoDB 7.0 (`mongo:7.0`)，开关 `TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1`。
- 结果：**`281 passed, 0 failed, 0 skipped`**（耗时 `189.11s`）。

### 3.3 视觉抽查与问题修复

- 首次抽查 `02_arbitration_locked_dialog.png` 发现 `BlindRoundsDialog` 在 480px 默认弹窗宽度下因内层表格/长行发生水平滚动裁剪；通过将 `[data-blind-rounds-dialog="true"]` 弹窗宽度放宽至 `min(680px, calc(100% - 24px))` 并补齐 `.ws-dialog-body` `overflow-x: hidden; min-width: 0` 与 `.checkbox-list`/`.action-row` 折行规则修复，二次复拍确认零裁切、零溢出。
- 截图清单（7 张，均 `0px` 横向溢出）：
  - [分歧待仲裁看板（桌面 1440×900）](screenshots/01_dashboard_disputed_desktop.png)
  - [分歧待仲裁看板（平板 768×1024）](screenshots/01_dashboard_disputed_tablet.png)
  - [分歧待仲裁看板（移动 390×844）](screenshots/01_dashboard_disputed_mobile.png)
  - [仲裁轮次抽签锁定弹窗](screenshots/02_arbitration_locked_dialog.png)
  - [仲裁已定稿看板（桌面 1440×900）](screenshots/03_dashboard_arbitrated_desktop.png)
  - [仲裁已定稿看板（平板 768×1024）](screenshots/03_dashboard_arbitrated_tablet.png)
  - [仲裁已定稿看板（移动 390×844）](screenshots/03_dashboard_arbitrated_mobile.png)
