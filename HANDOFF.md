# 校园论文分析与协作平台 · 开发入口

## 项目概览

面向高校课程论文与毕业论文的格式分析、师生协作改稿与多轮盲审终评平台。

- **技术栈**：React 19 + Vite + TypeScript（`frontend/`）、FastAPI + SQLAlchemy + Alembic + PyMongo（`backend/`）、PostgreSQL 18 + MongoDB 7.0（`docker-compose.yml`）。
- **已实现能力**：
  - **v1 分析引擎**：DOCX / PDF 解析、规则库评估、规则书聚合与 DOCX/LaTeX 修订辅助。
  - **v2.0 三角色闭环**：账号与班级隔离、规范模板与不可变快照、任务发布与认领、统一资料空间、多模文档存储与多态阅读器、自动/人工双轨 Issue 讨论、正式交付快照、导师连续终评队列、教秘实时看板与 CSV/XLSX 导出、规范升版免重传重判与逾期宽限审计。
  - **v2.1 协作与盲审增强**：受鉴权分片原生 PDF 阅读与 `pdf_bbox` 虚拟化批注画布、PostgreSQL `LISTEN/NOTIFY` + SSE 实时协作同步、多轮双盲抽签与脱敏终评队列、多评委共识聚合与分歧仲裁引擎、任务自定义总权重 100% 评分表。
- **数据库迁移头**：`0015_blind_review_rounds`。

## 仓库结构

- `backend/`：FastAPI 应用（`app/`）、数据库迁移（`alembic/`）、后端测试套件（`tests/`）、容器镜像定义（`Dockerfile`）。
- `frontend/`：React 正式前端（`src/`）、样式令牌（`src/styles/tokens.css`）、Nginx 配置与构建定义。
- `docs/`：静态设计参考文档（`ARCHITECTURE.md`、`REQUIREMENT.md`、`DESIGN.md`、`FLOW.md`、`CRITERIA.md`）。
- `PRD.md`、`SPEC.md`、`PHASE5_SPEC.md`：产品需求与早期技术规格。
- `report/`：各阶段实测报告与截图归档。
- `deploy/`、`docker-compose.yml`、`docker-compose.prod.yml`：本地双库编排与服务器部署配置。
- `input/`（已 `.gitignore`）：本地真实 PDF/CAJ 测试样本目录。

## 本地启动

### 1. 启动本地双库（PostgreSQL 18 + MongoDB 7.0）

```sh
docker compose up -d
```

默认暴露端口为 PostgreSQL `127.0.0.1:55432`、MongoDB `127.0.0.1:57017`（也可按需配置 `backend/.env`）。

### 2. 启动后端服务

```sh
cd backend
export APP_ENV=test SEED_DEMO_ACCOUNTS=true S0_DEMO_PASSWORD='Demo@2026'
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m app.db.seed
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

健康检查：`GET http://127.0.0.1:8000/api/v1/health` 应返回 `database: connected` 与 `mongodb: connected`。

### 3. 启动前端开发服务

```sh
pnpm --dir frontend dev --host 127.0.0.1 --strictPort
```

浏览器访问 `http://127.0.0.1:5173/`。

## 常用验证命令

```sh
# 后端测试（按需设置 TEST_DATABASE_URL / TEST_MONGO_URL 指向隔离测试库）
backend/.venv/bin/python -m pytest -q -ra backend/tests

# 全量双库 + 本地真实 PDF 样本回归（要求本地 PG18、Mongo7 与 input/pdf/ 可用）
TEST_REQUIRE_MONGO=1 TEST_REQUIRE_REAL_PDFS=1 backend/.venv/bin/python -m pytest -q -ra backend/tests

# 前端类型检查与构建
pnpm --dir frontend build
```

> 注意：`backend/tests/test_s4_polyglot_mongo_render.py` 会清理指定测试 MongoDB 集合，请勿将 `TEST_MONGO_URL` 指向共享或生产库。

## 历史文档

- [2026-12-06 交接快照](history/HANDOFF-2026-12-06.md)
- [v2.1 规划](report/v2.1-plan.md)
- [部署指南](deploy/DEPLOY.md)
