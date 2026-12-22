# 交接

2026-12-21 ｜ 分支 `claude/v3-impl-7e13fd`，未推送。上一版交接在 [history/HANDOFF-2026-12-21.md](history/HANDOFF-2026-12-21.md)。

## 现在停在哪

| 项 | 状态 |
|---|---|
| T-1 回归基线 | 已验证并提交：290 项，287 通过 / 3 失败 / 0 跳过 |
| 设计修订 | 检测由分步停用改为一次删除，任务由 12 项并成 7 项。四条正文已由用户确认冻结 |
| T-2 删除检测外围 | 代码已删并跑过全量回归：250 项，247 通过 / 3 失败 / 0 跳过，失败项与 T-1 相同。只差两项旧样本断言 |
| T-3 删除检测主体 | 未开始 |

**下一步**：用户决定两项旧样本断言能否改用合成样本；用户同意后开始 [T-3](report/v3-plan.md)。P-1 需要用户提供一篇 Word 论文。

## 分工

- 用户直接指挥实施会话。同一时间只开一项平台任务，子代理的报告不算证据。
- 独立审查在 T-3、T-6 之后各做一次，由没参与实现的会话读差异并重跑全量回归。
- 任务状态只在 `report/v3-plan.md` 第 2 节改；「已验收」只由用户确认。

## 测试环境

| 项 | 内容 |
|---|---|
| 数据库 | 一次性容器 `v3impl_pg18_test`（127.0.0.1:55442）、`v3impl_mongo7_test`（127.0.0.1:57027），没挂数据卷。不要动 55432 上别的项目的容器 |
| `TEST_DATABASE_URL` | 指向 55442 的 `paper_analyzer`，账号用 `docker-compose.yml` 的开发默认值 |
| `TEST_MONGO_URL` | 指向 57027 的 `paper_analyzer_test` |
| 开关 | `TEST_REQUIRE_MONGO=1`、`TEST_REQUIRE_REAL_PDFS=1` |
| `TEST_PDF_SAMPLE_DIR` | 主检出 `material/北京大学论文/` 的绝对路径，12 份 PDF，只读引用，不提交 |
| 单篇样本 | `TEST_PDF_ECHARTS` 样本 A、`TEST_PDF_STAT` 样本 E、`TEST_PDF_FL` 样本 D；`TEST_REPO_ROOT`、`TEST_PDF_TABLE` 不设置 |

```sh
backend/.venv/bin/python -m pytest -q -ra -p no:cacheprovider backend/tests
pnpm --dir frontend build
```

全量串行跑，T-1 时约 2.5 分钟。Mongo 测试会删共享集合，用到 `real_mongo` 或 `s4_pg` 的测试文件只能一起串行跑；其余文件可以同时跑，但要另建一个空的 PG 库。T-2 分两组同时跑用了 2 分 49 秒，没有更快。不要把测试库指向有数据的库。

## 要注意

- 本分支已把部署改为手动触发。合并之前，推送 `main` 仍会自动部署，最近几次因 SSH 连接超时失败。
- 主检出有未提交的 `HANDOFF.md` 改动和未跟踪的 `paper-workspace/`，合并前要先处理。
- `poc/`、`material/`、`report/` 下的几个试跑目录只在主检出里，没有进版本库，删除前先确认。
