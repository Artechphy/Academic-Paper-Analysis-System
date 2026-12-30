# 校园论文分析与协作平台

> **已归档，不作为依据。** 属于[第 2 阶段：校园协作平台](../README.md)。已推翻或失效：页面结构已改。现在看[需求总览](../../docs/requirements.md)。

> 同源导出元数据：`build_id=build-552ec7b950d5` · `spec_rev=6dc9d576f293ebe2` · 页面 7 · 采集态 16 · 动态交互 21/21（100.00%）

## student（3 页）

### MOD-STU 学生论文协作工作台（REQ-003@v1,REQ-004@v1,REQ-005@v1,REQ-006@v1,REQ-007@v1）

#### 学生待办首页（student-todo）
- 路由：`/?role=student&page=todo` · 切片：`S0`
- 采集状态（1 态）：`default`
- [stu-todo-open-workspace] 从待办进入论文原文与批注工作台 · 已验证
- [stu-todo-open-materials] 直达任务规范与模板资料空间 · 已验证

#### 学生论文原文与双轨批注工作台（student-workspace）
- 路由：`/?role=student&page=workspace` · 切片：`S0`
- 采集状态（4 态）：`default` / `auto-issue-sync` / `parse-error` / `submit-dialog`
- [stu-ws-select-auto-issue] 点击自动纠错批注联动定位图 3-2 题注 · 已验证
- [stu-ws-filter-track] 按自动检测/导师指导筛选批注轨 · 已验证
- [stu-ws-toggle-inspector] 折叠与展开右侧批注检查器 · 已验证
- [stu-ws-version-popover] 打开不可变版本链 Popover · 已验证
- [stu-ws-spec-popover] 打开冻结规范快照 v1.1 Popover · 已验证
- [stu-ws-upload-dialog] 打开上传新版本复检弹窗 · 已验证
- [stu-ws-sim-parse-error] 模拟损坏文件解析失败且保留既有版本 · 已验证
- [stu-ws-submit-dialog] 打开正式提交二次确认弹窗 · 已验证

#### 统一任务规范与资料空间（student-materials）
- 路由：`/?role=student&page=materials` · 切片：`S0`
- 采集状态（1 态）：`default`
- [stu-mat-download-template] 下载学院标准 DOCX 论文模板 · 已验证

## mentor（2 页）

### MOD-MNT 导师指导与连续终评台（REQ-001@v1,REQ-006@v1,REQ-007@v1,BR-001@v1）

#### 导师指导进度与待办台（mentor-todo）
- 路由：`/?role=mentor&page=todo` · 切片：`S0`
- 采集状态（2 态）：`default` / `manual-issue-dialog`
- [mnt-todo-enter-review] 一键进入连续最终评审工作台 · 已验证
- [mnt-todo-new-issue] 发起导师人工评审 Issue 弹窗 · 已验证

#### 导师连续最终评审专注台（mentor-review）
- 路由：`/?role=mentor&page=review` · 切片：`S0`
- 采集状态（3 态）：`default` / `scored-draft` / `return-dialog`
- [mnt-rev-quote-excerpt] 一键引用论文章节要点至评语 · 已验证
- [mnt-rev-score-dimension] 点击四维度分段评分并自动暂存 · 已验证
- [mnt-rev-save-next] 单次点击保存结论并进入下一篇 · 已验证
- [mnt-rev-return-dialog] 选择退回修改并打开确认弹窗 · 已验证

## secretary（2 页）

### MOD-SEC 教秘任务看板与规范快照（REQ-002@v1,REQ-008@v1,CON-001@v1）

#### 教秘任务实时管理看板（secretary-board）
- 路由：`/?role=secretary&page=board` · 切片：`S0`
- 采集状态（3 态）：`default` / `filtered-pending` / `grace-dialog`
- [sec-board-filter-pending] 按待终评与异常状态筛选交付台账 · 已验证
- [sec-board-grant-grace] 为逾期学生打开宽限提交授权弹窗 · 已验证
- [sec-board-export-csv] 一键导出与看板同口径汇总 CSV · 已验证

#### 论文规范配置库与不可变快照（secretary-specs）
- 路由：`/?role=secretary&page=specs` · 切片：`S0`
- 采集状态（2 态）：`default` / `upgrade-dialog`
- [sec-spec-upgrade-dialog] 打开规范升版生成新快照弹窗 · 已验证

