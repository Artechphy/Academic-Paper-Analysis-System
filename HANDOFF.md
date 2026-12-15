# 校园论文分析与协作平台 · 交接与开发入口

> 更新时间：2026-12-15  
> 当前仓库：`/Users/artechphy/Documents/作业/大三上/高级数据库开发/论文分析系统`  
> 当前分支：`feat/s0-platform-core`（已推送至 `origin/feat/s0-platform-core`，`main` 尚未合并）  
> 迁移头：`0015_blind_review_rounds`（`alembic check` 零漂移）

## 可直接发给下一个会话

> 请阅读根目录 `HANDOFF.md`，在 `/Users/artechphy/Documents/作业/大三上/高级数据库开发/论文分析系统` 的 `feat/s0-platform-core` 分支上继续推进「剩余批次」（批 A：最新代码真实 Chrome 端到端抽测 → 批 B：生产 Nginx+前后端容器全栈联调 → 批 C：合并 `main`、验证远程 GitHub Actions CI 并按需部署）。注意：目前仅面向中文论文（不做英文模板）；禁止重建任何门禁或外围脚本基础设施；`poc/` 保持未跟踪不提交；每批验证通过后直接自动 commit 并 push，无需询问。

---

## 协作约定（用户已明确）

- **范围**：当前仅面向中文论文，已裁掉全英文论文模板。
- **工程风格**：已完成门禁与多余脚本拆除，**禁止重新引入** Harness 门禁、探针脚本、契约锁或额外仪式文档。
- **Git 交付**：完成验证后**直接自动 `git commit` 并 `git push`**，不要逐次询问；未跟踪目录 `poc/` 保持原样不提交，真实样本 `input/` 保持 `.gitignore`。

---

## 当前已完成基线（勿重复返工）

1. **核心功能已完整落地**
   - **v1 分析引擎**：DOCX / PDF 解析、21 条规则评估、规则书聚合与 DOCX/LaTeX 辅助修订。
   - **v2.0 三角色闭环**（2026-12-13 已签认）：本地账号与班级隔离、规范模板与不可变快照、任务发布与认领、统一资料空间、PG 18 + MongoDB 7.0 多模存储与多态阅读器、自动/人工双轨 Issue 讨论、正式交付快照、导师连续终评队列、教秘实时看板与 CSV/XLSX 导出、规范升版免重传重判、逾期宽限审计、三角色待办首页。
   - **v2.1 协作与盲审增强**：受鉴权 Range 分片原生 PDF 阅读与 `pdf_bbox` 虚拟化批注画布、PG `LISTEN/NOTIFY` + SSE 实时协作同步、多轮双盲冲突回避抽签与脱敏终评队列、多评委共识聚合与分歧仲裁、25 列教秘多轮看板/CSV/XLSX 导出、任务自定义总权重 100% 评分表、4 份真实 PDF 边角修复。
2. **基础设施与门禁已拆除（提交 `e47e454`）**
   - 已整体删除 `harness/`、`scripts/`、`docs/standard.lock.json`、`docs/contracts/`、`docs/INDEX.md`、`prototype/`、`handoff/`、`specs/`。
   - 3 个后端单测的 DTO 边界已内联至测试内部；`.github/workflows/ci.yml` 已移除 Harness lint 门禁与多余 `docs` 卷挂载。
3. **本轮中文版 4 批本地收官已完成并实测通过（提交 `e47e454`）**
   - **DOCX 修订去硬编码与工作空间融合**：`backend/app/revisions/docx_fixer.py` 移除「福建师范大学」硬编码，支持 `even_template` 与任意 `even_pattern`；`backend/app/modules/workspaces/docx_assistant.py` 与 `frontend/src/components/DocxAssistantDialog.tsx` 新增受鉴权「导出批注 PDF」接口与入口（`page_mode: "issues_only" | "full"`）。
   - **生产安全加固与文档清理**：`APP_ENV=production` 下默认关闭无鉴权历史 `/api/v1/*` 业务接口（返回 404，仅保留 `/api/v1/health` 公开，可通过 `ENABLE_LEGACY_V1_API` 覆盖）；清理 `PRD.md`、`docs/REQUIREMENT.md`、`docs/DESIGN.md` 中的已删目录死链。
   - **双库零跳过全量回归与前端拆包**：隔离 PG 18 + MongoDB 7.0 全量回归 **283 passed / 0 failed / 0 skipped**（`TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1`）；`PdfAnnotationCanvas` 改为 `React.lazy` 按需加载，首屏主 JS 包由 **966.9 kB（gzip 284.3 kB）降至 449.3 kB（gzip 128.2 kB）**。
   - **生产配置加固与 2C4G cgroups 限额基准**：`frontend/nginx.conf` 新增 `/api/v2/workspaces/*/events/stream` 专用 SSE 无缓冲与 3600s 超时代理块；`docker-compose.prod.yml` 补齐 4 服务默认内存护栏（PG 512m / Mongo 640m / Backend 1536m / Web 128m）；`deploy/.env.prod.example` 补齐 `AUTH_JWT_SECRET`。限额 PG 18 + Mongo 7 + 生产双 Worker 实测：100 页 `吴立钊.pdf` 解析 4.84s、30 并发 30/30（P50 87.2ms）、Range 206 与跨 Worker SSE 推送均通过，PG 内存 62.2 MiB、Mongo 119.6 MiB。

---

## 剩余批次（交由下个会话继续推进）

| 批次 | 目标 | 具体动作与验收点 |
| :--- | :--- | :--- |
| **批 A** | **最新代码真实浏览器 E2E 抽测** | 本地拉起隔离双库 + 后端 + 前端，用真实 Chrome 走通核心路径：① 懒加载切换「原生 PDF」画布与框选批注；② 双会话 SSE 实时同步；③ 学生 DOCX 辅助弹窗一键微调/导出批注 PDF；④ 盲审抽签、分歧仲裁与教秘 25 列看板导出，确认零控制台报错与零布局异常。 |
| **批 B** | **生产镜像与 Nginx 全栈联调** | 使用 `docker-compose.prod.yml`（或本地构建 `backend` + `frontend` Nginx 镜像）经 80 端口验证前端静态资源、`/api/v1/health`、`/api/v1/rule-sets`（生产 404）、Range 206 原版 PDF 流与 Nginx 反代 SSE 长连接实时推送无缓冲。 |
| **批 C** | **合并 `main`、远程 CI 验收与部署交付** | 将 `feat/s0-platform-core` 合并至 `main` 并推送，确认精简后的 GitHub Actions [ci.yml](.github/workflows/ci.yml) 前端构建 + 双库容器 `pytest` 全绿；若仓库已配置部署 Secrets，验证 [deploy.yml](.github/workflows/deploy.yml) 推送 GHCR 镜像并完成 Ubuntu 服务器线上健康检查与冒烟。 |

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
export APP_ENV=test SEED_DEMO_ACCOUNTS=true S0_DEMO_PASSWORD='Demo@2026'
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
