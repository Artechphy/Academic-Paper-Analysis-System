---
doc_id: DESIGN
layer: standard
title: 校园论文分析与协作平台 设计基线、SDD 契约与边界承诺
updated_at: "2026-12-24"
---

# DESIGN — 校园论文分析与协作平台 设计基线、SDD 契约与边界承诺

> **已归档，不作为依据。** 属于[第 5 阶段：批量检测，不判合格](../../README.md)。已推翻或失效：平台不判定合格、不查排版。接口和数据表仅供历史对照，当前定义见[数据模型](../../../docs/data-model.md)。现在看[设计](../../../docs/design/06-format-check.md)。

> 本文件定义边界承诺（`PR-*`）、架构决策（`ADR-*`）与核心模块交互设计。

## 修订状态

**2026-12-24（用户已于 2026-12-25 确认）**：按 [REQUIREMENT](../REQUIREMENT.md#修订状态) 同步。

| 条款 | 改了什么 |
|---|---|
| ADR-010、PR-13、DB-010、API-017、API-018 | 新增：格式检测放回平台、可信承诺、存储、检查与自查、批注版 PDF 和给教秘的包 |
| ADR-011 | 新增：各角色拿掉哪些入口，牵连处怎么办 |
| PR-11 | 只约束旧检测的数据和接口，不限制新的格式检测 |
| PR-UI-01、设计宪章 | 检查结果可以出现在导师端和学生自己的论文页；终评和意见相关的界面停用 |

停用的条款加一行「入口」，正文不改，恢复时照原文执行。其中写有“不出现检测结论”的，指旧检测的结论。

以下是之前各次修订的记录。

本稿把规则检测移出平台，并把平台定为师生 Agent 之间的中介。总方案见 [ADR-008@v1](#adr-008-v1) 和 [ADR-009@v1](#adr-009-v1)，需求依据见 [REQUIREMENT](../REQUIREMENT.md#修订状态)。下表条款于 2026-12-20 确认冻结。更早的 DB-003 至 DB-006、API-005 至 API-008 已对照迁移脚本和接口代码核对，同日冻结。

| 条款 | 改了什么 |
|---|---|
| ADR-001 | 子系统只解析，不判断合格与否 |
| ADR-002、PR-01 | 规范可以不含检测规则，升版只提示变化 |
| PR-03 | 从自动问题去重改为人工意见的真实性 |
| PR-04、PR-05 | 提交不依赖检测和解析结果 |
| PR-06 | 去掉免重传重判的等价要求 |
| PR-UI-01 与设计宪章 | 去掉自动检测这一轨 |
| ADR-008、PR-11、DB-008、API-013 | 新增：检测退役方案、承诺、迁移、接口变化 |
| ADR-009、PR-12、DB-009、API-014、API-015、API-016 | 新增：平台作为师生 Agent 的中介，下载包、审稿包、意见导入与审核、处理说明、约束说明、AI 辅助标记 |

2026-12-21 修订检测退役的做法：由分步停用改为一次删除，不再兼容旧交付。改动的是 ADR-008、PR-11、DB-008、API-013 四条，以及 PR-03、DB-004、DB-006、API-006、API-008、ADR-009 中引用它们的句子。四条已于同日由用户确认冻结。

2026-12-23 按 [P-1 试跑](../../4-agent-exchange/p1-trial/README.md)修订交换格式：意见以摘录定位、保存真正的摘录、旧版本的意见先对上原文才挂批注、导入时可以回复已有意见，另有几处小改动。改动的是 ADR-009、DB-009、API-014、API-015、API-016 五条，同日由用户确认冻结，并增加「退回待修改」：导师可以把待复核的意见退回，不必先关闭再重开。

2026-12-23 放宽摘录定位：摘录可以跨连着的几段，不再限于一段之内。改动的是 ADR-009、API-014、API-015 三条。用户看过说明后要求先完成 T-6，据此视为确认；同日随 T-6 实现，并在 API-015 补上实现时定下的细节。原因和实测数据见 [ADR-009@v1](#adr-009-v1)「怎样对应到原文」。

2026-12-23 按 [T-7 验收](../../4-agent-exchange/acceptance/README.md)补上有评审轮次时由谁定稿、学生看到哪个结论。改动的是 ADR-007、API-012 两条，用户确认先补设计再改代码。REQ-013 原本就要求分歧稿件在仲裁前不得定稿，但设计没写导师的常规终评入口，实现时漏掉了。

未列出的条款正文不变，只更新了所引用条款的版本号。其中仍写有检测、重判或规则摘要的旧契约，记录的是检测删除前的接口和表。检测已于 T-2、T-3 删除，与 [API-013@v1](#api-013-v1) 冲突时以后者为准。

2026-12-23 随验收同步文档：补上此前没有写进本文的接口清单，见[没有单独写契约的接口](#没有单独写契约的接口)；在 ADR-007 记下一条已知限制。没有改动任何规则。

## 前端主导设计哲学与任务工学

> 按 `agent-engineering` 的 `L0–L3` 协议从教学协作场景推导自定义 `directed` 宪章，避免混拼 5 份内置预设。正式 UI 承诺见 [PR-UI-01@v3](#pr-ui-01-v1) 与同一条下的 UI 契约。

- **选定风格与模式**：`style_id: saas-editorial-workspace`（Notion 桌面工作台气质 · 温润石膏三栏层次 × 墨黑唯一主控 × 图标优先） · `mode: directed`

### L0 · 物理场景与任务心智（追溯 `REQ-001@v1`~`REQ-008@v3`、`BR-001@v3`、`CON-001@v1`）

1. **物理使用现场**：
   - **学生**：宿舍/图书馆笔记本（`1280–1440px` 为主，偶发平板/手机核对进度与收反馈），截止日前高焦虑、高频外部改稿后回传新版本、自查再改（`FLOW-002@v2`、`FLOW-011@v1`）。
   - **导师**：办公室/居家桌面端，学期节点上**一次检查全部学生的论文**（`FLOW-010@v1`），希望点一次就看到谁的稿子还有问题，不想收稿和来回翻找。
   - **教秘**：办公桌面端高频核对认领/交付进度、处理宽限与导出汇总表（`FLOW-001@v1`、`FLOW-005@v2`），追求一眼识别缺口且零手工二次汇总。
2. **使用频次与熟练度**：导师与教秘在学期节点呈**阶段性高频专业工具**特征（优先扫读吞吐、肌肉记忆与最少点击）；学生呈**短周期高频迭代**特征（单篇反复上传 `v1..vN` 对照 Issue，要求零学习成本直达下一步）。
3. **首要认知风险**：① 将「解析失败」误当成「论文不合格」，或把格式正确率当成合格结论（违背 `BR-001@v3`）；② 混淆过程草稿与不可变正式交付快照、规范升版后误判历史依据、或在缺少原文定位依据下误操作（违背 `PR-01@v2`、`PR-04@v2`）；③ 把过期的检查结果当成现在的，或以为 100% 表示字体和页边距也对（违背 `REQ-018@v1`）。
4. **屏幕唯一主角（Hero Object）**：**当前论文任务的状态与唯一待办行动**——学生端聚焦「当前版本 + 自查结果 + 提交」；导师端聚焦「整批报告：每位学生一行，剩余问题多的在前」；教秘端聚焦「任务实时进度漏斗与缺口名单」。
5. **排除语境（Anti-fit）**：排除 WPS 文档审阅台拟物界面、旧版 v1 暖米白+暗海军蓝单页工作台、传统冷蓝重框后台表格、暗黑霓虹运维控制台与 C 端卡片营销官网。

### L1 · 可证伪设计哲学公理（4 条带放弃代价的硬取舍）

1. **如实说明查了什么，优先于单指标爽感（承接 `BR-001@v3`、`REQ-018@v1`）**：我们优先保证**看的人知道查了哪些、没查哪些、还剩几条**，即使代价是放弃**一个醒目的大号分数**；体现为**正确率总与分子分母、剩余问题数写在一起，不用红绿色表示合格与否，不排名次**。
2. **桌面工作台三栏层次与连续作业流优先于平庸 Web 表格或重卡片装饰（承接 `FLOW-002@v2`、`FLOW-010@v1`）**：我们优先保证**桌面端沉浸式阅读对照与导师整批查看零断流**，即使代价是主动放弃**多层堆叠 Web 顶栏、厚重卡片套卡片或整页浏览器长滚布局**；体现在界面结构上表现为**全屏 `100dvh` 独立滚动三栏桌面壳（可折叠温润石膏左树栏 + 纯白居中论文画布 + 可折叠柔暖右检查器轨），常规容器嵌套深度 `≤ 1`（无盒中盒），导师从报告一行直接打开该生的批注版 PDF，返回时停在原来的位置**。
3. **图标优先极简顶栏与同屏依据优先于文字按钮堆叠（承接 `REQ-003@v1`、`REQ-005@v3`、`REQ-017@v1`）**：我们优先保证**首屏低镀铬、行动明确与正文呼吸感**，即使代价是主动放弃**在顶栏和列表里铺满大号文字按钮与说教式标语**；体现在界面结构上表现为**主画布顶部收拢为单条 `44px` 桌面标题栏，次要控件统一使用 `28px` 线性图标按钮（带 tooltip 与原生 `popover`/`<dialog>` 承接详情），全屏仅设 1 个紧凑墨黑实心主 CTA；每条检查出的问题都写明版本号、章节和原文摘录**。
4. **容错透明优先于强序步骤条简化（承接 `REQ-005@v3`、`REQ-017@v1`、`PR-13@v1`）**：我们优先保证**解析失败、没能检查、没有核对如实外显且不阻塞其他工作**，即使代价是放弃**“全绿逐步解锁下一步”的线性向导条**；体现为**解析失败单独显示原因且不覆盖上一有效版本，上传、自查和正式提交互不锁死入口**。

### L2 · 五轴信息密度标定、容器预算与 3 秒眼动读序契约

- **五轴标定**：`空间密度 7/10` · `时间密度 8/10` · `版式变异 2/10` · `色彩投入 Restrained（≥85% 静默中性基底 + ≤5% 单一交互强调色）` · `动效性格 2/10（120–160ms cubic-bezier(0.2, 0, 0, 1)，强制响应 prefers-reduced-motion）`
- **容器与镀铬预算**：采用 `100dvh` 桌面单视口应用壳，三栏各自独立细滚动条；桌面 `1440×900` 下左侧可折叠树状侧栏 `236px`（`--surface-sidebar`）、居中纯白文档画布 `max-width: 780px`（`--surface-canvas`）、右侧可折叠检查器轨 `368px`（`--surface-inspector`），顶部单行上下文标题栏固定 `44px`，禁用多层横条堆叠；常规容器嵌套深度 **`≤ 1`**（检查器轨内仅当前聚焦批注卡允许极轻单层微浮阴影，绝不允许盒中盒），重投影严格限定于顶层 `<dialog>`、`[popover]` 与 Toast。
- **3 秒眼动读序契约**：
  - **`0.5s`（第一眼锚点）**：工作空间顶部的**「版本与提交状态脊」**及右侧**唯一墨黑实心主 CTA**（首页直落最高优先级待办主操作）。
  - **`3s`（结构扫描 3 问）**：首屏不滚动即可确认：① 当前所在任务、论文版本与不可变规范快照；② 自查后剩余的问题数与提交状态；③ 下一步唯一主行动入口。
  - **`15s`（深度作业）**：点击具体问题、版本链或规范变更时，在主从分栏、原生 `popover` 或 `<dialog>` 中渐进披露原文摘录、规则依据与操作表单，不抢占 `0.5s` / `3s` 层级。

### 任务工学硬底线（Strict）、唯一视觉记忆点与专属反例

- **任务工学硬底线（违背即判 `Important`）**：
  1. **三角色统一办事入口与唯一主按钮**：首页基于真实状态直达「发现 → 理解 → 处理 → 反馈」且零重复录入；每项待办与视图顶栏仅设 1 个墨黑实心主 CTA（草稿期主按钮为上传新版本而非与正式提交并列实心）。
  2. **不把检查结果写成结论**：任何界面不得出现合格与否、及格线、名次或整批平均；教秘端和学生首页不出现检查结果。
  3. **导师四步连续走完**：检查全部学生、看报告、看批注版 PDF、打包，都从「格式检测」一页出发；检查中可以离开，回来仍能看到进度。
  4. **高危与跨权威写边界护栏**：正式提交、规范升版、宽限授权等不可逆/跨写权操作强制绑定原生 `<dialog>` 二次确认与独立回执。
  5. **多端零溢出与无障碍底线**：`390×844` / `768×1024` / `1440×900` 三档视口零横向溢出；禁用 `100vw`；正文、元数据、状态色与来源编码在 `L0`/`L1`/`L2` 与选中浅底上对比度均 **≥ 4.5:1**（禁止通过降低 `opacity` 表现已关闭项）；可见 `:focus-visible`；悬停样式包在 `@media (hover: hover)` 内；完整覆盖空态/加载态/解析失败态/已退回或宽限态。
- **全页唯一视觉记忆点**：单行 `44px` 桌面顶栏中的**「紧凑状态脊」**（`自查 剩余 N 条 | 提交 状态`）+ 批注版 PDF 里**问题写在原文旁边的页边**；页面阅读沿用原文对照样式（左缘 `2px` 轻锚线 + 柔和行内高亮 + 右缘图标锚点 + 右栏可展开检查器卡）。
- **专属反例清单（Anti-Patterns）**：
  - ❌ 顶部多层 Web 横条堆叠（面包屑 + 摘要横幅 + 多级 Tab + 筛选条连叠吃掉首屏）；
  - ❌ 满屏大号文字按钮或直接把 PRD 规范口径贴成界面说教标语；
  - ❌ 盒中盒（带边框容器内再嵌带边框子卡片）、厚重彩色左侧竖条卡片或静态四边闭合彩色选中框；
  - ❌ 三栏均质纯平无层次（把桌面工作台画成全宽 1px 线框电子表格）或把整批报告做成一屏仪表图；
  - ❌ 胶囊标签泛滥（常规状态须用 `6px` 实心圆点 + 图标/文字，禁止单条目 `≥ 2` 高饱和胶囊）；
  - ❌ 面向终端用户的界面文案泄露内部工程编号（`UX-*`、`D-0*`、`EX-0*`、`FR-*`、`BR-*`、`REQ-*`）；
  - ❌ 组件中散落裸 hex/裸色值，或使用 `100vw` 引发横向溢出。

### L3 · 派生语义令牌与现代原生工艺规划（由 L0–L2 编译，不反向主导）

- **色彩与三栏表面层次（OKLCH 权威规划，括号为对应 sRGB 参考；已核验全部前景色在全部表面上 WCAG AA ≥ 4.5:1）**：
  - **三栏温润石膏阶梯**：`--surface-sidebar: oklch(0.973 0.0041 91.4)`（`#F7F6F3`，可折叠左树栏）、`--surface-inspector: oklch(0.988 0.0024 91.4)`（`#FBFBF9`，右批注/检查器轨）、`--surface-canvas: oklch(1 0 0)`（`#FFFFFF`，核心主文档与作业画布）、`--surface-subtle: oklch(0.952 0.0068 88.0)`（`#F1EFEA`，轻量版本胶囊/槽位）、`--border-hairline: oklch(0.934 0.0072 91.4)`（`#EBE9E3`）、`--border-subtle: oklch(0.905 0.0098 91.4)`（`#E2DFD7`）、`--border-strong: oklch(0.835 0.0128 91.4)`（`#CCC8BE`）。
  - **文字与唯一主控**：`--text-primary: oklch(0.222 0.0059 91.6)`（`#1C1B18`）、`--text-secondary: oklch(0.431 0.0116 93.7)`（`#525049`）、`--text-muted: oklch(0.475 0.0131 89.8)`（`#5F5C54`）；唯一实心主 CTA `--cta-bg: oklch(0.222 0.0059 91.6)`（墨黑，`#1C1B18`）配 `--text-inverse: oklch(1 0 0)`（`17.22:1`）。
  - **单一交互点缀（学术黛青）**：`--accent-primary: oklch(0.446 0.0768 233.4)`（`#1F5B78`）、`--accent-soft: oklch(0.963 0.0085 225.1)`（`#EDF4F7`）、`--accent-text: oklch(0.380 0.0662 233.4)`（`#164860`）。
  - **状态与来源语义（与选中态视觉解耦）**：`--status-ok: oklch(0.471 0.0967 157.4)`（`#1E6B45`）、`--status-warn: oklch(0.516 0.1269 53.4)`（`#9E4F08`，`L1` 上 `4.98:1`）、`--status-danger: oklch(0.502 0.1798 23.9)`（`#B4232C`）；来源编码 `--track-manual: oklch(0.488 0.0826 181.5)`（`#136F63`，人工意见；原自动检测色 `--track-auto` 随检测退役），配套低透明度正文高亮底色（`9–10%` 常规 / `18–20%` 选中态）。
- **排印、图标与数字语法**：分离「软件控件」与「论文正文」字族——UI 控件用 `"Inter", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", system-ui, sans-serif`；论文正文预览用 `"Songti SC", "Noto Serif SC", "Source Han Serif SC", Georgia, serif`（行高 `1.82`）；版本号、页码、规则码、时间戳与表格数据用 `"JetBrains Mono", ui-monospace, monospace` + `font-variant-numeric: tabular-nums`；极简 `1.65px` 线性 SVG 图标贯穿导航、顶栏、属性行与检查器控件；属性区采用 Notion 风格无框双列属性行。
- **几何工艺与现代原生原语**：同心圆角（`4px` / `6px` / `8px` / `12px`）；桌面图标热区 `≥ 28px`（移动端 `≥ 36–44px`）；标准 `scrollbar-width: thin` 与 `scrollbar-color`（含 WebKit 降级）；优先原生 `<dialog closedby="any">`、`[popover]`、`@container`、`:focus-visible` 与 `@media (hover: hover)`。

## ADR-001@v2 论文解析为内聚子系统
<a id="adr-001-v1"></a><a id="adr-001-v2"></a>
状态：frozen
依赖：MOD-ANALYZER@v2,REQ-005@v3

决策内容：保留既有文档解析器、渲染块提取、DOCX 预览和批注绘制，封装为 `MOD-ANALYZER@v2`。子系统只接收原件，返回解析结果，不接收规范，也不输出结论或分数。规则目录、判定、归并和自动修复不再属于它。

决策问题：明确工作空间版本与解析子系统之间的写边界
绑定模块路径：MOD-SPACE@v1,MOD-ANALYZER@v2
关联边界规则：PR-05@v2,PR-06@v2
```mermaid
flowchart LR
    S["MOD-SPACE@v1\n维护不可变论文版本链"] -->|"原件"| A["MOD-ANALYZER@v2\n解析与渲染"]
    A -->|"解析结果或失败原因"| S
```

### 契约 contracts/dto/analyzer-boundary-v2.json
```json
{
  "kind": "dto",
  "owner_ref": "ADR-001@v2",
  "rule_refs": ["PR-05@v2", "PR-06@v2"],
  "body": {
    "from_mod": "MOD-SPACE@v1",
    "to_mod": "MOD-ANALYZER@v2",
    "public_entry": "app.parsers.entry.parse_paper",
    "allowed_fields": ["file_name", "file_ext", "file_bytes", "parse_status", "parse_error", "parsed_ir", "duration_ms"],
    "forbidden_imports": [
      "app.modules.auth",
      "app.modules.tasks",
      "app.modules.workspaces",
      "app.modules.issues",
      "app.modules.reviews",
      "app.engine.evaluator",
      "app.engine.rules_catalog",
      "app.db.seed.PKU_RULES_BY_CODE"
    ],
    "authoritative_writer": "MOD-ANALYZER@v2 仅返回解析结果，不直接写业务表、意见或终评",
    "error_map": {
      "PARSE_ERROR": "返回 parse_status=failed 与可读 parse_error，不产生结论或分数，不影响历史有效版本",
      "UNSUPPORTED_EXT": "抛出校验错误并映射为 HTTP 422"
    }
  }
}
```

## ADR-002@v2 规范快照不可变与升版提示边界
<a id="adr-002-v1"></a><a id="adr-002-v2"></a>
状态：frozen
依赖：MOD-TASK@v1,REQ-002@v3,REQ-007@v3

决策内容：已发布任务引用的规范不得原地修改，调整一律生成新快照。新快照不含检测规则，由规范名称与版本、提交前清单和教秘填写的变更说明组成；旧快照中的规则原样保留。学生看到的差异来自变更说明和清单对比，系统不判断论文是否符合新规范。正式提交绑定提交当时任务生效的快照，不再取自检测记录。

## PR-01@v2 任务规范快照不可变与历史可追溯承诺
<a id="pr-01-v1"></a><a id="pr-01-v2"></a>
状态：frozen
依赖：REQ-002@v3,MOD-TASK@v1
承诺：任务发布后绑定的规范快照不可原地篡改，后续模板编辑或规范升版不改变任何历史交付依据；没有检测规则的规范可以正常发布和升版
普通反例：规范缺少名称或版本、升版未填变更说明返回退出码 1
核心击穿：已发布快照或历史交付所绑定的规范发生变化，或正式提交绑定了非当时生效的规范返回退出码 2
缺证：数据库未就绪或规范快照查询读口不可达返回退出码 3

## PR-02@v1 跨角色权限隔离与过程草稿隐私承诺
<a id="pr-02-v1"></a>
状态：frozen
依赖：REQ-001@v1,CON-001@v1,MOD-AUTH@v1
承诺：所有读写入口强制校验角色与教学归属关系，严格隔离同班学生数据、非负责导师数据及教秘对未正式提交草稿的访问
普通反例：未登录或令牌过期请求返回明确拒绝（退出码 1）
核心击穿：任意跨学生/跨导师越权读取、学生关闭人工 Issue 或教秘篡改终评结论返回退出码 2
缺证：测试账号夹具未初始化或鉴权探针未配置返回退出码 3

## PR-03@v2 人工意见真实性与跨版本定位承诺
<a id="pr-03-v1"></a><a id="pr-03-v2"></a>
状态：frozen
依赖：REQ-006@v2,MOD-ISSUE@v2
入口：意见功能停用，承诺对已有数据仍然有效
承诺：问题单只由人写入；等待回复不阻塞学生改稿；跨版本定位不确定时如实标明原版本，不伪造对应位置；既有自动问题单留在库中，不再对外返回，不计入任何数量
普通反例：学生关闭导师意见被明确拒绝；读取或操作自动问题单按不存在处理（退出码 1）
核心击穿：程序自动新建、关闭或重开意见，解析失败改动既有意见，或伪造跨版本位置返回退出码 2
缺证：意见读口不可达或样本文件缺失返回退出码 3

## PR-04@v2 正式交付快照不可篡改与连续终评一致承诺
<a id="pr-04-v1"></a><a id="pr-04-v2"></a>
状态：frozen
依赖：REQ-007@v3,REQ-008@v3,BR-001@v3,MOD-REVIEW@v1
入口：终评停用，提交部分保留
承诺：正式提交固化不可变交付快照且不受后续草稿影响；原件可打开、格式允许且在窗口内即可提交，与解析和检测无关；终评提交后看板与导出实时一致
普通反例：原件打不开、无宽限的逾期提交或缺失必填评语被明确拒绝（退出码 1）
核心击穿：后续草稿覆盖交付快照、因没有检测记录或解析失败拒绝可打开的原件、评审界面出现检测结论，或看板与实库不一致返回退出码 2
缺证：终评队列或看板聚合读口不可达返回退出码 3

## PR-05@v2 论文版本不可变与单篇解析容错隔离承诺
<a id="pr-05-v1"></a><a id="pr-05-v2"></a>
状态：frozen
依赖：REQ-005@v3,NFR-001@v1,MOD-SPACE@v1,MOD-ANALYZER@v2
承诺：每次上传生成连续不可变版本并在后台解析；解析失败返回可读原因，不覆盖上一有效版本，不生成结论、分数或待办
普通反例：损坏文件、空文件或非法扩展名返回明确拒绝或可读解析失败状态（退出码 1）
核心击穿：上传失败覆写上一有效版本、破坏历史记录、解析失败显示成论文不合格，或单篇异常拖垮并发读写返回退出码 2
缺证：解析子系统未运行、样本文件缺失或工作空间读口不可达返回退出码 3

## PR-UI-01@v3 前端主导设计哲学、桌面工作台层次与多端硬边界承诺
<a id="pr-ui-01-v1"></a><a id="pr-ui-01-v2"></a><a id="pr-ui-01-v3"></a>
状态：frozen
依赖：REQ-001@v1,REQ-003@v1,REQ-005@v3,CON-001@v1
承诺：全站色彩、字号与圆角严格经语义 Token 消费（禁用组件裸色与 `100vw`），遵守 `saas-editorial-workspace` 的 Notion 桌面工作台三栏层次（`100dvh` 独立滚动可折叠三栏、单行 `44px` 图标优先顶栏、正文与批注双向联动、常规容器嵌套 `≤ 1` 无盒中盒、单屏唯一实心主 CTA、检查结果不写成合格与否、只出现在导师端和学生自己的论文页），在 `390x844` / `768x1024` / `1440x900` 三档视口零横向溢出且全表面满足 WCAG AA（≥ 4.5:1）对比度与 `tabular-nums` 底线
普通反例：局部对比度不足、阅读行宽越界、Token 漂移或出现次级胶囊噪音返回退出码 1
核心击穿：首屏核心任务不可达、任意视口横向溢出、检查结果写成合格与否或出现在教秘端、破坏唯一主 CTA/三栏层次硬取舍或界面泄露内部工程编号返回退出码 2
缺证：渲染环境、截图产物、语义 Token 源或探针配置缺失返回退出码 3

### 契约 contracts/ui/frontend-v1.json
```json
{
  "kind": "ui",
  "owner_ref": "PR-UI-01@v3",
  "rule_refs": ["PR-UI-01@v3"],
  "body": {
    "mode": "directed",
    "style": "saas-editorial-workspace",
    "token_sources": ["frontend/src/styles/tokens.css"],
    "scan_roots": ["frontend/src"],
    "viewports": ["390x844", "768x1024", "1440x900"],
    "contrast_cases": [
      "body-text-on-l0-l1-l2",
      "muted-meta-on-l0-l1-l2",
      "primary-cta-inverse",
      "issue-source-on-accent-soft",
      "status-semantic-on-l0-l1-l2"
    ],
    "task_cases": [
      "role-home-primary-cta",
      "student-self-check-and-pick-version",
      "mentor-batch-check-report-package",
      "secretary-realtime-board-export"
    ],
    "deck": false,
    "exceptions": []
  }
}
```

## DB-001@v1 S0 核心数据模型扩展与规范快照解耦迁移（Expand）
<a id="db-001-v1"></a>
状态：frozen
依赖：REQ-001@v1,REQ-002@v3,REQ-003@v1,REQ-005@v3,MOD-AUTH@v1,MOD-TASK@v1,MOD-SPACE@v1

采用 `expand → backfill → contract` 兼容迁移策略：在 100% 保持 v1 既有表（`rule_sets`、`rule_items`、`papers`、`check_batches`、`check_runs`、`check_violations`、`revision_sessions`）与 204 项自动化回归零破坏的前提下，以纯新增表与可空列扩展落地 S0 账号、班级、不可变规范快照、论文任务与个人工作空间版本链，同时放宽 `rule_sets.degree_level` 硬编码约束以支持通用学位/课程论文类型。

### 契约 contracts/db/s0-core-expand.json
```json
{
  "kind": "db",
  "owner_ref": "DB-001@v1",
  "rule_refs": ["PR-01@v2", "PR-02@v1", "PR-05@v2"],
  "body": {
    "from": "0003_spacing_rule_severity",
    "to": "0004_s0_platform_core",
    "phase": "expand",
    "compatible_readers": ["v1-api", "v2-s0-api"],
    "compatible_writers": ["v1-api", "v2-s0-api"],
    "retire_after": "S3 完成全量切换并确认下线旧单人批次入口后进入 contract 阶段",
    "rollback": "alembic downgrade 0003_spacing_rule_severity（仅涉及新增表、可空列与放宽枚举约束，可无损回退）",
    "operations": [
      {
        "op": "alter_constraint",
        "table": "rule_sets",
        "constraint": "ck_rule_sets_degree_level",
        "detail": "放宽为 degree_level IN ('bachelor', 'master', 'doctor', 'course', 'general')，兼容既有数据"
      },
      {
        "op": "create_table",
        "table": "users",
        "columns": ["id UUID PK", "username VARCHAR(64) UNIQUE NOT NULL", "password_hash TEXT NOT NULL", "display_name VARCHAR(64) NOT NULL", "role VARCHAR(16) CHECK (role IN ('student','mentor','secretary'))", "student_no VARCHAR(32) NULL UNIQUE", "department VARCHAR(128) NULL", "is_active BOOLEAN DEFAULT TRUE", "created_at TIMESTAMPTZ", "updated_at TIMESTAMPTZ"]
      },
      {
        "op": "create_table",
        "table": "class_groups",
        "columns": ["id UUID PK", "name VARCHAR(128) NOT NULL", "mentor_id UUID FK users.id NOT NULL", "invite_code VARCHAR(32) UNIQUE NOT NULL", "invite_expires_at TIMESTAMPTZ NULL", "status VARCHAR(16) CHECK (status IN ('active','archived'))", "created_at TIMESTAMPTZ", "updated_at TIMESTAMPTZ"]
      },
      {
        "op": "create_table",
        "table": "class_memberships",
        "columns": ["id UUID PK", "class_id UUID FK class_groups.id ON DELETE CASCADE", "student_id UUID FK users.id ON DELETE CASCADE", "status VARCHAR(16) CHECK (status IN ('active','removed'))", "joined_at TIMESTAMPTZ", "UNIQUE(class_id, student_id)"]
      },
      {
        "op": "create_table",
        "table": "spec_snapshots",
        "columns": ["id UUID PK", "source_rule_set_id UUID FK rule_sets.id ON DELETE SET NULL", "code VARCHAR(64) NOT NULL", "version VARCHAR(32) NOT NULL", "name VARCHAR(128) NOT NULL", "degree_level VARCHAR(32) NOT NULL", "manual_checklist JSONB NOT NULL DEFAULT '[]'", "rules_payload JSONB NOT NULL", "sha256 CHAR(64) NOT NULL", "created_by UUID FK users.id NULL", "created_at TIMESTAMPTZ NOT NULL"],
        "immutability": "应用层与触发器禁止 UPDATE/DELETE 已被任务或分析引用的规范快照行"
      },
      {
        "op": "create_table",
        "table": "paper_tasks",
        "columns": ["id UUID PK", "title VARCHAR(200) NOT NULL", "description TEXT NULL", "academic_term VARCHAR(64) NULL", "degree_level VARCHAR(32) NOT NULL", "status VARCHAR(16) CHECK (status IN ('draft','published','closed','completed','archived'))", "source_rule_set_id UUID FK rule_sets.id NOT NULL", "active_spec_snapshot_id UUID FK spec_snapshots.id NULL", "target_class_ids JSONB NOT NULL DEFAULT '[]'", "submit_deadline TIMESTAMPTZ NOT NULL", "review_deadline TIMESTAMPTZ NULL", "submission_policy JSONB NOT NULL", "rubric_config JSONB NOT NULL DEFAULT '[]'", "template_files JSONB NOT NULL DEFAULT '[]'", "created_by UUID FK users.id NOT NULL", "published_at TIMESTAMPTZ NULL", "created_at TIMESTAMPTZ", "updated_at TIMESTAMPTZ"]
      },
      {
        "op": "create_table",
        "table": "paper_workspaces",
        "columns": ["id UUID PK", "task_id UUID FK paper_tasks.id NOT NULL", "student_id UUID FK users.id NOT NULL", "class_id UUID FK class_groups.id NULL", "mentor_id UUID FK users.id NULL", "reviewer_id UUID FK users.id NULL", "status VARCHAR(24) CHECK (status IN ('in_progress','submitted','revision_requested','reviewed'))", "latest_version_no INT NOT NULL DEFAULT 0", "latest_valid_version_id UUID NULL", "claimed_at TIMESTAMPTZ NOT NULL", "updated_at TIMESTAMPTZ NOT NULL", "UNIQUE(task_id, student_id)"]
      },
      {
        "op": "create_table",
        "table": "paper_versions",
        "columns": ["id UUID PK", "workspace_id UUID FK paper_workspaces.id ON DELETE CASCADE", "version_no INT NOT NULL", "paper_id UUID FK papers.id NOT NULL", "spec_snapshot_id UUID FK spec_snapshots.id NOT NULL", "analysis_status VARCHAR(16) CHECK (analysis_status IN ('pending','running','completed','failed'))", "check_run_id UUID FK check_runs.id NULL", "rulebook_summary JSONB NOT NULL DEFAULT '[]'", "parse_error TEXT NULL", "note TEXT NULL", "is_void BOOLEAN NOT NULL DEFAULT FALSE", "uploaded_by UUID FK users.id NOT NULL", "created_at TIMESTAMPTZ NOT NULL", "UNIQUE(workspace_id, version_no)"]
      },
      {
        "op": "add_nullable_columns",
        "table": "check_runs",
        "columns": ["spec_snapshot_id UUID FK spec_snapshots.id NULL", "workspace_version_id UUID FK paper_versions.id NULL"]
      }
    ]
  }
}
```

## API-001@v1 身份认证与班级关系 API
<a id="api-001-v1"></a>
状态：frozen
依赖：REQ-001@v1,CON-001@v1,FLOW-001@v1,MOD-AUTH@v1,DB-001@v1

提供平台本地账号认证、会话用户查询、导师独立建班与邀请码/CSV 名单入班接口；所有业务接口强制经服务端 Bearer JWT 与角色/归属关系鉴权。

### 契约 contracts/api/auth-classes-v1.json
```json
{
  "kind": "api",
  "owner_ref": "API-001@v1",
  "rule_refs": ["PR-02@v1"],
  "body": {
    "operation": "POST /api/v2/auth/login | GET /api/v2/auth/me | POST /api/v2/classes | GET /api/v2/classes | POST /api/v2/classes/join | POST /api/v2/classes/{class_id}/members/import | GET /api/v2/classes/{class_id}/members",
    "direction": "provider",
    "request": {
      "auth": "Bearer JWT（除 /api/v2/auth/login 外全量必填）",
      "login": {"username": "string", "password": "string"},
      "create_class": {"name": "string", "invite_expires_at": "datetime|null"},
      "join_class": {"invite_code": "string"},
      "import_members": {"students": [{"student_no": "string", "username": "string", "display_name": "string"}]}
    },
    "response": {
      "login": {"access_token": "string", "token_type": "bearer", "user": {"id": "uuid", "username": "string", "display_name": "string", "role": "student|mentor|secretary", "student_no": "string|null", "department": "string|null"}},
      "class_group": {"id": "uuid", "name": "string", "mentor_id": "uuid", "mentor_name": "string", "invite_code": "string", "invite_expires_at": "datetime|null", "status": "active|archived", "member_count": "int"},
      "import_result": {"added_count": "int", "skipped_count": "int", "errors": ["string"]}
    },
    "error_semantics": {
      "401": "未携带有效令牌、令牌过期或登录凭证错误",
      "403": "角色不匹配（如学生建班）或访问非本人管理的班级成员名单",
      "404": "班级或邀请码不存在",
      "409": "学生已在目标班级中",
      "422": "邀请码已过期、班级已归档或导入名单格式非法"
    },
    "compatible_with": ["v2-s0"]
  }
}
```

## API-002@v1 规范模板库、不可变快照与论文任务发布/发现 API
<a id="api-002-v1"></a>
状态：frozen
依赖：REQ-002@v3,REQ-003@v1,CON-001@v1,FLOW-001@v1,MOD-TASK@v1,DB-001@v1

提供教秘规范模板管理（解除校本规则校验硬编码与学位类型限制）、任务创建与发布（原子固化不可变 `spec_snapshots`）、快照只读查询及按角色权限过滤的任务发现接口。

### 契约 contracts/api/tasks-specs-v1.json
```json
{
  "kind": "api",
  "owner_ref": "API-002@v1",
  "rule_refs": ["PR-01@v2", "PR-02@v1"],
  "body": {
    "operation": "GET /api/v2/spec-templates | POST /api/v2/spec-templates | PATCH /api/v2/spec-templates/{template_id}/rules/{rule_item_id} | GET /api/v2/spec-snapshots/{snapshot_id} | POST /api/v2/tasks | POST /api/v2/tasks/{task_id}/publish | GET /api/v2/tasks | GET /api/v2/tasks/{task_id}",
    "direction": "provider",
    "request": {
      "create_template": {"code": "string", "version": "string", "name": "string", "degree_level": "bachelor|master|doctor|course|general", "source_rule_set_id": "uuid|null", "rule_items": "list|null"},
      "create_task": {"title": "string", "description": "string|null", "academic_term": "string|null", "degree_level": "bachelor|master|doctor|course|general", "source_rule_set_id": "uuid", "target_class_ids": ["uuid"], "submit_deadline": "datetime", "review_deadline": "datetime|null", "submission_policy": "object|null", "rubric_config": "list|null"}
    },
    "response": {
      "spec_snapshot": {"id": "uuid", "source_rule_set_id": "uuid|null", "code": "string", "version": "string", "name": "string", "degree_level": "string", "sha256": "string", "rule_count": "int", "rules_payload": "list", "manual_checklist": ["string"], "created_at": "datetime"},
      "task_summary": {"id": "uuid", "title": "string", "degree_level": "string", "status": "draft|published|closed|completed|archived", "active_spec_snapshot_id": "uuid|null", "active_spec_version": "string|null", "target_class_ids": ["uuid"], "submit_deadline": "datetime", "review_deadline": "datetime|null", "claimed_workspace_id": "uuid|null"}
    },
    "error_semantics": {
      "401": "未认证请求",
      "403": "非教秘尝试修改规范模板或创建/发布任务；学生尝试访问非适用范围任务",
      "404": "模板、快照或任务不存在",
      "409": "任务已发布不可重复发布，或模板编号版本冲突",
      "422": "未注册的 rule_code、非法规则参数或空规则列表"
    },
    "compatible_with": ["v2-s0"]
  }
}
```

## API-003@v1 个人论文工作空间认领、版本上传与异步分析 API
<a id="api-003-v1"></a>
状态：frozen
依赖：REQ-003@v1,REQ-005@v3,CON-001@v1,NFR-001@v1,FLOW-001@v1,MOD-SPACE@v1,MOD-ANALYZER@v2,DB-001@v1

提供学生一键认领任务生成唯一工作空间、上传 `.docx`/`.pdf` 产生连续不可变版本链、在后台异步解析，以及严格隔离角色与过程草稿隐私的工作空间/版本查询接口。

### 契约 contracts/api/workspaces-versions-v1.json
```json
{
  "kind": "api",
  "owner_ref": "API-003@v1",
  "rule_refs": ["PR-01@v2", "PR-02@v1", "PR-05@v2"],
  "body": {
    "operation": "POST /api/v2/tasks/{task_id}/claim | GET /api/v2/workspaces | GET /api/v2/workspaces/{workspace_id} | POST /api/v2/workspaces/{workspace_id}/versions | GET /api/v2/workspaces/{workspace_id}/versions/{version_id}",
    "direction": "provider",
    "request": {
      "claim": "无必填表单元数据（自动继承学生账号、所属班级与导师信息）",
      "upload_version": "multipart/form-data {file: .docx|.pdf, note?: string}"
    },
    "response": {
      "workspace": {"id": "uuid", "task_id": "uuid", "task_title": "string", "student_id": "uuid", "student_name": "string", "class_id": "uuid|null", "mentor_id": "uuid|null", "reviewer_id": "uuid|null", "status": "in_progress|submitted|revision_requested|reviewed", "active_spec_snapshot_id": "uuid", "latest_version_no": "int", "latest_valid_version_id": "uuid|null", "versions": "list"},
      "upload_accepted": {"version_id": "uuid", "version_no": "int", "spec_snapshot_id": "uuid", "analysis_status": "pending|running|completed|failed"},
      "version_detail": {"id": "uuid", "version_no": "int", "file_name": "string", "file_ext": "docx|pdf", "spec_snapshot_id": "uuid", "analysis_status": "pending|running|completed|failed", "verdict": "pass|fail|error|null", "score": "number|null", "error_count": "int", "warning_count": "int", "parse_error": "string|null", "rulebook_summary": "list", "violations": "list", "ir_summary": "object|null"}
    },
    "error_semantics": {
      "401": "未认证请求",
      "403": "非适用学生认领、跨学生访问工作空间、导师访问非所带学生或教秘直接查阅未正式提交过程草稿",
      "404": "任务、工作空间或版本不存在",
      "409": "同一学生重复认领同一任务",
      "422": "非 .docx/.pdf 文件扩展名、空文件或超出大小限制"
    },
    "compatible_with": ["v2-s0"]
  }
}
```

## ADR-003@v1 关系型 + 文档型多模持久化与多态图表渲染边界
<a id="adr-003-v1"></a>
状态：frozen
依赖：MOD-SPACE@v1,MOD-ANALYZER@v2,REQ-009@v2

决策内容：采用「关系主库（PostgreSQL）+ 文档存储（MongoDB Split 模型）+ 本地内容寻址静态资产」多模持久化架构。关系主库专注账号、班级、任务、不可变规范快照、工作空间、版本链与文档指针；MongoDB 承载不可变解析 IR（头文档 + 段落子集合，消除 16 MiB 单文档上限、消除关系库超大 JSONB+GIN 膨胀与 `\u0000` 拒写、支撑亚毫秒按页/按节查询）及多态渲染块集合（`paragraph`/`table`/`figure`/`formula`）；裁剪后的插图、降级无竖线三线表图与 DOCX 原图以 SHA-256 内容寻址落盘本地静态资产目录并经工作空间鉴权读口提供，避免 GridFS 小文件写放大。PDF 图表识别沿用确定性解析与裁剪图保真兜底（路线 A），不引入重型 OCR 替换样式解析。

决策问题：明确关系主库、文档存储与内容寻址静态资产在论文版本写入、多态渲染中的写权边界
绑定模块路径：MOD-SPACE@v1,MOD-ANALYZER@v2
关联边界规则：PR-05@v2,PR-06@v2
```mermaid
flowchart LR
    S["MOD-SPACE@v1\n关系主库事务与版本指针"] -->|"提交文件或按指针取回 IR"| A["MOD-ANALYZER@v2\n解析与多态块提取"]
    A -->|"1. WORM 幂等写入 IR/渲染块"| M["文档存储（MongoDB Split）\nheaders / paragraphs / render_blocks"]
    A -->|"2. SHA-256 原子落盘裁剪图与原图"| F["内容寻址静态渲染资产\nrender_assets"]
    M -->|"返回不可变文档键"| S
    F -->|"返回资产哈希"| S
```

## PR-06@v2 多模存储 WORM 一致性、无损 IR 与渲染资产隔离承诺
<a id="pr-06-v1"></a><a id="pr-06-v2"></a>
状态：frozen
依赖：REQ-009@v2,NFR-001@v1,MOD-SPACE@v1,MOD-ANALYZER@v2
承诺：论文版本解析采用「先幂等写入不可变文档与内容寻址资产，再在关系事务提交版本指针」顺序写；含 `\u0000` 的真实论文 IR 必须无损落盘；多态渲染块与裁剪图片资产读口强制受工作空间角色归属鉴权隔离；关系事务回滚不得产生脏指针，未引用孤儿文档可被安全清理；历史检测产物仍被引用，不得当作孤儿清理
普通反例：非法页码/块类型筛选、不存在的资产哈希或未认证请求返回明确 4xx 拒绝（退出码 1）
核心击穿：含 `\u0000` 论文写入崩溃、跨角色越权读取他人裁剪图或渲染块、关系回滚留下脏指针，或历史检测产物被清理返回退出码 2
缺证：文档存储服务未就绪、迁移未应用或真实样本文件缺失返回退出码 3

## DB-002@v1 多模文档指针扩展与 MongoDB Split 集合契约（Expand）
<a id="db-002-v1"></a>
状态：frozen
依赖：REQ-009@v2,MOD-SPACE@v1,MOD-ANALYZER@v2,DB-001@v1,ADR-003@v1,PR-06@v2

采用 `expand → backfill → contract` 兼容迁移策略：在关系库仅新增可空文档指针列（保留既有 `papers.parsed_ir` 列 100% 兼容 v1 接口与 204 项回归），同步在文档库建立 4 个不可变/多态集合及复合索引，v2 新版本分析写入文档库并回填指针，读取端支持无指针历史版本自动回退关系库。

### 契约 contracts/db/s0-5-polyglot-expand.json
```json
{
  "kind": "db",
  "owner_ref": "DB-002@v1",
  "rule_refs": ["PR-05@v2", "PR-06@v2"],
  "body": {
    "from": "0004_s0_platform_core",
    "to": "0005_polyglot_mongo_render",
    "phase": "expand",
    "compatible_readers": ["v1-api", "v2-s0-api", "v2-s0.5-polyglot-api"],
    "compatible_writers": ["v1-api", "v2-s0.5-polyglot-api"],
    "retire_after": "全量版本完成回填且 v1 批次入口下线后进入 contract 阶段（可移除关系库 parsed_ir GIN 索引与冗余列）",
    "rollback": "alembic downgrade 0004_s0_platform_core（仅涉及新增可空指针列，可无损回退）",
    "operations": [
      {
        "op": "add_nullable_columns",
        "table": "papers",
        "columns": ["ir_doc_id VARCHAR(96) NULL"]
      },
      {
        "op": "add_nullable_columns",
        "table": "paper_versions",
        "columns": ["artifact_doc_id VARCHAR(96) NULL", "render_doc_id VARCHAR(96) NULL"]
      }
    ],
    "document_collections": [
      {
        "collection": "paper_ir_headers",
        "primary_key": "_id = ir:{sha256}:{schema_ver}",
        "immutability": "WORM 幂等去重",
        "indexes": [["sha256"]]
      },
      {
        "collection": "paper_ir_paragraphs",
        "primary_key": "ObjectId / deterministic composite",
        "immutability": "WORM",
        "indexes": [["ir_doc_id", "index"], ["ir_doc_id", "page_no", "index"], ["ir_doc_id", "section_key", "index"]]
      },
      {
        "collection": "analysis_artifacts",
        "primary_key": "_id = artifact:{version_id}",
        "immutability": "WORM",
        "indexes": [["workspace_id", "version_no"], ["ir_doc_id", "spec_snapshot_sha256"], ["violations.rule_code"]]
      },
      {
        "collection": "paper_render_blocks",
        "primary_key": "deterministic block key",
        "immutability": "WORM",
        "indexes": [["render_doc_id", "page_no", "order"], ["render_doc_id", "kind", "page_no"], ["render_doc_id", "section_key", "order"]]
      }
    ],
    "binary_asset_store": "本地 SHA-256 内容寻址只读静态目录（render_assets/{sha256}.png），不走 GridFS，由应用层工作空间权限守卫鉴权分发"
  }
}
```

## API-004@v1 工作空间多态渲染块、受鉴权资产与文档聚合扩展 API
<a id="api-004-v1"></a>
状态：frozen
依赖：REQ-009@v2,CON-001@v1,NFR-001@v1,MOD-SPACE@v1,MOD-ANALYZER@v2,DB-002@v1,API-003@v1,PR-06@v2

在 100% 向后兼容 `API-003@v1` 全部端点与字段的基础上，新增按页/按节/按类型读取多态渲染块接口、受工作空间权限隔离的渲染图片资产读口，并在版本详情补充渲染分页与块统计摘要，支撑前端无截断还原正文、二维表格与高清插图。

### 契约 contracts/api/workspaces-render-v1.json
```json
{
  "kind": "api",
  "owner_ref": "API-004@v1",
  "rule_refs": ["PR-02@v1", "PR-05@v2", "PR-06@v2"],
  "body": {
    "operation": "GET /api/v2/workspaces/{workspace_id}/versions/{version_id} (extended) | GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/blocks | GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/assets/{sha256}",
    "direction": "provider",
    "request": {
      "auth": "Bearer JWT（严格执行学生本人 / 所带导师或评审人工作空间归属校验，禁止教秘直接访问未正式提交草稿）",
      "list_blocks_query": {"page": "int|null (>=1)", "section": "string|null", "kind": "paragraph|table|figure|formula|null", "limit": "int (default 100, max 500)", "offset": "int (default 0)"},
      "get_asset_path": {"sha256": "64-hex string belonging to the target version's render blocks"}
    },
    "response": {
      "version_detail_extension": {"render_summary": {"render_doc_id": "string|null", "page_count": "int", "pages": ["int"], "block_counts": {"paragraph": "int", "table": "int", "figure": "int", "formula": "int"}}},
      "blocks_page": {"version_id": "uuid", "render_doc_id": "string|null", "page": "int|null", "total": "int", "page_count": "int", "pages": ["int"], "items": [{"block_id": "string", "kind": "paragraph|table|figure|formula", "page_no": "int|null", "order": "int", "section_key": "string|null", "paragraph_index": "int|null", "text": "string|null", "is_heading": "bool|null", "heading_level": "int|null", "caption": "string|null", "bbox": "list|null", "table": "object|null", "figure": "object|null", "formula": "object|null"}]},
      "asset_binary": "image/png binary stream with Cache-Control: private, max-age=3600"
    },
    "error_semantics": {
      "401": "未认证或令牌失效",
      "403": "跨学生、跨导师或教秘越权访问未正式提交工作空间的渲染块或图片资产",
      "404": "工作空间、版本、资产哈希不存在或该资产不属于目标版本",
      "422": "非法页码、未知块类型或非法 SHA-256 哈希格式"
    },
    "compatible_with": ["v2-s0", "v2-s0.5"]
  }
}
```

## DB-003@v1 本地账号激活与历史指导归属
<a id="db-003-v1"></a>
状态：frozen
依赖：DB-002@v1,MOD-AUTH@v1,MOD-SPACE@v1,PR-02@v1

已有账号的会话修订号初始为零。办理密码成功时递增修订号并清空设置码摘要和有效期。移出成员时先保留原归属，当前授权仅查询工作空间的现行关系。旧应用无法执行新会话吊销逻辑，切换期间不得混跑身份服务。

### 契约 contracts/db/account-guidance-expand.json
```json
{
  "kind": "db",
  "owner_ref": "DB-003@v1",
  "rule_refs": ["PR-02@v1"],
  "body": {
    "from": "0005_polyglot_mongo_render", "to": "0007_guidance_history", "phase": "expand",
    "compatible_readers": ["v2-account-guidance"], "compatible_writers": ["v2-account-guidance"],
    "retire_after": "当前授权和历史审计依赖这些字段，暂不移除",
    "rollback": "有归属历史时拒绝降级。空库可退至 0005，已有用户须先使全部旧会话失效，未使用的设置码须重新办理。",
    "operations": [
      {"op":"add_columns","table":"users","columns":["setup_digest VARCHAR(64) NULL","setup_expires_at TIMESTAMPTZ NULL","auth_revision INTEGER NOT NULL DEFAULT 0"]},
      {"op":"create_table","table":"guidance_history","columns":["id","workspace_id","class_id","mentor_id","reviewer_id","removed_by","ended_at"]}
    ]
  }
}
```

## API-005@v1 账号开通、成员管理与待分配指导班级
<a id="api-005-v1"></a>
状态：frozen
依赖：API-001@v1,API-003@v1,DB-003@v1,PR-02@v1

已导入账号按已有账号办理。教秘核验学生或导师身份，教秘账号仅通过本机管理员交互终端办理。设置码只显示一次，30 分钟内可用，重新签发使旧码失效。移出成员保留版本，撤销该班指导与默认评审，独立评审人不被覆盖。唯一适用且无独立评审人的未分配在写草稿可自动挂接，多班级由教秘指定，不提供草稿读取权限。

### 契约 contracts/api/account-guidance.json
```json
{
  "kind": "api",
  "owner_ref": "API-005@v1",
  "rule_refs": ["PR-02@v1"],
  "body": {
    "operation": "POST /api/v2/auth/setup-codes | POST /api/v2/auth/set-password | POST /api/v2/classes/{class_id}/reset-invite | DELETE /api/v2/classes/{class_id}/members/{student_id} | GET /api/v2/guidance | PUT /api/v2/guidance/{workspace_id}",
    "direction": "provider",
    "compatible_with": ["v2-s0"],
    "request": {
      "setup-codes": {"action":"create|reset","role":"student|mentor","username":"string","display_name":"string","student_no":"student only"},
      "set-password": {"username":"string","code":"secret","password":"secret 12..256"},
      "assign": {"class_id":"uuid"},
      "auth":"除设置密码外须登录。重置邀请码和移出仅限本班导师，签发设置码和分配仅限教秘。"
    },
    "response": {
      "setup-codes":{"code":"secret","expires_at":"datetime"},
      "set-password":{"updated":"true"},
      "reset-invite":"class_group，新码 7 天有效",
      "remove":{"removed":"true"},
      "guidance":[{"workspace_id":"uuid","student_name":"string","student_no":"string|null","task_title":"string","candidates":[{"id":"uuid","name":"string","mentor_name":"string"}]}],
      "assign":{"workspace_id":"uuid","class_id":"uuid"}
    },
    "error_semantics":{"400":"设置码不可用","401":"未登录或会话失效","403":"权限不足","404":"记录不存在","409":"账号冲突或分配已变化","422":"输入非法、班级已归档或不适用"}
  }
}
```

## DB-004@v1 工作空间分析运行历史
<a id="db-004-v1"></a>
状态：frozen
依赖：DB-003@v1,MOD-SPACE@v1,PR-05@v2,PR-06@v2

PaperVersion 保留上传时的规范和原件，check_run_id 表示当前判定。每个 CheckRun 保存判定使用的规范快照、规则聚合、违规明细和产物引用。初次上传兼容原有产物编号，重判产物以运行 UUID 区分。回收时扫描全部运行。按版本聚合会累计历史运行，当前判定统计须限定运行编号。本条记录检测删除前的结构；删除后运行表和数据保留，平台不再读写，见 [DB-008@v1](#db-008-v1)。

### 契约 contracts/db/workspace-run-history.json
```json
{
  "kind": "db",
  "owner_ref": "DB-004@v1",
  "rule_refs": ["PR-05@v2", "PR-06@v2"],
  "body": {
    "from": "0007_guidance_history", "to": "0009_run_protection", "phase": "expand",
    "compatible_readers": ["v2-run-history"], "compatible_writers": ["v2-run-history"],
    "retire_after": "历史运行及交付依据需要长期保存",
    "rollback": "有历史重判记录或判定规范不同于原稿时拒绝退至 0007。0009 降级只撤销检测明细不可改、运行不可删这两项保护。",
    "operations": [
      {"op":"add_columns","table":"check_runs","columns":["artifact_doc_id VARCHAR(96) NULL","rulebook_summary JSONB NULL"]},
      {"op":"backfill","table":"check_runs","source":"paper_versions.check_run_id"},
      {"op":"unique","table":"check_runs","columns":["workspace_version_id","spec_snapshot_id"]},
      {"op":"create_table","table":"sealed_workspace_runs","columns":["run_id UUID PRIMARY KEY REFERENCES check_runs"]},
      {"op":"guard","table":"check_runs","detail":"保护工作空间运行及其明细"}
    ]
  }
}
```

## API-006@v1 运行历史与免重传重判
<a id="api-006-v1"></a>
状态：frozen
依赖：API-004@v1,DB-004@v1,PR-02@v1,PR-05@v2

本条记录检测删除前的接口。删除后运行历史与重判接口都不再提供，见 [API-013@v1](#api-013-v1)。

### 契约 contracts/api/workspace-run-history.json
```json
{
  "kind":"api","owner_ref":"API-006@v1","rule_refs":["PR-02@v1","PR-05@v2"],
  "body":{
    "operation":"GET /api/v2/workspaces/{workspace_id}/versions/{version_id} | GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/runs | GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/runs/{run_id} | POST /api/v2/workspaces/{workspace_id}/versions/{version_id}/runs",
    "direction":"provider","compatible_with":["v2-s0.5-polyglot-api"],
    "request":{"auth":"学生本人、当前负责导师或评审人可读，只有学生本人可发起重判","version_query":{"run_id":"可选 UUID，默认当前运行"},"post":"空请求体，仅当前未提交有效版本，规范由服务端选取"},
    "response":{"version":["upload_snapshot_id","spec_snapshot_id","current_run_id","run_id","runs","rulebook_summary","violations"],"runs":"运行摘要列表，按检测时间降序","detail":["spec_snapshot","rulebook_summary","artifact","violations"],"post":"幂等返回版本与规范对应的运行摘要"},
    "error_semantics":{"401":"未登录","403":"无工作空间权限或操作越权","404":"版本或运行不匹配","409":"草稿、规范或可用解析快照不满足重判条件","503":"产物不可读或存储异常"}
  }
}
```

## DB-005@v1 任务附件与班级建议历史
<a id="db-005-v1"></a>
状态：frozen
依赖：DB-004@v1,MOD-TASK@v1,PR-02@v1

### 契约 contracts/db/task-materials.json
```json
{
  "kind":"db","owner_ref":"DB-005@v1","rule_refs":["PR-02@v1"],
  "body":{
    "from":"0009_run_protection","to":"0010_task_materials","phase":"expand",
    "compatible_readers":["v2-materials"],"compatible_writers":["v2-materials"],
    "retire_after":"交付与教学记录仍依赖历史附件时保留","rollback":"资料表非空时阻止降级",
    "operations":[{"op":"create_table","table":"task_materials","columns":["id","task_id","author_id","class_id","kind","body","file_name","sha256","media_type","created_at"]},{"op":"guard","table":"task_materials","detail":"追加历史，禁止原位修改与删除。文件按内容摘要存放并在下载时校验。"}]
  }
}
```

## API-007@v1 任务资料聚合、选题建议与下载
<a id="api-007-v1"></a>
状态：frozen
依赖：API-002@v1,DB-005@v1,REQ-004@v2,PR-02@v1
入口：选题建议停用

### 契约 contracts/api/task-materials.json
```json
{
  "kind":"api","owner_ref":"API-007@v1","rule_refs":["PR-02@v1"],
  "body":{
    "operation":"GET /api/v2/tasks/{task_id}/materials | POST /api/v2/tasks/{task_id}/materials/templates | POST /api/v2/tasks/{task_id}/materials/advice | GET /api/v2/tasks/{task_id}/materials/{material_id}/file",
    "direction":"provider","compatible_with":["v2-s0"],
    "request":{"auth":"按任务可见性校验。建议和配图同时校验当前班级。","template":"任务创建教秘上传 DOCX 或 PDF 文件 file","advice":"导师向自己的适用班级 class_id 发布 body，可附 PNG 或 JPEG 文件 image","create_task":"提交与评审截止，缺省评审期 7 天。submission_policy 支持 formats 和 allow_resubmit，软约束。评分表缺省为 25/30/30/15，可自定义 1 至 8 项、权重合计 100。模板通过独立上传接口添加。"},
    "response":{"materials":["task","snapshot","templates","advice"],"file":"摘要校验后的二进制内容，禁止共享缓存","published":"追加的资料元数据，列表按新到旧排列"},
    "error_semantics":{"401":"未登录","403":"角色、班级或任务不匹配","404":"任务或文件不存在","409":"任务已结束，或发布建议时任务不在发布期","422":"格式、日期或内容非法","503":"附件缺失或摘要不符"}
  }
}
```

## DB-006@v1 工作空间问题与追加事件
<a id="db-006-v1"></a>
状态：frozen
依赖：DB-005@v1,MOD-ISSUE@v2,PR-03@v2
入口：停用，数据保留

本条记录检测删除前的结构。删除后事件的运行编号改为可空，见 [DB-008@v1](#db-008-v1)；处理说明和 AI 辅助标记见 [DB-009@v1](#db-009-v1)。

### 契约 contracts/db/issues.json
```json
{
  "kind":"db","owner_ref":"DB-006@v1","rule_refs":["PR-03@v2"],
  "body":{
    "from":"0010_task_materials","to":"0011_issues","phase":"expand",
    "compatible_readers":["v2-issues"],"compatible_writers":["v2-issues"],
    "retire_after":"交付、评审与复核仍引用问题时保留","rollback":"含问题历史的数据拒绝降级",
    "operations":[
      {"op":"create_table","table":"issues","columns":["id","workspace_id","source","automatic_key","rule_code","title","body","category","status","remaining","anchor","created_at"],"checks":["source=auto 时自动键与规则编号必填，source=manual 时二者为空","status IN (open,pending_confirmation,awaiting_review,closed)"]},
      {"op":"create_table","table":"issue_events","columns":["id","issue_id","version_id","run_id","automatic_run_id","actor_id","action","status","message","remaining","anchor","created_at"]},
      {"op":"guard","table":"issues","detail":"只导入当前有效稿的规则摘要。工作空间内自动键唯一。工作空间行锁串行化讨论和复检。"},
      {"op":"guard","table":"issue_events","detail":"仅追加，自动验证按问题及运行唯一。早到的高版本不受迟到的低版本影响。"}
    ]
  }
}
```

## API-008@v1 工作空间问题、评论及复核
<a id="api-008-v1"></a>
状态：frozen
依赖：DB-006@v1,REQ-006@v2,PR-03@v2
入口：停用

本条记录检测删除前的接口。删除后请求和响应都不再含运行编号，见 [API-013@v1](#api-013-v1)；意见导入与处理说明见 [API-015@v1](#api-015-v1) 和 [API-016@v1](#api-016-v1)。

### 契约 contracts/api/issues.json
```json
{
  "kind":"api","owner_ref":"API-008@v1","rule_refs":["PR-03@v2"],
  "body":{
    "operation":"GET /api/v2/workspaces/{workspace_id}/issues | POST /api/v2/workspaces/{workspace_id}/issues | POST /api/v2/workspaces/{workspace_id}/questions | POST /api/v2/workspaces/{workspace_id}/issues/{issue_id}/events",
    "direction":"provider","compatible_with":["v2-materials"],
    "request":{"auth":"本人及工作空间负责导师或评审人","create":"导师提意见、学生提问，字段相同：version_id、run_id、category（内容/方法/逻辑/其他）、title、body，以及段落定位（paragraph_index）或预览页定位（page、bbox、quads）和可选 excerpt","event":"version_id、run_id、action 和可选 message。双方评论，学生以新版申请复核，导师关闭或重开人工问题。"},
    "response":{"issue":["id","source","rule_code","title","body","category","status","remaining","anchor","events"],"history":"事件包含实际版本、运行、作者、时间、动作、状态、备注和定位。列表按创建时间倒序，事件按写入顺序。"},
    "error_semantics":{"401":"未登录","403":"角色或工作空间不匹配","404":"版本、问题或空间不存在","409":"状态冲突或缺少新稿","422":"段落不存在或输入无效","503":"解析记录不可用"}
  }
}
```

## ADR-004@v1 双模定位协议（paragraph / pdf_bbox）与原生 PDF 虚拟化渲染边界
<a id="adr-004-v1"></a>
状态：frozen
依赖：MOD-SPACE@v1,MOD-ISSUE@v2,MOD-ANALYZER@v2,REQ-010@v2,ADR-003@v1
入口：创建批注停用，原页阅读保留

决策内容：采用零数据库迁移的双模 `Issue.anchor` 协议与受鉴权分片 PDF 流架构。`issues.anchor` 与 `issue_events.anchor` 保持现有 JSONB 结构不变：缺省 `anchor_kind` 的全部历史与段落批注统一视为 `"paragraph"`；新增 `"pdf_bbox"` 模式采用以 PDF 旋转后视觉页左上角为原点的归一化坐标（`{x0, y0, x1, y1}`，全部满足 `0 <= x0 < x1 <= 1`、`0 <= y0 < y1 <= 1`），支持可选多行划词矩形数组 `quads`（上限 64 条）与可选 `paragraph_index`（图表/空白区允许为 `null`），消除不同缩放倍数与 DPI 下的定位漂移。`MOD-ANALYZER@v2` 保持 PDF IR 契约（`ir:{sha256}:v1`）与既有 pt 单位 `bbox` 字段不变，结合视觉页宽高同步输出归一化 `normalized_bbox: {x0, y0, x1, y1}` 至 PDF 渲染块与自动 Issue 锚点，兼顾 v1/S4 零破坏与历史已提交版本回退归一化。原版 PDF 仅由 `MOD-SPACE@v1` 提供支持单范围 `Range`（`206 Partial Content`）与私有缓存头的受鉴权流接口，配合前端 `pdfjs-dist` 与 `IntersectionObserver` 视口 ±2 页窗口虚拟化渲染及 Canvas 及时回收，确保 100 页真实 PDF 在单机 `2 vCPU / 4 GiB` 环境下首屏快启与内存可控。

决策问题：明确工作空间模块、分析子系统与问题模块在原版 PDF 分片流、归一化坐标透传与双模锚点校验中的写权与向后兼容边界
绑定模块路径：MOD-SPACE@v1,MOD-ANALYZER@v2,MOD-ISSUE@v2
关联边界规则：PR-02@v1,PR-03@v2,PR-07@v1
```mermaid
flowchart LR
    S["MOD-SPACE@v1\n鉴权分片 PDF 流与版本守卫"] -->|"Range 206 原版 PDF 流"| U["前端原生 PDF 批注画布\n视口窗口虚拟化渲染"]
    A["MOD-ANALYZER@v2\n视觉页 bbox 归一化透传"] -->|"normalized_bbox 只读投影"| S
    A -->|"段落位置，只读"| I["MOD-ISSUE@v2\n双模锚点校验与持久写者"]
    U -->|"框选或划词 pdf_bbox 建 Issue"| I
    I -->|"paragraph / pdf_bbox 双轨叠加"| U
```

### 契约 contracts/dto/pdf-bbox-anchor-v1.json
```json
{
  "kind": "dto",
  "owner_ref": "ADR-004@v1",
  "rule_refs": ["PR-03@v2", "PR-07@v1"],
  "body": {
    "from_mod": "MOD-ANALYZER@v2",
    "to_mod": "MOD-ISSUE@v2",
    "public_entry": "app.modules.issues.anchor.validate_and_normalize_anchor",
    "allowed_fields": [
      "anchor_kind",
      "version_id",
      "run_id",
      "page",
      "bbox",
      "normalized_bbox",
      "quads",
      "excerpt",
      "paragraph_index",
      "section",
      "scope",
      "fingerprint"
    ],
    "forbidden_imports": [
      "app.modules.auth.router",
      "app.modules.reviews",
      "app.modules.tasks"
    ],
    "authoritative_writer": "MOD-ISSUE@v2 为 issues.anchor 与 issue_events.anchor 的唯一校验与写入者；MOD-ANALYZER@v2 仅输出只读视觉页坐标与 normalized_bbox 投影，不直接修改人工或自动 Issue 关系记录",
    "error_map": {
      "INVALID_ANCHOR_KIND": "anchor_kind 非 paragraph/pdf_bbox 时返回 HTTP 422",
      "NON_PDF_BBOX": "对非 .pdf 版本提交 anchor_kind=pdf_bbox 时返回 HTTP 409",
      "INVALID_PAGE_RANGE": "page 非正整数或超过 paper.page_count 时返回 HTTP 422",
      "INVALID_BBOX_COORDS": "bbox 或 quads 含非有限数、越出 [0,1]、x0>=x1、y0>=y1 或 quads 超过 64 条时返回 HTTP 422",
      "INVALID_EXCERPT": "excerpt 超过 120 字符或含 NUL 空字符时返回 HTTP 422",
      "PARAGRAPH_NOT_FOUND": "显式提供 paragraph_index 但不存在于目标版本 IR 时返回 HTTP 422"
    }
  }
}
```

## PR-07@v1 原生 PDF 鉴权分片流与归一化坐标批注边界承诺
<a id="pr-07-v1"></a>
状态：frozen
依赖：REQ-010@v2,FLOW-006@v2,CON-001@v1,NFR-001@v1,MOD-SPACE@v1,MOD-ISSUE@v2,MOD-ANALYZER@v2
入口：创建批注停用，原页阅读保留
承诺：原版 PDF 流读口强制执行工作空间角色归属鉴权、文件完整性校验与私有防嗅探响应头（`Cache-Control: private, max-age=3600`、`X-Content-Type-Options: nosniff`、`Accept-Ranges: bytes`），完整支持 `HEAD` 与单范围 `Range` 分片传输（`206 Partial Content`）；双模 `Issue.anchor` 100% 兼容既有 `paragraph` 锚点并严格校验 `pdf_bbox` 页码、归一化区间 `[0, 1]`、`quads` 与摘录边界，同时向前端透传自动违规 PDF 归一化坐标；前端以视口窗口虚拟化渲染大页数 PDF，严格隔离跨版本几何坐标，并在三档视口保持零横向溢出
普通反例：未登录（401）、非 `.pdf` 版本（409）、非法或越界 `Range`（416）、非法 `pdf_bbox` 坐标/页码/摘录/段落索引（422）或过期 `run_id`（409）返回明确 4xx 拒绝（退出码 1）
核心击穿：跨学生/非负责导师/教秘越权下载未提交草稿 PDF、学生创建人工批注成功、非法 `pdf_bbox` 入库、破坏既有 `paragraph` 锚点或 v2.0 回归、或跨版本伪造旧 `bbox` 对齐返回退出码 2
缺证：双库服务、PDF 样本、前端渲染环境或探针配置缺失返回退出码 3

## API-009@v1 原版 PDF 分片鉴权流与双模 pdf_bbox 批注扩展 API
<a id="api-009-v1"></a>
状态：frozen
依赖：REQ-010@v2,FLOW-006@v2,CON-001@v1,NFR-001@v1,MOD-SPACE@v1,MOD-ISSUE@v2,MOD-ANALYZER@v2,API-004@v1,ADR-004@v1,PR-02@v1,PR-03@v2,PR-07@v1
入口：创建批注停用，原页阅读保留

在 100% 向后兼容既有 `API-003@v1`、`API-004@v1` 与工作空间问题接口的前提下，新增受鉴权原版 PDF 分片流读口（`GET`/`HEAD /source-pdf`），扩展人工创建 Issue 接口以支持 `anchor_kind = "pdf_bbox"`，并在自动 Issue 锚点与 PDF 渲染块读口补充归一化坐标 `normalized_bbox: {x0, y0, x1, y1}`，支撑前端原生 PDF 虚拟化阅读与双轨批注叠加。

### 契约 contracts/api/workspaces-pdf-annotations-v1.json
```json
{
  "kind": "api",
  "owner_ref": "API-009@v1",
  "rule_refs": ["PR-02@v1", "PR-03@v2", "PR-07@v1"],
  "body": {
    "operation": "GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/source-pdf | HEAD /api/v2/workspaces/{workspace_id}/versions/{version_id}/source-pdf | POST /api/v2/workspaces/{workspace_id}/issues (extended: anchor_kind=paragraph|pdf_bbox) | GET /api/v2/workspaces/{workspace_id}/issues (extended: normalized_bbox) | GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/blocks (extended: normalized_bbox)",
    "direction": "provider",
    "request": {
      "auth": "Bearer JWT（复用工作空间角色与教学归属鉴权：仅本人学生、所带导师或分配评审人可读；禁止跨学生、非负责导师与教秘读取未提交草稿；创建人工 Issue 仅限负责导师/评审人）",
      "source_pdf_headers": {
        "Range": "可选单段字节范围 bytes=<start>-<end> / bytes=<start>- / bytes=-<suffix>"
      },
      "create_manual_issue_paragraph": {
        "anchor_kind": "paragraph（缺省默认，向后兼容 v2.0）",
        "version_id": "uuid",
        "run_id": "uuid",
        "paragraph_index": "int",
        "category": "内容|方法|逻辑|其他",
        "title": "string (1..100)",
        "body": "string (1..3000)"
      },
      "create_manual_issue_pdf_bbox": {
        "anchor_kind": "pdf_bbox（仅限 .pdf 且已解析完成版本）",
        "version_id": "uuid",
        "run_id": "uuid",
        "page": "int (1..page_count)",
        "bbox": {"x0": "float [0,1)", "y0": "float [0,1)", "x1": "float (x0,1]", "y1": "float (y0,1]"},
        "quads": "list[[x0,y0,x1,y1]]|null (最多 64 项，每项满足 0<=x0<x1<=1 且 0<=y0<y1<=1)",
        "excerpt": "string|null (最多 120 字符，不含 NUL)",
        "paragraph_index": "int|null（非空时须存在于目标版本 IR，可由图表/空白区留空）",
        "category": "内容|方法|逻辑|其他",
        "title": "string (1..100)",
        "body": "string (1..3000)"
      }
    },
    "response": {
      "source_pdf_200": "application/pdf 完整字节流，固定响应头 Accept-Ranges: bytes、Content-Length、Cache-Control: private, max-age=3600、X-Content-Type-Options: nosniff、Content-Disposition: inline; filename*=UTF-8''...",
      "source_pdf_206": "application/pdf 分片字节流，附精确 Content-Range: bytes <start>-<end>/<total>、Content-Length 与上述安全/私有缓存响应头",
      "source_pdf_head": "200 OK 空响应体，携带完整 Content-Length 与 Accept-Ranges: bytes 等响应头供 pdfjs-dist 初始化分片范围",
      "issue_anchor_pdf_bbox": {
        "anchor_kind": "pdf_bbox",
        "version_id": "uuid",
        "run_id": "uuid",
        "page": "int",
        "bbox": {"x0": "float", "y0": "float", "x1": "float", "y1": "float"},
        "quads": "list[[x0,y0,x1,y1]]",
        "excerpt": "string",
        "paragraph_index": "int|null",
        "section": "string|null"
      },
      "issue_anchor_auto_extension": "保留全部既有字段，PDF 违规含有效坐标时补充 normalized_bbox: {x0, y0, x1, y1} | null",
      "blocks_item_extension": "保留既有 bbox（pt 数组），PDF 渲染块补充 normalized_bbox: {x0, y0, x1, y1} | null"
    },
    "error_semantics": {
      "401": "未认证或令牌失效",
      "403": "跨学生、非负责导师、教秘越权访问未提交草稿 PDF 或学生尝试创建人工批注 Issue",
      "404": "工作空间或有效版本不存在",
      "409": "非 .pdf 版本请求 source-pdf 或提交 pdf_bbox、版本未解析完成、run_id 过期，或原件 PDF 磁盘缺失/SHA-256 校验失败",
      "416": "Range 头语法非法或字节区间越界（附 Content-Range: bytes */<total>）",
      "422": "anchor_kind 非法、页码越界、bbox/quads 越界或倒置或含非有限数、excerpt 超 120 字或含 NUL、paragraph_index 不存在于所选版本"
    },
    "compatible_with": ["v2-s0.5", "v2-issues"]
  }
}
```

## ADR-005@v1 零中间件多进程实时广播边界（PostgreSQL LISTEN/NOTIFY + SSE）
<a id="adr-005-v1"></a>
状态：frozen
依赖：MOD-AUTH@v1,MOD-SPACE@v1,MOD-ISSUE@v2,MOD-ANALYZER@v2,REQ-011@v2,FLOW-007@v1
入口：意见相关事件停用，版本和解析事件保留

决策内容：延续单机 `2 vCPU / 4 GiB` 零重型中间件基线（已确认决策 D-08），采用 **PostgreSQL 事务内 `pg_notify('workspace_events', payload)` + 每进程单条专用 `LISTEN workspace_events` 连接 + FastAPI `StreamingResponse`（SSE）** 支撑工作空间实时协作同步，无需新增数据库表迁移或 Redis/RabbitMQ。所有变更写路径（新建人工 Issue、Issue 评论/复核/关闭/重开、上传版本、后台分析完成/失败、免重传重判）均在提交事务内调用 `pg_notify`，由 PostgreSQL 原生保证「提交才广播、回滚零幽灵事件」及多 `uvicorn` worker 跨进程扇出。每个 worker 维护按 `workspace_id` 分桶的有界内存环形缓冲（默认保留最近 128 条轻量信号）与有界订阅队列，支持 `Last-Event-ID` 增量补发与游标过期 `resync_required` 兜底；SSE 鉴权在建流前通过短生命周期 DB 会话完成并立即归还连接池，严禁长连接占用 SQLAlchemy 连接槽位；前端采用 `fetch` + `Authorization: Bearer` 流式解析，杜绝在 URL 查询串暴露 JWT。

决策问题：明确工作空间与问题模块在事务内事件发布、跨进程 LISTEN 扇出、连接池隔离与断线补偿中的职责与写权边界
绑定模块路径：MOD-AUTH@v1,MOD-SPACE@v1,MOD-ISSUE@v2,MOD-ANALYZER@v2
关联边界规则：PR-02@v1,PR-03@v2,PR-08@v1
```mermaid
flowchart LR
    W["MOD-ISSUE@v2 / MOD-SPACE@v1\n业务事务提交内 pg_notify"] -->|"事务提交后原子广播"| PG["PostgreSQL 18\nCHANNEL workspace_events"]
    PG -->|"LISTEN 跨 worker 扇出"| B["Worker 事件代理\n有界环形缓冲 + 订阅队列"]
    A["MOD-AUTH@v1\n短会话鉴权后即释放 DB 连接"] -->|"仅授权订阅者入队"| B
    B -->|"SSE: connected / workspace_event / resync_required"| C["前端工作空间\nfetch SSE + Last-Event-ID 断线重连"]
    C -->|"按需回源 REST 读取权威状态"| W
```

### 契约 contracts/event/workspace-events-v1.json
```json
{
  "kind": "event",
  "owner_ref": "ADR-005@v1",
  "rule_refs": ["PR-02@v1", "PR-08@v1"],
  "body": {
    "topic": "workspace_events",
    "direction": "producer",
    "payload": {
      "event_id": "string（单调递增可排序事件标识，作为 SSE id 与 Last-Event-ID 游标）",
      "workspace_id": "uuid",
      "kind": "issue_created|issue_event|version_uploaded|analysis_completed|analysis_failed|rejudge_completed",
      "entity_id": "uuid|string|null",
      "version_id": "uuid|null",
      "action": "string|null（issue_event 附带 comment|request_review|close|reopen|respond|return）",
      "actor_id": "uuid|null",
      "ts": "ISO-8601 UTC timestamp"
    },
    "error_semantics": {
      "ROLLBACK_NO_EMIT": "数据库事务回滚时 PostgreSQL 自动丢弃未提交 pg_notify，绝不向订阅者发出幽灵事件",
      "CURSOR_EXPIRED": "重连携带的 Last-Event-ID 不在有界环形缓冲时立即下发 event: resync_required 提示客户端全量回源",
      "SUBSCRIBER_OVERFLOW": "慢订阅队列达到上限时停止堆积并发送 event: resync_required，严禁阻塞 LISTEN 线程或其他工作空间",
      "PG_LISTEN_DROP": "专用 LISTEN 连接异常断开时后台指数退避自动重连并向现存订阅者发出 resync_required"
    },
    "compatible_with": ["v2-issues", "v2.1-s1"]
  }
}
```

## PR-08@v1 实时事件事务一致性、多进程广播、断线不漏与权限隔离承诺
<a id="pr-08-v1"></a>
状态：frozen
依赖：REQ-011@v2,FLOW-007@v1,CON-001@v1,NFR-001@v1,MOD-AUTH@v1,MOD-SPACE@v1,MOD-ISSUE@v2,MOD-ANALYZER@v2
入口：意见相关事件停用，版本和解析事件保留
承诺：工作空间 SSE 实时流入口在建流前严格执行角色与教学归属鉴权（禁止 URL 传 Token）并立即释放数据库连接池会话；所有变更通知在 PostgreSQL 事务内经 `pg_notify('workspace_events', ...)` 发出，保证事务回滚零幽灵事件、跨进程/多 worker 稳定扇出；断线重连携带 `Last-Event-ID` 在缓冲窗口内按序补发遗漏事件，超出窗口或队列溢出时显式下发 `resync_required` 触发全量回源；双浏览器会话无需手动刷新即可秒级同步批注与状态变更，前端界面保持语义 Token 与三档视口零溢出底线
普通反例：未登录（401）、跨学生/非负责导师/教秘越权订阅（403）或工作空间不存在（404）在建流前直接拒绝（退出码 1）
核心击穿：越权用户成功订阅工作空间事件流、事务回滚仍广播幽灵事件、多 worker 隔离实例漏收 PG `NOTIFY`、`Last-Event-ID` 断线丢事件且无 `resync_required`、或长连接泄漏占满数据库连接池返回退出码 2
缺证：PostgreSQL 18 / MongoDB 7.0 服务、前端渲染环境或实时探针配置缺失返回退出码 3

## API-010@v1 工作空间受鉴权 SSE 实时事件流接口
<a id="api-010-v1"></a>
状态：frozen
依赖：REQ-011@v2,FLOW-007@v1,CON-001@v1,NFR-001@v1,MOD-AUTH@v1,MOD-SPACE@v1,MOD-ISSUE@v2,API-009@v1,ADR-005@v1,PR-02@v1,PR-08@v1
入口：意见相关事件停用，版本和解析事件保留

新增面向已鉴权师生工作空间的只读 SSE 实时事件流端点 `GET /api/v2/workspaces/{workspace_id}/events/stream`，零破坏兼容全部既有 REST 读写接口；鉴权通过后立即释放关系数据库连接，以标准 `text/event-stream` 帧持续推送 `connected`、`workspace_event`、`resync_required` 与保活心跳注释。

### 契约 contracts/api/workspaces-events-stream-v1.json
```json
{
  "kind": "api",
  "owner_ref": "API-010@v1",
  "rule_refs": ["PR-02@v1", "PR-08@v1"],
  "body": {
    "operation": "GET /api/v2/workspaces/{workspace_id}/events/stream",
    "direction": "provider",
    "request": {
      "auth": "Authorization: Bearer <JWT>（禁止 URL query 传 token；仅限工作空间本人学生、所带导师或分配评审人，禁止跨学生、非负责导师与教秘访问未提交草稿工作空间）",
      "headers": {
        "Accept": "text/event-stream（可选）",
        "Last-Event-ID": "string|null（可选，断线重连时传入上次收到的事件 ID）"
      }
    },
    "response": {
      "headers": {
        "Content-Type": "text/event-stream; charset=utf-8",
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no"
      },
      "sse_events": {
        "connected": {"workspace_id": "uuid", "heartbeat_seconds": "int", "ts": "ISO-8601"},
        "workspace_event": "id: <event_id> + data: contracts/event/workspace-events-v1.json payload（仅含轻量变更元数据，不含论文正文与敏感信息）",
        "resync_required": {"workspace_id": "uuid", "reason": "cursor_expired|subscriber_overflow|listener_reconnected", "ts": "ISO-8601"},
        "heartbeat": "SSE 注释行 : heartbeat <ISO-8601>"
      }
    },
    "error_semantics": {
      "401": "未认证、令牌失效或会话已吊销（建流前直接返回 JSON 错误）",
      "403": "跨学生、非负责导师或教秘越权订阅未正式提交工作空间（建流前直接返回 JSON 错误）",
      "404": "工作空间不存在（建流前直接返回 JSON 错误）"
    },
    "compatible_with": ["v2-issues", "v2.1-s1"]
  }
}
```

## DB-007@v1 多轮盲审轮次、指派、不可变抽签审计与终评扩展契约（Expand）
<a id="db-007-v1"></a>
状态：frozen
依赖：REQ-012@v2,FLOW-008@v2,MOD-REVIEW@v1,MOD-TASK@v1,MOD-SPACE@v1,DB-002@v1,PR-04@v2
入口：盲审停用

在完全保留 v2.0 既有 `formal_submissions`、`final_reviews` 历史记录及防改删触发器的前提下，通过 `0015_blind_review_rounds` 迁移新增 `review_rounds`、`review_assignments` 与不可变 `review_draw_audit_logs` 三张表，并将 `final_reviews` 平滑扩展为支持同一正式交付的多评委/多轮次终评（历史记录默认 `round_no = 1`、`assignment_id = NULL`，唯一约束演进为 `(submission_id, round_no, reviewer_id)`）。

### 契约 contracts/db/v21-s3-blind-review-rounds.json
```json
{
  "kind": "db",
  "owner_ref": "DB-007@v1",
  "rule_refs": ["PR-02@v1", "PR-04@v2", "PR-09@v1"],
  "body": {
    "from": "0014_grace_and_task_audit",
    "to": "0015_blind_review_rounds",
    "phase": "expand",
    "compatible_readers": ["v2-reviews-api", "v2.1-s3-blind-review-api"],
    "compatible_writers": ["v2-reviews-api", "v2.1-s3-blind-review-api"],
    "retire_after": "长期保留（mentor_default 单评委历史终评与多轮盲审终评共享 final_reviews 表）",
    "rollback": "alembic downgrade 0014_grace_and_task_audit（无盲审多评委数据时可无损还原 uq_final_review_submission 并删除新增表与触发器；存在盲审轮次/审计记录或同提交多评委终评时安全拦截防数据损坏）",
    "operations": [
      {
        "op": "create_table",
        "table": "review_rounds",
        "columns": [
          "id UUID PK",
          "task_id UUID FK paper_tasks.id NOT NULL",
          "round_no INT NOT NULL CHECK (round_no >= 1)",
          "mode VARCHAR(24) NOT NULL CHECK (mode IN ('mentor_default','single_blind','double_blind','arbitration'))",
          "reviewers_per_paper INT NOT NULL DEFAULT 1 CHECK (reviewers_per_paper BETWEEN 1 AND 5)",
          "consensus_policy JSONB NOT NULL DEFAULT '{}'::jsonb",
          "reviewer_pool_ids JSONB NOT NULL DEFAULT '[]'::jsonb",
          "draw_seed VARCHAR(128) NOT NULL",
          "status VARCHAR(16) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','locked','completed'))",
          "created_by UUID FK users.id NOT NULL",
          "locked_at TIMESTAMPTZ NULL",
          "created_at TIMESTAMPTZ NOT NULL DEFAULT now()",
          "updated_at TIMESTAMPTZ NOT NULL DEFAULT now()",
          "UNIQUE(task_id, round_no)"
        ]
      },
      {
        "op": "create_table",
        "table": "review_assignments",
        "columns": [
          "id UUID PK",
          "round_id UUID FK review_rounds.id NOT NULL",
          "task_id UUID FK paper_tasks.id NOT NULL",
          "workspace_id UUID FK paper_workspaces.id NOT NULL",
          "submission_id UUID FK formal_submissions.id NOT NULL",
          "reviewer_id UUID FK users.id NOT NULL",
          "blind_code VARCHAR(32) NOT NULL",
          "status VARCHAR(16) NOT NULL DEFAULT 'assigned' CHECK (status IN ('assigned','in_progress','submitted','recused'))",
          "recused_reason TEXT NULL",
          "assigned_by UUID FK users.id NOT NULL",
          "assigned_at TIMESTAMPTZ NOT NULL DEFAULT now()",
          "updated_at TIMESTAMPTZ NOT NULL DEFAULT now()",
          "UNIQUE(round_id, blind_code)",
          "UNIQUE(round_id, submission_id, reviewer_id)"
        ]
      },
      {
        "op": "create_table_with_immutable_trigger",
        "table": "review_draw_audit_logs",
        "trigger": "immutable_review_draw_audit_logs BEFORE UPDATE OR DELETE -> ERRCODE 23514",
        "columns": [
          "id UUID PK",
          "task_id UUID FK paper_tasks.id NOT NULL",
          "round_id UUID FK review_rounds.id NOT NULL",
          "assignment_id UUID FK review_assignments.id NULL",
          "actor_id UUID FK users.id NOT NULL",
          "action VARCHAR(32) NOT NULL CHECK (action IN ('create_round','preview_draw','lock_draw','recuse','reassign'))",
          "reason TEXT NOT NULL DEFAULT ''",
          "details JSONB NOT NULL DEFAULT '{}'::jsonb",
          "created_at TIMESTAMPTZ NOT NULL DEFAULT now()"
        ]
      },
      {
        "op": "alter_table_expand",
        "table": "final_reviews",
        "columns": [
          "round_no INT NOT NULL DEFAULT 1 CHECK (round_no >= 1)",
          "assignment_id UUID NULL REFERENCES review_assignments(id)"
        ],
        "constraint_evolution": "DROP CONSTRAINT uq_final_review_submission -> ADD CONSTRAINT uq_final_review_submission_round_reviewer UNIQUE(submission_id, round_no, reviewer_id)"
      }
    ]
  }
}
```

## ADR-006@v1 冲突回避确定性抽签与双盲严格脱敏边界（D-09）
<a id="adr-006-v1"></a>
状态：frozen
依赖：MOD-AUTH@v1,MOD-TASK@v1,MOD-SPACE@v1,MOD-ISSUE@v2,MOD-REVIEW@v1,REQ-012@v2,FLOW-008@v2,DB-007@v1
入口：盲审停用

决策内容：延续单机 `2 vCPU / 4 GiB` 轻量架构与已确认决策 `D-09`，由 `MOD-REVIEW@v1` 统一承担多轮盲审抽签、回避改派审计与双盲脱敏投影职责。抽签算法以纯确定性顺序执行四项硬回避约束（非本人、非现导师、非 `guidance_history` 历史指导导师、非该提交当前/前置轮次已评或重复评委），并在合法候选中按「本轮已分配篇数升序 → 同任务历史总分配篇数升序 → `sha256(draw_seed:submission_id:reviewer_id)` 升序」择优分配；任一提交无法凑齐 `reviewers_per_paper` 位合法评委时立即返回结构化冲突清单并拒绝锁定。双盲模式下，服务端经独立纯函数投影器构造盲审 DTO（彻底移除学生/导师/班级/原文件名字段，仅保留 `blind_code` 与固化交付检测摘要），并复用 PyMuPDF 剥离原件 PDF Document Info 与 XMP 元数据后按 `sha256` 缓存只读脱敏副本、经 `blind_code` 文件名流式分发；同步在学生正式提交预览/确认环节提供「盲审正文脱敏自查清单」，杜绝脆弱的后端正则正文涂改。盲审评委绝不获得原工作空间过程草稿、版本链、私密人工 Issue 或 SSE 实时事件流的访问权限。

决策问题：明确评审模块、工作空间模块与问题模块在冲突回避抽签、双盲响应体脱敏投影、PDF 元数据剥离流与过程协作隔离中的写权与防泄漏边界
绑定模块路径：MOD-AUTH@v1,MOD-TASK@v1,MOD-SPACE@v1,MOD-ISSUE@v2,MOD-REVIEW@v1
关联边界规则：PR-02@v1,PR-04@v2,PR-09@v1
```mermaid
flowchart LR
    SEC["教秘\nMOD-TASK@v1 / MOD-REVIEW@v1"] -->|"1. 预览与锁定确定性抽签"| DRAW["冲突回避抽签器\n4 项硬回避 + 负载均衡"]
    GH["guidance_history / paper_workspaces"] -->|"只读回避集合"| DRAW
    DRAW -->|"2. 原子落库"| DB["review_rounds / review_assignments\n+ 不可变 review_draw_audit_logs"]
    DB -->|"3. 盲审指派鉴权"| PROJ["双盲匿名 DTO 投影器\n+ PDF Info/XMP 元数据剥离缓存"]
    PROJ -->|"仅 blind_code / 固化摘要 / 脱敏流"| REV["盲审评委\n双盲连续终评队列"]
    REV -->|"4. 写入多评委终评"| FR["final_reviews\n(submission_id, round_no, reviewer_id)"]
```

### 契约 contracts/dto/blind-review-redaction-v1.json
```json
{
  "kind": "dto",
  "owner_ref": "ADR-006@v1",
  "rule_refs": ["PR-02@v1", "PR-04@v2", "PR-09@v1"],
  "body": {
    "from_mod": "MOD-SPACE@v1",
    "to_mod": "MOD-REVIEW@v1",
    "public_entry": "app.modules.reviews.blind.project_blind_assignment_dto",
    "allowed_fields": [
      "assignment_id",
      "round_id",
      "round_no",
      "mode",
      "blind_code",
      "status",
      "task_id",
      "task_title",
      "submission_id",
      "submission_sequence",
      "submitted_at",
      "is_overdue",
      "file_ext",
      "file_size",
      "spec_version",
      "spec_name",
      "auto_verdict",
      "auto_score",
      "error_count",
      "warning_count",
      "auto_issues",
      "rubric_config",
      "review_state",
      "review",
      "assigned_at"
    ],
    "forbidden_fields": [
      "student_id",
      "student_name",
      "student_no",
      "class_id",
      "class_name",
      "mentor_id",
      "mentor_name",
      "file_name",
      "submitted_by",
      "manual_issues",
      "grace_grant",
      "workspace_id"
    ],
    "forbidden_imports": [
      "app.modules.issues.router",
      "app.modules.workspaces.events"
    ],
    "pdf_metadata_redaction": "剥离 PDF Document Info（author/creator/producer/title/subject/keywords）与 XMP XML 元数据，按 sha256 缓存于 storage/blind-redacted-pdfs/，Content-Disposition 仅输出 <blind_code>.pdf",
    "authoritative_writer": "MOD-REVIEW@v1 为 review_rounds、review_assignments、review_draw_audit_logs 与盲审 final_reviews 的唯一写者；盲审评委无权读写原工作空间版本链、人工 Issue 或实时事件流",
    "error_map": {
      "CONFLICT_UNSOLVABLE": "候选评委满足 4 项硬回避条件的人数不足 reviewers_per_paper 时返回 HTTP 409 并附逐篇冲突明细",
      "ROUND_ALREADY_LOCKED": "对已锁定轮次重复锁定或修改参数返回 HTTP 409",
      "BLIND_ISOLATION_DENIED": "盲审评委越权访问工作空间过程草稿/Issue/SSE 或他人指派返回 HTTP 403",
      "REASSIGN_CONFLICT": "教秘改派目标评委违反任一硬回避约束返回 HTTP 409"
    }
  }
}
```

## PR-09@v1 多轮盲审迁移兼容、硬回避抽签与双盲零泄漏承诺
<a id="pr-09-v1"></a>
状态：frozen
依赖：REQ-012@v2,FLOW-008@v2,CON-001@v1,BR-001@v3,NFR-001@v1,MOD-AUTH@v1,MOD-TASK@v1,MOD-SPACE@v1,MOD-ISSUE@v2,MOD-REVIEW@v1,DB-007@v1,ADR-006@v1
入口：盲审停用
承诺：`0014 ↔ 0015` 迁移可往返且 100% 保留 v2.0 历史终评记录，`review_draw_audit_logs` 与已提交 `final_reviews` 不可改删；冲突回避抽签与改派严格执行 4 项硬回避约束（含 `guidance_history` 历史导师）且无解显式 409 拦截；双盲模式下接口响应体、原件下载与分片 PDF 流（含 Info/XMP 元数据）零学生/原导师/班级/原文件名泄漏，盲审评委严禁访问原工作空间过程草稿、人工 Issue 与实时事件流，学生端隐藏盲审评委身份；前端落地教秘轮次抽签、学生脱敏自查清单与双盲连续终评队列且三档视口零横向溢出
普通反例：非教秘管理轮次/抽签/审计（403）、无解抽签或改派冲突（409）、非法轮次参数或重复锁定（422/409）、非受派评委读写指派（403）、未登录（401）返回明确 4xx 拒绝（退出码 1）
核心击穿：`0015` 迁移破坏 v2.0 历史终评、抽签或改派将论文分配给学生本人/现导师/历史原导师、双盲队列/详情/PDF 元数据或响应头泄漏学生或导师身份信息、盲审评委成功读取工作空间过程草稿或私密 Issue、或修改/删除不可变抽签审计表成功返回退出码 2
缺证：PostgreSQL 18 / MongoDB 7.0 服务、PyMuPDF、前端渲染环境或探针配置缺失返回退出码 3

## API-011@v1 多轮盲审轮次抽签、双盲连续终评与脱敏分片流 API
<a id="api-011-v1"></a>
状态：frozen
依赖：REQ-012@v2,FLOW-008@v2,CON-001@v1,BR-001@v3,NFR-001@v1,MOD-AUTH@v1,MOD-TASK@v1,MOD-SPACE@v1,MOD-REVIEW@v1,DB-007@v1,ADR-006@v1,API-009@v1,PR-02@v1,PR-04@v2,PR-09@v1
入口：盲审停用

新增教秘多轮盲审轮次创建、确定性冲突回避抽签预览/锁定、回避与改派及不可变审计查询接口，以及盲审评委专用双盲连续终评队列、草稿/终评提交与脱敏原件 PDF 分片流接口；同时兼容扩展学生正式提交预览（补充盲审脱敏自查清单）与工作空间终评查询（对学生隐藏盲审评委身份），100% 保持既有 v2.0 导师默认终评与工作空间接口兼容。

### 契约 contracts/api/blind-review-rounds-v1.json
```json
{
  "kind": "api",
  "owner_ref": "API-011@v1",
  "rule_refs": ["PR-02@v1", "PR-04@v2", "PR-09@v1"],
  "body": {
    "operation": "POST /api/v2/tasks/{task_id}/review-rounds | GET /api/v2/tasks/{task_id}/review-rounds | POST /api/v2/tasks/{task_id}/review-rounds/{round_id}/preview-draw | POST /api/v2/tasks/{task_id}/review-rounds/{round_id}/lock | GET /api/v2/tasks/{task_id}/review-rounds/{round_id}/audit-logs | POST /api/v2/review-assignments/{assignment_id}/recuse | POST /api/v2/review-assignments/{assignment_id}/reassign | GET /api/v2/blind-reviews/queue | GET /api/v2/blind-reviews/{assignment_id} | PUT /api/v2/blind-reviews/{assignment_id}/draft | POST /api/v2/blind-reviews/{assignment_id}/submit | HEAD /api/v2/blind-reviews/{assignment_id}/source-pdf | GET /api/v2/blind-reviews/{assignment_id}/source-pdf | GET /api/v2/blind-reviews/{assignment_id}/original",
    "direction": "provider",
    "request": {
      "auth": "Bearer JWT；轮次配置/抽签/改派/审计仅限教秘（secretary）；盲审队列/详情/草稿/提交/脱敏原件仅限当前受派评委（mentor 且 assignment.reviewer_id == actor.id 且 status != recused）",
      "create_round": {
        "mode": "mentor_default|single_blind|double_blind|arbitration",
        "reviewers_per_paper": "int (1..5)",
        "reviewer_pool_ids": "list[uuid]（可选，默认取任务目标班级或全平台活跃导师）",
        "draw_seed": "string|null（缺省由服务端生成可复演种子）",
        "consensus_policy": "object|null（预留 V2.1-S4 仲裁阈值配置）"
      },
      "recuse": {"reason": "string (1..1000)"},
      "reassign": {"new_reviewer_id": "uuid", "reason": "string (1..1000)"},
      "blind_draft_and_submit": "复用四维评分表与 ReviewDraftInput / ReviewSubmitInput（不含向原工作空间建私密人工 Issue 开关）"
    },
    "response": {
      "preview_draw": {
        "round_id": "uuid",
        "draw_seed": "string",
        "solvable": "bool",
        "total_submissions": "int",
        "assignments": "list[{submission_id, blind_code, reviewer_id, reviewer_name}]",
        "workload": "list[{reviewer_id, reviewer_name, round_assigned, historical_assigned}]",
        "conflicts": "list[{submission_id, required, eligible_count, excluded_reasons}]"
      },
      "blind_queue_and_detail": "double_blind 模式严格遵循 contracts/dto/blind-review-redaction-v1.json 匿名投影，零学生/导师/班级/原文件名字段",
      "blind_source_pdf": "application/pdf 脱敏字节流（剥离 Info/XMP Metadata），支持 HEAD 与单范围 Range 206，固定响应头 Cache-Control: private, no-store、X-Content-Type-Options: nosniff、Content-Disposition: inline; filename=\"<blind_code>.pdf\"",
      "submission_preview_extension": "新增 blind_review_mode（null|single_blind|double_blind）与 blind_self_checklist（list[string]）供 D-09 学生自查确认",
      "workspace_reviews_extension": "学生读取盲审轮次已提交终评时 reviewer_id 为 null、reviewer_name 脱敏为「匿名评审专家 A/B」"
    },
    "error_semantics": {
      "401": "未认证或令牌失效",
      "403": "角色不匹配、访问非本人受派盲审记录、已回避评委继续读取，或盲审评委越权访问工作空间过程草稿/Issue/SSE",
      "404": "任务、轮次或盲审指派不存在",
      "409": "抽签无解（附冲突明细）、轮次已锁定不可重复锁定、改派评委违反硬回避约束、非 PDF 版本请求 source-pdf 或终评已提交不可修改",
      "416": "盲审 source-pdf 请求 Range 非法或越界",
      "422": "模式/评委数/评分维度或回避改派理由非法"
    },
    "compatible_with": ["v2-reviews", "v2.1-s1", "v2.1-s2"]
  }
}
```

## ADR-007@v1 零迁移多评委分歧仲裁引擎、多轮看板导出与 PDF 边角解析增强边界
<a id="adr-007-v1"></a>
状态：frozen
依赖：MOD-AUTH@v1,MOD-TASK@v1,MOD-SPACE@v1,MOD-REVIEW@v1,MOD-ANALYZER@v2,REQ-013@v1,DB-007@v1,ADR-003@v1,ADR-005@v1,ADR-006@v1
入口：仲裁、多轮统计和自定义权重停用，PDF 解析修正保留

决策内容：在维持 `0015_blind_review_rounds` 零新增关系表迁移的前提下，由 `MOD-REVIEW@v1` 新增纯确定性共识聚合与仲裁判定模块 `app.modules.reviews.consensus`（唯一权威口径），直接依据 `review_rounds`、`review_assignments` 与 `final_reviews` 计算每篇正式交付的聚合状态（`not_applicable | pending | agreed | disputed | arbitrated`）、最终结论、均值/仲裁加权分、分歧原因与分差，消除冗余状态列漂移风险。工作空间状态约束 `ck_paper_workspaces_status` 保持向后兼容不变：多评委轮次未完成或处于 `disputed` 分歧待仲裁时，`paper_workspaces.status` 维持 `submitted` 不提前定稿；仅当达成一致共识（`agreed`）或仲裁提交完成（`arbitrated`）时，才在提交同一事务内推进 `paper_workspaces.status` 并经 `MOD-SPACE@v1` 的 `publish_workspace_event` 发送实时通知。教秘汇总看板与 CSV/XLSX 导出（`dashboard.py`）消费同一聚合结果，在既有 18 列之后追加多轮与仲裁列以保持向后兼容与三端（页面/CSV/XLSX）逐行一致。`MOD-TASK@v1` 放开既有 `paper_tasks.rubric_config` JSONB 字段的自定义权重校验（1–8 维度、唯一键、正权重且总和严格等于 100，缺省 `FIXED_RUBRIC`）。`MOD-ANALYZER@v2` 在 `app/parsers/base.py` 与 `app/parsers/pdf_parser.py` 中对 4 类真实 PDF 边角（非编号汉字词首 `^表` 正文误认、左对齐正文续行误认图题、下置表题三线表底线 2pt 贴合容差、矢量流程图顶部短标签归入 `in_figure`）实施确定性几何/词法消歧，不修改 `DocumentIR` 结构定义。

决策问题：明确评审聚合与仲裁定稿的单一事实源边界、工作空间状态机兼容策略、多轮看板导出一致性与 PDF 解析边角修复的模块写权
绑定模块路径：MOD-TASK@v1,MOD-SPACE@v1,MOD-REVIEW@v1,MOD-ANALYZER@v2
关联边界规则：PR-01@v2,PR-02@v1,PR-04@v2,PR-08@v1,PR-09@v1,PR-10@v1
```mermaid
flowchart LR
    FR["final_reviews + review_assignments\n(0015_blind_review_rounds)"] -->|"1. 单一事实源读取"| CONS["MOD-REVIEW@v1\nconsensus.evaluate_submission_consensus"]
    CONS -->|"agreed / arbitrated"| WS["MOD-SPACE@v1\npaper_workspaces.status 定稿 + PG NOTIFY"]
    CONS -->|"disputed"| ARB["教秘发起 arbitration 仲裁轮次\n4 项硬回避含前置评委"]
    ARB -->|"仲裁指派与提交"| FR
    CONS -->|"统一聚合投影"| DASH["教秘实时汇总看板\nAPI / CSV / XLSX 同源输出"]
```

### 有评审轮次时，由谁定稿

一次正式提交只有一个定稿来源。轮次锁定并给这次提交派了评委后，结论只来自这些评委，导师的常规终评不再适用。

| 这次提交的情况 | 谁定稿 | 导师的常规终评 |
|---|---|---|
| 没有派过评委，包括学生退回后的重新提交 | 导师 | 照常 |
| 已派评委，还没有结论，包括分歧待仲裁 | 评委 | 不在待评队列和待办里，暂存、提交返回 409 |
| 评委意见一致或仲裁完成 | 评委 | 同上 |
| 导师先终评，教秘之后才锁定轮次 | 评委 | 已提交的保留在「已终评」列表里，只作记录 |

- 按「这次提交」判断，不按任务判断。派过的评委全部回避、还没有改派时，仍由轮次负责，等教秘改派。
- 导师在锁定前暂存的草稿留在库中，不再显示，也不能提交。
- 导师提交终评和教秘锁定轮次同时发生时，按谁先写入算，不会出现两边都生效。
- 已知限制：评审没结束时，学生仍可再次正式提交（任务默认允许截止前自主重交）。新提交没有派评委，由导师定稿，等于绕开盲审；旧提交定稿后，论文还会被标成「已终评」。2026-12-23 用户决定暂不修。要用盲审的任务，教秘建任务时应取消勾选「允许学生在截止前自主重交」，取消后被退回的论文仍可重交。

### 学生看到的结论

论文页、交付记录和待办都读同一个结论，由聚合函数给出，页面不自己从评审记录里挑。

| 状态 | 页面显示 |
|---|---|
| 还没有人终评 | 待导师终评 |
| 评委还没评完，或分歧待仲裁 | 评委评审中，不给出最终结论和分数 |
| 已定稿 | 结论和分数。一致时取平均分，仲裁时取仲裁分 |

交付记录在结论下面逐条列出每位评委已提交的意见，用匿名代号。评审没结束时注明「以最终结论为准」。

### 契约 contracts/dto/review-consensus-v1.json
```json
{
  "kind": "dto",
  "owner_ref": "ADR-007@v1",
  "rule_refs": ["PR-04@v2", "PR-09@v1", "PR-10@v1"],
  "body": {
    "from_mod": "MOD-REVIEW@v1",
    "to_mod": "MOD-SPACE@v1",
    "public_entry": "app.modules.reviews.consensus.evaluate_submission_consensus",
    "allowed_fields": [
      "submission_id",
      "workspace_id",
      "round_no",
      "round_mode",
      "effective_reviewer_count",
      "submitted_review_count",
      "consensus_status",
      "dispute_reason",
      "score_spread",
      "arbitration_triggered",
      "arbitration_round_no",
      "final_verdict",
      "final_weighted_score",
      "finalized_at",
      "reviewer_breakdown"
    ],
    "forbidden_imports": [
      "app.parsers.pdf_parser",
      "app.engine.render_blocks"
    ],
    "consensus_rules": {
      "unanimous_within_spread": "全部有效评委结论相同且（若配置 max_score_spread）最高分与最低分之差 <= max_score_spread -> agreed，均值定稿",
      "disputed": "全部有效评委已提交但存在不同结论或分差 > max_score_spread 且尚未完成仲裁 -> disputed，工作空间保持 submitted",
      "arbitrated": "针对分歧提交创建的 arbitration 轮次有效评委完成提交 -> arbitrated，以仲裁结论与仲裁加权分最终定稿",
      "round_owns_submission": "提交在已锁定或已完成的轮次中有指派（含已回避）-> 导师常规终评不适用"
    },
    "authoritative_writer": "MOD-REVIEW@v1 负责聚合判定、仲裁轮次派发与终评提交事务内同步推进 paper_workspaces.status；教秘看板与导出只读消费同一聚合函数",
    "error_map": {
      "NO_DISPUTED_SUBMISSIONS": "任务无待仲裁分歧提交或指定 target_submission_ids 包含非分歧提交时返回 HTTP 409",
      "ARBITRATION_POOL_EXHAUSTED": "剔除本人/现导师/历史导师/前置轮次评委后候选不足时返回 HTTP 409 与冲突明细",
      "INVALID_RUBRIC_CONFIG": "自定义评分表维度重复、非正权重或总权重不等于 100 时返回 HTTP 422",
      "INVALID_CONSENSUS_POLICY": "max_score_spread 非正数或大于 100 或 mode 非法时返回 HTTP 422"
    }
  }
}
```

## PR-10@v1 多评委聚合仲裁、多轮看板同源导出与 PDF 边角解析承诺
<a id="pr-10-v1"></a>
状态：frozen
依赖：REQ-013@v1,FLOW-009@v1,CON-001@v1,BR-001@v3,NFR-001@v1,MOD-AUTH@v1,MOD-TASK@v1,MOD-SPACE@v1,MOD-REVIEW@v1,MOD-ANALYZER@v2,DB-007@v1,ADR-007@v1
入口：仲裁、多轮统计和自定义权重停用，PDF 解析修正保留
承诺：多评委盲审全员提交后确定性触发一致定稿或分歧挂起（`disputed`），分歧稿件在仲裁完成前绝不提前定稿；仲裁抽签严格硬回避学生本人、现导师、`guidance_history` 历史原导师及前置轮次全部已评/已指派评委，仲裁提交后自动最终定稿并经 `workspace_events` 实时通知；教秘实时汇总看板与 CSV/XLSX 导出在多轮盲审与仲裁场景下保持逐行口径 100% 一致且中和 CSV 公式注入；任务创建支持总权重 100% 的自定义评分表且缺省向后兼容；PDF 解析引擎对 4 类边角版面（原见于旧样本 `sample_echarts` p.55、`sample_stat` p.32、`sample_table` p.33、`sample_fl` p.10，现用合成样本重现）准确消歧且既有全量回归零退化；前端落地仲裁触发、多轮看板筛选导出与自定义评分权重编辑且 `prescreen` 零硬错/Slop/Advisory、三档视口零横向溢出
普通反例：非教秘访问仲裁聚合或导出（403）、无分歧提交时创建仲裁轮次（409）、仲裁候选池剔除前置评委后不足（409）、非法 `consensus_policy` 或总和不等于 100 的自定义评分表（422）、未登录（401）返回明确 4xx 拒绝（退出码 1）
核心击穿：分歧稿件未仲裁即提前定稿、仲裁抽签指派给前置盲审评委或指导教师、看板与 CSV/XLSX 聚合数据不一致、CSV 未防公式注入、自定义非法评分表入库、或 PDF 修复破坏既有 Golden/真实样本解析断言返回退出码 2
缺证：PostgreSQL 18 / MongoDB 7.0 服务、真实 PDF 样本目录、前端渲染环境或探针配置缺失返回退出码 3

## API-012@v1 多评委聚合仲裁、多轮看板导出与自定义评分权重扩展 API
<a id="api-012-v1"></a>
状态：frozen
依赖：REQ-013@v1,FLOW-009@v1,CON-001@v1,BR-001@v3,NFR-001@v1,MOD-AUTH@v1,MOD-TASK@v1,MOD-SPACE@v1,MOD-REVIEW@v1,DB-007@v1,ADR-007@v1,API-011@v1,PR-02@v1,PR-04@v2,PR-09@v1,PR-10@v1
入口：仲裁、多轮统计和自定义权重停用，PDF 解析修正保留

在 100% 向后兼容既有 `API-011@v1`、教秘汇总看板（`/dashboard` 与 `/dashboard/export`）及任务创建接口的前提下，新增任务级多评委聚合与分歧查询读口，扩展仲裁轮次创建/预览/锁定（按分歧提交定向抽签并硬回避前置评委）、盲审终评提交自动聚合定稿与 SSE 同步、教秘看板/CSV/XLSX 多轮字段与 `disputed`/`arbitrated` 筛选，以及任务自定义 `rubric_config` 权重校验。

### 契约 contracts/api/review-consensus-dashboard-v1.json
```json
{
  "kind": "api",
  "owner_ref": "API-012@v1",
  "rule_refs": ["PR-02@v1", "PR-04@v2", "PR-09@v1", "PR-10@v1"],
  "body": {
    "operation": "GET /api/v2/tasks/{task_id}/review-rounds/consensus | POST /api/v2/tasks/{task_id}/review-rounds (extended: mode=arbitration, target_submission_ids, consensus_policy) | POST /api/v2/blind-reviews/{assignment_id}/submit (extended: consensus & auto-finalize) | GET /api/v2/tasks/{task_id}/dashboard (extended: stage=disputed|arbitrated & multi-round fields) | GET /api/v2/tasks/{task_id}/dashboard/export (extended: multi-round CSV/XLSX columns) | POST /api/v2/tasks (extended: custom rubric_config sum=100)",
    "direction": "provider",
    "request": {
      "auth": "Bearer JWT；聚合查询、仲裁轮次配置、看板与导出、创建任务仅限教秘（secretary）；盲审与仲裁终评提交仅限当前受派评委（mentor）",
      "consensus_policy": {
        "mode": "unanimous（默认）",
        "max_score_spread": "number|null（可选，(0, 100]，超出即触发分歧）"
      },
      "arbitration_round": {
        "mode": "arbitration",
        "reviewers_per_paper": "int (默认 1，1..3)",
        "target_submission_ids": "list[uuid]|null（缺省自动纳入本任务全部当前 disputed 提交；若显式传入则须全部为当前 disputed 提交）",
        "reviewer_pool_ids": "list[uuid]（可选，自动硬回避学生/现导师/历史导师/前置轮次全部评委）"
      },
      "custom_rubric_config": "list[{id: slug, label: 1..40 chars, weight: positive number}]（1..8 项，id 唯一且权重总和严格等于 100；缺省采用四维 25/30/30/15）"
    },
    "response": {
      "consensus_summary": {
        "task_id": "uuid",
        "counts": "{total_submissions, pending, agreed, disputed, arbitrated}",
        "items": "list[contracts/dto/review-consensus-v1.json]"
      },
      "dashboard_extension": "summary.review_progress 新增 disputed，summary 新增 multi_round；每行新增 round_no、round_mode、effective_reviewer_count、submitted_review_count、consensus_status、dispute_reason、score_spread、arbitration_triggered、arbitration_round_no、reviewer_summary；支持 stage=disputed|arbitrated 筛选",
      "submission_conclusion": "GET /api/v2/workspaces/{workspace_id}/submissions 每项新增 conclusion：{state: waiting|reviewing|final, by: mentor|round, verdict, weighted_score}；state 不为 final 时 verdict 与 weighted_score 为 null",
      "export_extension": "在既有 18 列之后追加 7 个多轮/仲裁列，CSV 维持 UTF-8 BOM 与公式注入中和，XLSX 与 CSV 及页面 rows 逐行值一致"
    },
    "error_semantics": {
      "401": "未认证或令牌失效",
      "403": "非教秘访问多轮聚合、仲裁派发或看板导出，或非受派评委提交仲裁终评",
      "404": "任务、轮次或提交不存在",
      "409": "任务无待仲裁分歧提交、指定目标非分歧态、仲裁抽签剔除前置评委与导师后无可用候选、或导师对已派评委的提交暂存或提交常规终评",
      "422": "consensus_policy 参数非法、或自定义 rubric_config 维度重复/非正数/总权重不等于 100"
    },
    "compatible_with": ["v2-reviews", "v2.1-s3"]
  }
}
```

## ADR-008@v1 规则检测一次删除
<a id="adr-008-v1"></a>
状态：frozen
依赖：REQ-002@v3,REQ-005@v3,REQ-006@v2,REQ-007@v3,REQ-008@v3,BR-002@v1,ADR-001@v2

决策内容：规则检测直接删除，不设停用期，不修规则，也不迁入个人论文工作区。检测表和其中的数据留在库里，平台不再读写。

| 依据 | 事实 |
|---|---|
| 检测不可靠 | 一篇 104 页论文报出 1116 条，估计约 17% 成立；自动修复会把符合指南的参考文献改错，而同一套规则复查仍给满分。证据见[反例报告](../../4-agent-exchange/detection-audit/规则检测反例.md) |
| 没有发现需要兼容的旧交付 | 2026-12-21 查开发库：正式提交、终评、盲审轮次、在线修订会话均为 0 行；210 条意见中 206 条由检测自动生成 |
| 没有发现 v2 部署成功的记录 | 部署流水线最后一次成功是 2026-11-25，早于 v2；此后 7 次均失败。服务器上的数据没有直接核实 |

**前提**：任何要升级的数据库里都没有正式提交。升级前先查正式提交表，行数不为 0 就停止升级，先设计旧交付怎样读取。

### 去向

| 部分 | 去向 |
|---|---|
| 文档解析、渲染块、DOCX 预览、批注绘制、通用文本工具 | 留在解析子系统，删除前先与规则代码分开 |
| 批注版 PDF 导出 | 保留，只画人工意见 |
| 旧版 v1 批次检测、在线修订、自动修复、AI 修订建议 | 删除 |
| 规则目录、判定、规则归并、自动建单、单篇与批量重判、格式分、看板检测列 | 删除 |
| 平台的模型服务配置 | 随 AI 修订建议删除，平台不再有任何模型调用入口（BR-001） |
| 规范模板与快照 | 保留，新快照不含检测规则 |
| 检测记录、违规明细、自动问题单、修订会话、文档库中的检测产物 | 表和数据保留，不提供查询入口。孤儿清理仍把它们视为被引用 |

### 规则所管的要求由谁承接

| 承接处 | 数量 | 内容 |
|---|---:|---|
| 学校模板 | 12 | 纸张、页边距、行距、页眉文字与横线、页码，以及声明、中英文摘要、目录、标题、正文的排版 |
| 提交前清单 | 5 | 文件名、封面要素、必备模块、模块顺序、字数 |
| 解析提示 | 1 | 扫描版 PDF 无法定位文字 |
| 个人论文工作区 | 3 | 图表编号与题注、参考文献、摘要字数与关键词。工作区只核对前后一致，编号与引用是否纳入留到原型验证，不沿用现有代码 |

模板参数须对照规范原文核对，不得直接照抄规则参数。

### 步骤

```mermaid
flowchart LR
  A[1 删除外围<br/>不改数据库] --> B{全量回归}
  B -- 通过 --> C[2 删除主体<br/>上传后只解析]
  C --> D{全量回归和<br/>主流程走通}
  D -- 通过 --> E[退役完成]
  B -- 未通过 --> A
  D -- 未通过 --> C
```

| 步骤 | 删什么 | 完成的标志 | 能否退回 |
|---|---|---|---|
| 1 删除外围 | 旧版 v1 批次检测、在线修订、自动修复、AI 修订建议及其测试和页面入口 | v2 主流程和检测照常运行；段落序号到 Word 段落的对应函数已移入解析子系统；健康检查仍可访问 | 可以，数据库没有变化 |
| 2 删除主体 | 规则目录、判定、归并、自动建单、重判及其测试和页面内容 | 上传后只有解析结果；没有检测记录的版本能提意见、提交、终评、退回、盲审和仲裁；页面、看板和导出没有检测内容 | 产生没有检测记录的提交或意见前可以，之后不能退回旧代码 |

删除后不提供恢复方案，需要时从版本库历史查看。课程展示以[反例报告](../../4-agent-exchange/detection-audit/规则检测反例.md)代替运行演示。

### 解析状态与可用操作

| 解析状态 | 结构化阅读 | 提意见 | 正式提交 |
|---|---|---|---|
| 等待或进行中 | 不可用 | 不可用 | 可以 |
| 失败 | 不可用，显示原因 | 不可用，提示重新解析或上传 | 可以 |
| 完成 | 可用 | 可用 | 可以 |

正式提交时单独检查原件：摘要一致、能打开、至少有一页或有正文部分。检查不通过才拒绝。PDF 结构损坏但内容完整的照常放行，页面内容已经丢失的按打不开处理。检查不等待解析，也不在锁住业务记录时进行。评审页没有结构化阅读时提供原件。盲审原件仍须先脱敏，脱敏失败时不向评委提供，由教秘处理。Word 原件只以脱敏后的 PDF 副本提供给盲审评委。

确认码包含本次提交的序号。退回后用同一版本再次提交会产生新的提交，旧确认码失效；同一次确认重复发送只产生一次提交。

### 放弃的方案

| 方案 | 放弃原因 |
|---|---|
| 硬规则改成软规则 | 误报仍由学生和导师逐条分辨 |
| 继续修规则 | 每种模板和学科都要调，且没有证据表明教秘因这些问题退稿 |
| 给新版本写一条空检测记录以免改表 | 会留下“已检测、零问题”的假记录 |
| 先停用、验证后再删除 | 停用期只为保护旧交付和旧客户端，两者都没有发现。分步要求先改造即将删除的代码，并同时维护两种交付格式 |
| 连同检测表一起删除 | 省不下多少工作，却不可恢复 |

重新考虑的条件：教秘确认有某类格式问题经常导致退稿，且模板和清单都防不住。届时只为该问题单独设计核对。

2026-12-24：依据指导老师的意见，平台重新提供格式检测，做法见 [ADR-010@v1](#adr-010-v1)。这里删掉的代码不恢复，旧检测表仍不读写。

## PR-11@v2 检测删除后的数据与流程承诺
<a id="pr-11-v1"></a><a id="pr-11-v2"></a>
状态：frozen
依赖：ADR-008@v1,REQ-005@v3,REQ-006@v2,REQ-007@v3,REQ-008@v3,REQ-014@v1
承诺：学生始终可以上传和提交；没有检测记录的版本能走完意见、提交、终评、盲审和仲裁；没有任何入口往旧检测表写记录，或生成自动问题；旧检测表及其中数据不删除、不改写。新的格式检测另存，由 PR-13 约束
普通反例：调用已删除的检测、重判、运行历史或在线修订入口返回不存在（退出码 1）
核心击穿：为新版本伪造旧检测记录、没有检查结果导致无法提交、任何接口返回旧检测结论或自动问题、旧检测表被删除或改写、下载包泄漏盲审评委身份返回退出码 2
缺证：升级前没有查过目标数据库的正式提交行数返回退出码 3

## DB-008@v1 提交与意见记录解除检测依赖（Expand）
<a id="db-008-v1"></a>
状态：frozen
依赖：ADR-008@v1,DB-004@v1,DB-006@v1,DB-007@v1,PR-04@v2,PR-11@v2

只放宽两处非空约束，不新增表，不回填，不改已有行。版本表的检测引用本来就可为空，自动问题的来源约束不动。交付快照只有一种格式，不含检测字段。升级时若已有正式提交，迁移拒绝执行并说明原因。

### 契约 contracts/db/detection-retirement.json
```json
{
  "kind": "db",
  "owner_ref": "DB-008@v1",
  "rule_refs": ["PR-04@v2", "PR-11@v2"],
  "body": {
    "from": "0015_blind_review_rounds", "to": "0016_detection_optional", "phase": "expand",
    "compatible_readers": ["v2.2-no-detection"], "compatible_writers": ["v2.2-no-detection"],
    "precondition": "formal_submissions 行数为 0，否则拒绝升级",
    "retire_after": "不进入 contract 阶段，检测表长期保留",
    "rollback": "存在 run_id 为空的行时拒绝降级，不补写虚构的检测记录",
    "operations": [
      {"op":"drop_not_null","table":"formal_submissions","column":"run_id"},
      {"op":"drop_not_null","table":"issue_events","column":"run_id"},
      {"op":"keep","tables":["check_runs","check_violations","check_batches","sealed_workspace_runs","revision_sessions","rule_sets","rule_items"],"detail":"表、外键、不可变触发器和数据不变；平台不再读写"}
    ]
  }
}
```

## API-013@v1 检测删除后的接口变化
<a id="api-013-v1"></a>
状态：frozen
依赖：ADR-008@v1,DB-008@v1,PR-01@v2,PR-03@v2,PR-04@v2,PR-05@v2,PR-11@v2

前端与后端同时发布，不兼容旧客户端。删除的入口直接返回 404，没有停用说明。

| 场景 | 现在 | 改为 |
|---|---|---|
| 发布任务、建模板、升版 | 必须有检测规则 | 不再有规则；升版必须填写变更说明，清单无差异也允许 |
| 上传完成 | 产生检测记录和自动问题 | 只有解析完成或失败 |
| 提意见、评论、申请复核 | 必须带当前检测编号 | 只凭版本和原文位置 |
| 意见列表 | 人工意见与自动问题 | 只有人工意见 |
| 提交预览与确认 | 取检测记录中的规范和结论 | 取任务当前规范、未关闭的人工意见；与上传时规范不同则列出变化 |
| 首页待办、导师队列、看板、盲审 | 含检测结论、分数、错误数或自动问题 | 全部去掉 |
| 看板导出 | 25 列 | 去掉「自动检测结论」「未解决Error数」，共 23 列 |
| 批注版 PDF | 检测结果与人工意见 | 只有人工意见。带检查结果的批注版是另一个接口，见 API-018 |
| 检测运行历史 | 可读可重判 | 不再提供 |
| 旧版 v1 接口 | 生产环境默认关闭 | 删除，只保留健康检查 |

### 契约 contracts/api/detection-retirement.json
```json
{
  "kind": "api",
  "owner_ref": "API-013@v1",
  "rule_refs": ["PR-01@v2", "PR-03@v2", "PR-04@v2", "PR-05@v2", "PR-11@v2"],
  "body": {
    "direction": "provider",
    "compatible_with": ["v2.2-no-detection"],
    "removed_in_step_1": [
      "/api/v1/* 全部业务接口，保留 GET /api/v1/health",
      "/api/v2/workspaces/{workspace_id}/versions/{version_id}/docx-assistant 及其全部子路径"
    ],
    "removed_in_step_2": [
      "GET 与 POST /api/v2/workspaces/{workspace_id}/versions/{version_id}/runs",
      "GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/runs/{run_id}",
      "POST /api/v2/tasks/{task_id}/rejudge",
      "PATCH /api/v2/spec-templates/{template_id}/rules/{rule_item_id}"
    ],
    "request_changes": {
      "issues, questions, issue events": "移除 run_id；新锚点不再写 run_id，已有锚点中的 run_id 读取时忽略",
      "spec-templates, publish, spec-upgrades": "移除规则列表；新快照 rules_payload 为空数组；summary 必填",
      "version_detail": "移除查询参数 run_id",
      "reanalyze": "语义改为用原件重新解析，仍生成新版本"
    },
    "response_changes": {
      "version_detail": "移除 verdict、score、error_count、warning_count、violations、rulebook_summary、current_run_id、run_id、runs",
      "issues": "只返回人工意见，移除 rule_code、remaining",
      "submission_preview, submission_snapshot": "新增 uploaded_spec_snapshot_id；移除 run_id 与全部检测字段；spec_snapshot_id 取任务当前值",
      "todos, review_queue, dashboard, export": "移除 auto_*、error_count 与自动检测列",
      "blind_review": "allowed_fields 移除 auto_verdict、auto_score、error_count、warning_count、auto_issues",
      "spec_upgrades": "移除 pending_rejudge_count，diff 只含清单差异，另附 summary"
    },
    "event_changes": {
      "analysis_completed, analysis_failed": "保留名称，表示解析完成或失败；entity_id 改为 version_id",
      "rejudge_completed": "不再发出"
    },
    "error_semantics": {
      "404": "调用已删除的入口，或对自动问题单写入事件",
      "409": "意见或规范在确认前已变化；解析未完成时提意见；原件打不开",
      "503": "原件缺失或摘要不一致"
    }
  }
}
```

## API-014@v1 学生下载包
<a id="api-014-v1"></a>
状态：frozen
依赖：REQ-014@v1,ADR-009@v1,PR-02@v1,PR-03@v2,PR-09@v1,PR-11@v2,PR-12@v1
入口：停用

学生选一个版本下载，不选时取最新有效版本。解压后不需要专用软件就能读。

| 文件 | 内容 | 不包含 |
|---|---|---|
| 批注版 | Word 版本为插入批注的副本；PDF 版本为现有的批注版 PDF | 未审核的意见草稿 |
| 原件 | 该版本的原文件 | |
| 意见 | 导师意见、学生提问及讨论；退回修改时，该次提交下学生可见的终评意见，已自动生成意见的不重复列出。Markdown 和 JSON 各一份 | 历史自动问题、评审草稿、抽签与仲裁内部信息 |
| 规范 | 变更说明、提交前清单；两者都为空时不放此文件 | 检测规则与参数 |
| 约束说明 | 当前规范快照中写给 Agent 的约束 | |
| 模板 | 任务当前提供的模板原文件、导师选题建议；都没有时不放此目录 | 其他任务或班级的资料 |
| 指引 | 学生指引、处理说明的格式、段落序号的数法、包里缺少哪些文件及原因 | |
| 版本说明 | 版本号、原件摘要、规范名称与版本、每条意见针对的版本 | |

每条意见写明编号、提出者角色、所针对的版本及其段落序号、页码与原文摘录、正文、讨论、状态和是否 AI 辅助，另写明它在所下载版本中的段落，挂不上的写原因。摘录被截短时末尾加省略号。编号取自记录本身的唯一标识，重复下载不变；不使用“评审专家 A”这类按顺序生成的代号作编号，因为有人晚交时顺序会变。能看到哪些终评、怎样匿名，与页面使用同一套判断，不另写一份。

学生提问下有导师的修改要求时，学生可以照改，但不列入处理说明，学生指引要写明这一点。

几种特殊情况这样处理：

| 情况 | 做法 |
|---|---|
| 没有指定版本 | 取最新一份解析完成的版本；都没有完成时取最新上传的一份 |
| 所选版本还在解析 | 返回 409，提示稍后再下载 |
| 所选版本解析失败 | 照常打包，不放批注版，在指引里说明原因 |
| Word 版本没有能挂上的批注 | 不放批注版，在指引里说明原因 |
| 几份模板同名 | 只放最新的一份，在指引里说明 |

### 契约 contracts/api/student-package.json
```json
{
  "kind": "api",
  "owner_ref": "API-014@v1",
  "rule_refs": [
    "PR-02@v1",
    "PR-03@v2",
    "PR-09@v1",
    "PR-11@v2",
    "PR-12@v1"
  ],
  "body": {
    "operation": "GET /api/v2/workspaces/{workspace_id}/package",
    "direction": "provider",
    "compatible_with": [
      "v2.3-agent-exchange"
    ],
    "request": {
      "auth": "仅该工作空间的学生本人",
      "query": {
        "version_id": "可选 UUID，默认最新有效版本"
      }
    },
    "response": {
      "media_type": "application/zip",
      "files": [
        "批注版/<原文件名>",
        "原件/<原文件名>",
        "意见.md",
        "意见.json",
        "规范.md",
        "约束.md",
        "模板/<原文件名>",
        "指引.md",
        "版本.json"
      ],
      "item_fields": [
        "编号",
        "提出者角色",
        "论文版本",
        "页码",
        "段落序号",
        "原文摘录",
        "所下载版本中的段落序号",
        "未挂上的原因",
        "标题",
        "正文",
        "讨论",
        "状态",
        "AI 辅助"
      ],
      "item_id": "意见为 M- 加意见标识，终评为 R- 加终评标识",
      "item_position": "段落序号和页码属于意见针对的版本，从 1 开始；所下载版本中的段落序号取摘录开始的那一段；Word 稿的页码取自预览 PDF，没有预览时为空",
      "review_dedup": "同一次交付、同一提出人、正文相同的退回意见与终评只列意见，附终评结论与评分",
      "optional_files": "规范.md、约束.md、模板/ 没有内容时不放，指引.md 说明原因",
      "word_comment": "按 ADR-009「怎样对应到原文」找到段落后插入；scope 为 excerpt 且在所定位的段落内只出现一次时框住摘录，其余框住整段；摘录跨段时，框选从开始的段落延伸到结束的段落；作者写角色与编号，不写姓名",
      "unanchored": "只有页面坐标或对不上原文的意见不插入，在意见清单注明页码和原因",
      "notice": "指引.md 开头和意见.md 开头均为 BR-003 固定提示",
      "headers": {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff"
      }
    },
    "consistency": "意见、终评、规范与约束说明在同一只读事务快照内读取；下载不写任何业务状态；批注版是副本，原件字节不变",
    "error_semantics": {
      "401": "未认证",
      "403": "非本人，包括教秘、导师与其他学生",
      "404": "工作空间或版本不存在",
      "409": "所选版本还在解析；或 PDF 版本的批注版尚未生成，提示先发起现有的批注版导出",
      "503": "任一原件或模板文件缺失或校验失败，整体报错，不返回残缺压缩包"
    }
  }
}
```

## ADR-009@v1 平台作为师生 Agent 之间的中介
<a id="adr-009-v1"></a>
状态：frozen
依赖：REQ-014@v1,REQ-015@v1,REQ-016@v1,BR-001@v3,BR-003@v1,ADR-008@v1
入口：停用

决策内容：平台用下载包和导入文件与本地 Agent 交换内容，格式公开并带版本号。平台不调用模型，也不给 Agent 发放凭据。Agent 的产出只能由登录的本人上传，先成为草稿或预览，经本人确认后才生效。

```mermaid
flowchart LR
  A[学生下载包] --> B[学生本地改稿<br/>对比前后版本]
  B --> C[学生确认后上传<br/>新版本和处理说明]
  C --> D[导师下载审稿包]
  D --> E[导师本地审稿<br/>核对处理说明]
  E --> F[导入草稿<br/>新意见或对已有意见的回复]
  F --> G{导师逐条审核}
  G -- 通过 --> H[学生可见的<br/>正式意见或回复]
  G -- 驳回 --> I[只留在导入记录里]
  H --> A
```

### 交换内容

| 内容 | 方向 | 包含 | 格式 |
|---|---|---|---|
| 学生下载包 | 平台到学生 | 批注版、原件、意见、规范、约束说明、模板、学生指引、版本说明 | 压缩包，意见另附 JSON |
| 处理说明 | 学生到平台 | 每条未关闭导师意见的处理结果、AI 辅助声明 | 页面填写，或上传 Agent 起草的 JSON 预填后确认 |
| 审稿包 | 平台到导师 | 待审版本与上一版、处理说明、全部意见、约束说明、评审标准、导师指引、导入格式 | 压缩包 |
| 脱敏审稿包 | 平台到评委 | 脱敏原件、评审标准、约束说明、评委指引 | 压缩包 |
| 意见导入文件 | 导师到平台 | 针对某个版本的草稿：新意见，或对已有意见的回复 | JSON |

### 关键规则

| 问题 | 做法 |
|---|---|
| 摘录定位 | 见下文「怎样对应到原文」，导入和 Word 批注用同一套规则 |
| 框选范围 | 在网页上按整段提的意见框住整段；导入的意见保存 Agent 给的摘录，只框摘录。跨段时，前者框住跨到的每一段，后者从摘录开头框到结尾；批注版 PDF 只在开始的那一段画框 |
| 挂不上的意见 | 只有页面坐标或对不上原文的，不插入 Word，在意见清单中写明页码和原因 |
| 批注作者 | 写角色和意见编号，盲审终评写匿名代号，不写姓名 |
| 原件 | 批注版是副本。版本说明记录版本号和原件摘要，Agent 用原件做对比 |
| 回复已有意见 | 草稿写明意见编号，通过后成为该意见下的导师评论，不新建意见，也不改变状态；关闭和重开仍由导师在页面上操作 |
| 意见编号 | 清单、处理说明和导入文件都用同一个编号，不需要转换 |
| 退回待修改 | 学生说已改、导师发现没改好时，导师写明原因把意见从待复核退回待处理，学生的待办随即更新 |
| 终评退回 | 退回时已自动生成意见的，清单只列这条意见，并写上终评的结论和评分；正文不同时两条都列 |
| 版本一致 | 导入文件须写明所针对的版本号和原件摘要，与上传位置不符时整体拒收 |
| 应回应的意见 | 导师提出、尚未关闭的人工意见，以首条事件的提出人判断；学生提问不要求回应 |
| 指引 | 平台内置学生、导师、评委三份指引，随平台版本发布，只讲步骤和格式，不含评判标准。任务的约束说明来自规范快照，只约束改稿；审稿时用来检查学生的改动 |
| 没有内容的文件 | 不放进包，指引说明缺少哪些、为什么。已配置却读不到的仍整体报错 |
| 固定提示 | 每份指引开头和每个确认页显示同一句提示，不可关闭（BR-003） |
| AI 辅助 | 导入后通过的意见自动标明；手写意见、处理说明和终评由本人确认时声明 |
| 共用代码 | 段落序号到 Word 段落的对应函数现在在线修订模块里，按 ADR-008 步骤 1 删除在线修订前先移入解析子系统 |

### 怎样对应到原文

```mermaid
flowchart TD
  A[意见带有摘录] --> B{在这个版本里<br/>出现几处}
  B -- 一处 --> C[定位到<br/>摘录开始的那一段]
  B -- 没有 --> U[不定位]
  B -- 多处 --> D{意见就是针对<br/>这个版本}
  D -- 否 --> U
  D -- 是 --> E{段落序号或页码<br/>能确定其中一个}
  E -- 能 --> C
  E -- 不能 --> U
```

- 不定位的，导入草稿由导师补上位置或驳回，Word 批注改列在清单里。平台不猜测。
- 直接在这个版本的页面上选段落提的意见，位置本来就准确，不需要重新查找。
- 摘录可以落在一段之内，也可以跨连着的几段，中间不能隔着别的段落。跨段时，段落序号和页码都取摘录开始的那一段。
- 比较时忽略空格、换行和不显示的占位字符，其余必须逐字相同。摘录与序号不一致时，以摘录为准。
- 跨段的一处和一段之内的一处同样计数。摘录出现多处时，序号或页码落在哪一处跨到的段落里，就指哪一处；落在不止一处，仍算不能确定。

允许跨段，是因为 PDF 的段落由平台切分，常把一个自然段切成几段。用 12 篇真实论文的 PDF 试算，每篇取最多 300 个整句作摘录，能唯一定位的比例如下：

| 规则 | 8 篇文字版 PDF | 4 篇扫描识别的 PDF |
|---|---|---|
| 只在一段之内（原规则） | 70% 至 91% | 0% 至 8% |
| 最多跨相邻两段 | 81% 至 94% | 0% 至 12% |
| 跨连着的几段，并忽略占位字符 | 83% 至 98% | 61% 至 77% |

句子跨页时，中间可能隔着页眉、页码或脚注，这样的摘录仍然对不上，由导师补上位置。

段落序号从 1 开始，与页面上的「原文第 N 段」一致。空段落计入；表格本身占一个序号，单元格里的段落再依次计数。PDF 的段落由平台切分，本地数不出来，用页码区分即可。页码从 1 开始，Word 稿的页码取自平台生成的预览，与 Word 里看到的可能不同。

### 放弃的方案

| 方案 | 放弃原因 |
|---|---|
| 以段落序号定位，摘录只作核对 | 试跑中 Agent 要靠反推才知道序号怎么数；改稿后序号会移动，会挂到另一段话上 |
| 摘录最多只能跨相邻两段 | 有的句子被切成三段以上，仍会对不上；不设段数上限没有增加挂错的风险，因为摘录必须逐字相同，最多 120 字 |
| 跳过页眉、页码和脚注，把前后两页接起来比较 | 平台要先猜哪些段落是页眉或脚注，猜错就会把不相连的文字当成一句 |
| 旧意见的摘录出现多处时，仍按原序号挂 | 改稿后序号可能已指向另一处，挂错比列在清单里更误导人 |
| 回复草稿通过时顺带重开或关闭意见 | 是否解决由导师判断，不能随导入文件一起生效 |
| 给 Agent 发放令牌，直接写入平台 | Agent 可以绕过人的确认，令牌也可能泄露 |
| 导入的意见直接写进问题表，状态标为待审 | 学生端现有的查询、待办、事件和导出都要加过滤，漏一处就泄露未审内容 |
| 平台核对处理说明是否属实 | 等于在云端做分析，违反 BR-001 |
| 处理说明写成一段自由文字 | 导师无法按意见查看，也无法核对条数 |

## PR-12@v1 Agent 产出须经人确认的承诺
<a id="pr-12-v1"></a>
状态：frozen
依赖：BR-003@v1,REQ-015@v1,REQ-016@v1,ADR-009@v1
入口：停用；上传时声明是否用 Agent 修改仍保留
承诺：意见草稿在导师通过前，不出现在学生可读的任何接口、实时事件、待办和下载包中；新版本与处理说明在同一事务内写入；每项正式意见、处理结果和终评都记录确认人和 AI 辅助标记
普通反例：学生读取草稿或导入记录、导入文件针对的版本不符、处理说明漏掉未关闭的导师意见时被拒绝（退出码 1）
核心击穿：未审核的草稿被学生读到、版本已写入而处理说明丢失、出现没有确认人的正式意见返回退出码 2
缺证：没有覆盖导入、审核、上传三步的端到端样例返回退出码 3

## DB-009@v1 Agent 交换记录（Expand）
<a id="db-009-v1"></a>
状态：frozen
依赖：ADR-009@v1,DB-008@v1,PR-12@v1
入口：停用

新增两张表保存导入文件和草稿。草稿有两种：新意见通过时在问题表生成正式意见，回复通过时在原意见下生成一条评论事件。位置多记一项，区分整段和摘录，写在现有位置字段里；旧意见没有这一项，按整段处理。处理说明复用意见事件：每条回应是一条事件，带新版本编号、处理结果和 AI 辅助标记。规范快照增加约束说明和确认人，规范模板保存约束说明的草稿，发布和升版时预填。旧数据的新列取默认值，不回填。

### 契约 contracts/db/agent-exchange.json
```json
{
  "kind": "db",
  "owner_ref": "DB-009@v1",
  "rule_refs": [
    "PR-12@v1"
  ],
  "body": {
    "from": "0016_detection_optional",
    "to": "0017_agent_exchange",
    "phase": "expand",
    "compatible_readers": [
      "v2.2-no-detection",
      "v2.3-agent-exchange"
    ],
    "compatible_writers": [
      "v2.3-agent-exchange"
    ],
    "reader_limit": "v2.2-no-detection 读不到草稿、处理结果和 AI 辅助标记，但不会误读",
    "rollback": "存在导入记录、respond 或 return 事件、模板中的约束说明草稿、已确认的约束说明时拒绝降级",
    "operations": [
      {
        "op": "create_table",
        "table": "comment_imports",
        "columns": [
          "id",
          "workspace_id",
          "version_id",
          "mentor_id",
          "file_name",
          "sha256",
          "format",
          "item_count",
          "created_at"
        ],
        "detail": "只增不改，不可删除"
      },
      {
        "op": "create_table",
        "table": "comment_drafts",
        "columns": [
          "id",
          "import_id",
          "seq",
          "reply_to_issue_id",
          "anchor",
          "locate_status",
          "title",
          "body",
          "category",
          "review_status",
          "issue_id",
          "event_id",
          "reviewed_by",
          "reviewed_at"
        ],
        "checks": [
          "reply_to_issue_id 为空时 anchor、locate_status、title、category 必填，非空时四项均为空",
          "locate_status IN ('located','unlocated')",
          "review_status IN ('pending','approved','rejected')",
          "review_status = 'approved' 当且仅当 issue_id 与 event_id 恰有一个非空",
          "issue_id 非空时 reply_to_issue_id 为空，event_id 非空时 reply_to_issue_id 非空",
          "issue_id 唯一，event_id 唯一"
        ],
        "detail": "草稿保留导入时的原文；修改后通过的以问题表和意见事件为准"
      },
      {
        "op": "add_column",
        "table": "issues",
        "column": "ai_assisted",
        "type": "boolean not null default false"
      },
      {
        "op": "add_column",
        "table": "issue_events",
        "column": "resolution",
        "type": "text null",
        "check": "resolution IS NULL OR (action = 'respond' AND resolution IN ('changed','not_changed'))"
      },
      {
        "op": "add_column",
        "table": "issue_events",
        "column": "ai_assisted",
        "type": "boolean not null default false"
      },
      {
        "op": "add_column",
        "table": "paper_versions",
        "column": "ai_assisted",
        "type": "boolean null",
        "detail": "旧版本为空，表示未声明"
      },
      {
        "op": "add_column",
        "table": "final_reviews",
        "column": "ai_assisted",
        "type": "boolean not null default false"
      },
      {
        "op": "add_column",
        "table": "spec_snapshots",
        "columns": [
          "agent_constraints text not null default ''",
          "constraints_confirmed_by uuid null",
          "constraints_confirmed_at timestamptz null"
        ],
        "detail": "旧快照约束为空、未确认，只读不受影响"
      },
      {
        "op": "add_column",
        "table": "rule_sets",
        "column": "agent_constraints",
        "type": "text not null default ''",
        "detail": "草稿，不代表已确认"
      }
    ]
  }
}
```

## API-015@v1 审稿包与意见导入
<a id="api-015-v1"></a>
状态：frozen
依赖：REQ-012@v2,REQ-015@v1,ADR-009@v1,DB-009@v1,PR-12@v1
入口：停用

| 操作 | 谁能用 | 结果 |
|---|---|---|
| 下载审稿包 | 负责导师 | 待审版本与上一版、处理说明、全部意见、约束说明、评审标准、导师指引、导入格式。意见的格式与学生下载包相同，位置按待审版本计算 |
| 下载脱敏审稿包 | 受派评委 | 脱敏原件、评审标准、约束说明、评委指引 |
| 导入意见文件 | 负责导师 | 生成一批草稿：新意见给出定位结果，回复给出原意见及其当前状态 |
| 审核草稿 | 导入该文件的导师 | 通过、修改后通过或驳回；新意见通过即成为正式意见，回复通过即成为原意见下的导师评论 |

导入格式说明随审稿包提供，写明必填项、字数上限、段落序号和页码的数法、坐标的含义。图和表没有可摘录的正文时，摘录图题或表题。

| 审核时的情况 | 做法 |
|---|---|
| 离开页面后再回来 | 只要还有未处理的草稿，导入者的待办里就有一项，写明是哪一版、还有几条；论文页面也会列出 |
| 导师给草稿选了位置 | 所选段落正好是摘录出现的地方，仍只框摘录；否则框住整段 |
| 导师修改后通过 | 正式意见用修改后的内容，草稿保留导入时的原文 |
| 一份草稿被同时处理两次 | 先到的生效，后到的返回 409 |
| 导入之后版本作废 | 不能再通过，只能驳回 |
| 导师不再负责这篇论文 | 不能再查看或审核，待办也不再出现 |

### 契约 contracts/api/review-package-and-import.json
```json
{
  "kind": "api",
  "owner_ref": "API-015@v1",
  "rule_refs": [
    "PR-03@v2",
    "PR-09@v1",
    "PR-12@v1"
  ],
  "body": {
    "direction": "provider",
    "compatible_with": [
      "v2.3-agent-exchange"
    ],
    "operations": {
      "GET /api/v2/workspaces/{workspace_id}/review-package": "负责导师；query version_id 必填；含待审版本与上一版原件、处理说明、全部意见、约束说明、评审标准、导师指引、导入格式说明",
      "GET /api/v2/blind-reviews/{assignment_id}/package": "受派评委；含脱敏原件、评审标准、约束说明、评委指引；不含姓名、学号、原文件名、过程意见、处理说明与版本链",
      "POST /api/v2/workspaces/{workspace_id}/versions/{version_id}/comment-imports": "负责导师；multipart 上传导入文件；返回导入记录与每条草稿的定位结果",
      "GET /api/v2/workspaces/{workspace_id}/comment-imports": "负责导师；只列本人导入的记录和其中的草稿，新的在前",
      "GET /api/v2/workspaces/{workspace_id}/comment-imports/{import_id}": "导入该文件的导师",
      "POST /api/v2/comment-drafts/{draft_id}/decision": "导入该文件的导师；decision 为 approve 或 reject；approve 可同时修改标题、正文、类别和位置，未定位的草稿必须给出位置；回复只能修改正文，不能改成新意见"
    },
    "import_format": {
      "format": "thesis-comments/1",
      "version": {
        "version_no": "整数",
        "sha256": "原件摘要"
      },
      "items": [
        {
          "title": "必填，最多 100 字",
          "body": "必填，最多 3000 字",
          "category": "内容 | 方法 | 逻辑 | 其他",
          "anchor": {
            "excerpt": "必填，从原文逐字截取，最多 120 字，可以跨连着的几段",
            "paragraph_index": "可选，从 1 开始，摘录出现多处时用来区分",
            "page": "可选，从 1 开始，摘录出现多处时用来区分",
            "bbox": "可选，仅 PDF 版本，须同时填 page；x0、y0、x1、y1 为占页宽和页高的比例，原点在页面左上角"
          }
        },
        {
          "reply_to": "意见编号，形如 M-<uuid>",
          "body": "必填，最多 3000 字"
        }
      ],
      "limits": {
        "items": 200,
        "file_bytes": 1048576
      }
    },
    "locate": "按 ADR-009「怎样对应到原文」；定位成功时保存导入的摘录并记 scope 为 excerpt，不再改存段落开头；bbox 不参与判断能否定位，只在页码与定位到的段落一致时用来画框，否则忽略",
    "request_changes": {
      "final review submit, blind review submit": "新增必填 ai_assisted 布尔值，由评审人本人声明"
    },
    "consistency": "导入在一个事务内写入导入记录和全部草稿；通过新意见时在同一事务内生成正式意见（ai_assisted=true）和首条事件，通过回复时在同一事务内给原意见加一条 comment 事件（ai_assisted=true，版本为导入所针对的版本），原意见状态不变；事务提交后发出实时事件；导入记录和草稿不进入任何学生可读接口、待办、事件或下载包",
    "error_semantics": {
      "401": "未认证",
      "403": "学生、教秘、非负责导师、盲审评委访问工作空间接口，或非导入者审核草稿",
      "404": "工作空间、版本、导入记录或草稿不存在",
      "409": "版本已作废、尚未解析完成或解析失败、导入文件的版本号或摘要与上传位置不符、草稿已被处理",
      "413": "导入文件超过大小上限",
      "422": "格式不符、条数或字数超限、类别非法、reply_to 不是本工作空间的人工意见、回复中带有标题、类别或位置、非 PDF 版本带有 bbox，均整体拒收并指出是第几条；通过未定位的草稿却没有给出位置；修改了回复的正文以外的内容；驳回时附带修改"
    }
  }
}
```

## API-016@v1 处理说明、约束说明与 AI 辅助标记
<a id="api-016-v1"></a>
状态：frozen
依赖：REQ-002@v3,REQ-016@v1,ADR-009@v1,DB-009@v1,PR-12@v1
入口：处理说明停用；约束说明和上传时的 AI 声明保留

| 场景 | 现在 | 改为 |
|---|---|---|
| 上传新版本 | 只有文件和备注 | 须声明是否 AI 辅助；有未关闭的导师意见时须逐条附处理结果 |
| 学生申请复核 | 逐条单独申请 | 保留；随新版本提交的“已改”等同申请复核 |
| 导师认为没改好 | 只能先关闭再重开 | 直接退回待处理，须写明原因 |
| 手写意见和提问 | 没有声明 | 须声明是否 AI 辅助 |
| 发布任务、升版 | 没有约束说明 | 约束说明不能为空，且须确认已对照规范原文 |
| 意见、事件、版本、终评 | 没有 AI 辅助信息 | 返回 AI 辅助标记，事件另返回处理结果 |

### 契约 contracts/api/version-responses.json
```json
{
  "kind": "api",
  "owner_ref": "API-016@v1",
  "rule_refs": [
    "PR-01@v2",
    "PR-03@v2",
    "PR-12@v1"
  ],
  "body": {
    "direction": "provider",
    "compatible_with": [
      "v2.3-agent-exchange"
    ],
    "request_changes": {
      "POST /api/v2/workspaces/{workspace_id}/versions": "multipart 增加 ai_assisted（必填）、responses（JSON 数组）与 expected_issue_ids（JSON 数组，页面当时显示的应回应意见编号）",
      "POST /api/v2/workspaces/{workspace_id}/versions/{version_id}/reanalyze": "不变；原件相同，不要求处理说明，沿用原版本的 ai_assisted",
      "POST issues, questions": "增加必填 ai_assisted",
      "POST /api/v2/workspaces/{workspace_id}/issues/{issue_id}/events": "action 增加 return：仅导师，意见须为待复核，message 必填，意见转为待处理",
      "spec-templates": "增加 agent_constraints 草稿，可为空",
      "publish, spec-upgrades": "增加 agent_constraints（最多 10000 字）与 constraints_confirmed；约束说明不能为空，且必须确认已对照规范原文"
    },
    "responses_item": {
      "issue_id": "意见编号，形如 M-<uuid>，与意见清单一致",
      "resolution": "changed | not_changed",
      "message": "必填，最多 2000 字"
    },
    "required_set": "导师提出且未关闭的人工意见（以首条事件的提出人判断）；学生提问不在其中，即使导师在讨论里要求修改；responses 必须与该集合完全一致",
    "effects": "同一事务内：写入新版本；每条回应写一条 respond 事件，带新版本编号、处理结果、留言和 ai_assisted；changed 将意见转为待复核，not_changed 不改状态；事务提交后发出实时事件",
    "response_changes": {
      "issues": "意见与事件返回 ai_assisted；事件返回 resolution",
      "version_detail": "返回 ai_assisted，旧版本为 null 表示未声明",
      "submission_snapshot": "记录规范快照中的约束说明摘要"
    },
    "error_semantics": {
      "409": "expected_issue_ids 与当前应回应的意见不一致，说明填写期间意见有变化，版本与处理说明都不写入；退回时意见不是待复核",
      "422": "缺少 ai_assisted；有应回应的意见却没有 expected_issue_ids；responses 漏项、多项或重复；退回没有写原因；约束说明为空或未确认"
    }
  }
}
```

### 验证方式

| 承诺 | 怎样验证 |
|---|---|
| PR-11 检测数据不动 | 用开发库的副本，比较迁移和上传新版本前后各检测表的行数和内容摘要 |
| PR-11 没有残留入口 | 逐个调用已删除的接口，均返回 404；意见列表不含自动问题 |
| PR-04 提交不依赖解析 | 分别用等待中、失败、完成三种版本提交同一份可打开的原件，再提交一份损坏文件 |
| PR-01 规范绑定 | 上传后升版再提交，检查交付绑定的是新规范，旧交付仍是旧规范 |
| PR-03 意见只由人写入 | 上传、解析失败、重新解析后，意见数量与状态不变 |
| PR-04 不显示检测结论 | 提交一份新交付，检查待办、终评、盲审、看板和两种导出文件 |
| API-014 匿名与权限 | 双盲退回后下载，检查包内不含评委姓名和账号；另用其他角色请求 |
| API-014 Word 批注 | 用一份 Word 版本下载，逐条核对批注所在段落和框选范围；上一版的意见在段落前移后仍挂对，原文已改的列入清单；一段拆成两段后，意见仍挂在原句上，框选跨两段；只有页面坐标的意见出现在清单里并注明原因；原件摘要不变 |
| PR-12 草稿不外泄 | 导入后、审核前，用学生账号读取意见列表、待办、实时事件和下载包，均看不到草稿 |
| PR-12 原子写入 | 上传过程中由导师关闭一条意见，检查版本和处理说明都没有写入 |
| API-015 摘录定位 | 分别导入只有摘录、摘录出现多处带序号、多处不带序号、原文没有、跨连着几段、跨段但中间隔着别的段落的六条，检查定位结果和保存的摘录 |
| API-015 回复已有意见 | 导入一条回复，通过前学生看不到；通过后原意见多一条标明 AI 辅助的导师评论，状态和意见总数不变 |
| API-015 版本一致 | 把针对上一版的导入文件上传到新版本，整体拒收 |
| API-015 盲审隔离 | 双盲下用评委账号下载脱敏审稿包，检查不含学生身份、过程意见和版本链 |

## ADR-010@v1 格式检测放回平台
<a id="adr-010-v1"></a>
状态：frozen
依赖：MOD-CHECK@v1,REQ-017@v1,REQ-018@v1,REQ-019@v1,REQ-020@v1,REQ-021@v1,BR-001@v3,BR-002@v1,ADR-008@v1

决策内容：新建格式检测模块，只做下面 13 项，重新写，不恢复 [ADR-008@v1](#adr-008-v1) 删掉的代码，也不读写旧检测表。学生自查和导师批量检测用同一套检查、同一份结果。

成败取决于误报。报错一条，就要有人去核对原文，省下的时间又还回去了。所以读不准的一律不报，列为“没有核对”。

```mermaid
flowchart TD
  S[学生查自己的一个版本] --> K{这个版本用现在的<br/>检查项查过吗}
  M[导师点一次<br/>检查全部学生] --> L[记下每位学生<br/>该查哪个版本] --> K
  K -- 查过 --> R[直接用已有结果]
  K -- 没查过 --> O[重新读原件<br/>查 13 项]
  O -- 读得出 --> N[保存结果]
  O -- 打不开或不是 Word --> X[写明没能检查的原因]
  N --> R
  R --> V[页面、整批报告、批注版 PDF、<br/>给教秘的包都从这一份结果取数]
  X -->|不显示正确率| V
```

### 13 项检查

| 编号 | 查什么 | 证据 | 这些情况不报 |
|---|---|---|---|
| C-1 | 正文引用的文献序号不存在 | 引用所在句，文献总条数 | 数组下标、区间等不是引用的方括号 |
| C-2 | 列出的文献没有被引用 | 该条文献 | 脚注、表格、题注里引用过的；用著者-出版年方式引用的论文 |
| C-3 | 同一文献列了两次 | 两条原文 | 题名相同但来源不同，如会议版和期刊版 |
| C-4 | 文献编号重复、跳号，或没有按首次引用的顺序排 | 第一处出错的位置 | 同一文献被多次引用 |
| C-5 | 图、表、公式编号重复、跳号，章号与所在章不符，或中英文题注编号不同 | 前后两个编号 | 全文连续编号、续表；附录单独核对 |
| C-6 | 正文提到的图、表、公式不存在 | 提到它的句子，本章已有的编号 | 指的是别人文献里的图表 |
| C-7 | 标题编号重复、跳号，或与上级标题不符；附录没有按 A、B、C 编号 | 前后两个标题 | 摘要、致谢等不编号的标题 |
| C-8 | 目录条目与正文标题的文字或编号不同 | 两处原文 | 目录没有列出的低级标题；页码 |
| C-9 | 残留文字，如“错误！未找到引用源”“待补充”“XXX” | 所在句 | 正文确实在讨论这些词 |
| C-10 | 中英文关键词数量不同 | 两行关键词 | 译法是否准确 |
| C-11 | 混用顺序编号和著者-出版年两种引用方式 | 两种写法各一处 | 句子里提到作者和年份，同时标了序号 |
| C-12 | 页眉与章名不同，或“硕士”“博士”前后不一 | 页眉文字，对应的标题或封面 | 页眉用了较短的章名 |
| C-13 | 缺少封面、版权声明、中英文摘要、目录或参考文献，或封面项目空着、仍是模板文字 | 缺少的部分或项目 | 中途稿；声明另行上传，不报缺少 |

每项的结果是四种之一：没有问题、有问题、不适用、读不出来。后两种都列在“没有核对”里并写原因，不算进格式正确率。

### 关键规则

| 问题 | 做法 |
|---|---|
| 读什么 | 检查时重新读原件，不用上传时保存的解析结果。旧版本不用重新解析也能查 |
| 自动编号 | 现有解析结果不含 Word 自动编号的标题号和文献号，要按 Word 的编号定义算出来。算不出的，依赖它的 C-1、C-2、C-4 至 C-8 记“读不出来” |
| 脚注、尾注和文本框 | 现有解析结果也不含这些，检查时要一并读，否则 C-2、C-5、C-6 会误报 |
| 修订痕迹 | 按接受全部修订后的文字查 |
| 位置 | 用段落序号，与页面阅读一致；报告里写章节名和原文摘录，不写页码，因为转换后的页码可能与 Word 不同 |
| 一处错误带出多个现象 | 只留最靠前的原因。例如图号重复又使另一处引用落空，只报图号重复，被合并的现象不另计条数，也不使它那一项算作有问题 |
| 认不全的时候 | 一半以上的文献找不到方括号引用时，C-2 不逐条报，列为没有核对，因为正文可能用脚注等别的方式引用。C-5、C-6 遇到读不出的题注编号，如“图三-1”，也列为没有核对 |
| 页眉的问题 | C-12 没有段落序号，只写所在部分的标题 |
| 中途稿与定稿 | 总是查 13 项，保存一份。按中途稿看时，不显示 C-13，也不算进正确率的分母。所以换一种查法不用重新检查 |
| 格式正确率 | 用同一段程序从结果计算，不单独保存。实际检查的项为 0 时不写正确率 |
| 检查项版本 | 改动、停用任何一项都换一个版本号，旧结果保留但算作过期。停用的项列在“没有核对”里，写“暂停检查” |
| 发现误报 | 先停用那一项，修好再启用 |
| 失败隔离 | 每篇单独检查、单独限时，超时或出错只影响这一篇，记为没能检查 |
| 中途断开 | 服务重启后没做完的标为“已中断”，再点一次即可，做完的直接复用 |

### 导师检查哪个版本

```mermaid
flowchart TD
  A[班级里在这个任务范围内的每位学生] --> B{正式提交过吗}
  B -- 是 --> C[最近一次提交的版本<br/>按定稿查]
  B -- 否 --> D{上传过没作废的版本吗}
  D -- 是 --> E[最新的一版<br/>按中途稿查]
  D -- 否 --> F[未交稿<br/>没认领任务的也算]
```

点下去的那一刻，把每位学生该查的版本记在这一批里。之后按同样的规则再算一遍，与记下的不同，就标“不是最新版本”。已经提交的学生又上传了草稿，该查的版本没有变，不算过期。

全部学生指所带班级里的学生，不含分配给自己评审的其他学生。

### 在页面上看结果

学生自查和导师看单篇用同一个论文页，左边是论文，右边是检查结果。

| 问题 | 做法 |
|---|---|
| 右侧放什么 | 剩余问题数、正确率和包含哪些检查，再按检查项分组列出问题，最后是没有问题和没有核对的项。右侧固定在屏幕上，单独滚动 |
| 定位 | 点一条问题，左边滚到出错的那句话并框出来，右边标出正在看的是哪一条 |
| 位置从哪来 | 与批注版 PDF 用同一套找法，每次看结果时现算，不保存。所以网页上的框与批注版的标注一致，页眉的问题也能定位 |
| 定位不到 | 找不到或拿不准的不给点击，写明没有定位，不猜。没有排版预览、只显示文字时，定位到那一段 |
| 批注版 PDF | 在左边替换原文显示；这时点问题，左边换回原文并定位 |
| 导师从哪里进 | 整批报告每行的「看问题和批注版」打开这个页面，可以回到整批报告。报告表格里不再展开明细。打开后按这一行的查法显示：已提交的按定稿，草稿按中途稿 |
| 窄屏 | 页面区域不到 700 像素宽时放不下两栏，结果排在原文上方 |

### 批注版 PDF

转换和页边画法沿用现有的批注版导出，内容换成检查结果。三处要改：

| 现状 | 改成 |
|---|---|
| 首页最多列 12 条 | 首页列出全部问题，放不下就续页，再列已核对和没有核对的项 |
| 一页最多画 8 条，全篇最多 240 条，其余没有说明 | 上限不变，没画出来的在首页注明“未标在页边” |
| 卡片写“导师批注”或“学生提问” | 写检查项名称和证据，不写改法；不带入意见和提问 |

找不到原文位置的只列在首页，不猜页码。页眉的问题标在出错那一部分里第一次出现这条页眉的页面。中途稿和定稿各是一份 PDF，因为首页内容不同。

### 报告与包

报告是 PDF，与批注版用同一套排版工具。打包前先核对，任何一位已提交的学生该查的版本与这一批不同，或检查项版本变了，就不打包，列出是谁，提示重新检查。开始打包后的新提交不影响这一次，报告写明结果的截止时间。

批注版生成得慢，而且同一时间只能转换一份，所以打包在后台做，显示做到第几篇。每生成一份就写进包里，不依赖缓存，因为缓存有容量上限，前面生成的可能被清掉。任何一份批注版生成失败，整包不给出，写明是哪一篇。

2026-12-25 用 20 篇合成稿实测（每篇约 60 至 70 页）：批量检查 5.7 秒，首次打包 136 秒，已生成过批注版时十几秒；打包途中另有学生要一份批注版，等了 16 秒。打包在后台做并显示进度，所以不提前生成。

### 放弃的方案

| 方案 | 放弃原因 |
|---|---|
| 恢复旧检测代码，只留相关规则 | 旧规则误报多，还依赖规范里的参数。这 13 项大多是前后对照，与旧规则重合不多 |
| 检查结果写进意见列表 | 意见只来自人（REQ-006）；还会触发学生待办和通知，并要求逐条回应 |
| 上传后自动检查 | 学生没要求时就出现一堆问题，等于把旧检测搬回来；REQ-005 也不允许 |
| 学生自查和导师检查各存一份 | 同一版本可能出现两种结果，双方对不上 |
| 沿用上传时的解析结果 | 其中没有自动编号和脚注；补进去就要把旧版本全部重新解析 |
| 拿不准的也报，标上“推测” | 要人逐条分辨，违反 BR-002 |
| 检查项做成可配置的规则 | 教秘要先学会配置，现在也只有一套检查项 |
| 用模型检查 | 结果不稳定，还要把论文发给外部，违反 BR-001 |

## ADR-011@v1 停用功能只拿掉页面入口
<a id="adr-011-v1"></a>
状态：frozen
依赖：REQ-003@v1,REQ-004@v2,REQ-006@v2,REQ-007@v3,REQ-008@v3,REQ-012@v2,REQ-013@v1,REQ-014@v1,REQ-015@v1,REQ-016@v1,REQ-021@v1

决策内容：停用的功能从三种角色的页面里一次拿掉，后端接口、数据和回归测试都保留。前端代码直接删除，恢复时从版本库取回，不做开关。

| 角色 | 保留或新增 | 拿掉 |
|---|---|---|
| 导师 | 「格式检测」（登录后先到这里）：选任务、检查全部学生、整批报告、批注版 PDF、打包。「学生与班级」：建班、名单、在线阅读、交付记录 | 今日待办、终评队列、盲审评阅、选题建议、写意见和回复、导入意见、审稿包 |
| 学生 | 任务资料；论文版本、阅读和自查；选版本提交和提交记录 | 意见、提问、处理说明、改稿包、评审结果 |
| 教秘 | 任务、规范、宽限；看板的认领和提交统计 | 盲审轮次、仲裁、评分标准、评审截止、终评统计 |

| 牵连的地方 | 做法 |
|---|---|
| 新建任务 | 不再填评分标准和评审截止。前者用默认四维，后者本来就可以不填 |
| 上传新版本 | 仍要声明是否用 Agent 修改，因为接口要求必填，也不能替学生填 |
| 提交后的状态 | 显示“已提交”，不再显示“待评审” |
| 首页待办 | 指向停用功能的待办不再显示。论文上有旧意见时，照常提示上传和正式提交。以前被退回的论文显示“已提交”，学生上传了新版本才提示再次提交 |
| 有旧意见的论文 | 上传时不再要求回应，旧意见保持原状。后端仍支持处理说明，只是页面不再发送 |
| 延期 | 提交截止改到评审截止之后时，评审截止自动顺延到提交截止后 7 天，否则页面上没有地方改，延期会一直失败 |
| 不允许重交的任务 | 确认页提前说明提交后不能再改，提交后不再显示提交按钮 |
| 看板与导出 | 导出由 23 列减为 9 列：学号、姓名、班级、指导老师、交付状态、交付序号、提交时间、是否逾期、规范版本。时间按北京时间写。导师筛选按指导老师，不再按评阅人 |
| 提交确认页 | 不再列未关闭意见和评分标准，改为显示这个版本按定稿自查的结果，仅供参考 |

先加新功能，再拿掉旧入口，中途每一步平台都能用。

### 放弃的方案

| 方案 | 放弃原因 |
|---|---|
| 连后端和数据一起删除 | 终评、盲审刚验收过，以后可能恢复；删除会丢数据 |
| 用开关隐藏 | 两套界面都要维护和测试，现在没有人需要另一套 |
| 只隐藏导师的入口 | 学生提的问题没人回复，教秘发起的盲审没人评 |

代价：停用的接口仍在，懂技术的人登录后可以直接调用。它们照旧检查权限，不会让人看到不该看的内容，所以接受。

## PR-13@v1 检查结果可信与可见范围承诺
<a id="pr-13-v1"></a>
状态：frozen
依赖：ADR-010@v1,REQ-017@v1,REQ-018@v1,REQ-019@v1,REQ-020@v1,REQ-021@v1,CON-001@v1
承诺：只报能从原文证明的问题，读不准的列为没有核对；同一版本、同一检查项版本只有一份结果，页面、报告、批注版 PDF 和包里的数字一致；检查不改动论文、提交和意见；每位学生都有明确结果
普通反例：检查 PDF 版本、打开别人的结果、用过期结果打包被明确拒绝（退出码 1）
核心击穿：合成稿的干净版报出任何问题、有问题没有列在首页、未正式提交的稿子或其结果进入给教秘的包、学生看到他人结果、教秘看板出现检查结果，或检查写入意见列表返回退出码 2
缺证：没有合成样稿，或转换工具不可用返回退出码 3

## DB-010@v1 格式检查记录（Expand）
<a id="db-010-v1"></a>
状态：frozen
依赖：ADR-010@v1,DB-009@v1,PR-13@v1

新增三张表：每个版本的检查结果、导师的每一批、批里的每位学生。结果写入后不再修改。已有的表不变，旧检测表仍不读写。

降级时直接删掉这三张表。结果可以从原件重新算出，丢失的只有批次记录。

```mermaid
erDiagram
  paper_versions ||--o{ format_check_results : "每个检查项版本一份"
  paper_tasks ||--o{ format_check_batches : "导师每点一次一批"
  format_check_batches ||--|{ format_check_batch_items : "每位学生一行"
  format_check_results |o--o{ format_check_batch_items : "引用结果"
  formal_submissions |o--o{ format_check_batch_items : "按定稿查时引用"
```

### 契约 contracts/db/format-check.json
```json
{
  "kind": "db",
  "owner_ref": "DB-010@v1",
  "rule_refs": ["PR-13@v1"],
  "body": {
    "from": "0017_agent_exchange", "to": "0018_format_check", "phase": "expand",
    "compatible_readers": ["v2.3-agent-exchange", "v2.4-format-check"],
    "compatible_writers": ["v2.3-agent-exchange", "v2.4-format-check"],
    "rollback": "删除三张表；检查结果可重新计算，批次记录不可恢复",
    "operations": [
      {"op":"create_table","table":"format_check_results",
       "columns":["id","version_id","file_sha256","checker_version","status","error","items","started_at","finished_at"],
       "checks":["status IN ('running','completed','failed')","status = 'completed' 当且仅当 items 非空","status = 'failed' 当且仅当 error 非空","(version_id, checker_version) 唯一"],
       "detail":"items 按 C-1 至 C-13 各一项，含结果、未核对的原因和问题列表；completed 之后不可改。failed 可以重试，不算结果"},
      {"op":"create_table","table":"format_check_batches",
       "columns":["id","task_id","mentor_id","checker_version","created_at"],
       "detail":"只增不改；整批报告取该导师在该任务下最近的一批"},
      {"op":"create_table","table":"format_check_batch_items",
       "columns":["id","batch_id","student_id","workspace_id","version_id","submission_id","mode","outcome","reason","result_id"],
       "checks":["mode IN ('draft','final')，未交稿时为空","outcome IN ('pending','checked','uncheckable','no_paper')","mode = 'final' 当且仅当 submission_id 非空","outcome = 'checked' 当且仅当 result_id 非空","(batch_id, student_id) 唯一"]}
    ]
  }
}
```

## API-017@v1 格式检查与学生自查
<a id="api-017-v1"></a>
状态：frozen
依赖：ADR-010@v1,DB-010@v1,PR-02@v1,PR-13@v1,REQ-017@v1,REQ-018@v1,REQ-021@v1

| 操作 | 谁能用 | 含义 |
|---|---|---|
| 检查全部学生 | 导师 | 建一批并在后台检查。已有结果的立即完成；上一批还在做时返回那一批，不重复建 |
| 看整批报告 | 该批的导师 | 每位学生一行：结果、剩余问题数、正确率、没有核对的项、是否过期。检查中也能看，显示已完成几篇 |
| 自查一个版本 | 学生本人 | 不建批次，直接检查这个版本 |
| 看一个版本的结果 | 学生本人、负责导师 | 逐项结果和每条问题的证据、位置。导师只能看自己某一批里检查过的版本 |

检查时不发实时事件，页面隔几秒查询一次进度。这样导师检查学生的稿子时，学生不会收到通知。

### 契约 contracts/api/format-check.json
```json
{
  "kind": "api",
  "owner_ref": "API-017@v1",
  "rule_refs": ["PR-02@v1", "PR-13@v1"],
  "body": {
    "direction": "provider",
    "compatible_with": ["v2.4-format-check"],
    "operations": {
      "POST /api/v2/tasks/{task_id}/format-check-batches": "仅导师；202 新建一批，200 返回仍在进行的一批",
      "GET /api/v2/tasks/{task_id}/format-check-batches/latest": "仅导师本人的最近一批；没有时 404",
      "POST /api/v2/workspaces/{workspace_id}/versions/{version_id}/format-check": "仅学生本人；200 已有结果，202 开始检查",
      "GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/format-check?mode=draft|final": "学生本人或负责导师"
    },
    "batch_row_fields": ["student", "class_name", "submitted", "version_no", "mode", "outcome", "reason", "remaining", "passed", "checked", "not_checked", "stale"],
    "result_fields": ["mode", "checker_version", "remaining", "passed", "checked", "items", "not_checked"],
    "finding_fields": ["check", "message", "evidence", "section", "paragraph_index", "place"],
    "place": "预览 PDF 的页码和框（按页面宽高的比例）；只在看一个版本的结果时给出，不确定或没有预览时为空",
    "submission_preview": "增加所选版本按定稿自查的 remaining、passed、checked，没查过为空；不进入确认码和交付快照，不影响能否提交",
    "error_semantics": {
      "401": "未认证",
      "403": "不是本人、不是负责导师，或教秘访问",
      "404": "任务、版本或结果不存在；导师访问自己没有检查过的版本",
      "409": "版本不是 Word，或已作废"
    }
  }
}
```

## API-018@v1 检查结果的批注版 PDF 与给教秘的包
<a id="api-018-v1"></a>
状态：frozen
依赖：ADR-010@v1,API-017@v1,DB-010@v1,PR-13@v1,REQ-019@v1,REQ-020@v1

批注版 PDF 沿用现有的后台任务方式：生成过的直接返回，否则先返回任务编号，再查询和下载。原来的批注版接口（只含意见）保留，但页面上没有入口。

包里的内容：

| 文件 | 内容 |
|---|---|
| 整批报告 | 一份 PDF，列出全部学生；没有正式提交的只写“未正式提交” |
| 论文原稿 | 每篇已正式提交的论文，字节与提交时一致 |
| 批注版 PDF | 每篇已正式提交且检查过的论文 |

文件名以学号和姓名开头，没有学号的用姓名加序号，避免重名。

### 契约 contracts/api/format-check-files.json
```json
{
  "kind": "api",
  "owner_ref": "API-018@v1",
  "rule_refs": ["PR-13@v1"],
  "body": {
    "direction": "provider",
    "compatible_with": ["v2.4-format-check"],
    "operations": {
      "POST /api/v2/workspaces/{workspace_id}/versions/{version_id}/format-check/pdf": "mode 为 draft 或 final；学生本人或检查过该版本的负责导师；200 或 202",
      "POST /api/v2/format-check-batches/{batch_id}/package": "仅该批导师；202 后台打包",
      "GET .../jobs/{job_id}, GET .../jobs/{job_id}/download": "同一发起权限；任务返回已完成篇数和总篇数"
    },
    "package_files": ["整批报告.pdf", "论文原稿/<学号_姓名>.<扩展名>", "批注版/<学号_姓名>_批注版.pdf"],
    "consistency": "原稿、批注版和报告都取自这一批记下的提交；下载不写任何业务状态",
    "headers": {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    "error_semantics": {
      "403": "不是本人或该批导师，包括教秘",
      "404": "版本没有检查结果，或批次、任务不存在",
      "409": "批次还在检查；没有任何已正式提交的论文；有结果过期，返回需要重新检查的学生名单",
      "503": "原件缺失或摘要不一致，或某篇批注版生成失败；整包不给出，写明是哪一篇"
    }
  }
}
```

### 格式检测的验证方式

| 需求 | 怎样验证 |
|---|---|
| REQ-017 准确 | 13 项各写至少一个该报和一个不该报的合成片段；两份合成稿的干净版报 0 条，带错版里已知的 11 处错误全部报出，每处一条 |
| REQ-017 真实稿 | 至少 3 份学生的 Word 稿，由人先标注再对照；报错一条就停用那一项 |
| REQ-017 自动编号 | 同一篇分别用手打编号和 Word 自动编号，结果相同；改成算不出的编号格式，相关项列为没有核对 |
| REQ-017 整批 | 一批里放入草稿、已提交、PDF、损坏文件、未认领和其他导师的学生，核对每行结果 |
| REQ-017 过期 | 已提交后再传草稿不过期；重新提交后过期；只有草稿时再传新版本过期 |
| REQ-017 不写别处 | 检查前后比较论文、提交、意见、事件和旧检测表 |
| REQ-018 | 人工算出正确率，与页面、报告和 PDF 首页对照，含不适用、读不出来和实际检查为 0 的情况 |
| REQ-019 | 11 处错误都标在正确位置；一页超过 8 条、找不到位置时，首页仍列全并注明 |
| REQ-020 | 解压核对文件、摘要和报告；重新提交后不能用旧结果打包；包内搜索不到未提交学生的结果 |
| REQ-021 | 学生自查、改稿、再查，从多个版本里选旧版提交；有问题也能提交；截止后能自查不能提交；导师随后检查，结果与学生看到的一致 |
| 权限 | 三种角色和其他班的师生逐个访问接口；教秘看板、导出和学生首页搜索不到检查结果 |
| ADR-011 | 三种角色逐页点一遍，没有停用功能的入口，也没有点了没用的按钮；停用接口的回归测试仍通过 |

## 没有单独写契约的接口

下面的接口已经实现，规则写在所列条款里，只是没有各自的契约。写在这里便于查找，字段以代码为准。终评相关的四个接口和只含意见的批注版 PDF 在页面上已停用（ADR-011）。

| 接口 | 谁能用 | 作用 | 规则见 |
|---|---|---|---|
| `GET /api/v2/todos` | 各角色本人 | 按真实状态计算的首页待办 | REQ-008、FLOW-004 |
| `GET /api/v2/spec-templates/{template_id}` | 已登录用户 | 单个规范模板的内容 | API-002 |
| `GET /api/v2/tasks/{task_id}/spec-upgrades` | 能看到该任务的人 | 规范升版记录与清单差异 | ADR-002、API-013 |
| `POST /api/v2/tasks/{task_id}/spec-upgrades` | 教秘 | 规范升版 | ADR-002、API-013、API-016 |
| `GET、POST /api/v2/tasks/{task_id}/grace-grants` | 教秘 | 查看、授予个人宽限 | FLOW-005 |
| `DELETE /api/v2/tasks/{task_id}/grace-grants/{grant_id}` | 教秘 | 撤销宽限 | FLOW-005 |
| `GET /api/v2/tasks/{task_id}/audit-logs` | 教秘 | 任务操作记录 | FLOW-005 |
| `GET /api/v2/workspaces/{workspace_id}/submissions/preview` | 学生本人 | 提交前确认：未关闭意见、规范变化 | PR-04、API-013 |
| `GET /api/v2/workspaces/{workspace_id}/submissions/{submission_id}/original` | 学生本人、负责导师 | 下载提交时固化的原件 | PR-04 |
| `GET /api/v2/workspaces/{workspace_id}/reviews` | 学生本人、负责导师 | 评审记录；学生只看到已提交的，盲审评委用匿名代号 | PR-04、ADR-007 |
| `GET /api/v2/review-queue` | 导师 | 常规终评队列，不含已派评委且导师未终评的提交 | ADR-007 |
| `GET /api/v2/review-queue/{submission_id}` | 负责导师 | 终评页内容 | PR-04、ADR-007 |
| `PUT /api/v2/submissions/{submission_id}/review/draft` | 负责导师 | 暂存终评草稿 | PR-04、ADR-007 |
| `POST /api/v2/submissions/{submission_id}/review/submit` | 负责导师 | 提交终评，须声明是否 AI 辅助 | PR-04、ADR-007、API-016 |
| `POST /api/v2/workspaces/{workspace_id}/versions/{version_id}/annotated-pdf` | 学生本人、负责导师 | 生成批注版 PDF；已生成过的直接返回，否则返回后台任务 | API-013 |
| `GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/annotated-pdf/jobs/{job_id}` | 同上 | 查询生成进度 | API-013 |
| `GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/annotated-pdf/jobs/{job_id}/download` | 同上 | 下载生成好的文件 | API-013 |
