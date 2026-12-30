# P0 本地验证记录

> **已归档，不作为依据。** 属于[第 2 阶段：校园协作平台](../../README.md)。现在看[工程计划](../../../../../../PLAN.md)。

2026-12-11，feat/s0-platform-core，HEAD d016fb4。接手时已修改 34、未跟踪 31、暂存 0，Harness 无活动切片，严格 lint 通过。保留原有候选与 S0/S4 历史记录。

## P0.2 正式应用布局

- 原候选 build-055b1c10d9736fe88f5a642b8600e0bf55f320f43c98b433246f8d63122007c4，三角色各 4 个零宽断点，见 [原始尺寸](layout/before/layout.json)。
- 修复候选 build-2569b8453dfcc6b0827429ab14f892a5d5b46fb1785d1f8399c83792c7134b65，Chromium 159.0.8154.6，Playwright 1.66.0，24 组主区、标题、按钮打开与关闭通过，见 [复测尺寸](layout/after/layout.json)。保留 768px 对照截图及师生阅读截图。
- 按根目录 HANDOFF 的隔离服务配置启动空库和正式 Vite。安装 playwright、python-docx、Pillow 和 Chromium，浏览器进程从环境读取 S0_DEMO_PASSWORD，可选 CHROMIUM_PATH。运行 python scripts/check_workspace.py /tmp/workspace-results。只对一次性演示库运行，测试会建班发任务并上传内存生成的两页 DOCX。
- 768px 实测导师建班、教秘定向发布、学生凭码加入并认领上传、异步分析、分页、合并表格、图片解码、正文选中违规、违规跨页返回正文、导师查阅。师生均在 390、1440、768px 收展检查器。前端构建通过。
- PostgreSQL 18 和 MongoDB 7.0 隔离回归首次 228 通过、13 项 401。S0 夹具在覆盖密码前种入账号，pytest 进程取消继承演示密码后复跑 241 通过，0 跳过。独立应用库与测试库，TEST_REQUIRE_MONGO=1。仅本地测试，未签认。

## P0.3 指导关系

候选 build-982ed95272596e8da70a5ba33d188b08167e05fe354a3d30a426f6cb0a55ea00。修复前，公开任务上传 v1 后再入班，双方刷新导师表格仍为 0 行，数据库 class_id、mentor_id、reviewer_id 均空。接口回归复现邀请码、导入漏分配以及多班级默认选首班三项失败。重置和移出接口原返回 404。

修复后，test_guidance.py 和 test_s0_platform_core.py 在隔离 PostgreSQL 通过 20 项。正式浏览器脚本追加先上传再入班、[导师查阅原版本](late-mentor.png)、重置邀请码、[教秘指定班级](guidance.png)、移出成员并复查。浏览器多班级用同一导师的两个班，独立导师隔离和旧码失效由接口实测。用户确认适用班级不唯一时由教秘指定。保留已有明确评审人，禁止自动将多班级待分配草稿授给查询返回的第一个班级。

### 开通与移交复测

候选 build-c85334579ba15290d1b2941c0fd795037d8e55c36f7c77c94a1bc99f36e3c260。原账号入口 404，历史归属查询缺表。新增 0006、0007，Alembic check 无差异。隔离双库 248 通过、无跳过。重新运行 check_workspace.py 全部通过，含新生名单导入、教秘签发、390px 设密、登录、重置和旧会话失效。临时账号未使用演示密码。用交互式伪终端在一次性库验证了教秘 create、reset 和设置后的登录。正式办理时在 backend 目录运行 .venv/bin/python -m app.modules.auth.secretary create 或 reset，按交互提示操作。教秘从任务页办理其他两种身份。设置码 30 分钟有效，重置后的班级邀请码 7 天有效。两项有效期是本地实现默认值。历史记录从迁移后第一次移出起保存，无法还原迁移前已丢失的关系。

### P0.4 验收约束

运行 python3 scripts/check_harness_flows.py。隔离目录、独立 CLI 和合成探针，不作为产品证据。原始版本拒绝 6 条备用流，单独取消上限后仍按流程数拒绝 4 项冻结用例。修正后验证非数组、空描述和非字符串拒绝，6 条备用流可绑定，WIP=1，0/4 至 3/4 拒绝，失败构建拒绝，原构建 4/4 可关闭。历史闭片事件未改。

interface-diff --base HEAD 初次缺提取器，新增静态 FastAPI 路由检查。对 d016fb4，MOD-AUTH 新增 6，MOD-SPACE 既有未提交的 S4 新增 3、变更 1，MOD-TASK 无变化。退出 1 表示敏感差异，仅提取静态路由声明和当前文件请求字段，响应内容与权限由接口实测补充。契约 API-005、DB-003 为新增草案，未改写 S0/S4 冻结条款。
