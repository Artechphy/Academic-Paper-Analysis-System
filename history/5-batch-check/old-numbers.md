# 旧编号对照

> **已归档，不作为依据。** 属于[第 5 阶段：批量检测，不判合格](../README.md)。现在看[需求总览](../../docs/requirements.md)。

> 本文回答：旧的产品需求、需求规格和验收口径三份文档里的每个编号，现在写在哪里，或者为什么不要了。

读旧的提交说明、测试报告和代码注释时用得上。平时不用看。AC-5xx 至 AC-7xx 属于已停用的功能，不是当前需求。

| 写法 | 含义 |
|---|---|
| AC-nnn | 现在由这条验收标准承接 |
| 取消 | 不再是需求，写明原因 |
| 归设计 | 说的是怎样实现或怎样测试，不是人能直接看到的结果，放到设计文档 |

## 需求条款

| 旧编号 | 内容 | 现在 |
|---|---|---|
| REQ-001 | 账号与班级 | [账号、班级与任务](../../docs/requirements.md#账号班级与任务)，AC-101 至 AC-107、AC-118 |
| REQ-002 | 规范与快照 | [规范与约束说明](../../docs/design/03-task.md#规范与约束说明)，AC-108 至 AC-111、AC-119 |
| REQ-003 | 任务发布与认领 | [任务与期限](../../docs/design/03-task.md#任务与期限)，AC-112、AC-113、AC-115 至 AC-117 |
| REQ-004 | 任务资料 | AC-114；选题建议为 AC-511；评审标准为 AC-605 |
| REQ-005 | 上传与解析 | [上传与解析](../../docs/design/05-paper.md#上传与解析)，AC-201 至 AC-205、AC-214 |
| REQ-006 | 意见协作 | [意见与提问](retired/opinions.md#意见与提问)，AC-501 至 AC-505 |
| REQ-007 | 正式提交 | [正式提交](../../docs/design/07-submission.md#正式提交)，AC-209 至 AC-213；连续终评为 AC-606 |
| REQ-008 | 看板、导出、待办 | [进度与待办](../../docs/design/10-progress.md)，AC-401 至 AC-405 |
| REQ-009 | 图表还原 | AC-206；保存方式归设计 |
| REQ-010 | PDF 阅读与页面批注 | 阅读为 AC-207；框选提意见为 AC-501 |
| REQ-011 | 自动更新 | AC-208；意见的自动更新为 AC-502 |
| REQ-012 | 盲审 | [终评与盲审](retired/final-review.md)，AC-608 至 AC-612 |
| REQ-013 | 仲裁、多轮统计、评分权重、解析修正 | AC-603、AC-605、AC-613；解析修正归设计 |
| REQ-014 | 下载包 | [下载包与审稿包](retired/review-packages.md)，AC-701 至 AC-706 |
| REQ-015 | 导入意见 | [导入 Agent 起草的意见](retired/opinions.md#导入-agent-起草的意见)，AC-508 至 AC-510 |
| REQ-016 | 处理说明 | [处理说明](retired/opinions.md#处理说明)，AC-503、AC-506、AC-507；上传时的声明为 AC-806 |
| REQ-017 | 批量格式检测 | [格式检测](../../docs/design/08-batch-check.md)，AC-301 至 AC-305、AC-308 至 AC-310 |
| REQ-018 | 整批报告与正确率 | AC-311、AC-801 |
| REQ-019 | 批注版 PDF | AC-312 |
| REQ-020 | 给教秘的包 | AC-313、AC-314 |
| REQ-021 | 学生自查与选版本提交 | AC-306 至 AC-308、AC-209、AC-210 |
| BR-001 | 不判定合格 | **已推翻**：2026-12-28 起平台判定格式合格与否，见 AC-801、AC-315；终评仍只由人作出，见 AC-601 |
| BR-002 | 不向人转移复杂度 | AC-802 |
| BR-003 | Agent 产出须经人确认 | AC-806、AC-505、AC-508、AC-604、AC-706 |
| CON-001 | 权限隔离 | AC-805 |
| NFR-001 | 容错与并发 | AC-804、AC-809 |

## 旧验收编号

| 旧编号 | 现在 | 旧编号 | 现在 |
|---|---|---|---|
| AC-01 | AC-109、AC-110 | AC-14 | AC-201、AC-203、AC-206 |
| AC-02 | AC-104、AC-105 | AC-15 | AC-701 至 AC-704 |
| AC-03 | AC-113、AC-405 | AC-16 | AC-508 至 AC-510 |
| AC-04 | AC-114 | AC-17 | AC-505、AC-601、AC-604、AC-706 |
| AC-05 | 取消：旧的格式检测已删除 | AC-18 | AC-301、AC-302 |
| AC-06 | AC-501、AC-502 | AC-19 | AC-306 至 AC-308 |
| AC-07 | AC-210 | AC-20 | AC-209、AC-116 |
| AC-08 | AC-503、AC-506 | AC-21 | AC-309 |
| AC-09 | AC-803 | AC-22 | AC-311、AC-801 |
| AC-10 | AC-606 | AC-23 | AC-312 |
| AC-11 | AC-401 至 AC-403 | AC-24 | AC-313、AC-314 |
| AC-12 | AC-204、AC-211、AC-111、AC-804 | AC-25 | AC-807 |
| AC-13 | AC-805 | | |

## 产品需求文档里的其他编号

| 旧编号 | 现在 |
|---|---|
| FR-01 至 FR-08 | 分别与 REQ-001 至 REQ-008 相同 |
| FR-09、FR-10 | 与 REQ-014、REQ-015 相同 |
| FR-11、FR-12、FR-13 | 与 REQ-017 和 REQ-018、REQ-019 和 REQ-020、REQ-021 相同 |
| EX-01 解析失败 | AC-204、AC-211、AC-214。扫描版的提示没有做，列为[已知偏差](../../../../../report/verification/checker-baseline.md#已知问题) |
| EX-02 传错文件 | AC-202、AC-209。“作废旧版本”取消：系统从来没有这个操作，重新上传就够了 |
| EX-03 规范变更 | AC-111、AC-119 |
| EX-04 导师未回复 | AC-504 |
| EX-05 重新提交 | AC-213、AC-310 |
| EX-06 意见重开 | AC-502 |
| EX-07 终评退回 | AC-607 |
| EX-08 延期与换导师 | AC-106、AC-115、AC-116 |
| EX-09 导入对不上 | AC-509 |
| EX-10 上传期间意见变化 | AC-507 |
| EX-11 没能检查 | AC-309、AC-311 |
| EX-12 读不出来 | AC-303 |
| EX-13 检查后又提交 | AC-310、AC-313 |
| UX-01 不重复录入 | AC-802、AC-113 |
| UX-02 明确的下一步 | AC-405 |
| UX-03 不设多余的前提 | AC-104、AC-210、AC-504 |
| UX-04 反馈能定位 | AC-307、AC-501 |
| UX-05 中断后能接着做 | AC-606、AC-804 |
| UX-06 局部失败不影响整体 | AC-204、AC-309 |
| UX-07 不改写历史依据 | AC-803、AC-110 |
| UX-08 不暴露技术细节 | AC-802 |
| UX-09 连续办理不反复找入口 | AC-309、AC-606 |
| UX-10 状态自动产生 | AC-401 |
| UX-11 不评价论文 | 只对学术质量成立，见 AC-801、AC-601；格式要下合格结论，见 AC-315 |
| UX-12 不是所有数据都公开 | AC-805 |

产品决策 D-01 至 D-16 说的是为什么这样选，写进架构和设计文档的决策里，不在这里重复。

## 验收口径里的条目

共 72 条。

| 条目 | 现在 |
|---|---|
| snapshot-immutable | AC-110、AC-803 |
| independent-class | AC-104、AC-105、AC-118 |
| task-publish-and-discover | AC-112 |
| claim-no-reentry | AC-113 |
| analyze-and-parse-error | 取消：随旧检测删除，解析部分见 AC-204 |
| role-isolation | AC-805 |
| analyzer-subsystem-boundary | 取消：由 v3-parser-boundary 取代 |
| ui-s0-workbench-tokens | AC-808；样式写法归设计 |
| polyglot-worm-and-nul-lossless | 归设计 |
| polymorphic-blocks-and-asset-auth | AC-206、AC-805 |
| mongo-rejudge-and-aggregation | 取消：随旧检测删除 |
| ui-reader-multimodal-blocks | AC-206、AC-808 |
| unified-materials | AC-114、AC-511 |
| auto-issue-dedup-and-reopen | 取消：不再自动生成意见 |
| manual-issue-parallel | AC-504 |
| formal-submission-snapshot | AC-803 |
| continuous-review-queue | AC-606 |
| secretary-realtime-export | AC-401、AC-403 |
| spec-upgrade-rejudge | 取消：升版后不再重新检测，见 AC-111 |
| pdf-range-stream-and-auth | AC-207、AC-805；传输方式归设计 |
| pdf-bbox-anchor-and-compat | AC-501 |
| pdf-virtual-annotation-canvas | AC-207、AC-501 |
| ui-pdf-annotator-tokens | AC-808 |
| sse-auth-and-stream-headers | AC-208、AC-805 |
| pg-notify-transactional-and-multiworker | AC-208；其余归设计 |
| sse-reconnect-last-event-id | AC-208 |
| ui-dual-session-realtime-sync | AC-502 |
| blind-migration-and-v20-compat | 归设计 |
| blind-draw-conflict-avoidance | AC-608 至 AC-610 |
| double-blind-redaction-and-isolation | AC-611 |
| ui-blind-review-queue-and-checklist | AC-606、AC-612 |
| consensus-dispute-and-arbitration | AC-603、AC-613 |
| multiround-dashboard-and-export-parity | AC-603；看板内容见[仲裁](retired/final-review.md#仲裁) |
| round-owns-final-review | AC-602 |
| student-sees-final-conclusion | AC-603 |
| pdf-parser-echarts-and-edge-cases | 归设计 |
| ui-arbitration-dashboard-and-rubric | AC-605、AC-613 |
| v3-parse-only | AC-203、AC-204、AC-211 |
| v3-parser-boundary | 归设计 |
| v3-no-detection-dependency | AC-210 |
| detection-optional-migration | 归设计 |
| v3-ui-no-detection | AC-801、AC-402 |
| v3-spec-upgrade-notice | AC-111 |
| constraints-confirmed | AC-109 |
| v3-no-blocking | AC-504 |
| student-package-word-comments | AC-702 |
| student-package-isolation | AC-704 |
| blind-review-package | AC-701、AC-704 |
| draft-never-leaks | AC-508 |
| import-version-and-locate | AC-509 |
| import-reply-to-issue | AC-510 |
| response-atomic-with-version | AC-507 |
| mentor-return-to-student | AC-503 |
| response-coverage | AC-506 |
| ai-assisted-and-fixed-notice | AC-806、AC-505、AC-604、AC-706 |
| agent-exchange-migration | 归设计 |
| format-check-accuracy | AC-301 |
| format-check-real-papers | AC-302 |
| format-check-word-structures | AC-304 |
| format-batch-coverage | AC-309、AC-804 |
| format-check-target-and-stale | AC-310 |
| format-check-no-side-effects | AC-305、AC-308 |
| format-score | AC-311 |
| format-annotated-pdf | AC-312 |
| secretary-package | AC-313、AC-314 |
| student-self-check | AC-306、AC-308 |
| format-report-beside-paper | AC-307、AC-808 |
| student-pick-version-submit | AC-209、AC-210、AC-116 |
| format-result-visibility | AC-805、AC-402 |
| format-check-migration | 归设计 |
| secretary-board-progress-only | AC-401 至 AC-403、AC-112 |
| retired-entries-removed | AC-807、AC-808 |
