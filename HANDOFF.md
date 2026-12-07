# 校园论文分析与协作平台 · 项目交接文档（HANDOFF）

> 更新时间：2026-12-06  
> 工作区路径：`/Users/artechphy/Documents/作业/大三上/高级数据库开发/论文分析系统`  
> 当前分支：`main`（HEAD `dd09a67`；文档、标准层、Harness、蓝图原型与导出资产尚未提交 Git，**零 `backend/` / `frontend/` / `deploy/` 业务代码修改**）  
> 交接对象：下一轮 **Orchestrator**（用于补齐 `S0` 后端/领域 SDD 契约、执行 `docs/` S0 冻结，并经 `harness-sync` + `agy-coder` 进入正式工程重构）

---

## 1. 当前阶段目标与边界

本项目正从 **v1「个人/批量论文格式合规性分析工作台」** 升级为 **v2「校园论文分析与协作平台」**（面向学生、导师、教秘三角色，以论文任务、班级、论文工作空间、统一 Issue 与连续终评组织教学协作；原 v1 分析引擎下沉为内聚验证子系统）。

当前进度节点：
- **已完成（本轮闭环）**：
  1. **前端 L0–L3 主导设计哲学定调并落盘**：按 `agent-engineering` 协议完成场景心智（L0）、4 条带放弃代价的可证伪取舍公理（L1）、五轴信息密度标定（`7 / 8 / 2 / Restrained / 2`）与 3 秒眼动读序（L2）、OKLCH 语义令牌规划（L3）及 `PR-UI-01@v1` / [frontend-v1.json](./docs/contracts/ui/frontend-v1.json)，写入 [DESIGN.md](./docs/DESIGN.md)（保持 `draft` 待 S0 统一冻结）。
  2. **三角色 Notion 桌面工作台原型重构并获用户确认**：先以「学生 DOCX 结构化原文 + 双轨批注对照」样张页（[prototype/sample/](./prototype/sample/index.html)）对齐视觉层次与图标密度，确认后铺开完整三角色交互原型（[prototype/](./prototype/index.html)），覆盖学生（待办 / 原文与批注对照 / 任务资料）、导师（待办进度 / 连续终评专注三栏）、教秘（任务实时看板 / 规范配置与快照）。
  3. **`blueprint-handoff` 确定性蓝图采集、校验与报告导出全绿**：建成 `specs/` 单一事实源、Playwright 多状态纯净采集流水线、`PR-01`/`PR-06`/`PR-07` 校验器，产出纯机器交接包 `handoff/`（16 态纯净 PNG + `manifest.json` + 21/21 实测 `acceptance-checklist.json`）与同源报告资产 `report/`（XMind 导图 + 截图索引）。
- **本轮严守边界**：
  - 未修改 `backend/`、`frontend/`、`deploy/` 下任何业务代码；
  - `docs/` 全部条款仍为 `draft`，尚未执行 `standard freeze`；
  - `harness/` 尚无 `RUNNING` 切片（`active: null`）；
  - `handoff/` 保持纯机器契约与图片资产目录，未混入自然语言笔记。

---

## 2. 仓库核心资产与实测交付物总览

### 2.1 本轮新增/更新目录清单

| 路径 | 职责与状态 | 关键内容 |
| :--- | :--- | :--- |
| [PRD.md](./PRD.md) | 顶层产品真源 | v2.0 完整产品需求文档（18 章），含五阶段流程、8 类逆向异常、旧系统 16 项能力映射与已确认决策 `D-01`~`D-07` |
| `docs/`（全 `draft`） | `agent-engineering v1.0` 标准层 | [INDEX.md](./docs/INDEX.md)、[ARCHITECTURE.md](./docs/ARCHITECTURE.md)（6 个逻辑模块）、[REQUIREMENT.md](./docs/REQUIREMENT.md)（`REQ-001`~`008` / `BR-001` / `CON-001` / `NFR-001`）、[FLOW.md](./docs/FLOW.md)（`FLOW-001`~`005`）、[DESIGN.md](./docs/DESIGN.md)（完整 L0–L3 前端哲学 + `ADR-001`~`002` + `PR-01`~`04` + `PR-UI-01@v1`）、[CRITERIA.md](./docs/CRITERIA.md)（12 行业务固定分母）、[frontend-v1.json](./docs/contracts/ui/frontend-v1.json)、[standard.lock.json](./docs/standard.lock.json) |
| `specs/` | `blueprint-handoff` 单一事实源 | [ia-routes.json](./specs/ia-routes.json)（3 端 · 7 页 · 16 态 · 21 项固定交互分母）、[design-tokens.json](./specs/design-tokens.json)（OKLCH/sRGB 色板与断点）、[flows.json](./specs/flows.json)（双轨状态机、软约束默认参数与种子人物） |
| `prototype/` | 定稿三角色 Notion 桌面工作台原型 | [index.html](./prototype/index.html)（`[data-capture-root]` 物理隔离）、[tokens.css](./prototype/styles/tokens.css)（由 `sync-tokens.mjs` 自动同步）、[workspace.css](./prototype/styles/workspace.css)、[app.js](./prototype/app.js)、[icons.js](./prototype/icons.js)、[seed.js](./prototype/data/seed.js)；`prototype/sample/` 为前期定调独立样张（已从 `computeBuildId()` 排除） |
| `scripts/` | 蓝图同步、采集、校验与导出脚本 | [meta.mjs](./scripts/meta.mjs)（内容寻址 `build_id` / `spec_rev`，不混入 `git HEAD`）、[sync-tokens.mjs](./scripts/sync-tokens.mjs)、[capture.py](./scripts/capture.py)、[check-pr01.mjs](./scripts/check-pr01.mjs)、[check-pr06.mjs](./scripts/check-pr06.mjs)、[check_pr07.py](./scripts/check_pr07.py)、[export-report-assets.mjs](./scripts/export-report-assets.mjs) |
| `handoff/` | 纯机器契约与截图包 | [manifest.json](./handoff/manifest.json)（`build_id=build-552ec7b950d5` · `spec_rev=6dc9d576f293ebe2`）、[acceptance-checklist.json](./handoff/acceptance-checklist.json)（21/21 覆盖率 100%）、`screenshots/`（16 张 `1440×900` 纯净 PNG）、`assets/favicon.svg` |
| `report/` | 同源汇报与 XMind 导出资产 | [ia-mindmap.md](./report/ia-mindmap.md)（可直接导入 XMind）、[screenshots-index.md](./report/screenshots-index.md)（分模块覆盖率汇总 + 全量 16 态截图明细） |
| `harness/` | `project-harness v3.0 Lite` | [config.json](./harness/config.json)、[TASK_SEQUENCE.md](./harness/TASK_SEQUENCE.md)（`GAP-01`~`GAP-04` 与 `S0`~`S3` 全 `OPEN`）、[progress-log.md](./harness/progress-log.md)、[REVIEW.md](./harness/REVIEW.md)、[INDEX.md](./harness/INDEX.md) |

### 2.2 已确认的 7 项核心产品决策（`D-01`~`D-07`）

| 编号 | 决策主题 | 已确认口径 |
| :--- | :--- | :--- |
| **D-01** | 正式提交准入与逾期策略 | 任务可配置软约束：默认允许带未关闭 Issue 提交并在快照中如实记录；逾期默认禁止，教秘可按人授宽限并打「逾期」标记 |
| **D-02** | 最终评审退回重交 | 支持单层退回重交（通过 / 退回修改 / 不通过），保留历史记录，重交后自动回到导师终评队列 |
| **D-03** | 旧 Phase 5 在线 DOCX 修订工作台 | 保留为学生端 `.docx` 独立辅助工具，不绑进 MVP 协作主干 |
| **D-04** | 指导老师与最终评审老师关系 | MVP 默认由班级导师兼任终评，数据模型预留独立 `reviewer` 字段支撑二期盲审/交叉评审 |
| **D-05** | 规范发布后变更策略 | 任务发布冻结不可变规范快照；教秘修改生成新版本，历史提交保留原依据，未提交工作空间可复用 `parsed_ir` 免重传重判 |
| **D-06** | 首期认证与人员入驻 | 平台本地账号 + 班级邀请码 / CSV 名单导入（不对接学校 CAS 与教务系统） |
| **D-07** | 前端视觉题材与已拍板设计基线 | `saas-editorial-workspace`（**Notion 桌面三栏工作台气质**：温润石膏左树栏 × 纯白居中论文画布 × 柔暖右检查器轨 × 墨黑唯一主 CTA × 图标优先单行顶栏，详见第 3 节） |

---

## 3. 已拍板的前端设计基线与反例约束（供 `frontend/src/` 重构直接承接）

本轮用户已确认 [prototype/](./prototype/index.html) 与 [DESIGN.md](./docs/DESIGN.md) 中的最终前端设计基线，后续在 `frontend/src/`（React + Vite + pnpm）实施时必须严格继承，不得退回旧版 v1 或早期平庸表格感：

1. **Notion 桌面三栏层次（`100dvh` 独立滚动）**：
   - 左栏 `236px` 温润石膏（`#F7F6F3` / `oklch(0.973 0.0041 91.4)`），图标树状导航 + 版本链 + 文档大纲，支持一键折叠；导师进入「连续终评」时左栏自动切换为待评队列（返回按钮回待办），彻底杜绝四栏挤压。
   - 中栏纯白沉浸式主画布（`#FFFFFF`），顶部仅保留 **1 条 `44px` 单行标题栏**（严禁 4 层横条堆叠），正文区采用宋体衬线排印（`max-width: 780px`、行高 `1.82`）搭配学术三线表与行内柔和双轨高亮 + 左侧 `2px` 轻锚线 + 右侧图标锚点。
   - 右栏 `368px` 柔暖检查器轨（`#FBFBF9` / `oklch(0.988 0.0024 91.4)`），学生端承接与正文双向联动的双轨批注卡（仅当前聚焦卡微浮，常规容器嵌套 `≤ 1` 无盒中盒），导师端承接 4 维度分段评分表与粘性底部「保存并进入下一篇」。
2. **图标优先与零说教文案**：次要动作收口为 `28px` 线性 SVG 图标或原生 `[popover]` / `<dialog>`；每屏仅设 1 个墨黑（`#1C1B18`）实心主 CTA；严禁把 PRD 口径写成界面说教标语，严禁泄露内部编号（`UX-*`、`D-0*`、`REQ-*` 等）。
3. **色彩无障碍实测底线**：全部前景色在全表面满足 WCAG AA（`≥ 4.5:1`），其中 `--status-warn` 已由 `#A8550B`（`L1` 上仅 `4.49:1`）修正为 `oklch(0.516 0.1269 53.4)`（`#9E4F08`，`L1` 上 `4.98:1`）；自动检测（靛蓝 `#3D4CB8`）与导师指导（黛青 `#136F63`）语义色独立于选中态，且视觉与文案严格隔离「自动格式检测（辅助）」与「导师最终评审（正式）」。
4. **现代原生原语与真响应式**：先查 `modern-web-guidance`，优先原生 `<dialog closedby="any">`、`[popover]`、`@container`、标准细滚动条与降级方案；禁用 `100vw` 与组件散落裸色，三档视口（`390×844` / `768×1024` / `1440×900`）零横向溢出。

---

## 4. 当前已实测通过的健康与蓝图校验基线（2026-12-06）

| 检查项 | 执行命令 | 实测结果 |
| :--- | :--- | :--- |
| **标准层索引与校验** | `standard_cli.py index --workspace . --apply` & `lint` | `index: ok` · `lint: ok`（已派生 `docs/contracts/ui/frontend-v1.json`） |
| **Harness 严格自检** | `./harness/script/harness lint --strict` | `ok: true, errors: [], warnings: []`（`layout: lite, active: null`） |
| **前端反 Slop / Token 预筛** | `standard_cli.py prescreen --workspace . --style saas-editorial-workspace --scan-root prototype` | `exit_code: 0`（`hard: 0, slop: 0, advisory: 0`） |
| **蓝图多态纯净采集** | `python3 scripts/capture.py` | `16` 态 PNG · `21/21` 交互 100% 实测通过 · `demo_shell_count = 0` |
| **PR-01 交接包完整性** | `node scripts/check-pr01.mjs` | `ok: true, exit_code: 0, checked_states: 16` |
| **PR-06 构建与契约绑定** | `node scripts/check-pr06.mjs` | `ok: true, exit_code: 0`（`build-552ec7b950d5` / `6dc9d576f293ebe2`） |
| **PR-07 三档视口零溢出** | `python3 scripts/check_pr07.py` | `ok: true, exit_code: 0, passed: 21/21, failures: []` |
| **同源报告资产导出** | `node scripts/export-report-assets.mjs` | `ok: true`（导出 `report/ia-mindmap.md` 与 `report/screenshots-index.md`） |
| **导出 PNG 人工视觉抽检** | `read_file` 抽检 5 张代表图（含解析失败、评分暂存、逾期宽限弹窗） | 无 Toast 遮挡、无顶栏折行、无文字重叠、无按钮裁切 |
| **v1 后端自动化回归** | `backend/.venv/bin/pytest -q` | **204 passed, 0 failed**（前序核验基线，本轮未改动 `backend/`） |

---

## 5. 下一轮 Orchestrator 推荐首轮动作

1. **先读真源（两跳定位，避免全量扫库）**：[docs/INDEX.md](./docs/INDEX.md) → [docs/DESIGN.md](./docs/DESIGN.md) → [harness/TASK_SEQUENCE.md](./harness/TASK_SEQUENCE.md) → [report/screenshots-index.md](./report/screenshots-index.md)。
2. **可选：整理一次干净的基线 Commit**：当前工作区已完整沉淀 v2 PRD、标准层草案、Harness Lite、定稿原型与蓝图交接包（`PR-06` 为纯内容寻址，提交后仍持续通过），建议先按用户意愿决定是否做一笔基线提交再开 `S0` 开发。
3. **补齐 `S0` 后端与领域契约并冻结（`ae-bootstrap`）**：
   - 在 [docs/DESIGN.md](./docs/DESIGN.md) 补齐 `S0` 切片所需的 `API` / `DB` / `DTO` 机器契约（重点：账号与班级关系、不可变规范快照与解除 `degree_level`/福师大校验硬编码、个人工作空间与连续版本链、单篇异步分析与全链路鉴权）；
   - 如需将前端 `PR-UI-01@v1` 纳入验收固定分母，同步在 [docs/CRITERIA.md](./docs/CRITERIA.md) 补充 UI 验收行；
   - 向用户展示 **S0 冻结确认卡**，确认后运行 `standard_cli.py freeze --workspace . --slice S0 --apply` 增量冻结 `S0` 最小闭包（其余切片继续留 `draft`）。
4. **启动 `S0` 垂直切片工程实现（`harness-sync` + `agy-coder`）**：
   - 经 `harness-sync` 认领 `GAP-01`（`S0`），保持 `wip_limit = 1`；
   - 后端业务代码、迁移、API、规则引擎解耦与回归单测委托 `agy-coder` 双会话（`impl` + detached worktree `audit`）；
   - 前端在 `frontend/src/`（React + Vite + pnpm）按已拍板的 `specs/design-tokens.json`、`docs/DESIGN.md` 与 `handoff/` 视觉蓝图逐步替换为正式页面，接入真实 API。

---

## 6. v1 论文分析子系统保留基线、已知遗留与常用命令

### 6.1 高价值可复用后端资产（实测 204 passed）

| 模块路径 | 复用判断 | 关键约束（已在 `PRD.md` 第 13 节核实） |
| :--- | :--- | :--- |
| `backend/app/parsers/` + `schemas/ir.py` | 直接复用 | 覆盖 `.docx`/`.pdf` 双解析；Dev 4 篇 + Holdout 3 篇真实知网硕士论文（`上官慧华`/`王飞扬`/`卢诗谕`/`吴立钊`/`刘紫玲`/`陈诚`/`谢琳璇`）5 项不变量违例全为 0，Dev Golden 43/44；暂不支持全英文论文正文 |
| `backend/app/engine/{evaluator,rules_catalog,utils}.py` | 复用 + 封装 | `evaluate()` 已与 DB 完全解耦；固定 21 条规则代码；需在 S0 解除 `degree_level IN ('master','doctor','general')` 及 `FJNU_RULES_BY_CODE` 校验硬编码，并为任务增加不可变规范快照 |
| `backend/app/revisions/consolidator.py` | 抽离复用 | 已实现 `global` / `cluster` / `point` 规则书聚合，可直接作为 v2 自动纠错 Issue 聚合底座（规避单篇论文 36–375 条原始报错刷屏） |
| `backend/app/services/paper_service.py` | 复用 + 扩展 | SHA-256 原子硬链去重落盘可直接复用；需在外层补工作空间与连续版本链元数据 |
| `backend/app/revisions/{incremental,docx_fixer,latex_annotator}.py` | 隔离保留（D-03） | 保留为学生端 `.docx` 独立辅助工具，不绑进 MVP 主干；注意 `docx_fixer.py:108` 硬编码了福师大偶数页页眉，且 LibreOffice + XeLaTeX 占后端镜像约 2.2 GiB |

### 6.2 v1 分析引擎已知遗留待办（归属 v2.1 深化，不阻塞 v2.0 MVP）

- **P0-1 内嵌原生 PDF 阅读器**：MVP 阶段以 `parsed_ir` 结构化正文预览 + 页码/章节定位 + 原件下载保底，二期再补 `pdfjs-dist` + `bbox` 原生 PDF Overlay。
- **P0-2 ECharts 图片识别与图表预览**：如 `input/pdf/基于ECharts的海洋数据可视化平台设计_刘紫玲.pdf` 中部分 ECharts 导出图存在漏检/边界异常。
- **P1 3 处盲测小边角**：`谢琳璇.pdf` p.32 `^表` 正文误命中无数字题注、`陈诚.pdf` p.33 下置表题三线表漏最底行、`吴立钊.pdf` p.10 流程图顶行短标签误报。

### 6.3 常用一键命令速查

```bash
# 1. 本地预览已拍板的三角色交互原型（含角色切换条；带 ?capture=1 进入纯净模式）
python3 -m http.server 4173 --directory prototype --bind 127.0.0.1

# 2. 复跑全量蓝图流水线（同步 Token -> Playwright 采集 -> PR-01/06/07 -> 导出 report/）
node scripts/sync-tokens.mjs
python3 scripts/capture.py
node scripts/check-pr01.mjs
node scripts/check-pr06.mjs
python3 scripts/check_pr07.py
node scripts/export-report-assets.mjs

# 3. 标准层（docs/）与执行层（harness/）索引、预筛及严格校验
/usr/bin/python3 -I ~/.gemini/config/plugins/agent-engineering/scripts/standard_cli.py index --workspace . --apply
/usr/bin/python3 -I ~/.gemini/config/plugins/agent-engineering/scripts/standard_cli.py lint --workspace .
/usr/bin/python3 -I ~/.gemini/config/plugins/agent-engineering/scripts/standard_cli.py prescreen --workspace . --style saas-editorial-workspace --scan-root prototype
./harness/script/harness index --apply
./harness/script/harness lint --strict
./harness/script/harness status

# 4. 启动 PostgreSQL 18 与运行后端既有 204 项测试
docker compose up -d --wait
backend/.venv/bin/pytest -q
```
