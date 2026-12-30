# 数据模型

**论文版本确定原件，正式提交确定交付事实，规范快照确定当时的要求，批次记录导师这次查了谁。** 一次检查可以供不同批次使用。下图表达业务关系，字段与数据库约束以[模型](../backend/app/db/models.py)和[迁移](../backend/alembic/versions/)为准。目标与代码的差距见[工程计划](../../../../PLAN.md)。

```mermaid
erDiagram
  USER ||--o| CLASS_GROUP : manages_active
  CLASS_GROUP ||--o{ MEMBERSHIP : contains
  USER ||--o{ MEMBERSHIP : joins
  TASK }o--|| SPEC_SNAPSHOT : uses
  TASK ||--o{ WORKSPACE : includes
  USER ||--o{ WORKSPACE : claims
  CLASS_GROUP o|--o{ WORKSPACE : guides
  WORKSPACE ||--o{ VERSION : stores
  VERSION ||--o{ SUBMISSION : selected_for
  SPEC_SNAPSHOT ||--o{ SUBMISSION : frozen_at
  VERSION ||--o{ RESULT : checked_as
  TASK ||--o{ BATCH : groups
  BATCH ||--o{ ITEM : includes
  SUBMISSION o|--o{ ITEM : targets
  VERSION o|--o{ ITEM : reads
  RESULT o|--o{ ITEM : reuses
```

## 对象归属和持久化边界

| 写入流程 | 表或介质 | 身份与生命周期 |
|---|---|---|
| 01、02 | `users`、`class_groups`、`class_memberships` | 一个导师只管理一个当前班级。成员关系按班级与学生唯一，退出后保留历史。此约束不限制全校班级数 |
| 03 | `paper_tasks`、`spec_snapshots`、`task_materials`、`task_spec_upgrades` | 当前规范指向唯一快照，变更追加新快照和说明。模板文件、面向学生的说明、可执行检查范围各有用途 |
| 03、07 | `submission_grace_grants`、`task_audit_logs` | 03 授予或撤销未用宽限，07 提交成功时核销。操作记录只追加 |
| 04 | `paper_workspaces`、`guidance_history` | 任务和学生唯一。归属未定允许班级和导师为空。改派不复制论文 |
| 05 | `paper_versions`、`papers`、本地原件、MongoDB 解析数据、预览 PDF | 空间内版本号唯一。原件和上传时规范引用固定，解析状态可变。阅读副本不参与判定 |
| 07 | `formal_submissions`、正式提交文件副本 | 空间内提交序号唯一。保存版本引用、文件摘要、提交时规范、时间和逾期标记。同一确认请求不得重复写入 |
| 06 | `format_check_results` | 版本与检查器版本唯一，核对原件摘要。执行中及失败可更新，完成后证据只读。项结果以 JSON 保存 |
| 08 | `format_check_batches`、`format_check_batch_items` | 批次记录导师、任务、时间与检查器版本。每批每人一行，可无论文，可引用已完成单篇证据 |
| 09、10 | 交付副本、进度查询 | 报告按同一次提交组装，打包任务状态与文件由后台管理。看板从事实记录计算，不保存另一份手填进度 |

## 证据、判定与历史

检查证据描述具体原件在某个规则版本下，各项能否核对、有哪些错误和位置。复用要求原件、适用规范中的可执行规则及证据覆盖范围兼容。逻辑身份不能只看文件名或当前任务 ID。

判定引用正式提交、检查证据和当时的判定依据。要能追溯合格线与适用范围，历史报告按当时依据重现。仅改合格线时用原证据计算新判定，不改写旧判定。判定依据如何持久化属于后续工程设计，图中未假定已有独立判定表。详见 [06](design/06-format-check.md#结果复用与历史判定)。

## 事务与失败

1. 原件安全落盘后登记待解析版本，事务提交再调度解析。登记失败时处理孤立文件，不发布不存在的版本。
2. 提交确认时核对当前规范、状态、原件和已有提交。提交记录、序号与宽限核销同成同败。新上传不改写提交。
3. 批次和初始名单一起建立。单篇任务各自完成或记录失败，不能让一个超时回滚全班。批次有效性相对于当前提交和标准推导。
4. 下载前复核权限。打包失败不改变论文、提交和检查事实。不得利用旧批次绕过改派后的权限。

[0018 的表和保护触发器](../backend/alembic/versions/0018_format_check.py) · [旧数据兼容约束](architecture.md#兼容与停用边界)
