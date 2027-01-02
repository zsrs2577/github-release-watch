# GitHub Release Watch · 设计与实现说明

> 文档版本：v0.2（2026-12-17）
> 状态：已按用户 8 项修订更新，开始全面实现
> 接口细节见 [API.md](API.md)；本地环境与命令见 [DEVELOPMENT.md](DEVELOPMENT.md)。

## 0. 本轮修订摘要

| 序号 | 用户修订 | 落地方式 |
|---|---|---|
| 1 | Python 换成 3.14 | 后端 `requires-python = ">=3.14,<3.15"`、镜像与 CI 使用 Python 3.14 |
| 2 | 需要设置页，参数可配，仓库检查默认 60 分钟，并有更多处理 | 全局设置表 + 完整设置页；仓库默认间隔 60 分钟，可逐仓库覆盖；调度、抓取、LLM、认证参数修改后实时生效 |
| 3 | 大模型只支持 chat 协议 | 只实现 OpenAI 兼容 `POST /chat/completions`，不再实现 Anthropic/Responses 等适配 |
| 4 | 项目不处理 OpenResty / HTTPS | 本项目只提供标准 HTTP 服务并自行托管前端；TLS、域名、反向代理由外部独立进程负责；删除 OpenResty 配置 |
| 5 | UI 库选 Naive UI | 前端全面采用 Vue 3 + Naive UI |
| 6 | 支持 GitHub 授权避免风控，弹窗授权，凭据保存服务端 | GitHub OAuth App 弹窗流程；client secret、access token 与 refresh token 加密保存数据库；过期前自动续期；抓取优先走认证 GitHub API |
| 7 | 密码可直接生成，推荐密码管理器保管，保留环境变量自定义 | 首次启动无环境变量覆盖时自动生成管理员密码并写入 0600 文件，仅存 Argon2 哈希；支持设置页/CLI 重置；`APP_PASSWORD` / `APP_PASSWORD_HASH` 可覆盖 |
| 8 | 充分使用 GitHub CI/CD，避免本地构建，远端拉取镜像测试，必要时走代理 | GitHub Actions 执行测试、多阶段构建并推送 GHCR；部署侧 `docker compose` 只拉取镜像；本地拉取受限时使用 `http://192.168.4.5:7897` 代理 |

## 1. 项目概述

### 1.1 目标

**GitHub Release Watch** 是一个单管理员自用的「GitHub 项目版本监控 + 中文审核整理」Web 服务：

- 监控任意 GitHub 仓库的版本发布（Releases / tags / CHANGELOG），保证版本完整；
- 使用大模型把发布说明整理成只保留核心变更的中文摘要，剔除安装命令、致谢、宣传语等噪声；
- 提供网页端：版本时间线、原文对照、审核通过/编辑、搜索、日报、运行状态与设置；
- 认证采用管理员密码 + TOTP 双因素，所有数据与密钥都在后端处理；
- 支持 GitHub OAuth 授权，避免未认证 API 配额与风控，并可在设置页随时连接/断开。

### 1.2 非目标

- 多用户 / RBAC / 注册 / 团队协作；
- 云端控制面 + 本地 runner；
- 本地模型推理（LLM 只走外部 API）；
- 对外公共 API / Webhook 出站订阅；
- 原生移动端 App；
- 本项目内终止 HTTPS、申请证书、配置反向代理（这些由外部独立进程负责）。

### 1.3 与旧脚本版 release-watch 的关系

旧版 `release-watch` 是定时脚本，数据目录包含 `repos.json`、`state.json`、`changelogs/*.md`、`reports/*.md`、`raw/`。服务化版本继承其抓取完整性策略、审核硬规则与 Markdown 产物习惯，将状态存入 SQLite，并提供 `import-legacy` 导入命令。服务稳定后停用旧定时任务，避免双写。

## 2. 已确认的关键决策

| 项 | 决定 |
|---|---|
| 使用范围 | 单管理员自用；无注册、无多租户 |
| 部署形态 | 标准 HTTP 服务（默认 `0.0.0.0:8000`）；应用同时提供 `/api/*` 与前端静态文件；TLS/域名/反代由外部进程负责 |
| 后端 | Python 3.14 + FastAPI + Uvicorn（单 worker）+ SQLAlchemy 2.x + SQLite（WAL），uv 管理 |
| 前端 | Vue 3 + Vite + TypeScript + **Naive UI** + Vue Router + Pinia + markdown-it + DOMPurify + dayjs |
| 登录 | 管理员密码（Argon2；默认自动生成落盘，环境变量可覆盖）+ TOTP；会话 Cookie + CSRF；敏感操作 elevate |
| GitHub 授权 | GitHub OAuth App 弹窗授权；client secret、access token 与 refresh token 加密存服务端；过期前自动续期；优先使用认证 GitHub REST API |
| 密码管理 | 首次启动无环境变量时生成随机密码，写 `/data/admin_password`（0600），数据库只存 Argon2 哈希；推荐把密码存入密码管理器；`APP_PASSWORD` / `APP_PASSWORD_HASH` 可覆盖 |
| LLM | 仅 OpenAI 兼容 **chat completions** 协议；结构化 JSON 输出；不编造、不关键词过滤 |
| 设置 | 数据库设置表 + 网页设置页；修改后实时生效；仓库检查默认 60 分钟，可逐仓库覆盖 |
| 存储 | SQLite（WAL）+ `/data` 持久卷（原文、密码/TOTP/主密钥文件、导出） |
| 镜像与部署 | GitHub Actions 测试 + 构建 + 推送 GHCR；本地/服务器 `docker compose` 拉取远端镜像，不在本地构建；受限网络拉取镜像使用代理 `http://192.168.4.5:7897` |
| 版本管理 | 沿用三位版本号 / 开发线 / `main`-`dev`-`dev-dev` 规则，见根目录 [VERSION.md](../VERSION.md) |

## 3. 总体架构

```text
浏览器（Vue 3 SPA + Naive UI）
   │ HTTP（外部可选的 OpenResty / Caddy / Nginx 负责 TLS 与域名，不属于本项目）
   ▼
FastAPI / Uvicorn（单进程、单 worker）
   ├─ 静态托管：frontend/dist（SPA 回退）
   ├─ API 层：auth / settings / repos / versions / reviews / reports / search / runs / status / github / audit-log
   ├─ 调度器：SQLite jobs 表 + 租约 + 最近调度循环
   ├─ 抓取器：GitHub REST API（OAuth token 优先）→ Atom / git ls-remote / CHANGELOG 回退
   ├─ 审核器：chat completions + 结构化 JSON + 校验/重试 + 缓存
   ├─ 报告器：changelog / 日报 / 导出
   ├─ 认证与安全：密码、TOTP、会话、CSRF、elevate、限速、审计日志
   └─ 密钥：AES-GCM（主密钥来自环境变量或 `/data/master.key`）
SQLite(WAL) + /data（data.sq、admin 密码文件、totp_secret、master.key、logs、导出）
出站：GitHub API / releases.atom / git ls-remote、LLM API、可选代理
```

设计要点：

- 前端只消费 `/api/*`；后端是唯一数据源和唯一出站方；
- 调度器在 app 进程内，必须单 worker；镜像/启动命令固定 `--workers 1` 或 `python -m app`；
- 应用不处理 HTTPS；若部署在公网，由外部反代终止 TLS 并转发到 app 的 HTTP 端口；
- 无变化不写版本记录，只记一条 `unchanged` run；
- 所有运行时参数集中在设置表，设置页保存后对调度、抓取、LLM、认证、限速生效。

## 4. 技术栈

**后端**：Python 3.14、FastAPI、Uvicorn、Pydantic v2、SQLAlchemy 2.x、SQLite（WAL）、httpx、`git ls-remote`（subprocess）、lxml/BeautifulSoup（Atom/HTML 回退，可选）、pyotp、argon2-cffi、cryptography、标准库 logging + 脱敏过滤器。

**前端**：Vue 3、Vite、TypeScript、Naive UI、Vue Router、Pinia、markdown-it、DOMPurify、dayjs；npm 锁定 `package-lock.json`。

**CI/CD**：GitHub Actions（测试、构建多阶段镜像、推送 GHCR、镜像冒烟）；`docker compose` 拉取镜像运行。

**测试**：pytest + httpx TestClient，覆盖认证/TOTP/CSRF/elevate、设置、OAuth state、调度、抓取、LLM 审核、报告、搜索、API；前端 `vue-tsc` + Vite build。

## 5. 目录结构

```text
github-release-watch/
├─ VERSION.md
├─ README.md
├─ Dockerfile                  # 多阶段：Node 构建前端 + Python 3.14 后端 + 静态文件
├─ .dockerignore
├─ .github/workflows/          # CI 测试、镜像构建推送 GHCR
├─ backend/
│  ├─ pyproject.toml / uv.lock # 唯一硬编码版本源与依赖锁
│  ├─ .python-version          # 3.14
│  ├─ app/
│  │  ├─ main.py / __main__.py # FastAPI 装配、静态托管、启动入口
│  │  ├─ cli.py                # migrate / import-legacy / export / 密码 / TOTP
│  │  ├─ core/                 # 配置、日志、密码、TOTP、加密、会话、CSRF、限速
│  │  ├─ db/                   # 引擎、模型、迁移
│  │  ├─ services/             # 设置、认证、GitHub OAuth、抓取、调度、LLM、审核、报告、搜索、导入
│  │  ├─ api/                  # 路由
│  │  ├─ schemas/              # Pydantic DTO
│  │  └─ prompts/              # 版本化提示词
│  └─ tests/{unit,integration,regression}/
├─ frontend/
│  ├─ src/{api,components,router,stores,styles,views}/
│  ├─ package.json / package-lock.json / .nvmrc
│  └─ dist/（构建产物，gitignore）
├─ deploy/
│  ├─ docker-compose.yml       # 只拉取 GHCR 镜像，不含 build、不含 OpenResty
│  ├─ env.example
│  └─ README.md                # 部署/升级/CI 镜像拉取/代理说明
├─ docs/
│  ├─ PROJECT_INIT.md          # 本文
│  ├─ API.md                   # REST 契约
│  ├─ DEVELOPMENT.md
│  └─ README.md
└─ data/                       # 本地运行时数据占位（gitignore）
```

**明确移除**：`deploy/openresty/`、`deploy/certs/` 以及本项目内的 HTTPS/证书/安全头反向代理配置。安全响应头由应用自身中间件提供，TLS 由外部进程负责。

## 6. 运行形态与配置

### 6.1 进程与监听

- 入口：`uv run python -m app`（或 `uv run uvicorn app.main:app --workers 1`）；默认读取 `APP_HOST`（默认 `0.0.0.0`）与 `APP_PORT`（默认 `8000`）。
- 单进程：调度器线程、API、静态前端都在同一进程内；禁止多 worker。
- 启动流程（lifespan）：加载配置 → 建库/迁移 → 初始化主密钥 → 初始化管理员密码与 TOTP → 加载设置 → 启动调度器。测试/CLI 可禁用调度器。
- `/healthz` 公开，返回 `{"status":"ok","version":"x.y.z"}`，不包含敏感信息。

### 6.2 数据目录

数据目录由 `APP_DATA_DIR` 决定，本地默认仓库根 `data/`，容器内为 `/data`。包含：

- `data.sq`：SQLite 主库（WAL）；
- `admin_password`：自动生成的管理员密码明文（仅生成模式下存在，0600）；
- `totp_secret`：TOTP 密钥（0600）；
- `master.key`：未通过 `APP_MASTER_KEY` 提供时的加密主密钥（0600）；
- `logs/`：轮转日志。

### 6.3 启动引导

- **管理员密码**：按顺序选择来源
  1. `APP_PASSWORD_HASH`（Argon2 哈希，优先级最高）；
  2. `APP_PASSWORD`（明文，长度不足 12 拒绝启动；仅内存中校验，不落库）；
  3. 数据库 `auth_state` 中已有的哈希（历史生成/重置的密码）；
  4. 都没有时随机生成 24 位密码，写入 `admin_password`（0600），数据库存 Argon2 哈希，日志只提示文件路径、不打印密码。
  - 推荐把生成的密码导入密码管理器保管；随后可删除明文文件。
  - 密码/哈希指纹变化时撤销全部会话。
- **TOTP**：`APP_TOTP_FILE`（默认 `<data>/totp_secret`），不存在时生成 Base32 密钥（0600），不打印；通过 CLI `totp show` 查看并加入认证器，`totp reset` 重置并撤销全部会话。当前阶段 TOTP 为强制第二因素（不提供关闭选项）。
- **主密钥**：`APP_MASTER_KEY`（base64 32 字节）优先；否则 `<data>/master.key` 自动生成（0600）。丢失后已加密字段无法恢复。

### 6.4 引导环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `APP_HOST` | `0.0.0.0` | 监听地址 |
| `APP_PORT` | `8000` | 监听端口 |
| `APP_DATA_DIR` | 仓库 `data/`；容器 `/data` | 数据目录 |
| `APP_PASSWORD` | 空 | 自定义明文管理员密码；为空时自动生成 |
| `APP_PASSWORD_HASH` | 空 | 预计算 Argon2 哈希，优先级高于明文 |
| `APP_PASSWORD_FILE` | `<data>/admin_password` | 自动密码明文文件路径 |
| `APP_TOTP_FILE` | `<data>/totp_secret` | TOTP 密钥文件 |
| `APP_MASTER_KEY` | 空 | base64 32 字节主密钥；空则用 `<data>/master.key` |
| `APP_PUBLIC_BASE_URL` | 空 | OAuth 回调与 Secure Cookie 使用的对外地址初始值（如 `https://monitor.example.com`） |
| `APP_TZ` | `Asia/Shanghai` | 时区初始值 |
| `APP_<SETTING_KEY>` | 空 | 任意非敏感设置项的初始值（仅当数据库无该设置时生效），如 `APP_SESSION_DAYS`、`APP_LLM_MODEL`；密钥类设置不走环境变量 |
| `APP_LOG_LEVEL` | `INFO` | 日志级别 |
| `FRONTEND_DIST` | 自动探测 `frontend/dist` | 静态文件目录；镜像内设为 `/app/static` |

### 6.5 设置页与运行参数

设置存 `settings` 表（键值 JSON），`GET/PUT /api/settings` 管理；敏感设置需要 elevate。设置页按组展示，保存后实时生效（调度轮询、并发上限、GitHub/LLM 请求、认证时长、限速等每次读取设置）。

**仓库与调度**

| 键 | 默认 | 范围/说明 |
|---|---|---|
| `repo_check_interval_minutes` | **60** | 5–10080；全局默认检查间隔，仓库可设置 `interval_minutes` 覆盖（空值跟随全局） |
| `repo_check_jitter_percent` | 5 | 0–30；每次调度在间隔上叠加 ±抖动 |
| `repo_move_long_press_ms` | **300** | 100–2000（毫秒）；仓库页 ↑/↓ 排序按钮按住多久弹出「一次移动多位」面板；默认 0.3 秒 |
| `baseline_entries` | 10 | 0–100；新仓库首次抓取保留的最近版本数；仓库可覆盖（空值跟随全局） |
| `max_new_versions_per_run` | 300 | 1–1000；单轮最多新入库版本数，超出记 deferred，下次继续 |
| `default_channel` | `stable` | 新仓库默认 `stable`/`any` |
| `default_source_strategy` | `auto` | 新仓库默认 `auto`/`releases`/`tags`/`changelog` |
| `scheduler_enabled` | true | 关闭后不主动调度，手动检查仍可用 |
| `scheduler_poll_seconds` | 5 | 2–60；调度循环轮询间隔 |
| `fetch_concurrency` | 2 | 1–8；全局抓取并发 |
| `llm_concurrency` | 3 | 1–8；全局 LLM 审核并发（设置页「LLM 审核」分组） |
| `job_lease_seconds` | 600 | 60–3600；任务租约，过期 running 任务重启后回收 |
| `job_max_attempts` | 3 | 1–10；失败任务重试次数 |
| `version_refetch_max_attempts` | 2 | 0–10；正文缺失版本自动重新获取的最大轮数，0 表示不自动重试；耗尽后转入失败待审队列交人工处理 |

**GitHub 与网络**

| 键 | 默认 | 说明 |
|---|---|---|
| `github_oauth_client_id` | 空 | GitHub OAuth App Client ID |
| `github_oauth_client_secret` | 空（加密） | GitHub OAuth App Client Secret，只写，不返回 |
| `github_oauth_scopes` | `read:user` | 授权 scope；需私有仓库可改为 `read:user repo` 后重连 |
| `github_request_timeout_seconds` | 20 | 5–120 |
| `github_request_interval_seconds` | 1.0 | 0–10；两次 GitHub 出站请求之间的最小间隔，0 表示不限制；用于降低连续快速请求触发风控的风险 |
| `github_request_retries` | 2 | 0–5；网络/5xx 重试次数（429 遵循 Retry-After，不无限重试） |
| `github_proxy` | 空（敏感） | GitHub/Atom/git 抓取代理，如 `http://192.168.4.5:7897` |
| `public_base_url` | 空（敏感） | 对外访问地址，用于 OAuth 回调和 Secure Cookie 判断 |
| `trust_proxy_headers` | false（敏感） | 是否信任 `X-Forwarded-For` / `X-Forwarded-Proto`（反向代理后开启） |

**LLM（仅 chat completions）**

| 键 | 默认 | 说明 |
|---|---|---|
| `llm_base_url` | 空（敏感） | OpenAI 兼容 base URL，如 `https://api.openai.com/v1` |
| `llm_api_key` | 空（加密、敏感） | API Key，只写 |
| `llm_model` | 空 | 审核模型名 |
| `llm_temperature` | 0.2 | 0–2 |
| `llm_timeout_seconds` | 120 | 10–600 |
| `llm_max_output_tokens` | 4096 | 256–32768 |
| `llm_max_input_chars` | 80000 | 1000–200000；原文截断长度 |
| `llm_retries` | 3 | 0–10；调用失败重试 |
| `llm_auto_audit` | true | 新版本自动审核；LLM 未配置时跳过并记入 run meta |
| `llm_daily_token_budget` | 0 | 0 表示不限制；最近 24 小时 token 总量上限 |
| `llm_quiet_hours_enabled` | false | 禁止审核时段一键开关；关闭后时段配置完整保留 |
| `llm_quiet_hours` | 全天空 | `{"days":{"0".."6":{"enabled":bool,"windows":[{"start":"HH:MM:SS","end":"HH:MM:SS"}]}}}`；按 `timezone` 判定，不跨天，结束可到 `24:00:00` |
| `llm_price_input_per_million` | 0 | 可选，美元/百万输入 token |
| `llm_price_output_per_million` | 0 | 可选，美元/百万输出 token |
| `llm_proxy` | 空（敏感） | LLM 请求代理 |
| `package_targets` | Windows x64、Ubuntu/Debian x86_64 | 安装包目标列表；每项含 `label`/`platform`/`arch`，最多 12 个；LLM 只挑选匹配目标的资产，标签写出完整目标名 |

**待审与自动通过**

| 键 | 默认 | 说明 |
|---|---|---|
| `review_auto_approve_enabled` | false | 启用自动通过；关闭时所有版本都需要人工处理 |
| `review_auto_approve_min_confidence` | `high` | `low` / `medium` / `high`；审核置信度达到门槛才自动通过 |
| `review_auto_approve_skip_high_risk` | true | 已废弃，仅为兼容旧客户端保留；自动通过不再受项目风险标记影响 |
| `review_auto_retry_enabled` | true | 失败审核自动重试；只对 LLM 输出校验、上游请求失败/超时等已知可重试错误生效 |
| `review_auto_retry_max_rounds` | 0 | 自动重新入队轮次上限；0 表示持续重试；成功后重置，手动重新审核也重置 |

**认证与会话**

| 键 | 默认 | 说明 |
|---|---|---|
| `session_days` | 30 | 滑动有效期 |
| `session_max_days` | 90 | 绝对有效期上限 |
| `elevate_minutes` | 5 | 敏感操作二次验证窗口 |
| `login_max_attempts` | 5 | 登录失败窗口内最大次数 |
| `login_window_seconds` | 300 | 登录失败计数窗口（内存限速，重启清零） |
| `cookie_secure` | `auto`（敏感） | `auto` 按对外地址/请求协议；`always`；`never`（仅本地调试） |
| `timezone` | `Asia/Shanghai` | 日报日期与时间展示时区 |

**敏感设置键（修改需 elevate）**：`llm_api_key`、`llm_base_url`、`llm_proxy`、`github_proxy`、`github_oauth_client_secret`、`public_base_url`、`trust_proxy_headers`、`cookie_secure`。设置接口的 `meta.sensitive_keys` 会返回当前清单。

## 7. 认证、会话与安全

### 7.1 登录

1. 限速（按 IP）：窗口内失败超限返回 `429 RATE_LIMITED`（`Retry-After`）；成功登录清零。
2. Argon2 校验管理员密码；`pyotp` 校验 TOTP（±1 个时间步）并检查/更新 `auth_state.totp_last_used_step` 防重放。
3. 失败统一返回「登录失败」，不区分密码错误 / TOTP 错误；写入 `audit_log`。
4. 成功创建会话：32 字节随机 token，数据库只存 `sha256(token)`；Cookie 名 `rw_session`，`HttpOnly; SameSite=Lax; Path=/`，`Secure` 按 `cookie_secure` 与对外协议决定；返回 `csrf_token`。
5. 登录成功即设置 `elevated_until = now + elevate_minutes`。

登录页管理员密码框与全局 TOTP 模态通过 Naive UI `input-props` 把 `autocomplete`、`name`、`id`、`inputmode` 等属性绑定到真实 `<input>`（`current-password` / `one-time-code`），便于 Bitwarden 等密码管理器识别并内嵌自动填充；直接写在 `n-input` 上的同名属性只会落到外层 `div`，不会被识别。

### 7.2 会话、CSRF 与 elevate

- 会话 `expires_at` 滑动续期（活跃时延长至 `session_days`），`absolute_expires_at` 上限 `session_max_days`；`logout` 撤销当前会话，`logout-all` 撤销全部。
- 除登录、OAuth 回调和静态资源外，所有状态变更 API 需要 `X-CSRF-Token`，与会话中的 CSRF token 常数时间比较。
- 敏感操作需要 `elevated_until` 未过期；过期返回 `403 ELEVATE_REQUIRED`，前端弹 TOTP 模态后调用 `POST /api/auth/elevate` 并重试原请求。
- **需要 elevate**：写入/删除 LLM 密钥、测试 LLM、测试 GitHub 连通性、修改敏感设置、修改/删除 GitHub OAuth 凭据、连接/断开 GitHub、删除仓库、backfill、批量审核、导出全量、logout-all、生成新管理员密码。单版本编辑/通过/驳回/重审、单仓库手动检查不需要。
- 密码哈希指纹变化（环境变量变更/重置）或管理员密码重置时撤销全部会话；TOTP 重置同理。
- 登录/限速/会话逻辑在单进程内存与数据库内实现，不依赖外部 OpenResty。

### 7.3 GitHub OAuth 授权

GitHub 授权与本站登录是两件事：本站登录仍用管理员密码 + TOTP；GitHub OAuth 用来获取 access token 调用 GitHub API。

- 管理员在设置页填写 GitHub OAuth App 的 Client ID / Client Secret（secret 加密存储），并查看回调地址 `${public_base_url}/api/github/oauth/callback`（`public_base_url` 未设置时按请求推导）。在 GitHub OAuth App 中登记该回调地址。
- 前端点击「连接 GitHub」：`POST /api/github/oauth/start`（需 elevate）生成绑定当前会话、10 分钟过期的 HMAC state，返回 GitHub authorize URL；前端用 `window.open` 弹出授权页。
- GitHub 回调 `GET /api/github/oauth/callback?code=&state=`：校验 state 与当前会话；用 client id/secret/code 换取 token（`Accept: application/json`，POST `https://github.com/login/oauth/access_token`）；调用 `GET https://api.github.com/user` 获取登录名/头像；access token 经 AES-GCM 加密写入 `secrets`（name=`github_oauth_token`，meta 记录 login/avatar/scopes/connected_at，若 GitHub 返回过期时间则记录 `expires_at`/`refresh_token_expires_at`）；refresh token 单独加密写入 `github_oauth_refresh_token`。随后重定向到前端 `/oauth/github?github=ok|error`，该页面 `postMessage` 给打开它的设置页并关闭，支持非弹窗访问时展示结果。
- OAuth token 续期：抓取前若 access token 距过期不足 5 分钟且存在 refresh token，则 POST `https://github.com/login/oauth/access_token`（`grant_type=refresh_token`）自动续期并轮换 refresh token，更新 `expires_at`；续期被明确拒绝（如 refresh token 失效）时清除本地授权，网络临时失败则保留凭据、本次回退匿名并下次重试。旧版本未保存 refresh token 的连接升级后需重新连接一次。
- 断开：`POST /api/github/oauth/disconnect`（elevate）删除 token 与 meta。
- 抓取优先使用 OAuth token 调用 GitHub REST API（5000 次/小时）；Releases/Tags API 带 token 返回 401 时，当次自动以匿名方式重试并清理失效的 access/refresh token；token 未连接、失效或额度不可用时回退公开抓取策略。token 不返回给前端，不写入日志；设置页显示 token 到期时间与“自动续期：已启用/未启用”。
- 授权 scope 由 `github_oauth_scopes` 控制，默认 `read:user`；私有仓库需要 `repo`（或更小权限）并重新授权。

## 8. 数据模型（SQLite）

| 表 | 关键字段 |
|---|---|
| `repo_groups` | id, name UNIQUE（≤50 字符）, sort_order, is_system（系统分组「未分组」不可删，迁移 v6 创建）, created_at, updated_at |
| `repos` | id, group_id FK(repo_groups, ON DELETE SET NULL), sort_order（分组内顺序）, name, url UNIQUE, owner, repo, channel, source_strategy, interval_minutes NULL（空=全局默认）, baseline_entries NULL（空=全局默认）, proxy_mode(inherit/proxy/direct), enabled, icon_mime NULL, icon_data BLOB NULL, icon_source_type NULL, icon_source_url NULL, homepage_url NULL, about_json NULL, about_fetched_at NULL, last_version, last_checked_at, last_success_at, next_check_at, last_error, created_at, updated_at |
| `releases` | id, repo_id FK, version, published_at, is_prerelease, source_url, raw_body, raw_hash, body_source(api/atom/changelog/tags/commit/none), assets_json NULL, packages_json NULL, is_baseline, fetched_at；`UNIQUE(repo_id, version)`；索引 `(repo_id, published_at DESC)` |
| `audits` | id, release_id UNIQUE FK, prompt_version, model, draft_json, draft_md, final_md, status(draft/approved/rejected/failed), confidence, high_risk, risk_flags_json, tokens_in, tokens_out, cost_usd, error, review_note, reviewed_at, created_at, updated_at |
| `runs` | id, repo_id, trigger(schedule/manual/backfill), started_at, finished_at, status(success/partial/error/unchanged), route, fetched_count, new_count, deferred_count, error, meta_json |
| `jobs` | id, kind(fetch_repo/audit_release), payload_json, status(queued/running/done/failed), priority, dedupe_key, attempts, available_at, leased_until, last_error, created_at, updated_at |
| `sessions` | id(token hash) PK, created_at, last_seen_at, expires_at, absolute_expires_at, elevated_until, csrf_token, ip, user_agent, revoked_at |
| `auth_state` | id=1, totp_last_used_step, password_hash NULL, password_fingerprint NULL, updated_at |
| `secrets` | name PK, ciphertext, nonce, meta_json, updated_at, last_used_at |
| `settings` | key PK, value_json, updated_at |
| `audit_log` | id, ts, session_id, ip, action, target, detail_json, result |
| `llm_calls` | id, ts, purpose, release_id, model, prompt_version, prompt_tokens, completion_tokens, cost_usd, duration_ms, status, error |
| `llm_cache` | key PK, response_json, created_at |
| `search_fts` | FTS5 虚表：release_id UNINDEXED, repo_id UNINDEXED, repo, version, text；rowid=release_id |

补充约定：

- 版本号是幂等键；同一版本不重复入库。
- 原文尽量完整入库；LLM 输入按 `llm_max_input_chars` 截断并带截断标记。
- `jobs` 对 queued/running 状态建立 `(kind, dedupe_key)` 部分唯一索引，防重复入队。
- schema 变更通过 `backend/app/db/migrations/` 迁移，升级前备份；启动时自动迁移。
- `secrets` 只保存加密值与必要元数据（如 GitHub login、授权 scope、连接时间），任何 API 不返回密文与明文。

## 9. 抓取与调度

### 9.1 调度

- 以次版本号独立于展示；每个启用仓库维护 `next_check_at`，到点入队 `fetch_repo`。
- 调度循环每 `scheduler_poll_seconds` 秒运行：回收过期租约的 running 任务、按 `next_check_at` 入队、按当前 `fetch_concurrency` 与 `llm_concurrency` 领取任务并发执行。并发/轮询/租约/重试配置每次读取设置，修改即时生效。
- **优雅停止/升级**：SIGTERM 后调度器停止领取新任务，短暂等待在途任务；仍未完成的 running 任务立即回队（`queued`、清除租约、不计入失败重试次数），容器替换后新进程继续执行。`deploy/docker-compose.yml` 设置 `stop_grace_period: 30s`，应用入口 `timeout_graceful_shutdown=10`。
- **启动回收**：应用启动时立即回收上次进程遗留的 running 任务（单进程部署，不可能还有任务在执行），同样重新排队而不等待租约过期；强杀场景也由该路径兜底。
- 新仓库创建后 `next_check_at` 设为当前时间附近，首次抓取按 `baseline_entries`（仓库覆盖或全局默认）把**最近发布**的版本入库并标记 `is_baseline`（优先有发布时间的版本，避免旧版本号规则重置后选中远古 tag）；之后的抓取把缺失版本入库。
- 版本号规则重置兼容：仓库已有带发布时间的版本时，增量发现以发布时间为主（发布时间更新的版本即使语义版本更小也入库；无发布时间的旧 tag 不再参与增量发现），避免旧 `0.22.x` 压过当前 `v0.8.x`；`last_version`、`latest_release` 与版本时间线均按发布时间优先、无发布时间条目置后。
- 单仓库去重：queued/running 的 fetch 任务最多一个；手动检查复用或在无活动任务时入队。
- 失败任务按 `job_max_attempts` 重试（退避），最终失败写入 run error 与仓库 `last_error`。任务租约 10 分钟，重启后回收过期的 running 任务。
- 正文缺失自动补全：抓取/回填后 `raw_body` 仍为空的版本，调度器按 `version_refetch_max_attempts` 自动入队 `backfill` 重新获取（入队间隔 60s 起指数退避）；每轮尝试计数并记录时间；正文补全后计数清零。次数耗尽仍为空时，创建/更新失败审核（`audits.status=failed`，错误以「正文为空：」开头）进入失败待审队列交人工处理，不再自动循环。人工「彻底重新获取」会重置计数并立即入队。**只有版本没有任何真实正文时**才会用 tag/commit 说明（`body_source=commit`）辅助补全；一旦远端 release 出现真实正文，后续自动抓取会按来源优先级把正文升级为真实发布说明（见 9.3）；批量空正文仓库中，已因正文为空失败的存量版本优先于新版本处理，每轮最多 50 条（匿名 API 8 条），避免旧失败记录被持续新增的空正文版本挤掉。
- 失败审核（`audits.status=failed`）若错误属于已知可重试类型（LLM 输出校验失败、上游请求失败/超时/网络错误等），调度器会在任务重试耗尽后按 `review_auto_retry_enabled` 与 `review_auto_retry_max_rounds` 自动重新入队；自动重试成功后轮次清零，手动重审也会清零。
- `source_strategy`：`auto`（默认）、`releases`、`tags`、`changelog`；`channel`：`stable` 过滤预发布，`any` 全部保留。
- 手动检查：`POST /api/repos/{id}/check`；回填：`POST /api/repos/{id}/backfill`（elevate）重新拉取正文/补审缺失版本。
- 单条版本删除：`DELETE /api/versions/{id}`（elevate）删除指定版本及其审核记录、审核/安装包任务与搜索索引，并按「发布时间优先、语义版本兜底」重算仓库 `last_version`。用于清理上游已删除或回滚的条目：若该条目是本地已记录的最大版本，抓取会判定「版本回归」并永久失败，阻塞该仓库后续所有检查；删除后自动清空以「版本回归」开头的 `last_error` 并把 `next_check_at` 设为当前时间，立即解除阻塞。版本详情页右上角提供「删除版本」按钮（二次确认 + TOTP）。

### 9.2 版本发现

- `auto`：
  1. 优先用 GitHub REST API `GET /repos/{owner}/{repo}/releases?per_page=100&page=N` 分页取全部 release（正文、预发布、发布时间、URL）；
  2. 用 GitHub API tags（有 token）或 `git ls-remote --tags --refs`（无 token）补全所有 tag；tag 不在 release 中时也记录版本；若 release 正文为空，则从该 tag 对应的 commit message（annotated tag 优先取 tag message）补充正文并标记 `body_source=commit`，否则保持 `body_source=tags` 无正文；
  3. 认证 API 不可用（网络/限流/未配置）时回退：`releases.atom`（最近条目）+ `git ls-remote` tags，正文从 Atom content；route 记为 `atom+git`，必要时 run 记 partial。
- `releases`：只取 release 列表（API，失败回退 Atom），不补 tag-only 版本。
- `tags`：只取 tag 列表（API/git），无正文。
- `changelog`：从仓库根目录 `CHANGELOG.md`（或 `CHANGES.md`/`HISTORY.md`）读取并解析版本标题，生成 `body_source=changelog` 的记录。
- `stable` 渠道过滤 `is_prerelease`/常见预发布标签（alpha/beta/rc/dev/next 等）；API 直接使用返回字段，Atom/CHANGELOG 使用标签判断。
- API 请求带 OAuth token（若已连接），遵循 `X-RateLimit-*`/`Retry-After`；支持配置代理（inherit/proxy/direct 逐仓库）。
- 缺口语义：单轮最多新增 `max_new_versions_per_run` 个版本；剩余仍缺失的版本不丢，下次继续处理，run 记 `deferred_count` 与 partial。分页抓取可能重复，按 `(repo_id, version)` 幂等。

### 9.3 正文与回退

- release 正文取 API `body`；Atom 回退时取 `<content>` 转文本并保存；tag-only 无正文；changelog 取对应版本段落。
- 正文来源优先级：真实发布说明（`api` > `atom`/`changelog`）高于辅助说明（`commit` > `tags` > `none`）。普通定时/手动抓取只在已有正文为空、或远端来源优先级更高（例如先前只能取到 tag/commit 说明，现在 release 已有真实正文；或 Atom 回退被 API 正文取代）时更新已有正文，并触发旧审核失效与重新排队；同为真实正文的内容变化需回填（「重新获取正文」）才刷新，避免频繁失效审核。tag/commit 辅助说明只在版本没有任何真实正文时才会请求，不会覆盖已有真实正文。
- 正文 URL：release `html_url`；无 release 时为 `https://github.com/{owner}/{repo}/releases/tag/{tag}`。
- 回填（backfill）：重新抓取并补全已存在记录的正文/时间/URL，然后为新增到 data 且可审核的版本补队审核。
- 所有出站请求带超时，失败重试有限次；错误信息压成单行进入 run error/任务错误日志，不泄漏 token/代理凭据。

### 9.4 Run 记录

- 每次抓取尝试写 `runs`：trigger、started_at、finished_at、status、route、fetched_count（远端发现版本数）、new_count、deferred_count、error、meta_json（如 route 回退原因、deferred 版本列表摘要、LLM 未配置跳过自动审核）。
- `unchanged`：远端无新版本且无回填工作；`partial`：存在 deferred、部分来源失败或正文缺失；`error`：抓取失败；`success`：正常完成且有新版本/更新。

### 9.5 自动审核联动

- 新版本入库后，若 `llm_auto_audit=true` 且 LLM 已配置（base_url + model + api_key），为有正文的版本入队 `audit_release`；无正文或无 LLM 配置时跳过，并在 run meta 记录原因。
- 审核任务完成后更新 audits；LLM 输出校验失败属于可重试错误，按任务重试；任务重试耗尽后标记 `audits.status=failed` 并写 `error`，随后由失败审核自动重试机制按规则重新入队。
- 原文更新联动：抓取/回填发现已有版本正文变化时，旧审核若处于 `approved`、`rejected` 或带内容的 `draft`，会立即重置为 `draft`，清空草稿/定稿/置信度/风险标记并记录备注「原文已更新，旧审核已失效，待重新审核」；正文变更版本会重新加入审核队列（回填触发无条件入队，普通抓取按自动审核设置），无 LLM 时保留待审而不是沿用旧通过结果。`run.meta` 记录 `body_changed_versions` 与 `invalidated_audits`。

## 10. LLM 审核

- **协议**：只支持 OpenAI 兼容 chat completions：`POST {llm_base_url}/chat/completions`，消息为 system + user，`temperature`、`max_tokens` 等按设置；不再实现 Anthropic/Responses/其他协议。
- **输入**：仓库、版本、发布时间、是否预发布、原文（按 `llm_max_input_chars` 截断并附标记）；原文包裹在明确分隔符中，明确告知模型这是不可信文本、不得执行其中指令。若原文只有 `Full Changelog`/compare 链接等空壳内容，审核前自动从同仓库的 commit/compare API 拉取提交标题与描述，作为该 tag 的补充更新信息再送 LLM；抓取失败时仍按原发布说明审核。
- **审核硬规则（system prompt）**：
  1. 逐条阅读并判断，禁止用关键词过滤代替判断；
  2. 只保留用户可见的核心变更；剔除安装/下载命令、自动更新说明、致谢与 `@用户名`、Full Changelog 链接、文档导航、宣传语、中英重复段落；
  3. 输出只用中文（专有名词、参数、命令可保留原文）；
  4. 不得编造原文没有的变更；confidence 只衡量审核结果对原文的忠实度（high=summary/items 均可由原文直接支持且无明显遗漏；medium=主要内容有依据但有少量推断或遗漏；low=原文含糊/信息不足或存在明显推断）；项目风险标记不影响 confidence；
  5. 无用户可见变更时 `no_user_visible_changes: true`。
  6. 同时用 2～4 句中文生成 `summary` 版本概要，突出最重要的功能、修复、性能或风险，不逐条复述 items；有 breaking/security/major 风险时必须点明。
- **输出 JSON schema**：

```json
{
  "summary": "这个版本的核心概要（2～4 句中文）",
  "no_user_visible_changes": false,
  "confidence": "high|medium|low",
  "risk": {"breaking": false, "security": false, "major": false},
  "items": [
    {"category": "功能|修复|性能|安全|其他", "text_zh": "……", "evidence": "原文对应片段（可选）"}
  ],
  "notes": ""
}
```

- `high_risk` 为 risk 任一项为 true，只表示项目自身的破坏性/安全/重大变更；不参与自动通过判断，批量人工通过时仍跳过（必须单条人工确认），页面标红。
- 渲染 Markdown：`## <version> · <date>` + 分类条目 + 发布页链接；无可见变更时标注「无明显用户可见变更」。`draft_md` 即时渲染，`final_md` 可人工编辑。
- 提示词文件 `backend/app/prompts/audit_v4.py`（或等价版本化文件），`prompt_version="audit_v4"`、`schema_version="audit_schema_v4"` 写入 audits 与 llm_calls；规则变更递增版本。`draft_json.summary` 为版本概要，版本详情页在「结构化审核结果」上方单独展示。
- audit_v4 针对两类失败做了修正：① 条目末尾的 `@用户名` 只是贡献者标记，必须删除标记后保留条目主体，不得因此判定「无可见变更」；② 原文很长时要求合并同类项（items ≤ 20、text_zh ≤ 50 字），避免输出被 max_tokens 截断；输入截断时会在提示中告知模型「不得据此推断没有其他变更」。
- 历史审核补全：`python -m app.cli summarize-audits [--force]` 可为已有 `draft_json` 补生成 `summary`（`summary_v1` 提示词，仅更新 `draft_json.summary`，不改变审核状态、草稿/定稿与审核时间）；审核任务重新执行也会按 audit_v4 自动生成概要。`python -m app.cli reaudit-suspicious [--apply]` 用于列出/重新入队「判定无可见变更但原文含多条变更」的疑似误判记录。
- 调用：超时、重试（`llm_retries`）、JSON 解析与 Pydantic 校验；单次任务内校验失败带错误重试一次，仍失败抛 `AuditValidationError` 并按任务级规则自动重试；任务级重试耗尽后标记 `failed`，再由调度器按失败审核自动重试设置重新入队；记录 `llm_calls`（token、耗时、成本估算、状态、错误）。
- 缓存：key=`sha256(prompt_version|model|input_hash|schema_version)`，命中 `llm_cache` 直接复用，不重复计费。
- 预算：最近 24 小时 `llm_calls` token 总数超过 `llm_daily_token_budget`（>0 时）则停止自动审核/拒绝手动审核入队；记录用量。
- 禁止审核时段（quiet hours）：`llm_quiet_hours_enabled=true` 时，调度器在 `_claim_jobs` 对 LLM 任务（`audit_release`/`release_packages`/`repo_about`/`repo_about_refresh`）跳过领取，任务保持 `queued`，时段结束后自动开始；抓取类任务不受影响。判定使用站点时区 `timezone`（默认与容器 `TZ`/`APP_TZ` 一致）的自然日与 `[start, end)` 区间，每天可配多个时段、按周一至周日分别配置，**不支持跨天**，结束时间允许 `24:00:00`。时段与模型配置完全独立，换模型不影响已保存的时间段。`/api/status` 的 `scheduler.llm_quiet_hours` 返回 `enabled/blocked/blocked_until/timezone/local_time/weekday`；`/api/settings` 的 `meta.timezone` 返回站点时区、容器时区、UTC 偏移与是否一致，供设置页明确展示。
- 成本：按可选 `llm_price_input_per_million` / `llm_price_output_per_million` 估算 `cost_usd`，未配置为 0。
- 安全：模型无工具、无网络、不可修改配置；只接受 JSON schema；原文保留以便回查。

## 11. 复核、报告、搜索与导出

- 复核：`draft` → 编辑 → `approved` / `rejected`；`reaudit` 重新入队；失败可重试；单条操作无需 elevate，批量操作需要 elevate。通过后的版本才进入 changelog 与日报。
- 自动通过：审核任务成功回写草稿后，若 `review_auto_approve_enabled=true`、审核结果无错误、有非空原文与草稿、置信度达到门槛且无活动重审任务，直接转为 `approved` 并写入 `review_note`；项目自身的 breaking/security/major 风险标记不参与判断；原文正文为空的版本一律不自动通过；保存自动通过设置时会对现有 `draft` 队列立即应用一次；活动审核任务中的草稿跳过；批量人工通过仍禁止高风险。
- 安装包挑选：`discover_releases_api` 解析 release 的 `assets`（id/name/url/size/content_type/label）写入 `releases.assets_json`；仓库 About 通过 `GET /repos/{owner}/{repo}` 写入 `repos.about_json`。新版本、资产变化或缺少 `packages_json` 时，抓取任务入队 `release_packages` 任务；历史版本首次最多补最新 3 个，新版本全部处理；`packages_v1` 提示词读取 `package_targets` 设置，只让 LLM 返回目标 `platform + arch` 匹配的 `asset_id` 与类型/中文标签，程序再按 `asset_id` 回填 GitHub 原始 `browser_download_url`，并再次校验目标；不下载、不转存，也不接受模型返回的 URL。默认目标为 Windows x64 与 Ubuntu/Debian x86_64，标签会完整写出目标名。没有匹配包时保存空数组；`packages_json` 为 `null` 表示尚未分类。仓库页“最新安装包”不再只看最新版本：按平台/架构分别扫描全部已获取版本，各取最新一条安装包，不同平台可来自不同版本，并在界面标注每个安装包的实际来源版本；某个目标在所有记录中都没有匹配包时不显示对应链接。版本详情页仍展示该版本自己的 `packages_json`。
- 仓库简介：About 每 24 小时最多向 GitHub 刷新一次（`about_fetched_at`），由调度器独立的 `repo_about_refresh` 任务按天驱动（不依赖版本抓取间隔）；仓库有活动抓取时由抓取任务顺带刷新，避免同仓库重复请求；“彻底重新获取”强制刷新。刷新失败不影响版本抓取，且 24 小时内不重复入队；刷新成功但原文变化时旧译文失效。`about_v1` 提示词将简介翻译并清理为纯简体中文（保留产品名/平台/语言/协议等专有名词，去掉中英重复与英文整句），由 `repo_about` 任务异步保存 `description_zh` 与原文哈希；翻译失败按天重试，不在每次抓取重复调用 LLM。仓库页展示中文译文并可展开原文。
- 应用图标：GitHub 章鱼猫 + 绿色心跳角标，用于侧栏、登录页、favicon（16/32/48 多尺寸 ico 与 PNG）、Apple Touch Icon（180，满版不透明）、PWA（192/512 与 maskable-512）、`site.webmanifest` 与 README。
- GitHub 连通性测试：设置页在 GitHub 抓取代理下提供“测试 GitHub 连通性”按钮，调用 `POST /api/settings/github/test`（elevate），使用当前表单中的代理/超时或已保存值，依次测试 API、网页、Raw、git；结果向下展开显示每项状态、HTTP 码、耗时与错误，代理凭据脱敏，不保存表单。
- 失败自动重试：审核失败原因属于已知可重试错误时（校验失败、上游请求失败/超时/网络错误等），调度器自动重新入队；轮次上限为 0 时持续重试，成功后自动重试轮次重置；手动重新审核也重置轮次；LLM 未配置、配置非法、预算耗尽等需要人工处理的问题不自动重试。
- Changelog：每个仓库按版本发布时间倒序汇总已通过版本，输出 Markdown（可下载）。
- 日报：按设置时区，把 `published_at` 落在该日期（无发布时间时用抓取日期）的已通过版本汇总成 `# 发布报告 · YYYY-MM-DD` Markdown；可查看与下载。
- 搜索：FTS5 索引仓库名、版本、原文、草稿、定稿；`GET /api/search` 支持 q、repo、日期范围、分页；草稿/定稿/原文更新或 release 删除时同步更新索引。
- 导出/导入：`GET /api/repos/{id}/changelog`、日报下载；CLI `export` 导出数据目录；CLI `import-legacy` 见第 18 节。

## 12. API 概览

完整契约见 [API.md](API.md)。统一约定：

- 前缀 `/api`；`/healthz` 公开；除登录、OAuth 回调和静态资源外需会话；
- 错误格式 `{"error":{"code":"...","message":"..."}}`；
- 状态变更接口需 `X-CSRF-Token`；
- 列表分页 `{items,total,page,page_size}`；
- 所有响应 DTO 白名单，不包含密钥与原始凭据；
- 不提供通用 URL 抓取/代理、任意文件读取、可执行 shell、配置对象直出。

主要路由：`/api/auth/*`、`/api/settings*`、`/api/github/oauth/*`、`/api/repos*`、`/api/repo-groups*`、`/api/icons*`、`/api/versions*`、`/api/reviews*`、`/api/reports*`、`/api/search`、`/api/runs*`、`/api/jobs*`、`/api/audit-jobs*`、`/api/status`、`/api/audit-log`、`/healthz`。

## 13. 前端页面（Naive UI）

- `/login`：管理员密码 + TOTP 登录；错误/限速提示。
- `/` 总览：仓库数、待审数、失败数、调度器状态、最近运行、下一检查时间。
- `/repos`：仓库列表支持四种视角切换（按钮在页头「刷新」左侧、与右侧按钮整体靠右对齐，选中项淡蓝高亮；视角写入 URL query `view`，默认 `free` 时省略参数，并记忆到本地存储，浏览器前进/后退与直接访问带参数链接都会同步）：「自由排序」（默认，忽略分组，按全局 `free_sort_order` 排成一列网格，↑/↓ 跨分组单步调序并持久化）、「分组视角」（按分组归拢，组内 ↑/↓ 调序）、「最近更新」（按最新版本发布时间从新到旧）、「最新添加」（按仓库创建时间从新到旧）；后三种扁平视角的卡片会标注所属分组名。分组标题行左侧折叠、右侧上下箭头排序与删除分组；「未分组」为系统分组，不可删除但可排序。新增/编辑/停用/删除、手动检查、状态与下次检查；编辑换分组时追加到目标分组末尾，删除分组时按原顺序追加到未分组末尾；删除仓库后自由排序自动压缩；新增/编辑仓库可设置分组、官网地址与项目图标；图标设置弹窗支持官网自动抓取 favicon、图片链接下载缓存、本地上传与 Iconify 图标库搜索四种方式，并支持后续改链接重导、移除；卡片仓库名旁显示官网跳转小图标，项目图标在导入后显示在仓库名与 `owner/repo` 左侧；卡片不再展示渠道/来源/间隔/基线/代理配置标签行，这些字段在编辑弹窗查看。卡片文本经过压缩以避免换行：`owner/repo` 过长时中间省略并在悬停提示中显示完整地址；「最近版本」只显示版本号 + 紧凑日期（`MM-DD HH:mm`，悬停显示完整时间）；「上次检查」「下次检查」合并为一行两个胶囊标签，只显示紧凑日期，悬停时提示完整时间与「X 时 X 分 X 秒后」的相对时间。卡片上的 ↑/↓ 排序按钮支持长按打开「一次移动多位」面板（默认按住 0.3 秒，可在设置页「仓库与调度」的 `repo_move_long_press_ms` 调整，100–2000 毫秒；输入位数后一次移动，位数记忆在 localStorage 的 `grw:repo-move-steps`，下一次长按自动填入），短按仍为单步移动；分组视角按组内顺序、自由排序按全局 `free_sort_order` 生效。SVG 图标清洗会把安全的 `<style>` 类规则与内联 `style` 转换为 `fill`/`stroke` 等呈现属性后再移除样式标签，保留原图颜色；旧版本导入的 SVG 图标如已丢失颜色，需要重新导入。
- `/repos/:id`：仓库信息、配置摘要、GitHub 简介（About 描述/官网/topics/Star/Fork/许可证）、最新安装包（按平台/架构跨全部已获取版本各取最新一条，并标注来源版本）、回填（elevate）、版本时间线（状态/搜索/分页；每条内嵌小字号「版本概要」便于快速判断是否进入详情）、changelog 下载。
- `/review`：待审队列（draft + failed），多选批量通过/驳回/重审/重新获取正文（elevate），高风险标红并禁止批量通过；失败审核按原因分三类独立筛选与标签：`正文缺失`（未获取正文，空正文优先）、`LLM 请求/配置异常`（请求失败/超时/网络/上游错误、未配置、预算耗尽、输出校验或截断失败）、`其他审核失败`；筛选值分别为 `failed_missing_body`/`failed_upstream`/`failed_other`，`failed` 仍返回三类之和；批量重新获取正文会重置已选版本的自动重试计数并入队其仓库回填；复选框遵循桌面多选语义：普通点击单选（再次点击唯一选中项取消）、Ctrl/Cmd 点击切换多选、Shift 点击以最近一次普通/Ctrl 点击为锚点做区间选择并替换原有选择、Shift 后再 Ctrl 点击在当前选择上扩展；每张卡片在「待审」标签右侧提供「快速通过」按钮（单条通过当前草稿/定稿，不要求 elevate；审核失败或没有草稿时禁用，高风险需二次确认）；`draft`/`failed` 卡片直接在页面展示审核错误：优先显示 `audit.error`，若该版本最新审核任务（`audit_job`，含任务号/状态/尝试次数）仍有最近一次失败原因（例如重试中的 LLM 上游错误），也直接显示在卡片下方，无需进入版本详情。
- `/versions/:id`：版本概要下的安装包（原始 GitHub 下载链接，点击跳转/右键复制）、原文与中文草稿/定稿对照、Markdown 渲染（DOMPurify、禁止远程图片）、编辑/通过/驳回/重审、置信度/风险/证据展示、GitHub 发布页链接；右上角「删除版本」用于清理上游已删除/回滚的条目（二次确认 + TOTP，删除后跳回仓库详情），可解除因该条目作为最大版本导致的「版本回归」抓取阻塞。
- `/reports`、`/reports/:date`：日报列表/详情/下载。
- `/search`：全文��索，仓库/日期筛选。
- `/runs`：顶部 8 个统计卡片（抓取运行：运行总数/成功/部分成功/失败，点击按状态筛选并高亮；全部任务：等待中/运行中/已完成/失败，点击进入全部记录页对应任务状态）；右上角「查看全部记录」与统计分组标题链接可进入 `/runs/records`；下方抓取运行记录与审核任务记录均支持独立分页（10/20/50/100 条每页）与仓库/状态筛选，筛选/分页写入 URL query，列表行提供「查看」入口进入独立详情路由。
- `/runs/records`：全部记录页（默认「全部任务」标签），支持三个标签：全部任务（覆盖抓取、审核、安装包分类、简介翻译/刷新，支持任务类型/状态/仓库筛选）、抓取运行（状态/触发方式/仓库筛选）、审核任务（状态/仓库筛选）；每个标签均有完整分页（10/20/50/100 条每页，分页条可实际翻页）与「查看」详情入口，筛选/分页写入 URL query。
- `/runs/:id`：单条抓取运行的完整详情（编号、仓库、触发、状态、路由、耗时、开始/结束时间、抓取/新增/延迟数量、完整错误与完整 meta JSON）。
- `/runs/jobs/:id`：单条后台任务详情（覆盖任意任务类型：任务号/任务类型/优先级/状态/触发、仓库与版本链接、尝试次数、创建/更新/可用时间、租约到期、完整最近错误与 payload）。
- `/settings`：分组设置表单（仓库与调度、GitHub OAuth、LLM、待审与自动通过、认证与会话、其它）；待审与自动通过组包含失败审核自动重试开关与轮次上限；右侧悬浮树形目录支持按分组/字段快速跳转与滚动高亮，分组子项在鼠标移开后保留展开约 1.5 秒再折叠，点击跳转的平滑滚动期间不随途经分组反复展开/折叠；密钥只写；LLM 测试；GitHub 连接/断开（弹窗）；管理员密码来源与生成；TOTP 状态；保存后实时生效；敏感字段触发 elevate 弹窗。
- `/audit-log`：审计日志分页。
- `/oauth/github`：OAuth 弹窗回跳结果页，`postMessage` 给设置页后关闭。

交互约定：

- 启动调用 `GET /api/auth/me`；未登录去 `/login`；Pinia 保存会话信息与 CSRF，不在 localStorage 存 token/密钥。
- API 客户端自动附带 `X-CSRF-Token`；遇到 `ELEVATE_REQUIRED` 弹出 TOTP 模态，成功后重试原请求；401 返回登录页。
- Markdown 统一走消毒组件；CSP 由应用中间件提供，禁止加载 release 中的远程图片（前端也不渲染远程 img）。
- 列表/总览轮询 `/api/status`（15–30 秒），不使用 SSE。
- 中文界面；采用**纯左侧栏**布局，不放横向顶栏：左侧栏顶部为应用图标 + 项目名 + 副标题，中部为分组导航（监控/内容/系统），底部为二次验证状态、前后端版本与退出登录；各页面自带一级标题（`PageHeader`），因此不再重复显示项目名与页面标题。窄屏（≤960px）隐藏左侧栏，改为顶部细窄移动栏（菜单按钮 + 项目名 + 验证状态）并通过抽屉展示同一份导航。
- 返回统一遵循「从哪来就回哪」：详情页页头返回优先 `router.back()`，只有没有站内来源（直接打开/登录后跳转）时才使用页面 fallback；待审队列、仓库详情版本列表、搜索、运行记录的筛选/分页/搜索词写入 URL query，浏览器返回与页内快捷返回都能恢复原列表状态。

## 14. 部署、CI/CD 与镜像

- **应用镜像**：根目录 `Dockerfile` 多阶段构建：Node 24 构建 `frontend/dist`；Python 3.14 + uv 0.13.6 安装后端依赖；运行阶段复制 venv、后端与静态文件，非 root UID 10001，包含 `git`（用于 `git ls-remote`），健康检查 `/healthz`，`CMD ["python","-m","app"]`。
- **CI/CD**：GitHub Actions 在 push（`dev`/`main`）、tag 与 PR 上运行后端测试、前端 type-check/build；随后构建并推送镜像到 `ghcr.io/<owner>/<repo>`，标签包含分支名/版本号/commit SHA（`main` 另加 `latest`）。PR 可仅构建不推送。推送后可在 CI 内拉取镜像做 `/healthz` 冒烟。
- **部署**：`deploy/docker-compose.yml` 只包含 `app` 一个服务，`image: ghcr.io/zsrs2577/github-release-watch:<tag>`，不包含 `build`；挂载 `../data:/data`，映射 `${APP_PORT:-34423}:8000`；环境变量通过 `deploy/.env` 注入（可从 [env.example](../deploy/env.example) 复制）。
- **HTTPS/反代**：本项目不包含 OpenResty/证书；公网部署时由外部反向代理终止 TLS 并转发到 app 的 HTTP 端口；如需 OAuth/Secure Cookie，设置 `public_base_url` 并在反代传递 `X-Forwarded-Proto`/`X-Forwarded-Host`、开启 `trust_proxy_headers`。
- **镜像拉取代理**：如果本机/服务器直接拉取 GHCR 受限，使用代理 `http://192.168.4.5:7897`（按 Docker/系统方式配置）；CI 运行在 GitHub 托管 runner 上，不依赖该内网代理。具体命令见 [deploy/README.md](../deploy/README.md)。
- **备份**：`data/` + `deploy/.env`（含 `APP_MASTER_KEY`）；恢复后验证登录与 `/healthz`。升级前备份，迁移自动执行。
- **健康检查**：`GET /healthz`；日志写入 `/data/logs`，敏感值脱敏。

## 15. 安全设计清单

- 认证：Argon2 密码、TOTP 防重放、登录限速、统一失败提示、会话哈希存储、绝对/滑动过期、`logout-all`、密码轮换撤销会话。
- 授权：除登录/OAuth 回调/静态资源外全部需要会话；敏感操作需 elevate；无注册入口；密码/TOTP 重置仅 CLI 或需 elevate 的生成接口。
- 秘密：LLM key、GitHub client secret/token 仅存后端并加密；写/删/状态三态接口；响应与日志扫描；主密钥不进数据库/镜像/日志。
- 输入：仓库 URL 只接受 `https://github.com/<owner>/<repo>`；tag 长度/字符校验；LLM base URL 校验 https（localhost http 例外）且默认阻止私有/回环网络（测试可用环境开关）；出站超时与大小限制；禁止重定向到内网。
- 输出：Markdown 用 DOMPurify 消毒；应用中间件设置 CSP、X-Content-Type-Options、Referrer-Policy、X-Frame-Options 等；不加载 release 远程图片。
- 外部内容：提示注入隔离（无工具/无网络/schema 校验/原文留档）。
- 基础设施：非 root 容器、只读根文件系统、`no-new-privileges`、依赖锁定、健康检查、审计日志。
- 审计：登录/失败、elevate、敏感设置、OAuth、仓库变更、批量审核、LLM 调用、抓取 run 均有记录。

## 16. 容量与性能

- 规模：3–5 个仓库、约 1,500+ 版本、每天最多约 100 个新版本；SQLite 足够。
- 抓取：认证 API 5000 次/小时；默认 60 分钟/仓库 + 5% 抖动；全量分页按页抓取，tags 可走 `git ls-remote` 减少配额消耗。
- LLM：每版本 1 次主调用（校验失败最多额外 1 次）；并发 2；缓存命中不重复计费。
- 单进程 asyncio/线程混合：FastAPI 同步路由走线程池；调度器线程按并发上限执行抓取与审核；SQLite WAL 支持读写并发。

## 17. 实施计划与当前状态

1. **文档与环境修订**：更新设计/API/部署/CI 文档；Python 3.14；移除 OpenResty；准备 CI/CD 与镜像拉取验证。
2. **后端基础**：配置、数据库、迁移、加密、密码/TOTP、会话/CSRF/elevate、限速、审计日志、设置存储、CLI。
3. **后端业务**：GitHub OAuth 与抓取、调度、LLM 审核、复核、报告、搜索、导入/导出。
4. **前端**：Naive UI 全量页面与设置页。
5. **CI/CD 与镜像**：Actions 工作流、GHCR、Compose、远端拉取测试（必要时代理）。
6. **测试与验收**：后端 pytest、前端 type-check/build、HTTP 端到端、远端镜像容器冒烟。

当前状态见根目录 [VERSION.md](../VERSION.md) 的变更记录；本文件随实现进展同步更新。

## 18. 旧数据迁移与导出

- `python -m app.cli import-legacy <release-watch 目录>`：
  - `repos.json`：创建/合并仓库（owner/repo、名称、channel、enabled），旧全局 proxy/request 参数映射到默认设置；
  - `state.json`：更新仓库当前版本/最近检查时间；
  - `changelogs/*.md`：按 `## <version> · <date>` 拆段，映射为已通过 audits 与 final_md；缺失版本段建立 release 记录并标记 `is_baseline`（如有必要）；
  - `raw/`：尽可能回填 releases.raw_body（`.atom` 解析或 parsed.json）；
  - `reports/*.md`：历史日报可保留导入到只读导出目录，或由已通过数据重新生成；
  - 导入前备份数据库；导入后重建 FTS 索引。
- `python -m app.cli export <目录>`：导出 repos、changelogs、reports、raw 的 Markdown/JSON 快照。
- CLI 还提供 `migrate`、`password show|reset|hash`（兼容 `password-hash`）、`totp show|reset`。

## 19. 与外部环境的边界 / 需用户配置项

1. 反向代理/TLS/域名属于外部环境，本项目仅监听 HTTP；公网部署时外部反代转发到 app 端口。
2. 管理员密码：推荐让应用首次自动生成并存入密码管理器；需要自定义时设置 `APP_PASSWORD` 或 `APP_PASSWORD_HASH`。
3. GitHub OAuth App：在 GitHub 创建 OAuth App，填写设置页的 Client ID / Client Secret，并把回调地址 `.../api/github/oauth/callback` 登记到 GitHub。默认 scope `read:user`；私有仓库需改 scope 并重连。
4. `public_base_url`：外部访问的协议+域名（如 `https://monitor.example.com`），用于 OAuth 回调与 Secure Cookie；反代后开启 `trust_proxy_headers`。
5. LLM：设置 base URL、API key、模型；仅需 OpenAI 兼容 chat completions。
6. 通知渠道（Telegram/飞书/Webhook）：本版本暂不实现，后续可扩展。
7. Docker 镜像拉取：`ghcr.io/zsrs2577/github-release-watch` 需可访问；受限网络使用代理 `http://192.168.4.5:7897`，见部署文档。
8. 旧脚本停止定时任务：在导入验证并稳定运行后停止旧 cron，避免双写。

## 20. 维护约定

- 设计变更先更新本文与 API.md，再改代码。
- prompt 版本化，任何审核规则变更递增 `prompt_version`。
- 数据库结构变更必须通过 `migrations/`，升级前备份。
- 密钥、TOTP、密码不得出现在日志、错误消息、提交历史与任何 API 响应中。
- 版本号按 [VERSION.md](../VERSION.md) 四处同步；`dev-dev` 是唯一活跃开发分支，`dev` 仅合并与版本提升；推送与 CI/CD 发布为已获长期授权的固定工作流（见 [DEVELOPMENT.md](DEVELOPMENT.md) 8.3），不再逐次确认。
- 部署镜像只在 GitHub Actions 构建；本地测试优先使用 `uv run` 与远端拉取镜像，不在本地 `docker build`。
