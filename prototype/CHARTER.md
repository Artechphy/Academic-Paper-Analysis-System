# 风格宪章：`saas-editorial-workspace`（温润石膏 × 墨黑主控 · 现代 SaaS 协作工作台）

> `style_id: saas-editorial-workspace` · `mode: directed` · 参考标杆：Notion × 飞书项目 × Linear Light

> 这里保留原型形成期的设计依据和反例。蓝图采集使用 [design-tokens.json](../specs/design-tokens.json) 及 [ia-routes.json](../specs/ia-routes.json)，正式工程查 [PR-UI-01@v1](../docs/DESIGN.md#pr-ui-01-v1) 和 [UI 契约](../docs/contracts/ui/frontend-v1.json)。下文的 `240px`、`#A8550B` 与排印参数为早期取值，可通过[定稿交接 §3](../history/HANDOFF-2026-12-06.md#visual-baseline)查阅收敛记录。

## 1. 题材边界与适应范围
- **适用题材**：高校论文教学协作平台（学生、导师、教秘三角色），以任务空间、版本链、统一 Issue 与连续终评为核心。
- **排除语境**：C 端营销官网、暗黑霓虹控制台、冷灰传统后台表格、WPS 文档审阅台拟物界面。

## 2. 任务工学硬底线（Strict · 违背即判 `Important`）
1. **四步办事入口与唯一主按钮**：三角色首页直达「发现 → 理解 → 处理 → 反馈」，每项待办与视图顶栏仅设 **1 个** 墨黑实心主 CTA（次要操作用柔框或幽灵按钮）。
2. **双轨硬隔离**：视觉层级与文案明确隔离「自动格式检测（辅助排错）」与「导师最终评审（正式结论）」，绝不将格式检测通过率换算或展示为最终成绩。
3. **导师连续心流与 1-Click 评审**：终评工作台支持全 4 维度（合计 100%）一键分段评分、「引用至评语」一键插入、评语实时暂存与单次点击「保存并进入下一篇」，且待评项默认无预选结论、保存前强制校验。
4. **多端零溢出与无障碍对比度**：`1440×900`、`768×1024`、`390×844` 零横向溢出；正文与元数据在 L0/L1/L2 上对比度均 ≥ 4.5:1（禁止用降低 `opacity` 表现已关闭项）。

## 3. 色彩与表面拓扑（温润石膏明度阶梯 + 墨黑主控 + 黛青点缀）
- **表面与细线**：`--surface-l0: #F7F6F3`（全高侧栏/队列轨/评审轨）、`--surface-l1: #EFECE6`（柔石膏槽/表头）、`--surface-l2: #FFFFFF`（核心阅读工作区）、`--border-subtle: #E6E4DD`、`--border-strong: #D3D0C7`，静态布局零 `box-shadow`（阴影仅限 top-layer `<dialog>` / `[popover]` / Toast）。
- **文字与主控点缀**：`--text-primary: #1C1B18`、`--text-secondary: #525049`、`--text-muted: #66635B`（L1 上 ≥ 5.0:1）；实心主 CTA `--cta-bg: #1C1B18`（墨黑）；交互点缀 `--accent-primary: #1F5B78`（学术黛青，soft `#EDF4F7`，text `#164860`）。
- **状态与来源语义**：`--status-ok: #1E6B45` / `--status-warn: #A8550B` / `--status-danger: #B4232C`；来源编码 `--status-auto: #3D4CB8`（自动检测）/ `--status-manual: #136F63`（导师指导，在选中底色 `#EDF4F7` 上 ≥ 5.2:1）。

## 4. 中英排印、图标与数字语法
- **字体与图标**：UI 无衬线 `"Inter", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", system-ui, sans-serif`；版本号/页码/规则码/时间戳等宽 `"JetBrains Mono", ui-monospace, monospace` + `tabular-nums`；极简 `1.6px` 线性 SVG 图标统一使用 `currentColor` 锚定导航与动作。
- **Notion 级去表单化**：属性区采用无边框属性行（图标 + 柔灰标签 + 清晰值），长阅读区限制行宽 `760–900px`，行高 `1.65`。

## 5. 全高侧栏骨架与唯一视觉记忆点
- **全高侧栏解放首屏**：桌面端左侧 `240px` L0 侧栏通顶贯穿 `100dvh`，右侧顶部仅留 `44px` 精简面包屑，正文工作区首屏占比最大化；选中使用 `--accent-soft` + 左侧 `2px` 黛青竖线。
- **唯一视觉记忆点**：工作空间顶部的 **「版本与规范快照双轨状态脊」**——在同一条 `1px` 通栏内清晰并置「当前版本 · 不可变规范快照 · 自动格式检测 vs 最终评审分轨状态 · 唯一墨黑主操作」。

## 6. 专属反例清单（Anti-Patterns）
- ❌ 传统冷蓝后台表格感（大面积 `kv-grid` 灰格子与堆叠原生 `<select>` 下拉框）
- ❌ 列表圆角白卡、盒中盒、四边闭合彩色选中框、单条目 ≥ 2 个高饱和胶囊
- ❌ 界面文案泄露内部工程编号（`UX-*`、`D-0*`、`EX-0*`、`FR-*`、`BR-*`）
- ❌ 使用 `100vw` 或在 `tokens.css` 之外散落裸 hex 色值
