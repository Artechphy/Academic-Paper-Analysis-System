# Review Charter（`harness/REVIEW.md`，硬上限 ≤35 行）

## 1. 本仓什么叫「失败」
- **越权写与状态漂移**：下层执行态私改 `docs/`、无写权组件改终态，或代码多出基线 UML 外的迁移边。
- **契约与边界失效**：漏验冻结范围内的必验用例、吞错 hack、破坏 DB 迁移兼容窗口或未处理公共 `interface-diff`。
- **假绿与分母篡改**：空断言、Mock 真库、删减 `docs/CRITERIA.md` 固定分母，或把 `git HEAD` 混入 `build_id`。
- **前端中看不中用**：违背 `docs/DESIGN.md` 任务工学底线、绕过语义 Token 硬编码色值、非法 `100vw` 或视口溢出。

## 2. 敏感路径（触及任一项 → 必须单独拆小 PR，与行数无关）
- `docs/contracts/**`、`harness/checks/**`、`harness/script/**`、`.github/**`、`.githooks/**`
- `backend/alembic/versions/**`、`backend/app/engine/**`、`backend/app/parsers/**`、`backend/app/modules/auth/**`
- 鉴权/权限隔离/快照写权路径、以及 `interface-diff` 检出公共签名变更

## 3. 跳过路径（省 Token）
- 锁文件（`pnpm-lock.yaml`、`uv.lock`）、构建产物（`dist/`、`build/`）、`input/` 样本与 `backend/storage/` 附件。

## 4. 输出与 2 轮收敛硬规则
1. 审查结果首行必须为 `Findings: <N> Important, <M> Pre-existing`（无问题写 `0 Important, 0 Pre-existing`）。
2. 每条附 `file:line` 与触发条件；丢弃纯风格建议；标签仅限 `Important / Nit / Pre-existing`。
3. **Agent 只修 `Important`**（忽略 `Nit`，不顺手重构 `Pre-existing`）；最多 **2 轮**，第 2 轮严格 Diff-only。

## 5. 失败驱动判例池（仅收复发第 2 次 / 真实怪癖 / 人工第 2 次纠偏；下沉脚本后即删）
<!-- 一行格式：[路径] 触发条件 → 必做/禁做（出处） -->
