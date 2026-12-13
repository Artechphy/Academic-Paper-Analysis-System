# V2.1-S1（Harness `S7` / `REQ-010@v1`）原生 PDF 分片阅读与坐标级批注实测报告

> 闭片日期：2026-12-13  
> 闭片构建：`build-25ee02a67fc8b44b3fb9e31fe269bb22b973cc805e52471bbc5ff067cafdcff6`  
> 冻结规格：`REQ-010@v1`（`spec_rev: 636678a68ded4ae6e721e861f7cafb058059ed71df61145a69d9640e45d8528b`，零数据库迁移，迁移头保持 `0014_grace_and_task_audit`）

---

## 1. 交付范围与架构实现

1. **后端受鉴权分片 PDF 流（`MOD-SPACE@v1`）**：
   - 新增 `HEAD` / `GET /api/v2/workspaces/{workspace_id}/versions/{version_id}/source-pdf`（[workspaces/router.py](../../backend/app/modules/workspaces/router.py)），复用工作空间角色归属鉴权（本人学生 / 负责导师 / 评审人可读；未登录 `401`，跨学生/非负责导师/教秘 `403`，非 `.pdf` 版本 `409`）。
   - 执行原件磁盘存在性与 SHA-256 完整性校验（缺失或篡改返回 `409`）；支持单范围 `Range` 分片传输（`206 Partial Content`、`Content-Range`、`Accept-Ranges: bytes`、`Cache-Control: private, max-age=3600`、`X-Content-Type-Options: nosniff`、`Content-Disposition: inline; filename*=UTF-8''...`），非法/多段/越界 `Range` 返回 `416`。
2. **双模 `Issue.anchor` 协议与自动违规归一化透传（`MOD-ISSUE@v1` / `MOD-ANALYZER@v1`）**：
   - 新增 [anchor.py](../../backend/app/modules/issues/anchor.py)（公开入口 `validate_and_normalize_anchor`，遵守 [pdf-bbox-anchor-v1.json](../../docs/contracts/dto/pdf-bbox-anchor-v1.json) 零越界导入约束）：向后兼容既有 `anchor_kind = "paragraph"`；新增 `anchor_kind = "pdf_bbox"`，强制校验 `1 <= page <= page_count`、`0 <= x0 < x1 <= 1`、`0 <= y0 < y1 <= 1`、`quads`（≤ 64 条）、`excerpt`（≤ 120 字符、禁 `\u0000`）与可选 `paragraph_index`（图表/空白区允许 `null`）。
   - 保持 `ir:{sha256}:v1` 与 pt 单位 `bbox` 契约零破坏，在 [render_blocks.py](../../backend/app/engine/render_blocks.py)（PDF 渲染块 schema 升级至 `v2`）与 [issues/service.py](../../backend/app/modules/issues/service.py) 同步输出 `[0, 1]` 归一化坐标 `normalized_bbox`。
3. **前端原生 PDF 虚拟化批注画布（`saas-editorial-workspace`）**：
   - 新增 [PdfAnnotationCanvas.tsx](../../frontend/src/components/PdfAnnotationCanvas.tsx)，基于 `pdfjs-dist`（本地 Vite 打包 worker，零外链 CDN）与 `disableAutoFetch: true` 分片加载；结合 `content-visibility: auto` 与 `IntersectionObserver` 实施 ±2 页视口窗口虚拟化并在离屏时清空 Canvas 缓冲。
   - 在 [WorkspaceReaderView.tsx](../../frontend/src/components/WorkspaceReaderView.tsx) 为 `.pdf` 版本提供「结构化阅读」↔「原生 PDF」切换（`.docx` 仅保留结构化阅读）；支持导师框选与划词经原生 `<dialog closedby="any">` 创建 `pdf_bbox` Issue、自动违规（靛蓝）与人工批注（黛青）双轨页内高亮、批注框与 [IssuePanel.tsx](../../frontend/src/components/IssuePanel.tsx) 双向联动，以及跨版本严格隔离（仅渲染同版本几何框，旧版本批注在右栏显式提示版本号并支持一键切回）。

---

## 2. 闭片探针与隔离双库实测证据

### 2.1 Harness `S7` 固定分母（4 / 4 全部 `exit: 0`）

| 固定用例 | 条款 | Harness Run ID | 实测结果摘要 |
| :--- | :--- | :--- | :--- |
| `pdf-range-stream-and-auth` | `API-009@v1` | `run-a6cf2660ee074aad91a734f756003858` | `HEAD`/`GET` 完整与单范围 `206`（闭区间/开尾/后缀/夹紧）、401/403 越权矩阵、`.docx` 409、非法 `Range` 416、磁盘篡改/缺失 409 全通过 |
| `pdf-bbox-anchor-and-compat` | `ADR-004@v1` | `run-b359d7f204fb4af99d334d5e768659ee` | DTO 导入边界静态校验通过；`pdf_bbox`（含 `quads` 与可选 `paragraph_index`）、`paragraph` 向后兼容、自动违规与 `/blocks` `normalized_bbox` 及 14 项非法输入 422 / 学生 403 / DOCX 409 全通过 |
| `pdf-virtual-annotation-canvas` | `PR-07@v1` | `run-9a3b0b144049446b97a33484e32efad9` | 100 页真实 PDF（`数据异质与设备异构下的可信联邦学习方法研究_吴立钊.pdf`，6.0 MB）真浏览器全流程、虚拟化、框选建 Issue、双向联动、跨版本隔离、DOCX 回退与三档视口全通过 |
| `ui-pdf-annotator-tokens` | `PR-UI-01@v1` | `run-752ac41ce3b14c6dba46e04f1a5357c2` | `standard_cli.py prescreen`（21 文件：**0 hard / 0 slop / 0 advisory**）、`tsc --noEmit` 与 `vite build` 通过 |

### 2.2 100 页真实 PDF 浏览器虚拟化与内存实测基线（见 [e2e-metrics.json](e2e-metrics.json)）

- **测试样本**：`input/pdf/数据异质与设备异构下的可信联邦学习方法研究_吴立钊.pdf`（100 页 / 6.0 MB）
- **首屏渲染耗时（切至原生 PDF 至 P1 Canvas 绘制完成）**：**`362.8 ms`**
- **分片流响应**：实测触发 `206 Partial Content` 且携带 `Accept-Ranges: bytes`、`Cache-Control: private, max-age=3600`、`X-Content-Type-Options: nosniff`
- **虚拟化 Canvas 挂载数与 JS 堆内存**：
  - P1：`3` 个 Canvas / `34.50 MB`
  - P50：`7` 个 Canvas / `32.57 MB`
  - P98：`7` 个 Canvas / `41.84 MB`
- **三档视口零横向溢出**：学生端（[1440](screenshots/student-pdf-native-1440.png) / [768](screenshots/student-pdf-native-768.png) / [390](screenshots/student-pdf-native-390.png)）与导师端（[1440](screenshots/mentor-pdf-annotator-1440.png) / [768](screenshots/mentor-pdf-annotator-768.png) / [390](screenshots/mentor-pdf-annotator-390.png)）全部实测 `overflow_px = 0`。

### 2.3 全量回归与过程发现修复

- **隔离 PG 18 + MongoDB 7.0 全量后端测试**（`TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1`）：**272 passed / 0 failed / 0 skipped**（原 269 项 + 新增 3 项 V2.1-S1 用例）。
- **真浏览器测试拦截并修复的 2 处真实缺陷**：
  1. Chrome 134+ 原生 `<dialog closedby="any">` 在 `pointerup` 同步调用 `showModal()` 时会将同一拖拽释放手势误判为弹窗外轻触并立即关闭对话框；改为延迟至下一事件循环打开，保留轻触关闭且彻底消除误关。
  2. 右栏检查器切回「规则聚合」后再次点击已选中的页内批注框时，因 `activeIssueId` 未变未触发切回「问题讨论」；新增 `issueSelectTick` 递增信号保障每次点击批注框均可靠联动右栏。
