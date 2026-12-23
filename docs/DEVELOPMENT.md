# 开发说明

本文面向在本仓库工作的开发者：环境准备、本地运行、CLI、测试、调试、GitHub OAuth 配置、CI/CD 与分支流程。设计见 [PROJECT_INIT.md](PROJECT_INIT.md)，接口见 [API.md](API.md)。

## 1. 环境要求

| 工具 | 版本 | 说明 |
|---|---|---|
| Python | 3.14.x | `backend/.python-version` 固定 3.14；依赖由 uv 管理 |
| uv | 0.13.6（或兼容版本） | `uv sync`、`uv run`、`uv lock` |
| Node.js / npm | Node 24.x / npm 12+ | 前端构建与类型检查 |
| git | 任意较新版本 | 后端用 `git ls-remote` 枚举 tags |
| Docker + Compose | 可选 | 只用于**拉取 CI 构建的镜像**运行，不在本地构建镜像 |
| 操作系统 | Linux/macOS（Windows 建议 WSL2） | 本项目开发环境为 Linux |

```bash
cd backend
uv sync                 # 创建/更新 backend/.venv（Python 3.14）
cd ../frontend
npm ci                  # 安装前端依赖
```

## 2. 本地运行

### 2.1 后端（标准 HTTP 服务）

```bash
cd backend
uv run python -m app
```

默认监听 `0.0.0.0:8000`；可用 `APP_HOST`、`APP_PORT` 调整。也可以显式运行：

```bash
cd backend
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

**必须单 worker**：调度器与登录限速在进程内；多 worker 会重复调度。`/healthz` 返回 `{"status":"ok","version":"..."}`。

数据目录优先级：`APP_DATA_DIR` → 本地默认仓库根 `data/`（容器内为 `/data`）。首次启动会：

1. 建库并执行迁移；
2. 生成/读取主密钥（`APP_MASTER_KEY` 或 `<data>/master.key`）；
3. 初始化管理员密码（环境变量优先；否则自动生成并写到 `<data>/admin_password`，0600）；
4. 初始化 TOTP 密钥（`<data>/totp_secret`，0600）；
5. 加载设置并启动调度器。

日志只提示密码/TOTP 文件路径与 usage，不打印密钥。`logs/` 在数据目录下。

### 2.2 前端开发服务器

```bash
cd frontend
npm run dev
```

默认 `http://127.0.0.1:5173`，Vite 将 `/api` 与 `/healthz` 代理到 `http://127.0.0.1:8000`。生产构建产物 `frontend/dist` 由后端直接托管（不再需要 OpenResty / Nginx 托管静态文件）；SPA 路由回退到 `index.html`。开发时后端需同时运行。

### 2.3 首次登录

1. 查看自动生成的管理员密码：

   ```bash
   cd backend
   uv run python -m app.cli password show
   ```

   或直接读取 `<数据目录>/admin_password`（0600）。推荐把它存入密码管理器。也可以用 `APP_PASSWORD`（明文，至少 12 位）或 `APP_PASSWORD_HASH`（Argon2 哈希）覆盖；此时不生成明文文件。

2. 查看 TOTP 密钥并加入认证器：

   ```bash
   cd backend
   uv run python -m app.cli totp show
   ```

   输出包含 Base32 密钥和 `otpauth://` URI。TOTP 是登录的强制第二因素。`totp reset` 重新生成并撤销全部会话；`totp show` 仅应在受信任的本机终端执行。

3. 打开 `http://127.0.0.1:5173/login`，输入管理员密码 + TOTP 六位码。

4. 登录后进入“设置”页：
   - “LLM”：填写 base URL、API key、模型，测试后保存；未配置时抓取不会自动审核。
   - “GitHub OAuth”：填写 OAuth App Client ID / Client Secret，连接 GitHub（会弹窗授权）。
   - “仓库与调度”：确认/调整默认检查间隔（默认 **60 分钟**）、并发、重试等，然后添加仓库。
   - 站点对外地址 `public_base_url` 需与浏览器访问地址一致，否则 OAuth 回调地址不对。

## 3. CLI

均在 `backend/` 下执行 `uv run python -m app.cli <命令>`（容器内为 `docker exec <container> python -m app.cli ...`）。

| 命令 | 作用 |
|---|---|
| `migrate` | 手动执行数据库迁移（启动时也会自动执行） |
| `password show` | 显示当前自动生成/存储的管理员密码（环境变量模式下只提示来源，不显示明文） |
| `password reset` | 生成新的管理员密码；更新哈希/文件，撤销全部会话；环境变量覆盖时拒绝 |
| `password hash` | 从标准输入/交互输入读取自定义密码，输出 Argon2 哈希（供 `APP_PASSWORD_HASH` 使用）；兼容别名 `password-hash` |
| `totp show` | 显示 TOTP 密钥与 otpauth URI |
| `totp reset` | 重置 TOTP 密钥并撤销全部会话 |
| `import-legacy <旧脚本目录>` | 导入旧 release-watch 的 repos/state/changelogs/raw 数据（见设计文档第 18 节） |
| `export <目录>` | 导出 repos、changelogs、reports、raw 的 Markdown/JSON 快照 |

注意：`show`/`reset` 会输出敏感信息，请在受信任的终端执行；不要在 CI 日志或聊天中粘贴。

## 4. 配置

### 4.1 引导环境变量

见 [PROJECT_INIT.md](PROJECT_INIT.md) 第 6.4 节。最常用：

| 变量 | 用途 |
|---|---|
| `APP_HOST` / `APP_PORT` | 监听地址/端口（默认 0.0.0.0:8000） |
| `APP_DATA_DIR` | 数据目录（本地默认仓库 `data/`，容器 `/data`） |
| `APP_MASTER_KEY` | base64 32 字节主密钥；不设则自动生成 `<data>/master.key` |
| `APP_PASSWORD` / `APP_PASSWORD_HASH` | 自定义管理员密码/哈希（优先于自动生成） |
| `APP_TOTP_FILE` | TOTP 密钥文件（默认 `<data>/totp_secret`） |
| `APP_PASSWORD_FILE` | 自动生成密码文件路径 |
| `APP_PUBLIC_BASE_URL` | 对外访问地址（如 `https://monitor.example.com`），用于 OAuth 回调与 Secure Cookie |
| `APP_TZ` | 时区初始值（默认 `Asia/Shanghai`） |
| `APP_<SETTING_KEY>` | 非敏感设置的初始值（仅当数据库无该设置时生效），如 `APP_SESSION_DAYS`、`APP_LLM_MODEL` |
| `APP_LOG_LEVEL` | 日志级别（默认 INFO） |
| `FRONTEND_DIST` | 静态目录；镜像内为 `/app/static`；本地自动探测 `frontend/dist` |

密钥类设置（`llm_api_key`、`github_oauth_client_secret`）不通过环境变量注入，统一在设置页保存（加密入库）。环境变量不会覆盖已保存的运行设置；设置页优先。

### 4.2 设置页与实时生效

全部设置项及默认值见 [PROJECT_INIT.md](PROJECT_INIT.md) 第 6.5 节、接口见 [API.md](API.md) 第 3 节。修改后：

- 调度器在下一次轮询读取新的间隔/并发/开关；间隔抖动在下次计算 `next_check_at` 时生效；
- 抓取器每次请求读取 GitHub 超时/重试/代理与 OAuth token；
- LLM 审核每次读取 base URL/key/model/超时/重试/预算；
- 会话有效期对新会话生效；elevate/限速/时区/安全 Cookie 策略读取最新值。
- 敏感设置（修改 LLM base URL/key/代理、GitHub client secret、public_base_url、trust_proxy_headers、cookie_secure）会要求 TOTP elevate。
- 修改 `public_base_url` 后，需要同步更新 GitHub OAuth App 的回调地址并视情况重新连接。

### 4.3 管理员密码与 TOTP 策略

- 自动生成模式：数据库 `auth_state` 保存 Argon2 哈希，明文只写 `<data>/admin_password`（0600）。设置页“生成新密码”与 CLI reset 都会更新哈希、重写文件并撤销全部会话。
- 环境变量模式（`APP_PASSWORD` / `APP_PASSWORD_HASH`）：不读写自动密码文件；应用启动时使用环境变量校验，密码/哈希变化会触发会话撤销；Web 端生成按钮不可用（CLI reset 拒绝）。推荐使用 `APP_PASSWORD_HASH` 避免 `docker inspect` 暴露明文。
- TOTP 当前为强制项；重置只能通过 CLI（`totp reset`），没有 HTTP 接口。

## 5. GitHub OAuth 配置（本地）

1. GitHub → Settings → Developer settings → OAuth Apps → New OAuth App。
2. **Authorization callback URL** 填：`http://127.0.0.1:8000/api/github/oauth/callback`（本地开发；若通过设置页的 `public_base_url` 或反代，则用 `<public_base_url>/api/github/oauth/callback`）。
3. 在应用设置页填入 Client ID / Client Secret，保存（需 elevate），点击“连接 GitHub”，在弹窗完成授权。
4. 授权成功后 token 加密存入 `secrets`，页面显示已连接账号；抓取将优先调用认证 GitHub API。
5. 默认 scope `read:user`；私有仓库需要把 `github_oauth_scopes` 改为 `read:user repo`（或更小权限）后重新连接。修改 scope 不会自动使旧 token 获得新权限。
6. 测试环境可在代码/服务中注入 mock 的 GitHub API/授权端点（测试不访问外网）。

## 6. 测试

```bash
cd backend
uv run pytest -q

# 版本一致性（根目录/任何目录均可）
backend/.venv/bin/python backend/tests/regression/test_version_sync.py

cd frontend
npm run type-check
npm run build
```

后端测试使用临时数据目录与 mock 上游，不应访问 GitHub/LLM 外网，也不应写入 `data/`。关键覆盖点：认证/TOTP/限速/CSRF/elevate、密码自动生成/重置、设置与敏感键、OAuth state/回调、调度租约/优雅停止回队/启动回收、GitHub 请求限速、抓取回退、运行与全部任务统计/详情（`/api/jobs`、分页 UI）、LLM 校验/重试/缓存/预算、复核/批量/高风险、报告/FTS/旧数据导入、静态 SPA、错误格式。

本地端到端（不构建镜像）：

```bash
# 终端 A
cd backend && APP_DATA_DIR=/tmp/grw-test-data uv run python -m app
# 终端 B
curl http://127.0.0.1:8000/healthz
```

前端构建产物可由后端托管；也可用 `npm run dev` 代理到后端。

## 7. 代码结构与实现约定

- 分层：`api/`（路由、鉴权依赖、DTO 转换）→ `services/`（业务逻辑）→ `db/`（模型/会话）；`core/` 放配置/安全/日志/调度基础。路由不直接拼 SQL。
- 数据库：SQLAlchemy 2.x + SQLite WAL；FTS5 虚表 `search_fts`；迁移在 `backend/app/db/migrations/`，启动自动执行。新增字段/表必须写迁移。
- 调度：`jobs` 表持久化；queued/running 期间同一 `dedupe_key` 唯一；租约过期回收；抓取与审核并发数实时读取设置；无变化只记 run，不写版本。
- 版本：`(repo_id, version)` 幂等；`releases.raw_body` 保留原文（按输入长度截断仅用于 LLM）；LLM 草稿/定稿更新时同步 FTS。
- 认证：会话 token 只存哈希；CSRF 头 `X-CSRF-Token`；敏感操作 elevate；密码/TOTP 密钥永不进日志/响应。
- 密钥：`secrets` 表用 AES-GCM + 主密钥；API 只返回 `configured` 布尔；写/清/省略语义见 API.md。
- 上游请求：只用 `httpx`/`git ls-remote`；带超时、重试与代理；错误压成单行；禁止把敏感值拼进 URL 日志。
- 响应：统一错误格式；GET 建议 `Cache-Control: no-store`；DTO 白名单；不返回 ORM 对象。
- 日志：标准库 logging + 轮转；不要在日志打印请求体、Cookie、Authorization、密码、TOTP、token。
- 配置：优先数据库设置；环境变量仅作引导/初始种子；不要硬编码可调参数。

## 8. CI/CD 与分支流程

### 8.1 GitHub Actions

`.github/workflows/ci.yml`：

- 触发：push 到 `dev`/`main`、tag `v*`、pull_request、workflow_dispatch；
- `backend`：Python 3.14 + uv 0.13.6，`uv sync --frozen` + `uv run pytest`；
- `frontend`：Node 24，`npm ci` + type-check + build；
- `image`（非 PR 的 push/tag/manual）：从仓库根多阶段构建并推送 `ghcr.io/zsrs2577/github-release-watch`，标签包含分支名、版本号、`sha-<commit>`，`main` 额外 `latest`；
- `smoke`：用 `GITHUB_TOKEN` 拉取刚推送的镜像运行容器，检查 `/healthz`。

**镜像只能由 CI 构建**。本地/服务器不要 `docker build`；验证镜像时等待 CI 推送后 `docker pull`。受限网络拉取镜像使用代理 `http://192.168.4.5:7897`（见 [deploy/README.md](../deploy/README.md)）；GitHub 托管 runner 不使用该内网代理。

### 8.2 本地提交与分支

- 唯一活跃开发分支：`dev-dev`（仅本地）；每个提交同步四处版本号：`VERSION.md`、`backend/pyproject.toml`、`backend/uv.lock`、`frontend/package.json`；提交信息末尾带 `(vX.Y.Z)`；只 `git add` 本次改动文件，禁止 `git add -A` / `git add .`。
- `dev`：只承载 `dev-dev` 的合并与版本提升（`X.Y.0`）；`main`：里程碑（`X.0.0`）。
- 推送 `dev`/`main`、触发并等待 CI、拉取 CI 镜像替换本地测试容器为固定工作流（8.3），已获长期授权，不再逐次询问确认；`dev-dev` 不上云。CI 由远端 `dev`/`main`/tag 的推送触发。
- 提交前检查：`uv run pytest`、前端 type-check/build、版本回归测试；确认无 `.env`、密钥、临时数据进入暂存区。

### 8.3 固定发布工作流（已获长期授权）

用户已明确授权：后续推送 GitHub 仓库、触发/等待 CI/CD、拉取镜像并替换本地测试容器，均**不需要再逐次向用户确认**。实现完成且以下检查通过后直接执行：

1. 后端 `uv run pytest`、前端 `npm run type-check && npm run build`、版本回归测试通过；只 `git add` 本次相关文件。
2. 在 `dev-dev` 提交功能（带版本号）；合并 `dev-dev` 到 `dev` 并提升 `X.Y.0` 版本；同步 `VERSION.md`、`pyproject.toml`、`uv.lock`、`package.json`/`package-lock.json`。
3. 直接 `git push origin dev`（必要时按环境使用可用网络/代理），触发 GitHub Actions；轮询 CI 到完成，确认后端/前端/镜像/冒烟作业成功且 annotations 为 0。
4. 记录 CI run id 与 GHCR 镜像 digest，更新 `temp/container-test` 的镜像标签并拉取新镜像、`docker compose up -d`，验证 `/healthz`、迁移、页面/接口与日志。
5. 将发布验证记录写入 `VERSION.md`，同步 `dev-dev` 并本地提交 `X.Y.1`（`dev-dev` 不推送）。

约束不变：不推送 `dev-dev`；不跳过测试；CI 失败或镜像未就绪时不得替换容器；密钥、TOTP、密码不进入日志、提交和回复。

## 9. 常见问题

| 现象 | 排查 |
|---|---|
| 启动提示管理员密码环境变量过短/哈希非法 | 明文至少 12 位；`APP_PASSWORD_HASH` 应为 Argon2 哈希；二者同时设置时哈希优先 |
| 登录 429 | 登录失败次数/窗口限制；等待 `Retry-After` 或重启进程重置内存限速；检查反代 IP 透传与 `trust_proxy_headers` |
| TOTP 总是失败 | 服务器时钟需准确；`totp show` 确认密钥；验证码 ±1 时间步；不能重复使用同一时间步（防重放） |
| 手机/浏览器登录后立刻掉线 | 检查 `public_base_url`/协议与 `cookie_secure`；HTTPS 反代需传 `X-Forwarded-Proto` 并开启 `trust_proxy_headers`；本地 HTTP 调试勿强制 always |
| GitHub OAuth 回调 400/redirect_uri | GitHub OAuth App 的回调地址必须与设置页显示的回调地址完全一致；检查 `public_base_url` |
| GitHub API 限流 | 连接 GitHub OAuth；或降低频率/等待；抓取会自动回退 Atom/git；查看运行记录 route |
| LLM 测试失败 | 只支持 OpenAI 兼容 `/chat/completions`；检查 base URL 是否包含版本前缀（如 `/v1`）；检查 key/模型/网络/代理 |
| 审核状态 failed | 查看 audit.error 与运行/审计日志；检查 key、模型、超时、预算；单条重审或批量重审 |
| 没有自动审核 | 设置中 `llm_auto_audit`；LLM 是否已配置；版本是否有正文；run meta 中记录了跳过原因 |
| 仓库不更新 | 是否启用；`next_check_at`；`scheduler_enabled`；查看 `/api/status` 队列与运行记录 |
| 拉取镜像失败 | 按 deploy/README 配置 Docker 代理 `http://192.168.4.5:7897` 或登录 GHCR；检查镜像标签 |
| 网页刷新 404 | 确认后端 `FRONTEND_DIST` 指向 `frontend/dist`（镜像 `/app/static`），且请求未命中 `/api` 未匹配路由 |

## 10. 相关文档

- [PROJECT_INIT.md](PROJECT_INIT.md) — 设计、设置项、数据模型、抓取/LLM 流程、部署与安全
- [API.md](API.md) — REST 契约与字段
- [部署说明](../deploy/README.md) — Compose、GHCR、代理、备份与升级
- [版本规则](../VERSION.md) — 分支与版本号流程
