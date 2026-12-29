---
doc_id: CRITERIA
layer: standard
title: 校园论文分析与协作平台 验收口径与固定分母
updated_at: "2026-12-24"
---

# CRITERIA — 校园论文分析与协作平台 验收口径与固定分母

> **已归档（2026-12-28），不作为依据。** 这是验收口径 v3.1，写着“平台不判定合格”，已被推翻。现行需求见[需求总览](../docs/requirements.md)，旧编号见[对照表](../docs/requirements/old-numbers.md)。文中的“现行”“冻结”都指当时。

> 在行动前确立**不可私自删减的固定分母**与独立观察读口。分母涵盖 PRD 第 16 章的业务目标及工程回归。每个 `(范围, 条款, case)` 唯一，按切片增量冻结。
>
> 2026-12-20 按 v3 冻结稿同步：行不删除。与检测相关的 case 标为已退役或部分退役，写明由哪一行取代；v3 新增 17 行。退役的 case 不再计入通过率分母，部分退役的 case 只验收仍有效的判据。
>
> 2026-12-21 随 [ADR-008@v1](platform-v3.1/DESIGN.md#adr-008-v1) 改为一次删除，调整 v3-no-detection-dependency、detection-optional-migration、v3-ui-no-detection、v3-parse-only 四行判据，去掉旧交付兼容；polyglot-worm-and-nul-lossless 去掉检测产物集合，因为不再产生检测产物。行数不变。
>
> 2026-12-21 用户同意 pdf-parser-echarts-and-edge-cases、polyglot-worm-and-nul-lossless 改用合成样本，因为旧样本已归档，现有北大论文没有对应内容。这两行不再是真实论文的证据；原 9 份旧样本的回归要求一并去掉，真实论文由 golden matrix 测试覆盖，该项目前仍失败。

> 2026-12-23 随 [ADR-009@v1](platform-v3.1/DESIGN.md#adr-009-v1) 的格式修订，调整 student-package-word-comments、student-package-isolation、import-version-and-locate、agent-exchange-migration 四行判据，新增 import-reply-to-issue、mentor-return-to-student 两行；ai-assisted-and-fixed-notice 补上手写意见的声明。
>
> 2026-12-23 随 [ADR-009@v1](platform-v3.1/DESIGN.md#adr-009-v1) 放宽摘录定位，调整 student-package-word-comments、import-version-and-locate 两行判据，已随 T-6 实现。

> 2026-12-23 随 [ADR-007@v1](platform-v3.1/DESIGN.md#adr-007-v1) 补充定稿规则，新增 round-owns-final-review、student-sees-final-conclusion 两行。原来的 consensus-dispute-and-arbitration 没有测导师这条路，验收时漏过了。

> 2026-12-23 T-7 的核对结果见[验收报告](../report/v3/acceptance/README.md)。本文只写判据，不记通过与否。

> 2026-12-24 随 [ADR-010@v1](platform-v3.1/DESIGN.md#adr-010-v1) 和 [ADR-011@v1](platform-v3.1/DESIGN.md#adr-011-v1) 新增 15 行，行不删除。标「入口停用」的 case 不计入本轮验收分母，后端回归测试照跑，恢复功能时再验收；标「部分停用」的只验收仍有入口的部分。新增行随设计一起待用户确认。

## 固定分母

| 范围 | 条款 | case | 判据 | 独立读口 | 状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-005@v1 | PR-01@v1 | snapshot-immutable | 教秘发布任务冻结规范快照后修改原模板参数，任务绑定快照与历史检测依据保持不变，且支持多校/本科/课程等通用学位配置 | 规范快照表、模板表与历史分析记录独立查询 | 有效 |
| REQ-005@v1 | API-001@v1 | independent-class | 无已发布任务时导师可建班并生成邀请码或导入名单，学生凭邀请码加入建立师生关系，非法/失效邀请码被拒绝 | 班级成员关系表独立查询与接口响应核验 | 有效 |
| REQ-005@v1 | API-002@v1 | task-publish-and-discover | 教秘发布任务固化不可变规范快照与适用范围，学生登录后仅发现适用任务，非适用范围任务不可见 | 任务主表、规范快照表与任务列表读口独立核验 | 有效 |
| REQ-005@v1 | API-003@v1 | claim-no-reentry | 学生一键认领适用任务生成唯一个人工作空间，零重复录入个人/班级/导师信息，重复或越权认领被明确拒绝 | 工作空间主表唯一约束计数与接口返回核验 | 有效 |
| REQ-005@v1 | PR-05@v1 | analyze-and-parse-error | 上传合规/违规 `.docx`/`.pdf` 经分析子系统异步产出结构化分析结果与规则书聚合；上传损坏文件返回 `error` 且不覆盖上一有效版本与既有历史记录 | 论文版本链、分析运行记录与历史有效版本前后比对 | 已退役，由 v3-parse-only 取代 |
| REQ-005@v1 | PR-02@v1 | role-isolation | 学生 A 不可访问学生 B 工作空间与版本；导师 A 不可访问非所带学生记录；教秘不可直接查阅未正式提交学生草稿；未登录请求返回 401 | 三角色交叉越权请求 HTTP 状态与响应体核验 | 有效 |
| REQ-005@v1 | ADR-001@v1 | analyzer-subsystem-boundary | 分析子系统仅经公开契约接收文件/IR 与规范快照，不反向依赖业务模块或校本规则硬编码，既有回归全绿 | 静态导入检查、pytest 回归与数据库迁移结构检查 | 已退役，由 v3-parser-boundary 取代 |
| REQ-005@v1 | PR-UI-01@v1 | ui-s0-workbench-tokens | S0 正式前端（登录/班级/任务发现认领/论文上传与分析工作台）严格消费 `frontend/src/styles/tokens.css` 语义 Token、遵守三栏层次、预筛零硬错/Slop 且三档视口零横向溢出 | `standard_cli.py prescreen` 与 Playwright 三档视口/交互探针独立核验 | 有效 |
| REQ-009@v1 | PR-06@v1 | polyglot-worm-and-nul-lossless | 字体映射损坏、解析文本含 `\u0000` 的合成 PDF 经 v2 链路无损写入 MongoDB Split（`paper_ir_headers`/`paper_ir_paragraphs`），同 `sha256` 二次上传幂等复用 `ir_doc_id`，PG 事务回滚零脏指针且孤儿文档可被清理 | 关系指针表、MongoDB 集合独立查询与回滚/GC 探针核验 | 有效 |
| REQ-009@v1 | API-004@v1 | polymorphic-blocks-and-asset-auth | 上传富图表 DOCX（合并单元格表+内嵌图）与 PDF（图表+三线表）生成多态 `paper_render_blocks` 与内容寻址裁剪图；按页/按节查询返回完整多态块与受鉴权图片流，跨学生/非负责导师/教秘访问返回 403、未登录返回 401 | `/blocks` 与 `/assets/{sha256}` 接口响应、二进制校验与三角色越权矩阵核验 | 有效 |
| REQ-009@v1 | ADR-003@v1 | mongo-rejudge-and-aggregation | 基于 MongoDB Split 重建 IR 执行免重解析重判结果与原引擎 100% 等价，MongoDB 聚合管道违规统计与关系表一致，且既有 204 项 v1 回归与 8 项 S0 探针零退化 | 重判对比脚本、聚合管道核对、pytest 回归与 S0 探针独立核验 | 已退役：重判删除，见 v3-no-detection-dependency |
| REQ-009@v1 | PR-UI-01@v1 | ui-reader-multimodal-blocks | 正式前端阅读画布按页渲染多态块（宋体正文 + HTML 合并单元格三线表 + 鉴权加载的高清插图/降级表裁剪图 + 违规高亮联动），无 260 段硬截断，预筛零硬错/Slop 且三档视口零横向溢出 | `standard_cli.py prescreen` 与 Playwright 真实后端多态渲染/三档视口探针核验 | 部分退役：违规高亮不再验收，见 v3-ui-no-detection |
| REQ-004@v1 | REQ-004@v1 | unified-materials | 学生在任务空间「任务」视图一站式获取规范、模板、导师选题建议、双截止时间与终评标准 | 任务空间资料聚合接口与页面独立核验 | 部分停用：选题建议、双截止时间中的评审截止、终评标准不再验收 |
| REQ-006@v1 | PR-03@v1 | auto-issue-dedup-and-reopen | 重复上传不重复生成自动 Issue；修复复检归零自动关闭并记版本号；后续版本复现自动 Reopen；不确定点位显式标待确认 | Issue 主表唯一性与状态变更历史独立查询 | 已退役：不再生成自动问题 |
| REQ-006@v1 | REQ-006@v1 | manual-issue-parallel | 未清零自动 Issue 时导师可创建人工评审 Issue；等待导师回复期间学生可正常上传新版本并推进其他 Issue；仅导师可关闭人工 Issue | 并发操作链路状态与 Issue 权限拒绝响应核验 | 已退役，由 v3-no-blocking 取代 |
| REQ-007@v1 | PR-04@v1 | formal-submission-snapshot | 学生执行正式提交固化不可变交付快照；之后再上传草稿版本不改变已冻结交付内容 | 正式交付快照与当前草稿版本独立对照查询 | 有效 |
| REQ-007@v1 | PR-04@v1 | continuous-review-queue | 导师在终评队列完成 1 篇评审后单次点击保存进入下一篇，刷新恢复暂存草稿与队列位置；自动检测 `pass` 不自动置终评通过 | 评审草稿/终评记录查询与前端队列交互核验 | 入口停用（此前部分退役：检测结论不再出现，见 v3-ui-no-detection） |
| REQ-008@v1 | PR-04@v1 | secretary-realtime-export | 导师提交终评后教秘任务看板实时重算认领/提交/终评统计，导出 CSV/Excel 字段与看板一致 | 聚合查询结果与导出文件逐行核对 | 部分停用：终评统计不再验收，见 secretary-board-progress-only |
| REQ-002@v1 | PR-01@v1 | spec-upgrade-rejudge | 规范升版发布新快照后，历史正式交付保留旧依据，未提交工作空间可基于既有解析快照免重传重判 | 历史提交快照与重判新运行记录对照查询 | 已退役，由 v3-spec-upgrade-notice 取代 |
| REQ-010@v1 | API-009@v1 | pdf-range-stream-and-auth | `.pdf` 版本支持 `HEAD`/`GET` 完整与单范围 `Range` 分片流（`206 Partial Content`、`Content-Range`、`Accept-Ranges: bytes`、`Cache-Control: private`、`X-Content-Type-Options: nosniff`）且内容与原件字节一致；未登录返回 401，跨学生/非负责导师/教秘访问未提交草稿返回 403，`.docx` 请求返回 409，非法 `Range` 返回 416，磁盘缺失/摘要失配返回 409 | `/source-pdf` 响应头、分片字节摘要与三角色越权/异常矩阵核验 | 有效 |
| REQ-010@v1 | ADR-004@v1 | pdf-bbox-anchor-and-compat | 导师可对 `.pdf` 版本创建 `anchor_kind = "pdf_bbox"` 人工 Issue（支持 `quads` 与可选 `paragraph_index`），既有 `paragraph` 锚点创建与历史读取 100% 兼容；自动违规 PDF 锚点与渲染块透传合法 `[0, 1]` `normalized_bbox`；越界/倒置坐标、非法页码、超长摘录、不存在段落返回 422，学生建人工 Issue 返回 403，`.docx` 提交 `pdf_bbox` 返回 409 | `issues`/`issue_events` 实库查询、`/blocks` 归一化坐标与异常校验矩阵核验 | 部分停用：创建批注不再验收；此前部分退役：自动违规锚点不再验收 |
| REQ-010@v1 | PR-07@v1 | pdf-virtual-annotation-canvas | 前端对 `.pdf` 版本提供「结构化阅读」↔「原生 PDF」双视图切换（`.docx` 保持结构化阅读），基于 `pdfjs-dist` 虚拟化按页渲染（100 页真实 PDF 仅挂载视口窗口附近页 Canvas 并记录首屏与翻页内存基线），支持页内框选/划词建人工 Issue、自动违规（靛蓝）与人工指导（黛青）页内高亮、批注框与右栏检查器双向联动，跨版本浏览不伪造旧版本 `bbox` 几何对齐 | Playwright 真实双库与 100 页真实 PDF 端到端交互、挂载页数与内存/耗时基线核验 | 部分停用：只验收原页阅读；此前部分退役：自动违规高亮不再验收 |
| REQ-010@v1 | PR-UI-01@v1 | ui-pdf-annotator-tokens | 原生 PDF 批注视图工具栏、双轨叠加层语义色与原生 `<dialog>` 建 Issue 表单严格消费 `frontend/src/styles/tokens.css` 语义 Token、遵守三栏桌面层次与单行 `44px` 顶栏，预筛零硬错/Slop/Advisory 且 `390x844` / `768x1024` / `1440x900` 三档视口零横向溢出 | `standard_cli.py prescreen` 与 Playwright 三档视口/交互探针独立核验 | 部分停用：只验收阅读工具栏 |
| REQ-011@v1 | API-010@v1 | sse-auth-and-stream-headers | `GET /api/v2/workspaces/{workspace_id}/events/stream` 严格执行三角色鉴权（未登录 401、跨学生/非负责导师/教秘 403、不存在 404），不接受 URL 查询串 Token，建流返回 `text/event-stream`、`Cache-Control: no-cache, no-transform`、`X-Accel-Buffering: no` 与 `connected` 首帧，且鉴权完成后立即归还数据库连接池槽位 | SSE 端点响应头、三角色越权矩阵与连接池占用计数独立核验 | 有效 |
| REQ-011@v1 | ADR-005@v1 | pg-notify-transactional-and-multiworker | 在真实 PostgreSQL 18 下挂载两个独立 `WorkspaceEventBroker` 实例（模拟多 worker），写入建 Issue（含 `pdf_bbox`）、评论、关闭/重开、上传与分析完成均经 `LISTEN/NOTIFY` 向双实例实时扇出轻量事件；模拟事务回滚时双实例均零幽灵事件 | 真实 PostgreSQL 18 双监听实例、事务提交/回滚对照与事件负载核验 | 部分停用：只验收上传和解析事件 |
| REQ-011@v1 | PR-08@v1 | sse-reconnect-last-event-id | 客户端断线期间工作空间发生多条变更，携带 `Last-Event-ID` 重连后按序无遗漏补发缓冲内全部增量事件；携带过期/未知游标重连或慢订阅溢出时收到 `resync_required` 事件 | SSE 断线重连序列表、过期游标回源信号与溢出保护探针独立核验 | 有效 |
| REQ-011@v1 | PR-UI-01@v1 | ui-dual-session-realtime-sync | 真实 Chromium 双浏览器会话（导师 + 学生）同时打开同一 PDF 工作空间原生 PDF 视图，导师框选新建 `pdf_bbox` 批注、学生回复评论与导师关闭问题均无需手动刷新秒级同步至对方画布与检查器；`standard_cli.py prescreen` 零硬错/Slop/Advisory 且三档视口零横向溢出 | Playwright 双会话实时同步实测、`standard_cli.py prescreen` 与三档视口探针独立核验 | 入口停用 |
| REQ-012@v1 | DB-007@v1 | blind-migration-and-v20-compat | `0014_grace_and_task_audit ↔ 0015_blind_review_rounds` 迁移往返且 100% 保留既有 v2.0 历史终评记录（`round_no = 1, assignment_id = NULL`）；支持同一正式交付写入多评委/多轮次 `final_reviews`；`review_draw_audit_logs` 与已提交 `final_reviews` 的 `UPDATE`/`DELETE` 均被 PostgreSQL 触发器以 `23514` 拦截；既有 v2.0 回归零退化 | Alembic 往返迁移实库验证、约束与触发器负向用例及隔离双库回归核验 | 入口停用 |
| REQ-012@v1 | ADR-006@v1 | blind-draw-conflict-avoidance | 确定性冲突回避抽签严格执行 4 项硬回避（非本人、非现任导师、非 `guidance_history` 历史原导师、同提交不重复评审）与负载均衡排序，同种子预览 100% 可复演；无解时明确返回冲突清单并 409 拒绝锁定；评委回避与教秘改派同样强制全部硬回避并写入不可变审计日志 | 真实 PostgreSQL 18 抽签预览/锁定/无解/回避改派与审计表实库查询核验 | 入口停用 |
| REQ-012@v1 | API-011@v1 | double-blind-redaction-and-isolation | 双盲轮次下盲审队列/详情响应体递归零学生/原导师/班级/原文件名身份字段与实名泄漏；盲审原件 PDF 分片流（`206`）与下载均剥离 PDF Info/XMP 元数据且响应头仅含 `blind_code`；盲审评委访问工作空间过程草稿、版本链、私密人工 Issue 与 SSE 实时流一律返回 403；学生端终评结果隐藏盲审评委身份与实名 | 双盲响应体递归防泄漏断言、PyMuPDF 元数据剥离检测与越权隔离矩阵核验 | 入口停用（此前有效；检测字段过滤见 v3-ui-no-detection） |
| REQ-012@v1 | PR-UI-01@v1 | ui-blind-review-queue-and-checklist | 正式前端落地教秘盲审轮次配置/预览锁定、学生盲审提交前脱敏自查清单（D-09）与盲审评委双盲连续终评队列（刷新恢复草稿、一键提交进入下一篇、界面零学生/原导师身份泄漏）；`standard_cli.py prescreen` 零硬错/Slop/Advisory 且 `390x844` / `768x1024` / `1440x900` 三档视口零横向溢出 | Playwright 真实双库全流程双盲界面实测、`standard_cli.py prescreen` 与三档视口探针独立核验 | 入口停用 |
| REQ-013@v1 | ADR-007@v1 | consensus-dispute-and-arbitration | 多评委盲审全员提交后按 `consensus_policy` 确定性判定一致定稿（`agreed` → 工作空间流转且发 SSE `NOTIFY`）或分歧挂起（结论不一致或分差超 `max_score_spread` → `disputed` 且工作空间保持 `submitted` 不提前定稿）；仲裁轮次仅针对分歧提交抽签并严格硬回避本人/现导师/历史导师/前置轮次全部评委，仲裁提交后最终定稿；无分歧提交或候选不足返回 409，自定义总权重 100% 评分表生效且非法权重返回 422 | 真实 PostgreSQL 18 多评委一致/分歧/分差阈值/仲裁与自定义评分权重实库核验 | 入口停用 |
| REQ-013@v1 | API-012@v1 | multiround-dashboard-and-export-parity | 教秘实时看板在单导师（v2.0 兼容）、多评委盲审、分歧待仲裁与已仲裁混合场景下准确展示多轮汇总计数与 `stage=disputed / arbitrated` 筛选；看板 API、CSV 导出（UTF-8 BOM 与公式注入中和）与 XLSX 导出逐行逐列口径 100% 一致；非教秘访问返回 403 | 真实 PostgreSQL 18 看板 API、CSV 与 XLSX 逐行解析对照与权限矩阵核验 | 入口停用 |
| REQ-013@v1 | ADR-007@v1 | round-owns-final-review | 提交派了评委后（评审中、分歧、一致、仲裁完成、全部回避各验一次），导师的待评队列、待办和「下一篇」都没有它，打开、暂存和提交常规终评返回 409，论文状态、看板和学生待办不变；锁定前已提交的导师终评仍在已终评列表；没派评委的提交和退回后的重新提交照常由导师终评；导师提交与锁定轮次同时发生时只有一方定稿 | 工作空间状态与终评表独立查询、队列与看板读口对照、并发用例 | 入口停用 |
| REQ-013@v1 | API-012@v1 | student-sees-final-conclusion | 评委没评完或有分歧时，学生的论文页、交付记录和待办都不给出最终结论和分数，已提交的单个意见可以看，但注明以最终结论为准；一致时显示平均分，仲裁后显示仲裁结论，与看板一致；交付记录列出每位评委的意见且只有匿名代号；单导师终评的显示不变 | 提交列表、待办与看板读口对照，页面检查 | 入口停用 |
| REQ-013@v1 | PR-10@v1 | pdf-parser-echarts-and-edge-cases | 合成 PDF 重现 4 类边角缺陷并解析正确：正文续行 `图5-7 即可完成配置。` 不误认图题，图与图题全部配对；正文续行 `表达、协作力和时间安排等多个方面。` 不误认表题；下置表题与底线略有重叠的三线表完整囊括最末行 `第三类问题的示例`；流程图上方短标签 `数据整理阶段：` 归入图内，不漏进正文 | 合成 PDF 定点断言；逐个撤掉对应修复时断言必须失败 | 有效 |
| REQ-013@v1 | PR-UI-01@v1 | ui-arbitration-dashboard-and-rubric | 正式前端落地教秘多轮汇总看板（分歧/仲裁指标卡、`disputed`/`arbitrated` 筛选、一键发起仲裁轮次、多轮 CSV/XLSX 导出）、盲审轮次分差阈值与仲裁抽签弹窗、任务创建自定义总权重 100% 评分表编辑器；`standard_cli.py prescreen` 零硬错/Slop/Advisory 且 `390x844` / `768x1024` / `1440x900` 三档视口零横向溢出 | Playwright 真实双库全流程仲裁看板与自定义评分表实测、`standard_cli.py prescreen` 与三档视口探针独立核验 | 入口停用 |
| REQ-005@v2 | ADR-008@v1 | v3-parse-only | 上传 `.docx`/`.pdf` 只解析，不产生检测运行和自动问题；版本详情不含运行编号、判定、分数与违规；损坏文件单独显示解析失败原因，不覆盖上一有效版本与既有意见；解析失败但能打开的原件仍可正式提交，打不开的被拒 | 版本表与检测运行表计数、版本接口响应独立核验 | 有效 |
| REQ-005@v2 | ADR-001@v2 | v3-parser-boundary | 删除步骤完成后平台代码不再引用规则目录、判定与修复；段落序号到 Word 段落的对应函数位于解析子系统；回归全绿 | 静态导入检查与 pytest 回归 | 有效 |
| REQ-007@v2 | PR-11@v1 | v3-no-detection-dependency | 没有检测记录的版本可以提意见、正式提交、终评、退回、盲审与仲裁；已删除的检测、重判、运行历史与在线修订入口返回 404；意见接口只返回人工意见；检测表的行数与内容不变 | 无检测记录的实库全流程、已删除入口逐个调用、检测表行数与摘要前后比对 | 部分停用：提意见、终评、退回、盲审与仲裁不再验收；检测表指旧检测表 |
| REQ-007@v2 | DB-008@v1 | detection-optional-migration | `0015_blind_review_rounds ↔ 0016_detection_optional` 迁移往返；升级前已有正式提交时拒绝升级；存在 `run_id` 为空的行时拒绝降级，且不补写虚构的检测记录 | Alembic 往返迁移实库验证与升级、降级负向用例 | 有效 |
| REQ-008@v2 | API-013@v1 | v3-ui-no-detection | 页面、看板、终评与盲审队列、CSV/XLSX 导出均不出现检测结论、格式分或自动问题；导出为 23 列 | 接口响应递归字段断言、导出逐列核对与页面检查 | 部分停用：禁止的是旧检测结论；新检查结果谁能看，见 format-result-visibility；导出列数见 secretary-board-progress-only |
| REQ-002@v2 | ADR-002@v2 | v3-spec-upgrade-notice | 规范升版后历史正式交付保留旧依据；未提交学生看到要求与约束说明的变化；升版不产生新的检测运行 | 快照表、交付快照与检测运行表计数对照 | 有效 |
| REQ-002@v2 | API-016@v1 | constraints-confirmed | 约束说明为空或未确认时，发布任务与规范升版返回 422；确认后快照记录约束说明、确认人与确认时间，之后不可改 | 快照表独立查询与接口错误矩阵 | 有效 |
| REQ-006@v2 | REQ-006@v2 | v3-no-blocking | 等待导师回复期间学生可上传新版本和提问；没有检测记录时导师可提意见和终评；只有导师能关闭导师意见 | 并发操作链路状态与权限拒绝响应核验 | 入口停用 |
| REQ-014@v1 | API-014@v1 | student-package-word-comments | 下载 Word 版本的包，意见以批注挂在对应段落，整段提的框住整段，导入的只框住摘录；上一版的意见在段落移动或拆成连着的几段后仍挂在原句上，原文已改或出现多处的不插入；只有页面坐标的意见不插入；不插入的都在意见清单注明页码与原因；序号从 1 开始，与页面一致；包内原件摘要与版本说明一致 | 解压后读取批注 XML、对照意见表逐条核验并比对摘要 | 入口停用 |
| REQ-014@v1 | API-014@v1 | student-package-isolation | 仅学生本人可下载，导师、教秘与其他学生返回 403；包内不含意见草稿；双盲退回后不含评委姓名与账号；原件或已配置的模板读不到时整体返回 503，没有配置的不放并在指引中说明，不给出残缺压缩包；下载不改变任何业务状态 | 三角色越权矩阵、包内容递归检索与下载前后状态对照 | 入口停用 |
| REQ-012@v2 | API-015@v1 | blind-review-package | 受派评委下载的脱敏审稿包只含脱敏原件、评审标准、约束说明与评委指引，不含学生身份、原文件名、过程意见、处理说明与版本链；非受派评委返回 403 | 包内容递归防泄漏断言与越权矩阵 | 入口停用 |
| REQ-015@v1 | PR-12@v1 | draft-never-leaks | 导入后、审核前，用学生账号读取意见列表、待办、实时事件与下载包，均看不到草稿或导入记录；驳回的草稿始终不出现；通过后学生可见且标明 AI 辅助 | 学生侧全部读口与 SSE 事件流逐项核验 | 入口停用 |
| REQ-015@v1 | API-015@v1 | import-version-and-locate | 导入文件的版本号或原件摘要与上传位置不符时整体返回 409 且不写入；摘录在原文中只出现一处即定位成功，可以跨连着的几段，不要求填序号；出现多处时用序号或页码区分，仍不能确定或找不到的标为未定位，未补位置即通过返回 422；定位成功的保存导入的摘录；标题、正文、摘录超长返回 422；超过 200 条返回 422，超过 1 MiB 返回 413；非导入者审核返回 403 | 导入表与草稿表实库查询、接口错误矩阵 | 入口停用 |
| REQ-015@v1 | API-015@v1 | import-reply-to-issue | 导入对已有意见的回复，通过前学生侧全部读口看不到；通过后原意见下增加一条标明 AI 辅助的导师评论，意见状态与意见总数不变；编号不属于本工作空间或不是人工意见时整体返回 422 且不写入 | 意见表与事件表前后比对、学生侧读口核验、接口错误矩阵 | 入口停用 |
| REQ-016@v1 | PR-12@v1 | response-atomic-with-version | 上传期间导师关闭或新增一条意见，版本与处理说明都不写入并返回 409；正常上传时版本与全部回应事件在同一事务写入，事务提交后才发出实时事件 | 并发注入用例、版本表与事件表对照、SSE 回滚探针 | 入口停用 |
| REQ-016@v1 | API-016@v1 | mentor-return-to-student | 导师写明原因把待复核的意见退回，意见转为待处理并回到学生待办，下一版仍须回应；没写原因返回 422，意见不是待复核返回 409，学生退回返回 403 | 意见状态与事件表独立查询、学生待办核对、接口错误矩阵 | 入口停用 |
| REQ-016@v1 | API-016@v1 | response-coverage | 处理说明须恰好覆盖全部未关闭的导师意见，漏项、多项或重复返回 422；学生提问不要求回应；「已改」的意见转为待复核，「未改」的状态不变；上传后处理说明不可修改 | 意见状态与事件表独立查询、接口错误矩阵 | 入口停用 |
| BR-003@v1 | PR-12@v1 | ai-assisted-and-fixed-notice | 正式意见、处理说明、版本与终评都记录确认人和 AI 辅助标记，导入后通过的意见自动为真，旧版本为空表示未声明；缺少声明时上传、手写意见、提问与终评提交返回 422；每份指引开头与每个确认页显示固定提示且不可关闭；平台没有一键生成终评的入口 | 实库字段查询、接口错误矩阵与 Playwright 页面检查 | 部分停用：只验收上传时的声明 |
| REQ-015@v1 | DB-009@v1 | agent-exchange-migration | `0016_detection_optional ↔ 0017_agent_exchange` 迁移往返；草稿表满足「通过当且仅当已生成正式意见或回复，二者只有其一」；存在导入记录、回应事件或已确认的约束说明时拒绝降级 | Alembic 往返迁移实库验证与约束负向用例 | 有效 |
| REQ-017@v1 | ADR-010@v1 | format-check-accuracy | 13 项各有该报和不该报的样例且结果正确；两份合成稿的干净版报 0 条，带错版里属于这 13 项的 11 处错误全部报出，每处只报一条 | 合成稿错误清单与结果逐条对照 | 有效 |
| REQ-017@v1 | ADR-010@v1 | format-check-real-papers | 至少 3 份学生的 Word 稿由人先标注再对照，报出的每一条都成立；报错的那一项停用后不再出现，并列入没有核对 | 人工标注表，只用编号指代论文，不提交原文 | 有效 |
| REQ-017@v1 | ADR-010@v1 | format-check-word-structures | 标题、图表和文献用手打编号与 Word 自动编号时结果相同；脚注、尾注和文本框里的引用与题注都读到；算不出编号时，相关项列为没有核对，不报问题 | 成对合成稿的结果比较 | 有效 |
| REQ-017@v1 | API-017@v1 | format-batch-coverage | 一批含草稿、已提交、PDF、损坏文件、未认领的学生时，每人恰好一行，原因正确；损坏的一篇不影响其他篇；别的导师的学生不出现；中断后再点能接着做完 | 批次表与班级名单对照 | 有效 |
| REQ-017@v1 | DB-010@v1 | format-check-target-and-stale | 已提交的查最近一次提交、按定稿查，再传草稿不算过期，重新提交才算；只有草稿的查最新版本、按中途稿查且不报缺少部分，再传新版本就算过期；重查时没变的直接复用 | 批次表、提交表与版本表对照 | 有效 |
| REQ-017@v1 | PR-13@v1 | format-check-no-side-effects | 检查、看报告、生成 PDF 和打包前后，论文、提交、意见、事件和旧检测表都不变，学生没有收到通知；检查过程不访问外部网络 | 前后行数与摘要比对、网络调用断言 | 有效 |
| REQ-018@v1 | API-017@v1 | format-score | 正确率与人工计算一致，写出分子分母，旁边有剩余问题数和没有核对的项；不适用、读不出来的不进分母；没能检查的不显示正确率；不出现合格、平均和名次 | 页面、报告、批注版首页三处对照 | 有效 |
| REQ-019@v1 | API-018@v1 | format-annotated-pdf | 11 处错误标在正确位置；首页条数与报告一致，超过页边上限或找不到位置的仍在首页列出并注明；不含意见和提问；原稿摘要不变 | 解析 PDF 文字与位置，人工看图 | 有效 |
| REQ-020@v1 | API-018@v1 | secretary-package | 包内有整批报告、每篇已提交论文的原稿和批注版；没能检查的只有原稿；未提交的在报告里只写“未正式提交”；三种文件对应同一次提交；结果过期时拒绝打包并列出学生；任何一份生成失败都不给残缺的包 | 解压后核对摘要、名单与全文检索 | 有效 |
| REQ-021@v1 | API-017@v1 | student-self-check | 学生对自己的任一 Word 版本自查，看到问题并下载批注版 PDF，改稿后可再查；同一版本用同一种查法，与导师看到的结果相同；导师检查前，自查结果不出现在导师端 | 两个角色的接口响应对照与页面检查 | 有效 |
| REQ-021@v1 | ADR-010@v1 | format-report-beside-paper | 学生和导师的论文页都是左边论文、右边检查结果，滚动论文时结果不离开屏幕；点一条问题，左边到出错的地方并框出来，框住的是证据里的原文，与批注版 PDF 的位置一致；定位不到的写明；窄屏改为上下排，三档视口不横向溢出 | 带错合成稿逐条点击，核对框内文字与证据；三档视口检查 | 有效 |
| REQ-021@v1 | PR-04@v2 | student-pick-version-submit | 学生可选不是最新的版本提交；没查过、有问题或检查失败都能提交，确认页如实显示自查情况；截止后能自查，没有宽限不能提交；提交后再传草稿不改变已提交的版本 | 交付快照与版本表对照、接口错误矩阵 | 有效 |
| CON-001@v1 | PR-13@v1 | format-result-visibility | 学生只能看自己的结果，导师只能看自己检查过的本人学生的版本，教秘和其他人返回 403；教秘看板、看板导出、学生首页和待办都搜索不到检查结果 | 三角色越权矩阵与响应递归检索 | 有效 |
| REQ-017@v1 | DB-010@v1 | format-check-migration | `0017_agent_exchange ↔ 0018_format_check` 迁移往返，已有表的行数和内容不变 | Alembic 往返迁移实库验证 | 有效 |
| REQ-008@v3 | ADR-011@v1 | secretary-board-progress-only | 看板只统计认领和提交，提交后显示“已提交”；导出为 9 列，与页面一致；新建任务不填评分标准和评审截止也能发布 | 聚合查询与导出文件逐行核对 | 有效 |
| REQ-008@v3 | ADR-011@v1 | retired-entries-removed | 三种角色的页面、待办和提示里都没有停用功能的入口，也没有点了没用的按钮；导师登录后先到「格式检测」，四步能连续走完；三档视口不横向溢出 | 三种角色逐页走查与页面检查 | 有效 |
