# P4 全量回归、性能/易用性基线与验收清点 · 2026-12-12（2026-12-13 签认收口）

> **已归档，不作为依据。** 属于[第 2 阶段：校园协作平台](../../README.md)。已推翻或失效：检测作为平台的辅助、上传后自动检测；终评和盲审已停用。现在看[工程计划](../../../../../../PLAN.md)。

- **候选构建**：S3/S6 闭片构建 `build-db3449ff3be3a1e29c93af0619708fcb9b294e7f3f2dffbffe14318d61600203`（`feat/s0-platform-core`，迁移头 `0014_grace_and_task_audit`）；2026-12-13 追加远程 CI 样本开关拆分与容器测试路径修复
- **实测环境**：本机一次性隔离 PostgreSQL 18（Docker `postgres:18-alpine` / 本机 PG 18.4）+ 一次性隔离 MongoDB 7.0（Docker `mongo:7.0`），Google Chrome 真实无头浏览器。
- **证据分层**：
  - **已有实现**：PRD v2.0 全部 MVP 模块（`MOD-AUTH` / `MOD-TASK` / `MOD-SPACE` / `MOD-ANALYZER` / `MOD-ISSUE` / `MOD-REVIEW`）与三角色前端均已落地；原生 PDF 实时批注与多轮盲审按 PRD §14.2 规划至 v2.1（见 [v2.1 规划](../v2.1-plan.md)）。
  - **技术测试**：2026-12-13 隔离双库三模式复测通过——本地完整模式（`TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1`）后端全量 **269 passed, 0 failed, 0 skipped**；模拟远程 CI 无私有 PDF 模式（`TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=0`）合成 S4 双库测试与全部 S0 测试 **20 passed, 3 skipped (仅真实 PDF 样本), 0 failed**；缺 MongoDB 负向校验按预期 `FAILED`；迁移 `upgrade head` / `alembic check` / `downgrade` 往返通过；前端构建通过；UI 预筛 **0 hard / 0 slop / 0 advisory**；真实 Chromium 端到端与 30 并发 + 100 页真实 PDF 基线实测通过；`git diff --check` 与 `harness lint --strict` 通过。
  - **用户签认与未执行边界**：**已获项目负责人（用户本人）于 2026-12-13 正式签认通过 v2.0 交付评审**；按用户明确授权边界，本次仍未推送分支、未执行远程 GitHub Actions、未执行严格 Docker cgroups `2 vCPU / 4 GiB` 容器限额压测、未部署且未开展外部真实课堂试点。

## 1. 产品必验场景（AC-01 ~ AC-13）与异常场景（EX-01 ~ EX-08）清点

| 编号 | 场景 | 实测状态 | 证据位置 |
| --- | --- | --- | --- |
| AC-01 | 发布任务冻结规范快照，修改模板不影响快照 | 已通过（2026-12-13 已签认） | `test_s0_platform_core.py`、`report/p1/collaboration.md` |
| AC-02 | 无任务时导师独立建班、邀请码与名单导入 | 已通过（2026-12-13 已签认） | `test_s0_platform_core.py`、`test_guidance.py` |
| AC-03 | 学生发现适用任务并一键认领免补录 | 已通过（2026-12-13 已签认） | `test_s0_platform_core.py`、`report/p3/lifecycle.md` |
| AC-04 | 一站式获取规范、模板、建议、双截止与终评标准 | 已通过（2026-12-13 已签认） | S5 `run-6d6086a8…`、`report/p1/collaboration.md` |
| AC-05 | 上传分析并生成带定位的规则书聚合自动 Issue | 已通过（2026-12-13 已签认） | S1 `run-b9295096…`、`report/p1/collaboration.md` |
| AC-06 | 导师创建定位人工 Issue，学生可见并回复 | 已通过（2026-12-13 已签认） | S1 `run-bdc88065…`、`report/p1/collaboration.md` |
| AC-07 | 双轨并行，等待回复不阻塞改稿复检 | 已通过（2026-12-13 已签认） | S1 `run-bdc88065…`、`report/p1/collaboration.md` |
| AC-08 | 复检关闭自动 Issue，人工 Issue 仅导师关闭 | 已通过（2026-12-13 已签认） | S1 `run-b9295096…` / `run-bdc88065…` |
| AC-09 | 正式提交固化不可变快照，后续草稿隔离 | 已通过（2026-12-13 已签认） | S2 `run-1a976b2d…`、`report/p2/reviews.md` |
| AC-10 | 导师连续终评队列一键保存进入下一篇与草稿恢复 | 已通过（2026-12-13 已签认） | S2 `run-fb9bfbf8…`、`report/p2/reviews.md` |
| AC-11 | 教秘实时看板自动重算与 CSV/XLSX 同口径导出 | 已通过（2026-12-13 已签认） | S3 `run-9a742ef3…`、`report/p2/reviews.md` |
| AC-12 | 损坏文件、规范升版免重传重判、草稿恢复、Issue 重开 | 已通过（2026-12-13 已签认） | S6 `run-be8e81e5…`、`test_s3_lifecycle.py`、`report/p3/lifecycle.md` |
| AC-13 | 三角色权限隔离（草稿、Issue、终评、DOCX 辅助工具） | 已通过（2026-12-13 已签认） | `test_s0_platform_core.py`、`test_s4_polyglot_mongo_render.py`、`test_reviews.py`、`test_s3_lifecycle.py` |
| EX-01 ~ EX-08 | 损坏文件、错传/作废、规范升版、暂未回复、重交草稿保留、Reopen、退回重交、逾期宽限与换导师 | 已通过（2026-12-13 已签认） | `test_s0_platform_core.py`、`test_collaboration.py`、`test_reviews.py`、`test_s3_lifecycle.py`、`scripts/check_s3_lifecycle.py` |

## 2. 工程固定分母（19 / 19 项）闭片状态

| 切片 | 范围 | 固定分母用例 | 闭片证据（本机 Run ID） |
| --- | --- | --- | --- |
| S0 | REQ-005@v1 | 8 项（`snapshot-immutable` ~ `ui-s0-workbench-tokens`） | `run-bb1a45d548364856a9cad4a1d46daceb` |
| S4 | REQ-009@v1 | 4 项（`polyglot-worm-and-nul-lossless` ~ `ui-reader-multimodal-blocks`） | `run-73d30494…`, `run-90c170e3…`, `run-a2010c5c…`, `run-ff6bd986…` |
| S1 | REQ-006@v1 | 2 项（`auto-issue-dedup-and-reopen`, `manual-issue-parallel`） | `run-b9295096…`, `run-bdc88065…` |
| S5 | REQ-004@v1 | 1 项（`unified-materials`） | `run-6d6086a881cb49758a6a4b9a3eef783d` |
| S2 | REQ-007@v1 | 2 项（`formal-submission-snapshot`, `continuous-review-queue`） | `run-1a976b2d…`, `run-fb9bfbf8…` |
| S3 | REQ-008@v1 | 1 项（`secretary-realtime-export`） | `run-9a742ef3cab44cee897de4e5bfc51dca` |
| S6 | REQ-002@v1 | 1 项（`spec-upgrade-rejudge`） | `run-be8e81e56ac14d4b9e05e1dbd2a7a6a9` |

## 3. PRD §11.3 性能与容错隔离 & §16.2 七项易用性基线实测

运行命令：`backend/.venv/bin/python scripts/check_p4_baseline.py report/p4/baseline-metrics.json`（完整 JSON 见 [baseline-metrics.json](baseline-metrics.json)）。

- **大文档与容错隔离**：上传真实 100 页 / 5.97 MB 论文 PDF（`sample_fl.pdf`）耗时 **4.76 s** 完成解析与多态块提取（925 段、12 表、32 图、320 公式）；同时并发上传损坏 PDF 独立返回 `analysis_status=failed`、`verdict=error`，不干扰其他用户。
- **30 并发活跃请求可用性**：在大 PDF 与损坏 PDF 后台解析期间并发发起 30 路学生/导师/教秘高频读请求（`/todos`、`/review-queue`、`/dashboard`），**30/30 成功、0 失败**，P50 **599.3 ms**、P95 **880.6 ms**、Max **913.1 ms**。
- **资源占用快照**：应用进程峰值 RSS **470.8 MiB**，PostgreSQL 18 进程总 RSS **96.1 MiB**，留足余量适配 2 vCPU / 4 GiB 单机部署基线（注：本机宿主机 CPU 核数高于 2 vCPU，严格容器 cgroups `2 vCPU / 4 GiB` 限额压测可在启用 Docker 权限后复核）。
- **PRD §16.2 七项易用性实测基线**（学生改稿交付 + 导师连续终评 5 篇 + 教秘发布至导出）：
  1. 单项核心事项操作次数：学生认领到交付 5 步，导师终评单篇 **1 次点击**（「保存并进入下一篇」）；
  2. 跨页面上下文切换次数：导师连续终评 5 篇 **0 次**返回列表切换；
  3. 重复录入已有信息次数：**0 次**；
  4. 非必要等待与前置阻塞次数：**0 次**；
  5. 中断恢复工作现场耗时与步骤：导师草稿与队列位置恢复 **8.9 ms**（1 次自动恢复，0 手动重寻）；
  6. 学生获取统一资料耗时：**5.2 ms**（单任务聚合接口直出，无需跨渠道）；
  7. 跨角色人工信息搬运次数：**0 次**（导师终评提交后教秘看板与 CSV/XLSX 导出实时一致）。

## 4. CI 与部署流水线核对

- 已补齐 [.github/workflows/ci.yml](../../../.github/workflows/ci.yml) 与 [.github/workflows/deploy.yml](../../../.github/workflows/deploy.yml) 的 `mongo:7.0` 服务容器、`TEST_MONGO_URL` / `TEST_REQUIRE_MONGO=1` / `TEST_REQUIRE_REAL_PDFS=0` 双库回归、容器内 `/workspace/docs` 只读挂载与 `TEST_REPO_ROOT=/workspace` 路径解析、`alembic check` 漂移检测与 `harness lint --strict`。
- 2026-12-13 修复了推送前发现的远程 CI 阻断项：在 [test_s4_polyglot_mongo_render.py](../../../backend/tests/test_s4_polyglot_mongo_render.py) 中拆分 `TEST_REQUIRE_MONGO`（强验 PG 18 + MongoDB 7.0）与 `TEST_REQUIRE_REAL_PDFS`（强验本地私有 `input/pdf/` 论文原件），新增不依赖私有论文的合成 S4 双库回归用例 `test_s4_synthetic_polyglot_and_rejudge_without_private_pdfs`，并修正 [test_s0_platform_core.py](../../../backend/tests/test_s0_platform_core.py) 与 S4 测试在容器 `/app` 布局下读取 `alembic.ini`、`app/` 源码与契约文件的路径；s4_probe.py（历史路径 `../../../harness/checks/s4_probe.py`，当前树无此目标） 显式开启 `TEST_REQUIRE_REAL_PDFS=1` 保持本地严格探针不降级。
- 已补齐 [deploy/deploy.sh](../../../deploy/deploy.sh) 的 `postgres mongo` 双库就绪等待及 `/api/v1/health` 对 `"mongodb":"connected"` 的强校验，并在 [docker-compose.prod.yml](../../../docker-compose.prod.yml) 显式挂载 `RENDER_ASSETS_DIR=/app/storage/render_assets` 至持久卷。
- 真实论文 PDF 样本位于本地 `input/pdf/`（未公开推送）；远程 GitHub Actions 与服务器部署状态因本次未授权推送/部署标记为「待后续授权推送后验证」。
