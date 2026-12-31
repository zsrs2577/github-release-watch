# GitHub Release Watch

<img src="frontend/public/icon-192.png" alt="GitHub Release Watch" width="96" />

单管理员自用的 **GitHub 版本监控 + 中文审核整理** Web 服务：定时抓取 GitHub 仓库的 Releases / tags / CHANGELOG，用大模型把发布说明整理成中文核心变更，经人工复核后生成版本日志与日报。

当前版本与变更记录见 [VERSION.md](VERSION.md)；设计见 [docs/PROJECT_INIT.md](docs/PROJECT_INIT.md)，接口契约见 [docs/API.md](docs/API.md)。

## 功能

- **版本监控**：GitHub REST API（GitHub OAuth 认证优先）抓取全部 releases，并用 tags 补全所有版本；API 受限时回退 Atom / `git ls-remote`；支持 `auto` / `releases` / `tags` / `changelog` 来源策略。
- **仓库管理**：仓库按分组展示并支持折叠与上下箭头排序，分组标题行右侧也有上下箭头（一次移动一位），右上角可新增分组、可删除分组（组内仓库按原顺序追加到不可删除但可排序的「未分组」系统分组）；每张仓库卡片底部有 ↑/↓ 箭头，同组内一次上移/下移一位并持久化；新增/编辑仓库时可选择分组与官网地址；仓库卡片可在项目名称与 `owner/repo` 左侧显示项目图标（不设置则不显示），并在仓库名旁显示官网跳转小图标；项目图标支持官网地址自动抓取 favicon（栅格转为 128×128 PNG、SVG 清洗）、图片链接下载缓存（之后改链接可重导）、本地上传和 Iconify 图标库搜索四种方式，卡片只保留必要状态信息，详细配置在编辑弹窗查看。
- **调度**：每仓库默认 **60 分钟** 检查一次（±抖动），支持逐仓库覆盖间隔；手动检查、彻底重新获取、暂停/启用、并发上限、任务租约与失败重试、失败退避；正文缺失版本会按可配置次数自动重新获取，耗尽后转入失败待审队列交人工处理；参数在设置页实时调整。
- **GitHub OAuth**：设置页弹窗授权 GitHub OAuth App；access token、refresh token 与 client secret 只在服务端加密存储；支持 token 到期前自动续期，并在 401 时自动回退匿名 API / 公开抓取，避免 OAuth 过期导致定时抓取失败。
- **LLM 审核**：只支持 OpenAI 兼容 **chat completions**；中文摘要、核心变更筛选、证据与置信度、破坏性/安全/大版本风险标记；审核时同时生成 2～4 句「版本概要」，在版本详情页结构化审核结果上方展示，并在仓库详情页的版本时间线条目中以内嵌小字展示，便于快速判断是否需要进入详情；仅含 Full Changelog/compare 链接的发布说明会自动改用同仓库 commit 描述作为补充信息再审核；结构化 JSON 校验、重试、缓存、token 预算与调用记录。
- **安装包与仓库简介**：抓取 GitHub release assets 与仓库 About 信息；设置页可配置安装包目标（默认 Windows x64、Ubuntu/Debian x86_64），LLM 只挑选匹配目标的安装包/便携包并写出完整中文标签，只保存并展示 GitHub 原始下载链接，不下载、不转存；版本详情页在版本概要下展示该版本安装包，仓库详情页在顶部信息与版本时间线之间上下排列 GitHub 简介和最新一个有安装包的版本。
- **人工复核与自动通过**：原文与中文草稿/定稿对照；通过、驳回、重审、批量操作（含批量重新获取正文）；高风险版本禁止批量通过；待审队列复选框支持单击单选、Ctrl/Cmd 多选与 Shift 区间选择，每张卡片「待审」标签右侧可一键「快速通过」当前草稿；自动通过只按审核结果对原文的置信度门槛判断，项目自身的破坏性/安全/重大变更标记不会阻止自动通过；原文为空的版本一律不自动通过；已有版本的原文更新后，旧审核会立即失效并重新进入审核队列，避免沿用旧结论；校验失败、上游网络失败等已知可重试错误的审核会自动重新入队；通过后才进入 changelog 与日报。
- **任务记录**：抓取运行与审核任务分开展示；`/runs` 和版本详情页可查看审核任务 ID、关联版本、排队/运行/完成/失败状态、尝试次数与最近错误，进行中的审核任务会在版本详情页突出提示。
- **报告与搜索**：仓库 changelog、按日报告（Markdown 下载）、SQLite FTS5 全文搜索。
- **设置页**：仓库/调度、GitHub OAuth、LLM、安装包目标、待审自动通过、认证与会话、站点与网络等全部参数分组配置；右侧悬浮目录快速跳转；密钥只写；敏感字段需 TOTP 二次验证；GitHub 抓取代理下可一键测试 API/网页/Raw/git 连通性并展开逐项结果。
- **仓库简介翻译**：GitHub About 每天刷新一次，LLM 将简介翻译并清理为纯简体中文（去掉中英混杂与重复），仓库页展示中文译文并可展开原文。
- **认证**：管理员密码（首次自动生成、可用环境变量覆盖）+ TOTP；会话 Cookie、CSRF、elevate、登录限速、审计日志。
- **密码管理器兼容**：登录密码与 TOTP 输入框提供标准 `autocomplete`/`name`/`id` 标记，支持 Bitwarden 内嵌自动填充与 TOTP 填充。
- **返回与状态保持**：详情页优先原路返回；待审队列、仓库详情版本列表、搜索和运行记录的筛选/分页/搜索词写入 URL，浏览器返回与页内返回都能恢复原列表。
- **部署**：GitHub Actions 测试并构建多阶段镜像推送 GHCR；`docker compose` 只拉取远端镜像运行；应用自身托管前端，是标准 HTTP 服务，HTTPS/反代交给外部独立进程。

## 技术栈

- 后端：Python 3.14、FastAPI、Uvicorn（单 worker）、Pydantic v2、SQLAlchemy 2、SQLite（WAL + FTS5）、httpx、pyotp、argon2-cffi、cryptography
- 前端：Vue 3、Vite、TypeScript、**Naive UI**、Vue Router、Pinia、markdown-it、DOMPurify、dayjs
- 工程：uv、npm、Docker（仅 CI 构建）、GitHub Actions、GHCR

## 架构

```text
浏览器（Vue 3 + Naive UI SPA）
   │ HTTP（可选的外部反向代理负责 HTTPS / 域名）
   ▼
FastAPI / Uvicorn 单进程
   ├─ 静态托管 frontend/dist（SPA 回退）
   ├─ /api/* REST 接口
   ├─ 调度器（SQLite jobs + 租约 + 抓取/审核并发）
   ├─ GitHub 抓取（API → Atom / git ls-remote / CHANGELOG）
   ├─ LLM 审核（chat completions）
   └─ 认证、设置、报告、搜索、审计
/data：SQLite、master.key、totp_secret、自动生成的 admin 密码、日志
```

项目**不包含** OpenResty / 证书 / TLS 配置。容器内应用监听标准 HTTP 端口 8000；生产 Compose 默认发布到宿主机 **34423**（可用 `APP_PORT` 调整）；公网部署时在外部放一个反向代理终止 TLS，再转发到本应用。

## 目录结构

```text
backend/                 FastAPI 后端（app/、tests/、pyproject.toml、uv.lock）
frontend/                Vue 3 + Naive UI 前端（src/、dist/ 构建产物）
deploy/                  docker-compose.yml、env.example、部署说明
docs/                    设计（PROJECT_INIT.md）、API（API.md）、开发说明（DEVELOPMENT.md）、可复刻架构（ARCHITECTURE.md）
.github/workflows/       CI 测试、GHCR 镜像构建与冒烟
Dockerfile, .dockerignore
VERSION.md               版本管理规则与变更记录
```

## 本地开发

要求：Python 3.14、[uv](https://docs.astral.sh/uv/) 0.13.6、Node 24 / npm、git；可选 Docker Compose 用于生产部署验证。详细说明见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。

```bash
# 后端（默认监听 0.0.0.0:8000，数据目录默认仓库根 data/）
cd backend
uv sync
uv run python -m app

# 前端开发（另一个终端；/api 与 /healthz 代理到 127.0.0.1:8000）
cd frontend
npm ci
npm run dev
```

首次启动后，管理员密码与 TOTP 需要从容器/本机获取：

```bash
# 查看/重置管理员密码（自动生成模式下）
cd backend
uv run python -m app.cli password show
uv run python -m app.cli password reset

# 查看/重置 TOTP（把 otpauth URI 加入认证器）
uv run python -m app.cli totp show
uv run python -m app.cli totp reset
```

- 管理员密码默认由应用生成，写入数据目录 `admin_password`（0600），数据库只存密码/TOTP/；推荐把密码导入密码管理器。也可以用 `APP_PASSWORD`（明文）或 `APP_PASSWORD_HASH`（Argon2 哈希）覆盖。详见设计文档第 6、7 节。
- TOTP 为强制第二因素；登录后进入设置页配置 LLM、GitHub OAuth、仓库与调度参数。

## 生产部署（使用 CI 构建的镜像）

镜像由 GitHub Actions 构建并推送：

```text
ghcr.io/zsrs2577/github-release-watch:<tag>
```

`<tag>` 可为分支名（`dev` / `main`）、版本号（如 `0.2.0`）、git tag（如 `v0.2.0`）或 `sha-<commit>`；`main` 同时发布 `latest`。本地/服务器**不要** `docker build`，只拉取远端镜像：

```bash
cd deploy
cp env.example .env        # 按需编辑；不要提交 .env
mkdir -p ../data && chown -R 10001:10001 ../data && chmod 700 ../data
docker compose pull
docker compose up -d
curl http://127.0.0.1:34423/healthz
```

- 受限网络拉取 GHCR 失败时，按 [deploy/README.md](deploy/README.md) 为 Docker 配置代理 `http://192.168.4.5:7897`；GitHub 托管 runner 直连，不使用该代理。
- `data/` 需对容器 UID 10001 可写；`deploy/.env` 保存引导用环境变量（多为可选项）。备份 `data/` 与 `deploy/.env`（尤其 `APP_MASTER_KEY`）。
- 公网使用 HTTPS 时，由外部反向代理负责 TLS；在设置页填写 `public_base_url`，并在反代传递 `X-Forwarded-Proto`，必要时开启 `trust_proxy_headers`。GitHub OAuth App 的回调地址是 `<public_base_url>/api/github/oauth/callback`。
- 升级：`docker compose pull && docker compose up -d`；启动时自动执行数据库迁移。

完整部署、镜像标签、代理与首次启动步骤见 [deploy/README.md](deploy/README.md)。

## CI/CD

- `.github/workflows/ci.yml`：push 到 `dev`/`main`、tag（如 `v0.2.0`）、PR 触发；运行后端 pytest（Python 3.14 + uv 0.13.6）与前端 type-check/build；非 PR 的 push 构建并推送 GHCR 镜像；push 后使用 `GITHUB_TOKEN` 拉取刚推送的镜像做 `/healthz` 容器冒烟。
- 本地不构建镜像；需要验证镜像时等待 CI 推送后拉取。

## 设置项与默认值

- 仓库检查全局默认 **60 分钟**（`repo_check_interval_minutes`），每仓库可通过 `interval_minutes` 覆盖；退避、抖动、并发、租约、重试、基线版本数、每轮最大新版本数等均可配置。
- LLM：base URL、API key、模型、温度、超时、最大输入/输出、重试、自动审核、每日 token 预算与可选价格；仅 chat completions。
- GitHub：OAuth App Client ID/Secret、scope、回调地址（由 `public_base_url` 推导）、请求超时/重试、代理。
- 认证：会话滑动/绝对有效期、elevate 时长、登录失败次数与窗口、时区、Secure Cookie 策略。
- 全部键、默认值与校验范围见 [docs/PROJECT_INIT.md](docs/PROJECT_INIT.md) 第 6.5 节与 [docs/API.md](docs/API.md) 第 3 节；设置页保存后实时生效。

## GitHub OAuth 配置

1. 在 GitHub → Settings → Developer settings → OAuth Apps 新建 OAuth App（或使用已有应用）。
2. 在设置页填写 Client ID / Client Secret；把页面显示的回调地址（`<public_base_url>/api/github/oauth/callback`）登记到 OAuth App。
3. 点击“连接 GitHub”，在弹窗完成授权；token 加密保存在服务端数据库。
4. 默认 scope `read:user`；若要监控私有仓库，把 scope 改为 `read:user repo`（或更小权限）后重新连接。

## 测试

```bash
cd backend && uv run pytest
backend/.venv/bin/python backend/tests/regression/test_version_sync.py
cd frontend && npm run type-check && npm run build
```

## 版本管理与分支

- `main`：里程碑（X.0.0）；`dev`：远端次版本（X.Y.0，只合并）；`dev-dev`：本地唯一活跃开发分支（X.Y.Z）。
- 每个提交同步更新 `VERSION.md`、`backend/pyproject.toml`、`backend/uv.lock`、`frontend/package.json`，提交信息末尾带 `(vX.Y.Z)`。
- 推送 `dev`/`main`、等待 CI、拉取 CI 镜像替换本地容器属于**固定发布工作流**，已获长期授权，不再逐次确认；`dev-dev` 不上云。完整规则见 [VERSION.md](VERSION.md) 与 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。

## 许可

见 [LICENSE](LICENSE)。

---

[![](https://img.shields.io/badge/powered_by-dsh-4D6BFE?style=flat-square&logo=deepseek&logoColor=white)](https://github.com/deepseek-ai/deepseek-harness)
