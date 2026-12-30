# 论文分析系统

帮助导师一次检查全班的论文格式，并把报告和正式材料交给教秘。教秘发布任务并指定规范，导师管理自己的一个班级，学生上传多个版本、自查问题并选择一版正式提交。

**当前代码能批量查问题，还不能给出格式合格判定。** 新判定何时可用、已经验证了什么，见[工程计划](PLAN.md)。本仓库不提供论文样本。

## 怎样阅读

| 想了解什么 | 从哪里开始 |
|---|---|
| 做什么、哪些规则已定、如何验收 | [产品需求](docs/requirements.md) |
| 跟一篇论文从上传走到打包 | [全局流程与十份设计索引](docs/workflow.md) |
| 系统怎样协作、数据保存在哪里 | [架构](docs/architecture.md) · [数据模型](docs/data-model.md) |
| 检查为什么报错，哪些情况必须放过 | [检测规则](docs/format-rules.md) · [单篇检测与渲染](docs/design/06-format-check.md) |
| 导师查的是哪一版，为什么不能打包 | [批量检测](docs/design/08-batch-check.md) · [报告与交付](docs/design/09-delivery.md) |
| 如何接手、验证和部署 | [工作约束](AGENTS.md) · [测试环境](harness/README.md#测试环境) · [部署说明](deploy/DEPLOY.md) |
| 历史决定与证据 | [导师意见](report/advisor-guidance.md) · [方向演变](history/README.md) · [文档迁移核对](report/verification/document-migration.md) |

## 核心区别

草稿自查只列问题。正式提交固定原件和规范快照，不要求先通过检测。正式稿判定仅覆盖有证据的规范项目。平台不代写、不改稿、不评学术质量。导师的检测结果与教秘的提交进度分开，材料由导师下载后转交。
