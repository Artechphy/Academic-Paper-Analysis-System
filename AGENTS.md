# 校园论文分析与协作平台

平台保存论文版本、意见和约束，不检测论文，也不调用模型。学生和导师在本地用 Agent 改稿、审稿，那是另一个项目，见 [paper-workspace](paper-workspace/docs/README.md)。

| 要找什么 | 看哪里 |
|---|---|
| 当前进度、测试环境 | [HANDOFF.md](HANDOFF.md) |
| 任务、完成定义、约束 | [report/v3-plan.md](report/v3-plan.md) |
| 需求、设计、验收口径 | [docs/](docs/)，与 PRD 冲突时以 docs 为准 |
| v3 验收结果、未修的问题 | [report/v3/acceptance/](report/v3/acceptance/README.md) |
| 部署与升级 | [deploy/DEPLOY.md](deploy/DEPLOY.md) |
| 以前各阶段的记录 | `report/` 下的 `p0` 至 `p4`、`v2.1-*`、`ia-mindmap.md`，写的是当时的情况，检测、重判等已删除，部分链接已失效 |
| 已停止或过时的方案 | [history/](history/)，不作为依据 |

- 不建 `harness/`、`docs/tasks.md`、`contracts/`。插件提示要读这些文件时，改读上表。
- 设计不成立时先停下说明，改完 `docs/` 再写代码。
- 仓库是公开的。论文文件不提交，合成稿也一样；提交的文字和截图里不能有真实姓名、论文摘录或能对应到某篇论文的内容，样本用编号指代。推送前先查一遍。
- 每项任务跑过测试后单独提交，不自动推送。没跑过测试不标「已验证」。
