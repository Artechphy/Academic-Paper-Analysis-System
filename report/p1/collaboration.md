# 任务资料与问题协作 · 2026-12-12

本地 S1、S5 已按冻结范围串行闭片。两者使用同一构建 `build-7a016d6872148cf3eaeaf300a463bc8135222dd23466559685b8fd474a6918b6`。Harness 严格检查通过。未推送、部署或代签，未验证远程 CI。

| 范围 | 检查 | 运行 |
| --- | --- | --- |
| S1 / REQ-006 | auto-issue-dedup-and-reopen | run-b9295096de964dfea2d6ba2798f5307a |
| S1 / REQ-006 | manual-issue-parallel | run-bdc8806549164e51b0c15d8b581bd7a9 |
| S5 / REQ-004 | unified-materials | run-6d6086a881cb49758a6a4b9a3eef783d |

## 复跑条件及证据

- 依 HANDOFF 的隔离 PostgreSQL 18 和 MongoDB 7.0 步骤运行。应用与测试分库。只对一次性 MongoDB 运行测试，夹具会清空测试集合。设置 TEST_REQUIRE_MONGO=1，测试进程不继承演示密码。后端全量 `backend/.venv/bin/python -m pytest -q --tb=short backend/tests` 259 通过，0 跳过，75 条警告。前端 `pnpm --dir frontend build` 通过。已含旧数据的本地库升级至 0011，Alembic check 无差异。
- 本机正式 Vite、FastAPI、合成账号及 DOCX。按 [工作台脚本](../../scripts/check_workspace.py) 的环境运行 `python scripts/check_materials.py <输出目录>` 与 `python scripts/check_collaboration.py <输出目录>`。三个独立 Chromium 登录上下文，后者从一个新班级、新任务开始。脚本仅用于隔离演示库。
- 资料场景核对模板原件字节、规则参数修改后发布冻结、恢复源模板后任务仍读冻结值、导师两次建议及配图解码、双截止与评分表。见 [390](materials/materials-390.png)、[768](materials/materials-768.png)、[1440](materials/materials-1440.png)。
- 协作场景核对学生下载模板、上传 v1、自动问题跳转正文、导师从原文提问、学生留言、v2 复核申请、等待期间上传 v3、自动文件名问题关闭。导师从请求回到 v2 读到该版独有的抽样说明，附评语关闭。两方刷新后都看到双方留言、关闭与申请记录，均能回到 v1 的原段落。见 [390](discussion-390.png)、[768](discussion-768.png)、[1440](discussion-1440.png)。讨论在打开、刷新、版本切换和写入后读取，无实时推送。

## 失败与处理

- 原运行明细可直接改写。0009 在结果发布后封存，拒绝修改明细及删除历史运行。验证旧产物缺失时只影响该运行。0011 的降级保护先于 0008 触发，现已分别验证两层拒绝和事务回滚。
- 资料与问题接口原先返回 404，旧任务接受反向截止时间。0010 和 0011 分别建立资料历史和问题事件。班级、角色、附件权限及失败路径见 [后端场景](../../backend/tests/test_collaboration.py)。旧任务未给评审期时，新建请求按提交后 7 天缺省。上传的有效 PNG 曾触发原检测方法类型错误，已改用 Pillow。
- 单点缺唯一定位时，以版本编号去重会让同一文件原样重传产生额外问题。现在按文件摘要、位置、同点顺序匹配此类点位。跨文件可靠匹配要求唯一段落文本和索引一致。点位无法确认时保留待确认，可能与新点位并存。迁移只导入最新有效稿，不从旧稿推断历史状态。跳过、损坏、乱序和重复回调均有回归。运行重判后过期的讨论写入返回 409。
- 公开接口相对 5117f10 的敏感差异为任务新增 4 项、调整 1 项，问题新增 3 项。运行历史相对 796b953 新增 3 项、调整 1 项。已同步接口快照及草案 DB-004～006、API-006～008。Mongo 按版本聚合可能包含多次运行，正式交付须固定运行编号。
