# S1 · P1.1 暂停记录

> **已归档，不作为依据。** 属于[第 2 阶段：校园协作平台](../../README.md)。已推翻或失效：检测作为平台的辅助、上传后自动检测；终评和盲审已停用。现在看[工程计划](../../../../../../PLAN.md)。

2026-12-12。本机分支 feat/s0-platform-core。代码 c257c2e，后端 6c19c05，构建 build-7462b974e69870bce2c391001f9d208650c06e03dd2fc9ca8ea1815312b26256。S1 / GAP-02 / REQ-006@v1 正在执行，尚未闭片。实际回退如需保全接手候选，见 0301e28。切片绑定事件记录的是当时 Git HEAD d016fb4，对应工作区包含尚未提交的 S4 和 P0，不能按该 HEAD 重置。

## 观察与复跑

- 旧代码对 DOCX 和 PDF 查询 runs 都返回 404。新增 0008，将原版本的产物指针和规则聚合回填 CheckRun，以版本和规范快照联合去重。PaperVersion.spec_snapshot_id 表示上传依据，check_run_id 指向当前运行。新重判产物按运行编号写入，GC 查全部历史引用。旧 DOCX reanalyze 入口仍生成新版本。
- 按 HANDOFF P4 准备隔离双库。仅用全新临时 Mongo 实例，夹具会清空 paper_analyzer_test 集合。关闭演示初始化，pytest 进程不继承演示密码，令牌签名密钥与浏览器服务分开随机生成。运行 TEST_REQUIRE_MONGO=1 backend/.venv/bin/python -m pytest -q backend/tests/test_run_history.py。新增 3 项在前端接入历史切换之前通过。两个格式均实际解析，在删除隔离副本原件后复用 IR，并发两次重判，同一论文版本保留两次运行。校验旧读口、Mongo 摘要、PG 违规统计、权限、过期运行和 GC。首次 PDF 样本只有文件名违规，第二套规范同样只查文件名，无法区分两次摘要，改用带纸张尺寸违规的 PDF 后复测通过。
- 迁移前已有 DOCX 的一次性应用库升级至 0008，Alembic check 无差异。用测试文件的 upgrade_fixture 为「平板回归任务」在隔离 SQL 中模拟切换规范，保留文件名规则。正式 Chromium 学生点击「按新规范重判」，导师刷新后查阅，双方都能在 1 个版本内切换 33 错误和 1 错误，检查器分别显示 22 组和 1 组。见[学生原运行](student-history-1.png)、[学生新运行](student-history-0.png)、[导师原运行](mentor-history-1.png)、[导师新运行](mentor-history-0.png)。规范升版管理页尚未实现。浏览器验证是一次性脚本操作，尚未合入常规 Playwright 复跑。
- 最终 pnpm --dir frontend build、Harness 严格 lint 通过。248 项完整回归属于 P0，尚未在加入 0008 和最终读口后全量复跑。未执行远程 CI、推送、部署或签认。

## 下一步

1. 保持 S1 RUNNING，先补 P1.1 的 API / DB 增量契约和最终回归，复核旧版本、并发乱序、空产物和迁移回退保护。harness/interface 为 P0 快照，需对 796b953 复核新路由并同步。当前 Mongo 版本统计累计所有运行，后续看板按明确运行号选取，勿把累计值当当前值。PG 限制既有工作空间运行 UPDATE，尚未验证对直接删除运行或改动明细的数据库级保护。
2. 继续 P1.2 资料、P1.3 自动 Issue、P1.4 人工评审。补齐 backend/tests/test_collaboration.py 三个场景，探针已登记，当前文件尚不存在。新模块落地后更新 harness/config.json 中 MOD-ISSUE 的 planned 状态及实建图。S1 的两项证据齐全才可闭片，随后串行绑定 S5 / GAP-06 / REQ-004@v1 验统一资料。勿重写 S0、S4 历史事件。
3. 复核 P0 的两个边界。原有已入班但未分配的数据可通过教秘名单指定，本轮没有为存量数据静默批量授权。重置后的班级邀请码有效 7 天，设置码 30 分钟。旧账号会话在密码实际设置后失效。
