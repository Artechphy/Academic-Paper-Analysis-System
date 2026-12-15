# 产品验收与工程证据追溯

<a id="coverage"></a>

## 验收分母

- 产品有 **13 项**必验场景及 7 个易用性观察指标，见 [PRD §16](../PRD.md#product-acceptance)。完整产品流程、三档视口与七项易用性基线已于 2026-12-12 实测落盘（见 [P3 报告](../report/p3/lifecycle.md)、[P4 回归清点](../report/p4/regression-checklist.md) 与 [基线指标](../report/p4/baseline-metrics.json)），并于 2026-12-13 获项目负责人正式签认。
- 工程固定分母现共 **31 项**判据：v2.0 基线 **19 项**（S0～S6 全部 DONE 并已正式签认）+ v2.1 **12 项**（S7 / `REQ-010@v1`、S8 / `REQ-011@v1` 与 S9 / `REQ-012@v1` 均已闭片 DONE）。用例全键、判据和独立读口以[标准判据](../docs/CRITERIA.md#固定分母)为准。
- 蓝图有 **21 项**交互（学生 11、导师 6、教秘 4），历史清单记录 21/21。另有 16 态截图和 21 个视口检查组合（7 页 × 3 视口），各有自己的计数口径。蓝图版本为 `build-552ec7b950d5` / `6dc9d576f293ebe2`。具体操作和截图见[交互清单](../handoff/acceptance-checklist.json)及[截图索引](../report/screenshots-index.md)。

## 产品场景与工程读口

以下关联用于查找证据。多条用例可支持同一个 AC。蓝图动作对应可观察的界面步骤，生产行为仍需要正式应用的运行证据。表中的 S1–S3 对应基本流或备用流中的描述，范围绑定见[待决事项](#pending-scope)。

| 产品场景 | 工程用例 | 蓝图交互 ID | 正式应用证据及缺口 |
| --- | --- | --- | --- |
| AC-01 发布任务、模板修改不影响原快照 | `snapshot-immutable`、`task-publish-and-discover` | `stu-ws-spec-popover`（查看） | S0 后端覆盖发布、模板修改和快照隔离。 |
| AC-02 无任务时导师建班、邀请或导入 | `independent-class` | — | S0 后端覆盖独立建班、加入与导入。 |
| AC-03 发现适用任务、认领免补录 | `task-publish-and-discover`、`claim-no-reentry`、`ui-s0-workbench-tokens` | `stu-todo-open-workspace`（已认领入口） | S0 后端覆盖适用任务、认领和拒绝分支；正式 UI 三角色首页交互与 1440/768/390 三档视口零溢出已于 P0/P3 补齐实测。[S3 实测](../report/p3/lifecycle.md) |
| AC-04 集中获取规范、模板、建议、双截止与终评标准 | `unified-materials` | `stu-todo-open-materials`、`stu-mat-download-template` | S5 已通过，三角色查阅资料并核对原件字节。[实测](../report/p1/collaboration.md) |
| AC-05 上传后生成带定位和指引的聚合自动 Issue | `analyze-and-parse-error`、`auto-issue-dedup-and-reopen`。S4 阅读和定位可补充 `polymorphic-blocks-and-asset-auth`、`ui-reader-multimodal-blocks` | `stu-ws-upload-dialog`、`stu-ws-select-auto-issue` | S1 已通过，自动问题定位与文件名复检关闭已实测。[实测](../report/p1/collaboration.md) |
| AC-06 导师创建定位 Issue、学生看到并回复 | `manual-issue-parallel`（部分） | `mnt-todo-new-issue` | S1 已通过，导师自正文提问，学生打开讨论后回复。[实测](../report/p1/collaboration.md) |
| AC-07 双轨并行，等待回复时照常改稿 | `manual-issue-parallel` | `stu-ws-filter-track`、`mnt-todo-new-issue` | S1 已通过，学生请求复核 v2 后上传 v3。[实测](../report/p1/collaboration.md) |
| AC-08 复检关闭自动 Issue，人工 Issue 由导师关闭 | `auto-issue-dedup-and-reopen`、`manual-issue-parallel` | `stu-ws-upload-dialog`（上传入口） | S1 已通过，导师查看 v2 后关闭，双方刷新回看 v1。[实测](../report/p1/collaboration.md) |
| AC-09 正式交付不可变，后续草稿隔离 | `formal-submission-snapshot` | `stu-ws-submit-dialog` | S2 已通过，不可变快照、独立原件存储与后续草稿隔离已实测。[实测](../report/p2/reviews.md) |
| AC-10 连续终评一次保存到下一篇 | `continuous-review-queue` | `mnt-todo-enter-review`、`mnt-rev-quote-excerpt`、`mnt-rev-score-dimension`、`mnt-rev-save-next` | S2 已通过，草稿刷新恢复、EX-05 重交保留草稿与一键保存进入下一篇已实测。[实测](../report/p2/reviews.md) |
| AC-11 教秘实时看板与导出同口径 | `secretary-realtime-export` | `sec-board-filter-pending`、`sec-board-export-csv` | S3 已闭片（`run-9a742ef3…`），后端与浏览器 CSV/XLSX 导出同口径已实测。[S2 实测](../report/p2/reviews.md) / [S3 实测](../report/p3/lifecycle.md) |
| AC-12 损坏文件、升版重判、草稿刷新、Issue 重开 | `analyze-and-parse-error`、`spec-upgrade-rejudge`、`continuous-review-queue`、`auto-issue-dedup-and-reopen` | `stu-ws-sim-parse-error`、`sec-spec-upgrade-dialog`、`mnt-rev-score-dimension`（暂存） | S6 已闭片（`run-be8e81e5…`），损坏文件、规范升版免重传重判与旧快照保留、草稿刷新恢复及 Issue 重开均已通过隔离双库与真实 Chromium 实测。[S3 实测](../report/p3/lifecycle.md) / [P4 清点](../report/p4/regression-checklist.md) |
| AC-13 学生、导师、教秘资源权限 | `role-isolation`、`polymorphic-blocks-and-asset-auth` | — | 已覆盖工作空间、渲染块与资产、Issue 权限、终评权与独立评审人、教秘草稿隔离、换导师权属切换与学生端独立 DOCX 辅助工具 403 拦截。[P4 清点](../report/p4/regression-checklist.md) |

其余原型交互也保留在各自的设计边界内。以下四项与表中出现的 17 个不同 ID 合为清单的 21 项。

| 蓝图交互 ID | 对应设计或产品决策 |
| --- | --- |
| `stu-ws-toggle-inspector` | PR-UI-01 的检查器交互。 |
| `stu-ws-version-popover` | 版本链可追溯，关联 REQ-005；已在 P1/P3 真实浏览器验证多版本切换、复检与独立 DOCX 辅助版本隔离。 |
| `mnt-rev-return-dialog` | D-02、REQ-007、FLOW-004。S2/S3 已实测退回确认、历史终评保留与解锁重交入队。 |
| `sec-board-grant-grace` | D-01、REQ-007、FLOW-005。S3 已实测按人宽限弹窗、逾期强制标记、审计日志与无宽限拒绝路径。 |

## 决策追溯

方案和否决理由以 [PRD §17.1](../PRD.md#product-decisions) 为准。§17.2 的 A-01 至 A-06 保有假设身份。

| 决策 | 工程条款和待核项 |
| --- | --- |
| D-01 提交软约束和逾期宽限 | [REQ-007](../docs/REQUIREMENT.md#req-007-v1)、[FLOW-005](../docs/FLOW.md#flow-005-v1)。S2/S3 已实测确认页未解决 Error 与人工 Issue 展示、逾期默认拒绝、按人宽限授与/撤销、`is_overdue=true` 强制标记及审计日志。 |
| D-02 单层退回重交 | [REQ-007](../docs/REQUIREMENT.md#req-007-v1)、[FLOW-004](../docs/FLOW.md#flow-004-v1)。S2/S3 已实测退回保留历史终评记录、解锁重交产生 `#2` 并自动回到终评队列。 |
| D-03 Phase 5 独立 DOCX 辅助工具 | [REQ-005](../docs/REQUIREMENT.md#req-005-v1)的排除范围、[旧规格](../PHASE5_SPEC.md)和[旧能力记录](../PRD.md#legacy-analysis)。S3 已落地学生端 `.docx` 独立辅助修订入口（`/docx-assistant`），实测本人隔离、不改原版与显式导入新版本。 |
| D-04 导师兼任终评 | [REQ-007](../docs/REQUIREMENT.md#req-007-v1)。S2/S3 已实测默认导师终评、独立 `reviewer` 权限隔离与换导师权属切换。 |
| D-05 升版免重传、历史依据保留 | [REQ-002](../docs/REQUIREMENT.md#req-002-v1)、[PR-01](../docs/DESIGN.md#pr-01-v1)、[FLOW-005](../docs/FLOW.md#flow-005-v1)。S6（`spec-upgrade-rejudge`，`run-be8e81e5…`）已实测发布新快照、差异对比、单篇/批量免重传重判与历史交付旧快照留存。 |
| D-06 本地账号和班级邀请码或名单 | [REQ-001](../docs/REQUIREMENT.md#req-001-v1)、[API-001](../docs/DESIGN.md#api-001-v1)和 S0 的 `independent-class`。 |
| D-07 三角色现代 SaaS 工作台 | [PR-UI-01](../docs/DESIGN.md#pr-ui-01-v1)、[UI 契约](../docs/contracts/ui/frontend-v1.json)和[原型宪章](../prototype/CHARTER.md)。浏览器证据缺口见下节。 |

<a id="closure-evidence"></a>

## 闭片与运行证据

任务状态见[切片表](TASK_SEQUENCE.md)，闭片事件见[进度日志](progress-log.md#分切片完成日志)。以下 run ID 在本机对应 `harness/script/logs/<run_id>.summary.json` 和 `<run_id>.meta.json`，该目录由 Git 忽略。候选版本的内容哈希以 Harness 的 `build_inputs` 计算，规格版本以冻结闭包计算。

| 切片 | 闭片记录 | 提交与绑定 | 正式签认 |
| --- | --- | --- | --- |
| S0 | DONE。历史 run `run-bb1a45d548364856a9cad4a1d46daceb` 有 8 个探针成功 | 历史闭片构建 `build-643550c5…`（`d016fb4`，规格 `1e662072…`）；全量回归于最终候选复验通过。 | 已签认（2026-12-13，项目负责人） |
| S4 | DONE。下表 4 个历史 run 各有 1 个探针成功 | 历史闭片构建 `build-95b42e78…`（原始候选保存于 `0301e28`，规格 `c3bba1ca…`）；全量双库与容器路径/合成测试已于 2026-12-13 复验通过（269 passed）。 | 已签认（2026-12-13，项目负责人） |
| S1 | DONE。`run-b9295096…`、`run-bdc88065…`（2 项探针成功） | 闭片构建 `build-7a016d68…`（规格 `03610b1c…`）。 | 已签认（2026-12-13，项目负责人） |
| S5 | DONE。`run-6d6086a881cb49758a6a4b9a3eef783d`（1 项探针成功） | 闭片构建 `build-7a016d68…`（规格 `030b484d…`）。 | 已签认（2026-12-13，项目负责人） |
| S2 | DONE。`run-1a976b2d…`、`run-fb9bfbf8…`（2 项探针成功） | 闭片构建 `build-9b129184…`（规格 `d39e39cd…`）。 | 已签认（2026-12-13，项目负责人） |
| S3 | DONE。`run-9a742ef3cab44cee897de4e5bfc51dca`（1 项探针成功） | 闭片构建 `build-db3449ff…`（规格 `e2bf201a…`）。 | 已签认（2026-12-13，项目负责人） |
| S6 | DONE。`run-be8e81e56ac14d4b9e05e1dbd2a7a6a9`（1 项探针成功） | 闭片构建 `build-db3449ff…`（规格 `eb68576c…`）。 | 已签认（2026-12-13，项目负责人） |
| S7 | DONE（V2.1-S1 / `REQ-010@v1`）。`run-a6cf2660…`、`run-b359d7f2…`、`run-752ac41c…`、`run-9a3b0b14…`（4 项探针成功，含 100 页真实 PDF Chromium E2E） | 闭片构建 `build-25ee02a6…`（规格 `636678a6…`，[V2.1-S1 报告](../report/v2.1-s1/pdf-annotations.md)）。 | 待 v2.1 阶段签认 |
| S8 | DONE（V2.1-S2 / `REQ-011@v1`）。`run-ccc2841c…`、`run-2dd366f5…`、`run-0c85a7ea…`、`run-a763b98a…`（4 项探针成功，含 2-worker uvicorn 双浏览器会话实时同步与三档视口 E2E） | 闭片构建 `build-e55be366…`（规格 `3dd70502…`，[V2.1-S2 报告](../report/v2.1-s2/realtime-sync.md)）。 | 待 v2.1 阶段签认 |
| S9 | DONE（V2.1-S3 / `REQ-012@v1`）。`run-526d3bc6…`、`run-67eb9690…`、`run-5a01831d…`、`run-bdafe57e…`（4 项探针成功，含 `0014↔0015` 迁移往返、硬回避抽签、双盲脱敏流与连续队列 E2E） | 闭片构建 `build-91e24253…`（规格 `5adcdeb9…`，[V2.1-S3 报告](../report/v2.1-s3/blind-reviews.md)）。 | 待 v2.1 阶段签认 |
| S10 | DONE（V2.1-S4 / `REQ-013@v1`）。`run-8f70b567…`、`run-8c5cca9c…`、`run-5cce742e…`、`run-fd21cb35…`（4 项探针成功，含多评委共识仲裁、25 列看板/CSV/XLSX 等价导出、4 份真实 PDF 边角修复、自定义评分权重与 Chromium 三档视口 E2E） | 闭片构建 `build-bde8370f…`（规格 `40dfcbd7…`，[V2.1-S4 报告](../report/v2.1-s4/consensus-arbitration-and-parser.md)）。 | 待 v2.1 阶段签认 |

### v2.0 正式签认记录

- **签认结论**：**通过（v2.0 MVP 交付评审通过，转入 v2.1 规划）**
- **签认人与授权时间**：项目负责人（用户本人），2026-12-13 明确授权登记
- **签认依据**：S0～S6 全部 19/19 工程固定分母闭片 DONE；[P3 报告](../report/p3/lifecycle.md)、[P4 回归清点](../report/p4/regression-checklist.md) 与三档视口截图复核通过；2026-12-13 修复远程 CI 样本开关拆分与容器测试路径后，隔离 PostgreSQL 18 + MongoDB 7.0 全量回归 **269 passed / 0 failed / 0 skipped**（`TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1`），模拟无私有 PDF 的 CI 模式 **20 passed / 3 skipped / 0 failed**，缺 MongoDB 负向校验按预期失败；`harness lint --strict` 通过。
- **签认时显式保留的未执行边界**：尚未推送至远端运行 GitHub Actions、尚未执行严格 Docker cgroups `2 vCPU / 4 GiB` 容器限额压测、尚未部署至服务器、尚未开展外部真实课堂试点；原生 PDF 实时批注与多轮盲审抽签按 PRD §14.2 规划至 v2.1（见 [v2.1 规划](../report/v2.1-plan.md)）。

[S0 探针](checks/s0_probe.py)执行七个后端用例和一个 UI 用例。产品流程之外的工程读口包括 `analyzer-subsystem-boundary` 与 `ui-s0-workbench-tokens`。边界探针做了导入检查和文件/IR 输入测试，本次查到的 S0 摘要未单列 204 项完整回归。UI 探针只记录静态预筛，缺正式应用交互和三档视口观察。

[S4 的 REQ-009@v1](../docs/REQUIREMENT.md#req-009-v1) 同时承接存储一致性和工作空间阅读体验。PostgreSQL 指针和 MongoDB 集合的契约由 [DB-002](../docs/DESIGN.md#db-002-v1) 承载，阅读器的 API 与 UI 验证分别落到以下用例。

| 条款 | 用例与历史 run | 探针实测范围与缺口 |
| --- | --- | --- |
| [PR-06](../docs/DESIGN.md#pr-06-v1) | `polyglot-worm-and-nul-lossless` · `run-73d30494e84842da9a90d69f507003db` | 真实公式 PDF 的 45 个 NUL、重复上传复用、回滚无脏指针和孤儿清理。 |
| [API-004](../docs/DESIGN.md#api-004-v1) | `polymorphic-blocks-and-asset-auth` · `run-a2010c5c84d74b398d1e7748cf0de4d8` | 合成富图表 DOCX 与两篇真实 PDF 的多态块、受鉴权资产及越权拒绝。 |
| [ADR-003](../docs/DESIGN.md#adr-003-v1) | `mongo-rejudge-and-aggregation` · `run-ff6bd986372348818af7e19de357c228` | 真实样本及两套规则的等价重判、关系库与文档库统计对账。该 run 只执行一个测试节点。另一历史构建 `build-1fa5107b…` 上，S0 复跑 `run-f0cad56208f24e1fbaab4b0055de463f` 记录八项退出码 3（缺证）；单项 `run-010ad14b155f45bd934f2d3288e5f228` 同样缺证。S4 闭片构建上的完整 v1 回归与 S0 全量复跑仍需独立记录。 |
| [PR-UI-01](../docs/DESIGN.md#pr-ui-01-v1) | `ui-reader-multimodal-blocks` · `run-90c170e3dc3646739725e4b3cc1d1624` | 静态预筛、TypeScript 与 Vite 构建。[S4 探针](checks/s4_probe.py)明确要求另补真实应用浏览器证据，涵盖表格和插图上屏、按页全文、违规联动与三档视口。 |

### 工程依据和旧系统样本

- [IR 存储 POC](../poc/mongo_ir_poc/README.md)用 9 篇真实 PDF 和 1 份生成 DOCX 比较存储方案。[早期 NUL 反例](../poc/mongo_ir_poc/HOST_NUL_REPRO.md)保留 PostgreSQL JSONB 对该样本拒写的原始记录。样本规模、NUL 处理方式和基准重判口径见 POC 本地输出 `results/POC_REPORT.md`。
- [图表渲染 POC](../poc/chart_render_poc/README.md)用 3 篇 PDF 和 1 份生成 DOCX 比较 309 页的块和资产，两库回读一致。本地报告 `results/CHART_POC_REPORT.md` 中，ECharts 样本的未配对候选位于第 55 页，误把正文当题注仍是待核假设。POC 的 GridFS 与正式 ADR 的本地内容寻址资产分别适用各自实现。
- [v1 复用边界](../PRD.md#legacy-analysis)、[原交接的真实样本与已知遗留](../history/HANDOFF-2026-12-06.md#legacy-backlog)保留原生 PDF 阅读、ECharts 和三处盲测记录。S4 的结构化阅读和裁剪回退有上述探针证据，原生 PDF 阅读仍是 PRD 的后续规划。

<a id="pending-scope"></a>

## 单范围绑定与关联验收

[执行工具](script/harness_slice.py)将「范围」作为单个冻结闭包的绑定键，闭片读取该范围的固定用例，其他范围的用例需要显式安排。基本流文字可比当前范围宽。下表记录这种差异，供下次绑定时决定。

| 切片 | 已写入基本流的工作 | 用例实际归属与影响 |
| --- | --- | --- |
| S1 · REQ-006@v1 | 统一任务资料与双轨 Issue | `unified-materials` 归 REQ-004@v1，REQ-006 的两项用例均是 Issue。资料明确在基本流内，按现有范围绑定无法把该用例纳入 S1 闭片分母。 |
| S2 · REQ-007@v1 | 正式交付、连续终评及看板导出 | `secretary-realtime-export` 归 REQ-008@v1。REQ-007 范围只能读到交付与终评两项。 |
| S3 · REQ-008@v1 | 规范升版重判、逾期宽限、统一首页 | `spec-upgrade-rejudge` 归已冻结的 REQ-002@v1。宽限与退回涉及 REQ-007；统一首页涉及 REQ-008，但 REQ-008 现有判据只列看板导出。 |

按交接计划保留 19 项用例及原归属。S1 绑定 REQ-006，关闭后串行执行 S5 / GAP-06 / REQ-004 的 unified-materials。S1 和 S5 均有证据后再汇总 AC-04 至 AC-08。S2、S3 在各自绑定前独立核对上表关联项。新增用例的入口为 harness/checks/collaboration_probe.py，要求显式设置隔离双库，不接受跳过。
