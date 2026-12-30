# 04 任务认领

[全局流程](../workflow.md) · [验收标准](../requirements.md#验收标准) AC-107、113、805 · [数据模型](../data-model.md)

学生选定已发布的任务。服务端按登录身份读取有效班级与任务范围的交集，姓名、学号、班级和导师均从已有记录带入。

| 情况 | 处理 | 导师可见范围 |
|---|---|---|
| 未发布、已停止认领或没有适用班级 | 拒绝并说明，不建空空间 | 不新增关系 |
| 一个适用班级 | 一次建立论文空间和指导关系 | 由该班导师指导 |
| 多个适用班级 | 先建立空间，教秘从适用班级中指定 | 指定前不授予论文访问权 |
| 同一学生重复认领同一任务 | 拒绝重复创建，保持原空间 | 归属不变 |

## 认领之后

`POST /api/v2/tasks/{task_id}/claim` 成功后可[上传论文](05-paper.md)。任务与学生的唯一约束处理并发认领。教秘通过 `/api/v2/guidance` 查看待分配项，指定时重新校验候选班级，记录变更。换班只变更归属，不丢历史。截稿和完成只停止提交，这时换班仍可重新确定导师。归档任务不再列入待分配。待分配是指导状态，不给教秘进度增加第四种提交状态。

验证两个并发请求只形成一个空间。用学生同时属于两位导师各自班级的场景核对指定前后的权限、[批次名单](08-batch-check.md)和[看板去重](10-progress.md)。

## 实现与验证入口

[认领](../../backend/app/modules/workspaces/router.py) · [分配](../../backend/app/modules/auth/router.py) · [归属](../../backend/app/modules/auth/guidance.py) · [GuidanceQueue](../../frontend/src/components/GuidanceQueue.tsx) · [相关测试](../../backend/tests/test_guidance.py)
