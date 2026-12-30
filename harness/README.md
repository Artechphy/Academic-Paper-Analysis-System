# 工程验证

从项目根目录运行下列命令。以下是此前测试配置，运行前核对容器、端口和样本是否就绪。不得提交论文、合成稿、含原文的输出或个人信息。

## 测试环境

| 项 | 内容 |
|---|---|
| 数据库 | 一次性容器 `v3impl_pg18_test`（127.0.0.1:55442）、`v3impl_mongo7_test`（127.0.0.1:57027），没挂数据卷。不要动 55432 上别的项目的容器 |
| `TEST_DATABASE_URL` | 指向 55442 的 `paper_analyzer`，账号用 `docker-compose.yml` 的开发默认值 |
| `TEST_MONGO_URL` | 指向 57027 的 `paper_analyzer_test` |
| 开关 | `TEST_REQUIRE_MONGO=1`、`TEST_REQUIRE_REAL_PDFS=1` |
| `TEST_PDF_SAMPLE_DIR` | 根目录 `material/北京大学论文/` 的绝对路径，12 份 PDF，只读引用，不提交 |
| 单篇样本 | `TEST_PDF_ECHARTS` 样本 A、`TEST_PDF_STAT` 样本 E、`TEST_PDF_FL` 样本 D；`TEST_REPO_ROOT` 不设置 |

```sh
backend/.venv/bin/python -m pytest -q -ra -p no:cacheprovider backend/tests
pnpm --dir frontend build
```

| 怎么跑 | 说明 |
|---|---|
| 全量串行 | 约 2.5 分钟。不要把测试库指向有数据的库 |
| 用到 `real_mongo` 或 `s4_pg` 的测试 | 会删共享集合，只能串行。想同时跑，就给每组单独的临时 Mongo 和空的 PG 库 |
| 分组同时跑 | 每组要设自己的 `REVISIONS_DIR`，否则会排队等 Word 转换，出现“等待异步分析超时” |
| 前端构建 | 不要和测试同时跑，批注版 PDF 的用例会超时 |

检查模块的测试从上级目录找合成稿，也可以用 `FORMAT_SAMPLES_DIR` 指定，找不到就跳过 4 项。

## 工作区摘要复核

三份本地摘要放在根目录的 `.agents/`。主目录运行 `python3 harness/workspace_review.py` 即可只读检查。首次接手按任务选择视角，续作优先恢复差量。产品、设计、工程分别按八、十、六个方面理解，内容完整性由 Agent 判断。

项目入口复用全局 project-workspace 检查器，只检查根目录的 main。提交后钩子仅提示和标记。即使漏触发，仍从上次复核位置核对中间提交。用 `--list` 展开未审提交，另查相关暂存、未暂存、新文件及验证证据。工具缺失时回查 Git 和项目资产，保留待审范围。

任务结束时据本轮变化评估三个视角，只复读和修订受影响段落与关联结论。阶段交付或无法恢复差量时全面复核。用户只要求讨论或只读时不写入、不登记。

以下参数只在完成相应语义复核后追加，使用检查时的完整提交号。

- `--reviewed MAIN_HEAD --only main=COMMIT` 仅登记指定提交，可重复使用 --only。尚未查完的提交保留待审。
- `--reviewed MAIN_HEAD` 确认全部待审范围。首次或历史改写后，完整重建认知再加 `--rebuild`。
- 重新运行只读检查。若提交位置变化，核实新增差异后再登记。不能用新的 HEAD 代替原检查值跳过未审内容。

复核记录仍位于主目录 Git 元数据中的 workspace-reviewed.json。部分登记保留原基线和已审提交集合，未提交变化不计入提交复核。复核不会自动提交或推送。
