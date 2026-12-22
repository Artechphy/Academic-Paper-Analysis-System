# 校园论文分析与协作平台 · 下一会话交接

2026-12-21 ｜ 当前本地分支 `main`，核对时 HEAD 为 `6dcde19`。本次只更新需求、设计、PRD、验收口径与任务拆分，未改业务代码、迁移或运行配置。

## 先读这里

> **v3 平台改造（2026-12-21）**　平台四份文档、PRD v3.0 与验收口径已冻结并同步。任务拆分见 [v3 任务拆分](report/v3-plan.md)：12 项任务，约束 C-1 至 C-14，均为待办。下一步是 **T-1 确立回归基线**，等用户放行再开工；开工前先读该文件第 4 节约束与第 5 节未决事项。下面关于研究 Agent 的段落是另一条线，仍然有效。

> **后续设计更新**　先读[研究协作 Agent 设计方案与首轮验证协议](docs/RESEARCH-AGENT.md)。下一步是第 6 节的无代码校准。两组均须执行核查并交付阶段成果，重点比较新证据出现后重新规划的增量价值。协议尚未执行，以下保留此前的设计依据与工程记录。

> 先读 [最终对齐与验证方案](docs/ANALYSIS-PLAN.md)，再读另一所高校案例复核（只在本机）。目前停在设计阶段。请保留用户“先不要写代码”的边界，等待新的任务指示。若继续验证，优先比较一次性静态建议与最多三轮的动态规划，不要直接启动旧版工程批次、模型横评或架构重构。

[PRD](PRD.md) 和 [REQUIREMENT](docs/REQUIREMENT.md) 描述现有平台。新方向以 [ANALYSIS-PLAN](docs/ANALYSIS-PLAN.md) 为准。PRD 中“论文问题发现与大数据实践”是该文件的早期链接文字。研究规划仍待验证，不能当作已上线功能，也不覆盖现有提交、评审与盲审权限。

## 为什么做，为什么停在这里

学生和导师有有限的时间、注意力与研究资源，AI 能低成本生成大量合理质疑。**Agent 必须论证一个问题为什么值得重新研究，为什么现在比别的行动优先，什么情况下不必继续。** 一次讨论可能仅澄清目标或避免无效实验，这也可能有价值。禁止用发现数、采纳率或清零率替代研究收益。

用户用“研究的二阶导”描述产品。把研究状态看作原函数，比较不同方向多走一步的收益，再观察继续投入的边际变化和方向间的相互影响。例如明确贡献可能使重训失去必要性。梯度用于比较方向，步长取最小有效行动，能合理停止即收敛。无需假装能计算精确学术效用。目标本身可以被追问，改变目标由人决定。

| 每次规划最多三轮 | 交付什么 |
|---|---|
| 1 一阶求导 | 对照研究目标、证据、成本、依赖、时机和维持现状，说明哪项行动值得先做、可能结果将如何改变决策 |
| 2 二阶求导 | 找反证、已有材料和廉价替代，检查首选如何影响其他行动。保留、降级、替换或撤回均可 |
| 3 收敛决策 | 比较首选与次选，说明最小行动、暂缓理由、改判与停止条件。即使无定论也必须结束 |

只有仍有关键不确定性、有可行且获授权的具体核查、收益值得成本且未满三轮时才继续。允许提前交付 `RECOMMEND`（建议）、`ASK`（交还人类）、`DEFER`（暂缓）、`STOP`（无需投入）或 `INCONCLUSIVE`（无法确定）。不能用子任务或会话拆分续轮。新目标、新材料或行动结果须能实质改变判断，才触发新规划。内层 Deep Research 另计预算。

程序复算及定位，Deep Research 按需调查，规划 Agent 启发与取舍，学生掌握研究主张和作者责任，导师承担教学判断与专业裁决。规范提供权威依据，外校规范不直接约束本校。继续复用已有解析、阅读、协作与数据库。暂不自建通用研究框架、固定多 Agent 编排、庞大规则库或额外数据库。

大数据实践关注“目标和约束 → 证据与候选行动 → 建议与人类取舍 → 实际投入、结果和认识变化”。保留否决、反驳、停止与未观察到的结果。早期 Finding、Issue、三种状态、权限矩阵、界面和首屏数量都只是提案。模型、数据用途、预算及验收阈值也未定。

## 已有材料与证据

| 材料 | 接手用途 |
|---|---|
| [三校对照](report/thesis-standards/三校学位论文规范对照.md) · [11 份原件](report/thesis-standards/sources/) | 北大、斯坦福、东大的学位和院系差异；当前系统内置规范已切至北京大学 `pku_master_2026` / `pku_doctor_2026` |
| 公开中文硕士论文样本（只在本机） · 统一提示词（只在本机） | 2021 年公开中文论文，104 页。只有 Gemini 的实际研究报告 |
| Gemini 原报告（本机附件，路径已脱敏） | 用户提供的原会话本机附件，不在仓库。若不可读，不能用摘要冒充原报告开展等材料对照 |
| 优先级回放与复算（只在本机） | 原件定位、计算口径、四组增幅与假设分支，供评审者核对 |

单案复核的具体内容涉及真实论文，只在本机。

由此得到的示例决策是 **ASK**。先请作者区分固定预算下的效果、达到同等效果所需交互量或更新次数。若要保留加速收敛主张，再查已有轨迹，最后考虑是否补实验。作者回应、源码、日志、修订稿与导师签认均没有在这次研究中实际发生。已知答案的单案回放不能证明自动三轮稳定运行或师生实际获益。

## 下一项待验证命题

相同研究材料与资源预算下，动态规划能否比原始报告及静态建议改善研究决策？详见[规划第 8 节](docs/ANALYSIS-PLAN.md)。

- 参照组 A 独立阅读，B 阅读 Gemini 报告。重点比较 C 一次性建议（允许条件分支）和 D 最多三轮自举。使用相同起始证据，先记录选择，再同步揭示新证据。无需新增厂商。
- 比较首个有价值决策用时、合理改判与错误迎合、关键遗漏、重复投入、人类及模型成本、能否解释取舍。自动自检不能代替真实师生判断。
- 若收益仅来自摘要与导航，就优先做这两项。若静态建议同样有效，暂缓长期 Agent 编排。未经新授权，不运行付费研究、不上传私有材料、不进入实现。

## 工程交接的适用范围

以下保留既有研发基线和历史操作索引，供以后明确恢复工程任务时参考。旧交接日期为 2026-12-15。旧分支已在本地通过 `4d07f36` 合并到 `main`，不要重复合并。此后提交包括异步批注导出和校验缓存（`0c1d084`）、统一 PDF 画布与盲审 DOCX 脱敏（`c5e295c`）、规则置信度、PDF 分阶段解析和跨版本匹配（`6dcde19`）。本轮未核查远端、CI、部署或重跑回归。旧迁移记录为 `0015_blind_review_rounds`，零漂移是当时的检查结果。

本次交接时，`docs/ANALYSIS-PLAN.md`、`report/oag-pilot/`、`report/thesis-standards/` 和 `poc/` 为本地未跟踪内容，`PRD.md` 已有修改。换工作区先检查材料是否存在，勿重置用户工作。当前文档任务未提交或推送。

## 旧版工程协作约定（仅供恢复开发时参考）

- **范围**：当前仅面向中文论文，已裁掉全英文论文模板。
- **工程风格**：已完成门禁与多余脚本拆除，**禁止重新引入** Harness 门禁、探针脚本、契约锁或额外仪式文档。
- **Git 交付**：完成验证后**直接自动 `git commit` 并 `git push`**，不要逐次询问；未跟踪目录 `poc/` 保持原样不提交，真实样本 `input/` 保持 `.gitignore`。

---

## 2026-12-15 历史工程记录（非本轮验证）

1. **核心功能已完整落地**
   - **v1 分析引擎**：DOCX / PDF 解析、21 条规则评估、规则书聚合与 DOCX/LaTeX 辅助修订。
   - **v2.0 三角色闭环**（2026-12-13 已签认）：本地账号与班级隔离、规范模板与不可变快照、任务发布与认领、统一资料空间、PG 18 + MongoDB 7.0 多模存储与多态阅读器、自动/人工双轨 Issue 讨论、正式交付快照、导师连续终评队列、教秘实时看板与 CSV/XLSX 导出、规范升版免重传重判、逾期宽限审计、三角色待办首页。
   - **v2.1 协作与盲审增强**：受鉴权 Range 分片原生 PDF 阅读与 `pdf_bbox` 虚拟化批注画布、PG `LISTEN/NOTIFY` + SSE 实时协作同步、多轮双盲冲突回避抽签与脱敏终评队列、多评委共识聚合与分歧仲裁、25 列教秘多轮看板/CSV/XLSX 导出、任务自定义总权重 100% 评分表、4 份真实 PDF 边角修复。
2. **基础设施与门禁已拆除（提交 `e47e454`）**
   - 已整体删除 `harness/`、`scripts/`、`docs/standard.lock.json`、`docs/contracts/`、`docs/INDEX.md`、`prototype/`、`handoff/`、`specs/`。
   - 3 个后端单测的 DTO 边界已内联至测试内部；`.github/workflows/ci.yml` 已移除 Harness lint 门禁与多余 `docs` 卷挂载。
3. **当时中文版 4 批本地收官已完成并实测通过（提交 `e47e454`）**
   - **DOCX 修订去硬编码与工作空间融合**：`backend/app/revisions/docx_fixer.py` 移除历史院校硬编码，支持 `even_template` 与任意 `even_pattern`；`backend/app/modules/workspaces/docx_assistant.py` 与 `frontend/src/components/DocxAssistantDialog.tsx` 新增受鉴权「导出批注 PDF」接口与入口（`page_mode: "issues_only" | "full"`）。
   - **生产安全加固与文档清理**：`APP_ENV=production` 下默认关闭无鉴权历史 `/api/v1/*` 业务接口（返回 404，仅保留 `/api/v1/health` 公开，可通过 `ENABLE_LEGACY_V1_API` 覆盖）；清理 `PRD.md`、`docs/REQUIREMENT.md`、`docs/DESIGN.md` 中的已删目录死链。
   - **双库零跳过全量回归与前端拆包**：隔离 PG 18 + MongoDB 7.0 全量回归 **283 passed / 0 failed / 0 skipped**（`TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1`）；`PdfAnnotationCanvas` 改为 `React.lazy` 按需加载，首屏主 JS 包由 **966.9 kB（gzip 284.3 kB）降至 449.3 kB（gzip 128.2 kB）**。
   - **生产配置加固与 2C4G cgroups 限额基准**：`frontend/nginx.conf` 新增 `/api/v2/workspaces/*/events/stream` 专用 SSE 无缓冲与 3600s 超时代理块；`docker-compose.prod.yml` 补齐 4 服务默认内存护栏（PG 512m / Mongo 640m / Backend 1536m / Web 128m）；`deploy/.env.prod.example` 补齐 `AUTH_JWT_SECRET`。限额 PG 18 + Mongo 7 + 生产双 Worker 实测：100 页 `sample_fl.pdf` 解析 4.84s、30 并发 30/30（P50 87.2ms）、Range 206 与跨 Worker SSE 推送均通过，PG 内存 62.2 MiB、Mongo 119.6 MiB。

---

## 历史工程验证清单（非当前任务，恢复前核对状态）

| 批次 | 目标 | 具体动作与验收点 |
| :--- | :--- | :--- |
| **批 A** | **最新代码真实浏览器 E2E 抽测** | 本地拉起隔离双库 + 后端 + 前端，用真实 Chrome 走通核心路径：① 懒加载切换「原生 PDF」画布与框选批注；② 双会话 SSE 实时同步；③ 学生 DOCX 辅助弹窗一键微调/导出批注 PDF；④ 盲审抽签、分歧仲裁与教秘 25 列看板导出，确认零控制台报错与零布局异常。 |
| **批 B** | **生产镜像与 Nginx 全栈联调** | 使用 `docker-compose.prod.yml`（或本地构建 `backend` + `frontend` Nginx 镜像）经 80 端口验证前端静态资源、`/api/v1/health`、`/api/v1/rule-sets`（生产 404）、Range 206 原版 PDF 流与 Nginx 反代 SSE 长连接实时推送无缓冲。 |
| **批 C** | **远程 CI 验收与部署交付** | 本地合并已完成。若后续恢复工程验收，核对远端状态，确认精简后的 GitHub Actions [ci.yml](.github/workflows/ci.yml) 前端构建 + 双库容器 `pytest` 全绿；若仓库已配置部署 Secrets，验证 [deploy.yml](.github/workflows/deploy.yml) 推送 GHCR 镜像并完成 Ubuntu 服务器线上健康检查与冒烟。 |

---

## 仓库结构速览

- `backend/`：FastAPI 应用（`app/`）、Alembic 迁移（`alembic/`）、pytest 测试套件（`tests/`）、`Dockerfile`。
- `frontend/`：React 19 + Vite + TypeScript（`src/`）、`nginx.conf`、`Dockerfile`。
- `docs/`：静态设计文档（`ARCHITECTURE.md`、`REQUIREMENT.md`、`DESIGN.md`、`FLOW.md`、`CRITERIA.md`）。
- `PRD.md`、`SPEC.md`、`PHASE5_SPEC.md`、`history/`、`report/`：需求、规格与历史实测报告。
- `deploy/`、`docker-compose.yml`、`docker-compose.prod.yml`：本地双库与生产部署编排。
- `input/`（`.gitignore`）：本地真实 PDF/CAJ 样本；`poc/`（未跟踪）：历史 PoC 实验目录。

---

## 本地启动与验证命令

```sh
# 1. 启动本地双库（PostgreSQL 18: 55432, MongoDB 7.0: 57017）
docker compose up -d

# 2. 启动后端开发服务
cd backend
export APP_ENV=test SEED_DEMO_ACCOUNTS=true  # 演示密码由本地环境提供
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m app.db.seed
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# 3. 启动前端开发服务（http://127.0.0.1:5173/）
pnpm --dir frontend dev --host 127.0.0.1 --strictPort

# 4. 全量双库零跳过回归（请将 TEST_DATABASE_URL / TEST_MONGO_URL 指向独立测试库）
TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1 backend/.venv/bin/python -m pytest -q -ra backend/tests
pnpm --dir frontend build
```

> 注意：`backend/tests/test_s4_polyglot_mongo_render.py` 会清理指定测试 MongoDB 集合，勿将 `TEST_MONGO_URL` 指向生产或含重要数据的库。本机曾有旧临时容器 `paper_s3_mongo7`（`127.0.0.1:57019`）在运行，可按需复用或停删。
