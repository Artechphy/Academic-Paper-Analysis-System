# Ubuntu 云服务器部署指南（Docker + Nginx + GitHub Actions CI/CD）

本方案面向低成本演示环境，使用 **GitHub Actions** 免费构建 Linux 容器镜像并推送至 **GitHub Container Registry (GHCR)**，再通过 SSH 部署到任意 **Ubuntu 22.04 / 24.04 云服务器**。云服务器本地无需编译 TeX/LibreOffice 或前端包，只需拉取镜像运行即可。

---

## 1. 服务器配置建议

| 资源项 | 推荐配置（演示流畅） | 最低配置（极限省钱） | 说明 |
| :--- | :--- | :--- | :--- |
| **系统** | Ubuntu 22.04 / 24.04 LTS | Ubuntu 22.04 / 24.04 LTS | 64 位 x86_64 |
| **CPU / 内存** | **2 vCPU / 4 GiB RAM** | **2 vCPU / 2 GiB RAM** | 2 GiB 机型务必开启 4 GiB Swap 且设 `UVICORN_WORKERS=1` |
| **磁盘** | **≥ 30 GiB** | **≥ 25 GiB** | `backend` 镜像含 LibreOffice + XeLaTeX + 中文字体，解压后约 2.2 GiB |
| **开放端口** | `22`（SSH）、`80`（HTTP） | `22`、`80` | `postgres:5432`、`mongo:27017` 与 `backend:8000` 仅 Docker 内网互通，不暴露公网 |

---

## 2. Ubuntu 服务器一次性初始化

登录你的 Ubuntu 云服务器后，拉取或上传本仓库的 `deploy/` 目录（或直接执行以下命令）：

```bash
# 1. 下载或进入仓库后，以 2G Swap（2G 内存机器建议改 SWAP_SIZE=4G）执行初始化：
chmod +x deploy/bootstrap-ubuntu.sh
SWAP_SIZE=2G ./deploy/bootstrap-ubuntu.sh

# 2. 检查生成的生产环境变量：
nano /opt/paper-analyzer/.env
```

重点检查 `/opt/paper-analyzer/.env` 中以下参数：
- `POSTGRES_PASSWORD`：`bootstrap-ubuntu.sh` 已自动生成随机密码（若未生成请手动修改）。
- `AUTH_JWT_SECRET`：**必须手动改成随机值**，可用 `openssl rand -hex 32` 生成。初始化脚本不会替换它；模板里的占位文字是公开的，长度又够，平台照样能启动，任何人都能据此伪造登录。如果 `.env` 里没有这一行，请补上，否则容器无法启动。
- `UVICORN_WORKERS`：4 GiB 内存设为 `2`；2 GiB 内存建议改为 `1`。

> 若需要把当前非 root 登录用户加入 `docker` 组后立即生效，可执行 `newgrp docker` 或重连一次 SSH。

---

## 3. 配置 GitHub Secrets（供部署流程使用）

在 GitHub 仓库 **Settings → Secrets and variables → Actions → Repository secrets** 中添加：

| Secret 名称 | 必填 | 示例 / 说明 |
| :--- | :---: | :--- |
| `DEPLOY_HOST` | 是 | Ubuntu 服务器公网 IP 或域名 |
| `DEPLOY_USER` | 是 | SSH 登录用户名（如 `ubuntu` 或 `root`，需具备免密码运行 `docker` 权限） |
| `DEPLOY_SSH_KEY` | 是 | 用于连接服务器的 SSH 私钥完整内容（`-----BEGIN ...-----`） |
| `DEPLOY_PORT` | 否 | SSH 端口，不填默认 `22` |
| `GHCR_USER` | 私有库必填 | 你的 GitHub 用户名（若仓库为 Public 且 GHCR 镜像公开，可不填） |
| `GHCR_TOKEN` | 私有库必填 | 具备 `read:packages` 权限的 GitHub Classic PAT（供服务器 `docker login ghcr.io` 拉取私有镜像） |

> 提示：在配置好 `DEPLOY_HOST` 和 `DEPLOY_SSH_KEY` 之前运行流程，仍会执行测试并推送镜像到 GHCR，远程 SSH 部署步骤会自动跳过，不会报错。

---

## 4. 发布与验收

1. **手动触发**：此流程说明适用于 `claude/v3-impl-7e13fd` 的[工作流](../.github/workflows/deploy.yml)。该分支仅手动触发，本地 main 的工作流仍监听推送，且含脱敏前历史，禁止推送。运行前先完成下方升级检查。在 GitHub 仓库 **Actions → Build and Deploy to Ubuntu** 点击 **Run workflow**，标签留空，`.github/workflows/deploy.yml` 会从所选分支的当前提交执行：
   - 前端构建校验（`pnpm build`）
   - 后端镜像构建，在容器内连接 `postgres:18-alpine` 与 `mongo:7.0` 执行迁移检查和 `pytest`（真实论文不进 CI，依赖它们的用例跳过）
   - 推送 `backend:sha-<7位>` / `web:sha-<7位>` 与 `latest` 到 GHCR
   - SSH 上传 `docker-compose.prod.yml` 与 `deploy.sh` 到 `/opt/paper-analyzer/`，执行 `alembic upgrade head`、`python -m app.db.seed` 并重启容器
2. **指定版本回滚**：
   - 同一入口输入历史标签（如 `sha-abc1234`）可以重放部署。
   - 只有两个版本的数据库结构相同时才能直接回滚，原因见下面的「数据库升级与回滚」。
3. **验收检查**：
   - 浏览器访问 `http://<服务器IP>/` 能打开工作台；
   - 访问 `http://<服务器IP>/api/v1/health` 返回 `{"status":"ok","database":"connected","mongodb":"connected"}`；
   - 在隔离演示环境使用获准的本地测试材料。教秘发布任务，导师建班，学生认领并上传允许的 Word，确认可预览、自查且没有教师评价入口。
   - 选版提交，导师批量检查并下载交付包。核对原稿、报告与批注来自同一次提交，草稿与其结果不进包。教秘看板只能看到进度。
   - 区分[部署版本已有能力](../../../../report/verification/checker-baseline.md)与[新版验收标准](../docs/requirements.md#验收标准)。尚未启用判定的版本不能显示合格结论。运行冒烟检查不等于完成产品验收。

### 数据库升级与回滚

**升级任何数据库前先查正式提交行数。** 非零立即停止。查不到表、无法连接或不能确定目标环境时也不能当作零行。先确认当前迁移版本和数据保留方案，再决定如何处理。手动重放历史标签也要检查。

| 迁移 | 影响 |
|---|---|
| `0016_detection_optional` | 正式提交解除旧检测依赖，非零提交会阻止这一迁移 |
| `0017_agent_exchange` | 上传、发布和升版等请求有新增字段，前后端必须配套 |
| [0018_format_check](../backend/alembic/versions/0018_format_check.py) | 新增单篇结果、导师批次和学生明细及保护触发器。此版本不代表排版检查与合格判定已经开发完成 |

先备份 PostgreSQL、MongoDB 和 `paper_storage` 三个数据卷。[部署脚本](deploy.sh)会执行升级与初始化，不自动备份。只有数据库结构兼容时才能重放旧镜像。结构不兼容须先制定备份恢复方案，不能直接降级。

在服务器部署目录检查正式提交数。

```bash
docker compose -f docker-compose.prod.yml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT count(*) FROM formal_submissions"'
```

还没有在服务器上按这份说明实际升级过。

---

## 5. 常用运维与排障命令

在 Ubuntu 服务器 `/opt/paper-analyzer` 目录下执行：

```bash
# 查看容器状态与实时日志
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f --tail=100 backend web

# 手动部署指定标签（数据库结构不同的版本不能这样回滚）
./deploy.sh sha-abc1234

# 演示结束后停机并清理数据卷（会永久删除全部论文、意见和账号，先备份）
docker compose -f docker-compose.prod.yml down -v
docker system prune -af
```

### 国内云服务器网络提示
- 若服务器位于国内且访问 `ghcr.io` 较慢，可为 Docker daemon 配置可用的 registry mirror，或直接在 GitHub Actions 中保留构建，在服务器上配置 HTTP/HTTPS 代理供 Docker daemon 拉取镜像（`/etc/systemd/system/docker.service.d/http-proxy.conf`）。
- 如需公网演示时增加一层简易账号密码弹窗，取消 `frontend/nginx.conf` 中 `auth_basic` 两行注释，并在 `docker-compose.prod.yml` 为 `web` 挂载 `.htpasswd` 文件即可。
