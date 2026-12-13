# 校园论文分析与协作平台 · 交接入口

## Codex / Astra Middle 执行计划 · 2026-12-11

**目标**　完成 PRD v2.0 的三角色教学闭环。先让学生和导师围绕同一篇论文完成一次真实改稿与复核，再接通正式交付、连续终评、教秘汇总和异常恢复。保留现有 React、FastAPI、PostgreSQL 18、MongoDB 7.0、文件资产与分析引擎。范围以 PRD §14.1、§16、§17 为准。

**当前接力点**　2026-12-13 **v2.1 首片 `V2.1-S1`（Harness 切片 `S7` / `GAP-08` / `REQ-010@v1`）已增量冻结并闭片 DONE**（闭片构建 `build-25ee02a6…`，4 项探针 `run-a6cf2660…` / `run-b359d7f2…` / `run-752ac41c…` / `run-9a3b0b14…` 全绿；v2.0 S0～S6 19/19 历史闭片与正式签认原样保留，累计 23/23 工程固定分母 DONE，迁移头保持 `0014_grace_and_task_audit`）。完成 `HEAD`/`GET /source-pdf` 鉴权分片流（`206 Partial Content`）、零迁移双模 `pdf_bbox` 锚点校验与自动违规 `normalized_bbox` 透传，以及前端 `pdfjs-dist` 虚拟化批注画布（100 页真实 PDF 首屏 `362.8 ms`、仅挂载 `3～7` 个 Canvas、JS 堆内存 `32.6～41.8 MB`、三档视口 6 张截图零横向溢出、`prescreen` 0 hard / 0 slop / 0 advisory）。隔离 PG 18 + MongoDB 7.0 全量回归 **272 passed / 0 failed / 0 skipped**（`TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1`），实测报告落盘于 [V2.1-S1 报告](report/v2.1-s1/pdf-annotations.md)。`V2.1-S1` 已按敏感路径整理为本地原子提交；**未推送、未部署、未执行严格 cgroups 2 vCPU / 4 GiB 容器压测**；`poc/`（19 个文件）保持未跟踪。下一切片为 **`V2.1-S2`（工作空间 SSE + PostgreSQL `LISTEN/NOTIFY` 实时同步）**。

**接手须知**

- 原始 S4 候选已单独保存为 0301e28，构建指纹与接手时一致。poc/ 的 19 个未跟踪文件按用户要求保持原样。临时应用及一次性双库均已停，按 P4 重建。不要按历史绑定的 HEAD 重置工作区。
- 用户确认适用班级不唯一时由教秘指定，已有独立评审人保留。教秘核验学生与导师身份并签发设置码，教秘账号由本机管理员办理。首次开通操作见 P0 记录。
- P0.1 至 P0.4 已执行，下文保留最初任务与失败描述供复核。已取消备用流数量限制及按流程数推导用例数的约束，保留格式、WIP、冻结范围与逐项证据校验。S0、S4、S1、S5、S2、S3、S6 均已串行 DONE，全量 19/19 工程固定分母已闭片；当前无活动切片。勿按旧回退点重置工作区。
- v2.0 已于 2026-12-13 获项目负责人（用户本人）正式签认通过，签认记录已落盘于 [验收追溯](harness/VERIFICATION_MAP.md) 与 [P4 回归清点](report/p4/regression-checklist.md)。P3.1 正式升版、P3.2 宽限审计、P3.3 统一待办首页与学生端独立 DOCX 辅助入口均已开发并在隔离双库与真实 Chromium 实测通过；历史测试通过数字不替代新候选回归。

**本次暂停的恢复细节**

- v2.0 与 V2.1-S1 本地提交记录：CI 开关拆分与容器路径修复 `d266351`、v2.0 正式签认与 v2.1 规划 `fe47330`、`REQ-010@v1` 增量冻结 `b824c02`，以及本轮 `S7`（`V2.1-S1`）按敏感路径拆分的引擎/后端/前端/闭片证据提交。详细实测记录见 [V2.1-S1 报告](report/v2.1-s1/pdf-annotations.md) 与 [100 页 PDF 基线指标](report/v2.1-s1/e2e-metrics.json)。
- 当前无运行中的临时应用（uvicorn/Vite）与一次性 PostgreSQL 18（`paper_v21_s1_pg18` 已停删），仅保留 `poc/` 未跟踪；一次性 `paper_s3_mongo7` 容器（`127.0.0.1:57019`）仍在运行，可供 `V2.1-S2` 复测复用或执行 `docker stop paper_s3_mongo7` 清理。
- 待人工确认与下一步：
  1. 基于已确认的 `D-08`（SSE + PostgreSQL `LISTEN/NOTIFY`）与 [v2.1 规划](report/v2.1-plan.md)，在 `docs/` 起草 **`V2.1-S2`（工作空间实时同步通道 `GET /api/v2/workspaces/{workspace_id}/events/stream`、`Last-Event-ID` 断线重连与多 worker 广播）** 标准条款与契约草案并提交冻结确认卡，获确认后增量冻结并绑定 `S8`（`GAP-09`）串行实施；
  2. 后续按 `D-11` 推进 `V2.1-S3`（`0015_blind_review_rounds` 多轮盲审抽签与双盲脱敏队列）与 `V2.1-S4`（多评委聚合仲裁、看板导出扩展与解析增强）；
  3. 推送/远程 CI 复核、严格 Docker cgroups `2 vCPU / 4 GiB` 容器限额压测与部署均待用户另行明确授权；保持 S0～S7 历史闭片证据与 `poc/` 原样。

**可直接发给下一次会话**

> 按根目录 HANDOFF.md 与 report/v2.1-plan.md 接手 v2.1 第二片（`V2.1-S2` 工作空间实时同步：SSE + PostgreSQL `LISTEN/NOTIFY`）推进。先复核当前状态（仓库路径 `/Users/artechphy/Documents/作业/大三上/高级数据库开发/论文分析系统`，分支 `feat/s0-platform-core`，S0～S7 共 23/23 工程固定分母 DONE，其中 `V2.1-S1`/`S7` 已闭片且 272/272 隔离双库实测通过，迁移头 `0014_grace_and_task_audit`，保留 `poc/` 未跟踪）及 `harness status` / `harness lint --strict`。`D-08`～`D-11` 均已按方案 A 确认（`D-08` SSE + PG `LISTEN/NOTIFY`、`D-09` 严格脱敏 + 学生盲审提交前自查清单、`D-10` 结论不一致或可选加权分差阈值触发仲裁、`D-11` 先 S1/S2 再 S3/S4）。下一步直接在 `docs/` 起草 `V2.1-S2`（`REQ-011@v1`）的需求/流程/API 与事件契约草案并提交冻结确认卡，获确认后增量冻结并经 Harness 绑定 `S8`（`GAP-09`）串行实施。保持历史闭片证据与 `poc/` 未跟踪，未经授权不推送、不部署。

## 从哪里接手

- [PRD](PRD.md)维护产品边界、验收口径和 D-01 至 D-07 的确认结论。
- [标准索引](docs/INDEX.md)列出现行条款、状态、验收读口和机器契约。
- [切片表](harness/TASK_SEQUENCE.md)维护进度。[验收追溯](harness/VERIFICATION_MAP.md)连接产品场景、工程用例、蓝图交互、闭片运行及签认状态。
- [三角色原型](prototype/index.html)、[截图索引](report/screenshots-index.md)和[蓝图清单](handoff/acceptance-checklist.json)提供界面与交互依据。

## 执行与恢复约定

- 一次只推进一个活动切片。下文 P0、P1、P2、P3、P4 是工作顺序，子编号供会话续接。仓库切片 ID、状态与历史以切片表为准。首次只读本页和当前任务引用的文件，按需再查 [业务流](docs/FLOW.md)、[模块写权](docs/ARCHITECTURE.md)和[判据](docs/CRITERIA.md)。
- **用户已取消备用流数量要求。** 按业务风险选择反例，允许一个用例验证多个行为，也允许多个用例验证同一行为。已有损坏文件、越权、乱序、重交等真实风险继续覆盖。不要凑数、删反例或用流程条数推导验收用例数。
- 每项先留失败证据，再实现最小完整路径，最后从正式入口复测。前后端、迁移、契约和回归按实际变更一起交付。涉及敏感路径时按 [审查约定](harness/REVIEW.md)拆分变更，执行前核实当次 Git 授权。不要混入原有未提交改动。
- 中断或交接时更新本页的“当前接力点”，用一行写明任务编号、候选版本、通过/失败/阻塞/未验证、证据路径和下一步。切片运行及闭片记录由 Harness 维护。实现、测试、真实使用和用户签认分别报告。

## P0 · 先稳定现有应用

### P0.1 核对候选和测试环境

从仓库根目录执行以下只读检查。有活动切片时先辨认其范围，避免覆盖他人工作。无活动切片时，P0 作为已交付候选的修复工作单独留证，保留 S0/S4 的历史 DONE 记录。进入 S1 前完成 P0.4。

```sh
git status --short --branch --untracked-files=all
git rev-parse HEAD
git diff --stat
git diff --cached --stat
harness/script/harness status --json
harness/script/harness lint --strict --json
```

2026-12-11 本地观察为 `feat/s0-platform-core`、HEAD `d016fb4`、34 个已修改文件和 31 个未跟踪文件。S0、S4 账面 DONE，无活动切片。S4 仍含未跟踪的 0005 迁移、MongoDB 存储、渲染和测试代码。当前候选 `build-055b1c10…` 与[闭片构建](harness/VERIFICATION_MAP.md#closure-evidence) `build-95b42e78…` 不同。先清点并保全候选，勿清理、重置、切回 main 或只复制 HEAD。核实差异后再确定修复基线。

上次独立检查使用隔离双库，后端 241 通过、0 跳过，TypeScript 和 Vite 构建通过。正式 Chromium 跑通导师建班、教秘发布、学生入班认领、上传含合并表和图片的 DOCX、正文与违规联动、导师查阅，以及真实 88 页 PDF 的末页和插图。该次抽测留下两项失败，见 P0.2、P0.3。临时服务已停，需按下文复跑，历史数字不作新版本通过证明。

### P0.2 修复平板空白并补正式浏览器回归

1. 在 [工作台样式](frontend/src/styles/workspace.css) 和 [应用布局](frontend/src/App.tsx) 复核导航侧栏隐藏后的网格列。旧版实测 760、768、1024、1080px 下 `.ws-main` 宽度为 0，759、1081px 恢复。先用可重复运行的浏览器测试保留失败，再调整列布局。
2. 用正式前端、真实 API、隔离账号验证 390×844、768×1024、1440×900，并检查上述断点两侧。对学生、导师、教秘首页断言主区尺寸、可见文本、核心按钮可点击、无水平裁切。检查阅读器收展检查器后正文仍可达。
3. 学生完成认领、上传、等候分析、翻页、查看表格与已解码图片、双向定位，导师可查阅。保存修复前后截图、尺寸与操作结果。只检查页面无横向滚动会漏掉空白页。

### P0.3 补齐入驻与指导关系

- 从 [班级路由](backend/app/modules/auth/router.py)、[任务匹配](backend/app/modules/tasks/router.py) 和 [工作空间认领](backend/app/modules/workspaces/router.py) 入手。复现“未入班认领公开任务 → 加入唯一适用班级 → 双方刷新”。原工作空间的班级、导师、评审人仍为空，导师看不到论文。
- 同时覆盖邀请码加入和名单导入。唯一匹配时让未分配工作空间获得正确归属，重复事件保持幂等。验证先入班后认领、非适用班级、换班与历史记录保护。多班级均适用或已有明确评审人时，先核对分配政策。缺少依据时保留待分配状态并提请确认，禁止按查询顺序让导师获得草稿访问权。
- 核对 [账号初始化](backend/app/db/seed.py) 与导入新账号后的首次登录。补齐本地账号开通、首次设置或重置密码、邀请码重置和移出成员。验证新导入学生无需演示账号即可登录，旧邀请码失效，非负责导师不能读取草稿。凭据、令牌和真实论文不得进入日志或提交。

### P0.4 在进入 S1 前解决验收范围

执行时先核对 [切片脚本](harness/script/harness_slice.py) 的 `flows()` 与 `close`、切片表和审查约定。当前版本仍限制备用流上限，并按流程条数校验用例数。将这两处旧数量约束及文档表述一并独立修正，保留格式、WIP、冻结范围、逐项证据与失败拦截。隔离测试应证明超过旧上限的有效场景可登记，缺任一必验用例证据仍不能关闭。不要改写历史闭片事件。

建议保留现有 19 项判据的原始归属，按下表分别落实[跨范围用例](harness/VERIFICATION_MAP.md#pending-scope)。每个阶段开始前核对依赖、草案、模块路径和探针，按仓库标准流程冻结后再绑定。若单范围无法覆盖，单独登记对应范围的关联验收任务并串行执行。主切片关闭后仍须核对关联结果。

| 阶段 | 主范围 | 需单列的关联验证 |
| --- | --- | --- |
| S1 | REQ-006 | REQ-004 的 `unified-materials`，对应 AC-04 |
| S2 | REQ-007 | REQ-008 的 `secretary-realtime-export`，对应 AC-11 |
| S3 | REQ-008 | REQ-002 的 `spec-upgrade-rejudge`，以及 REQ-007 宽限、退回重交和 REQ-008 三角色待办的补充场景 |

现有 [探针配置](harness/config.json) 主要覆盖 S0/S4。新增用例时注册实际执行入口。仅对 RUNNING 范围执行已注册且属于该范围的 `check`，跨范围回归单独留证。S0/S4 候选复测保留独立结果，不把旧 run 改绑到新构建。正式闭片需同一切片、范围、构建、规格下的完整有效证据。

## P1 · S1 完成一轮真实师生协作

| 顺序 | 实现任务 | 可观察的完成条件 |
| --- | --- | --- |
| P1.1 | 区分上传版本、规范快照、分析运行、正式交付。核对 [关系模型](backend/app/db/models.py)、[分析写入和清理](backend/app/modules/workspaces/analysis.py)、[文档产物](backend/app/db/mongo_store.py)。优先复用 CheckRun，按运行保存不可变结果，兼容旧指针。 | 同一原件按两套规范重判，论文版本数不增加。两次结果、依据和产物均可回读。重复执行不重复写，旧运行晚完成不覆盖当前结果，清理不删除历史引用。分别对账 DOCX、PDF 的两库统计。 |
| P1.2 | 补全任务配置与统一资料页。接通规则调参、模板附件、导师选题建议、双截止、准入策略、固定评审表、资料变更提示及历史。 | 教秘配置发布、导师更新建议、学生在同一任务查看并下载。无资格用户不可读附件，更新不改原依据。 |
| P1.3 | 在 `backend/app/modules/issues` 落地自动 Issue、定位依据和状态历史。复用 [规则聚合器](backend/app/revisions/consolidator.py)，按工作空间和规则归并，单点仅在可可靠匹配时沿用身份。 | 违规 → 同稿复检 → 修复 → 复现，原 Issue 依次更新、关闭、重开，可查验证版本。插入段落导致定位不确定时显示待确认。损坏文件、跳过规则、重复回调和乱序完成均不误关。 |
| P1.4 | 导师从 [正式阅读器](frontend/src/components/WorkspaceReaderView.tsx) 建定位 Issue，接通评论、申请复核、导师关闭与重开、双轨筛选和回到原文。 | 两个独立登录会话完成一轮。导师未回复时学生能继续改稿复检，自动问题未清零时导师能指导。学生关闭人工问题被拒绝，同班其他学生、非负责导师和教秘不能读取私密讨论。 |

**首次协作验收**　用一个新任务从建班开始，学生下载资料、上传 v1，导师提出人工问题，学生回复并上传 v2，系统给出自动问题验证依据，导师复核关闭。刷新双方页面，核对同一工作空间的版本、评论与状态历史。覆盖 AC-01～08 和 AC-12、13 的相关分支。

## P2 · S2 正式交付、连续终评和汇总

1. **P2.1 正式交付。** 在 `backend/app/modules/reviews` 实现提交确认与不可变交付序号。按 D-01 默认软约束，展示原件、版本、未解决 Error 和人工 Issue 数，冻结分析运行、规范、问题摘要与评审依据。验证双击提交、截止边界、后续草稿、允许重交时的旧快照及已有评审草稿保护。
2. **P2.2 导师队列。** 按 D-04 默认导师兼任终评，保留独立评审人。实现固定评分表、评语自动暂存、刷新恢复、明确提交结论及一键进入下一篇。至少两篇实测，验证草稿不发布、队列不串稿、自动通过不触发终评、学生可见本人已发布结论。
3. **P2.3 教秘汇总。** 用同一查询口径生成认领、未交、提交、合规、终评进度及结论，支持筛选和 CSV/Excel 导出。对照数据库、页面和导出文件逐行核验。教秘不得修改终评或读取未提交原稿。覆盖 AC-09～11 及 AC-12、13 的相关分支。

## P3 · S3 逆向流程和三角色首页

1. **P3.1 规范升版。** 按 D-05 发布新快照，展示差异，对未交稿复用 IR 单篇或批量重判，更新自动 Issue。已提交与已终评记录可按旧依据复查。现有 DOCX 重新分析会新建版本，不能替代此流程。
2. **P3.2 宽限与退回。** 补齐延期、归档、按人宽限、逾期标记与审计。验证过期默认拒绝、授权只对指定学生生效、退回保留旧结论、重交产生新序号并重新入队。换导师时复测现行权限与历史归属。
3. **P3.3 办事入口。** 按真实记录生成学生、导师、教秘待办，替换固定终评文案。按 D-03 保留学生 DOCX 独立辅助入口，核对授权和版本隔离。用蓝图检查交互，用正式应用逐项验证 EX-01～08、AC-12、AC-13。原生 PDF 阅读器和盲审留在 v2.1。

## P4 · 回归、交付与签认

**复跑入口**　创建一次性 PostgreSQL 18 和 MongoDB 7.0 实例。隔离设置 `DATABASE_URL`、`TEST_DATABASE_URL`、`MONGO_URL`、`TEST_MONGO_URL`、`MONGO_DB` 及临时 `STORAGE_DIR`、`REVISIONS_DIR`、`RENDER_ASSETS_DIR`。浏览器应用与 pytest 分库。尤其注意 [S4 夹具](backend/tests/test_s4_polyglot_mongo_render.py)会清空指定测试集合，禁止连接共享或生产实例。确认 `input/pdf/` 中三份真实样本可读。

**P0.2 启动方式**　在隔离的本机演示环境中注入临时 `S0_DEMO_PASSWORD`，不要输出其值。确认应用连接指向临时库后，在根目录的两个终端分别运行下列命令。登录凭据由测试进程从环境读取。首个浏览器回归从学生登录、任务列表、工作空间开始。

```sh
# 终端 A，独立应用库
(
  cd backend || exit 1
  export APP_ENV=test SEED_DEMO_ACCOUNTS=true
  .venv/bin/python -m alembic upgrade head &&
  .venv/bin/python -m app.db.seed &&
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
)

# 终端 B，Vite 将 /api 转发至 8000
pnpm --dir frontend dev --host 127.0.0.1 --strictPort
```

从 `http://127.0.0.1:5173/` 操作正式应用。对照 `/api/v1/health` 中的 `database` 和 `mongodb` 均为 `connected`。沿用 [演示账号定义](backend/app/db/seed.py)，分别建立导师、教秘、学生的独立浏览器上下文。新增并保留可复跑的 Playwright 测试、截图和断言。原型采集脚本会重建 `handoff/`，正式证据另存。

**阶段回归**　从根目录另开测试进程，关闭演示初始化，确认应用和测试连接均已切到专用回归环境，再运行以下命令。缺少依赖、样本或跳过必验项时单列缺口。

```sh
TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1 backend/.venv/bin/python -m pytest -q -ra backend/tests
pnpm --dir frontend build
git diff --check
harness/script/harness lint --strict --json
```

- 核对 [CI](.github/workflows/ci.yml)、[部署流水线](.github/workflows/deploy.yml) 与 [健康检查](deploy/deploy.sh)。补齐双库验证、样本可用性检查、迁移和恢复演练。缺真实样本时标缺证，禁止把论文原件随仓库公开。单独记录本地、远程 CI 和部署状态。
- 按 PRD §11.3 在接近 2 vCPU / 4 GiB 的隔离环境验证常见论文上限与 20～50 人并发活跃场景，记录耗时、失败、资源峰值和其他请求可用性。按 §16.2 走完学生改稿交付、导师连续评审 5 篇、教秘发布至导出，实测七项易用性指标。
- 最终按 [验收追溯](harness/VERIFICATION_MAP.md) 逐项列出 AC-01～13、原有 19 项工程判据和新增反例的结果。记录候选、环境、命令、证据位置及未覆盖项。未获授权评审者签认时明确标记待签认。

## 历史入口

[2026-12-06 交接快照](history/HANDOFF-2026-12-06.md)保留 v2 蓝图定稿、历史启动方案、v1 复用条件和解析反例。v1 技术规格保留在 [SPEC](SPEC.md) 与 [Phase 5 规格](PHASE5_SPEC.md)。
