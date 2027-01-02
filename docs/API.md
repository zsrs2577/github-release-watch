# GitHub Release Watch · REST API 契约

> 适用于 docs/PROJECT_INIT.md v0.2 的后端与前端实现。
> 所有 API 在 `/api` 前缀下；`/healthz` 单独定义。

## 1. 通用约定

- 数据交换：JSON（UTF-8）；下载接口返回 `text/markdown; charset=utf-8`。
- 时间：请求/响应中的时间使用 UTC ISO 8601（如 `2026-12-17T01:30:00Z`）；日期参数 `YYYY-MM-DD` 按设置 `timezone` 解释（默认 `Asia/Shanghai`）。
- 分页：`?page=1&page_size=20`；`page_size` 默认 20、最大 100；响应 `{"items": [...], "total": 0, "page": 1, "page_size": 20}`。
- 鉴权：登录后写入 Cookie `rw_session`（`HttpOnly; SameSite=Lax; Path=/`，`Secure` 按设置），除登录、OAuth 回调、`/healthz` 与静态资源外所有接口都需要有效会话；否则 `401 UNAUTHENTICATED`。
- CSRF：所有 `POST/PUT/PATCH/DELETE` 状态变更接口（登录与 OAuth 回调除外）必须带 `X-CSRF-Token` 头，值来自 `/api/auth/me`、登录或 elevate 响应；缺失/不匹配返回 `403 CSRF_INVALID`。
- elevate：敏感操作要求当前会话 `elevated_until` 未过期，否则 `403 ELEVATE_REQUIRED`；前端弹出 TOTP 模态，调用 `POST /api/auth/elevate` 后重试原请求。当前敏感设置键清单由 `GET /api/settings` 的 `meta.sensitive_keys` 返回。
- 错误格式：

```json
{"error": {"code": "VALIDATION_ERROR", "message": "human readable", "details": []}}
```

`details` 可选。常用错误码：`UNAUTHENTICATED(401)`、`INVALID_CREDENTIALS(401)`、`RATE_LIMITED(429，带 Retry-After)`、`FORBIDDEN(403)`、`ELEVATE_REQUIRED(403)`、`CSRF_INVALID(403)`、`VALIDATION_ERROR(422)`、`NOT_FOUND(404)`、`CONFLICT(409)`、`UPSTREAM_ERROR(502)`、`INTERNAL_ERROR(500)`。具体接口可增加语义化 code（如 `REPO_EXISTS`、`AUDIT_NOT_FOUND`、`HIGH_RISK_MANUAL`）。
- 响应 DTO 白名单：任何响应不得包含密钥、密码、TOTP 密钥、access token、原始 Cookie。
- 前端自动处理：401 回登录页；`ELEVATE_REQUIRED` 触发 elevate 流程；`CSRF_INVALID` 时重新拉取 `/api/auth/me`。

## 2. 认证与管理员密码

### SessionInfo

```json
{
  "authenticated": true,
  "csrf_token": "string",
  "elevated_until": "2026-12-17T01:35:00Z",
  "totp_configured": true,
  "password_source": "stored"
}
```

未登录时只返回 `{"authenticated": false}`（HTTP 200）。`password_source` 取值：`env_plain`（`APP_PASSWORD`）、`env_hash`（`APP_PASSWORD_HASH`）、`stored`（数据库中的哈希，来自自动生成或重置）。

### 端点

| 方法 路径 | 说明 | 请求 | 响应 |
|---|---|---|---|
| GET `/api/auth/me` | 当前会话 | 无 | 200 `SessionInfo` |
| POST `/api/auth/login` | 密码 + TOTP 登录 | `{"password": "...", "totp": "123456"}` | 200 `SessionInfo`；设置 Cookie；失败 401 `INVALID_CREDENTIALS`；超限 429 `RATE_LIMITED` |
| POST `/api/auth/logout` | 撤销当前会话 | 无 | 204；清除 Cookie |
| POST `/api/auth/logout-all` | 撤销全部会话（elevate） | 无 | 204；清除 Cookie |
| POST `/api/auth/elevate` | 提交 TOTP 提升 5 分钟（可配） | `{"totp":"123456"}` | `{"elevated_until":"..."}` |
| POST `/api/auth/password/rotate` | 生成新管理员密码（elevate） | 无 | `{"password":"新密码"}`；撤销全部会话并清 Cookie；环境变量覆盖时 409 `PASSWORD_ENV_OVERRIDE` |

说明：

- 登录失败统一文案「登录失败」，不区分密码/TOTP；失败写入审计日志。
- 登录限速按 IP（`login_max_attempts` / `login_window_seconds`）；超限返回 `429` 与 `Retry-After` 秒数。
- `POST /api/auth/password/rotate` 仅在非环境变量模式可用；生成的密码同时写入 `<data>/admin_password`（0600）；响应中的明文只返回这一次。
- TOTP 重置不提供 HTTP 接口，只能通过宿主机 CLI `totp reset`。

## 3. 设置

### SettingsResponse

```json
{
  "values": {
    "repo_check_interval_minutes": 60,
    "repo_check_jitter_percent": 5,
    "baseline_entries": 10,
    "max_new_versions_per_run": 300,
    "default_channel": "stable",
    "default_source_strategy": "auto",
    "scheduler_enabled": true,
    "scheduler_poll_seconds": 5,
    "fetch_concurrency": 2,
    "llm_concurrency": 2,
    "job_lease_seconds": 600,
    "job_max_attempts": 3,
    "version_refetch_max_attempts": 2,
    "repo_move_long_press_ms": 300,
    "github_oauth_client_id": "",
    "github_oauth_scopes": "read:user",
    "github_request_timeout_seconds": 20,
    "github_request_retries": 2,
    "github_proxy": "",
    "llm_base_url": "",
    "llm_model": "",
    "llm_temperature": 0.2,
    "llm_timeout_seconds": 120,
    "llm_max_output_tokens": 4096,
    "llm_max_input_chars": 80000,
    "llm_retries": 3,
    "llm_auto_audit": true,
    "llm_daily_token_budget": 0,
    "llm_quiet_hours_enabled": false,
    "llm_quiet_hours": {
      "days": {
        "0": {"enabled": true, "windows": [{"start": "00:00:00", "end": "08:00:00"}]},
        "1": {"enabled": false, "windows": []},
        "2": {"enabled": false, "windows": []},
        "3": {"enabled": false, "windows": []},
        "4": {"enabled": false, "windows": []},
        "5": {"enabled": false, "windows": []},
        "6": {"enabled": false, "windows": []}
      }
    },
    "llm_price_input_per_million": 0,
    "llm_price_output_per_million": 0,
    "llm_proxy": "",
    "package_targets": [
      {"label": "Windows x64", "platform": "windows", "arch": "x64"},
      {"label": "Ubuntu/Debian x86_64", "platform": "linux", "arch": "x64"}
    ],
    "review_auto_approve_enabled": false,
    "review_auto_approve_min_confidence": "high",
    "review_auto_approve_skip_high_risk": true,
    "review_auto_retry_enabled": true,
    "review_auto_retry_max_rounds": 0,
    "session_days": 30,
    "session_max_days": 90,
    "elevate_minutes": 5,
    "login_max_attempts": 5,
    "login_window_seconds": 300,
    "public_base_url": "",
    "trust_proxy_headers": false,
    "cookie_secure": "auto",
    "timezone": "Asia/Shanghai"
  },
  "secrets": {"llm_api_key": false, "github_oauth_client_secret": false},
  "defaults": {"...": "与 values 同键，值为代码内默认值"},
  "sensitive_keys": [
    "llm_api_key", "llm_base_url", "llm_proxy", "github_proxy",
    "github_oauth_client_secret", "public_base_url", "trust_proxy_headers", "cookie_secure"
  ],
  "meta": {
    "version": "0.2.0",
    "password_source": "stored",
    "password_env_override": false,
    "password_rotate_allowed": true,
    "password_file_exists": true,
    "totp_configured": true,
    "llm_configured": false,
    "github_oauth": {
      "configured": false,
      "connected": false,
      "login": null,
      "avatar_url": null,
      "scopes": null,
      "connected_at": null,
      "callback_url": "http://127.0.0.1:8000/api/github/oauth/callback"
    },
    "data_dir": "/data",
    "listening": {"host": "0.0.0.0", "port": 8000}
  }
}
```

- `values` 仅包含非密钥设置（敏感但非密钥的设置也在其中，禁止返回密钥）。
- `secrets` 只返回是否已配置（布尔）；密钥值永不返回。
- `llm_configured` 为 `llm_base_url`、`llm_model`、`llm_api_key` 均非空。
- `github_oauth.configured` 为 client id 与 client secret 均已配置；`connected` 为存在 access token。
- `callback_url` 按 `public_base_url`（优先）或当前请求推导，始终为 `<base>/api/github/oauth/callback`。

### 端点

| 方法 路径 | 说明 | 权限 |
|---|---|---|
| GET `/api/settings` | 读取设置 | 会话 |
| PUT `/api/settings` | 保存设置，body 为键值对象（任意子集） | 会话 + CSRF；若包含敏感键则 elevate |
| POST `/api/settings/llm/test` | 用当前（或覆盖）配置测试 chat completions | 会话 + CSRF + elevate |
| POST `/api/settings/github/test` | 测试 GitHub API/网页/Raw/git 连通性 | 会话 + CSRF + elevate |

`PUT /api/settings` 约定：

- 非密钥键：只接受 `values` 中存在的键，值类型/范围按默认清单校验；未知键 400/422。
- 密钥键：`"llm_api_key"`、`"github_oauth_client_secret"`。非空字符串 = 写入/更新（加密存储）；`null` = 清除；省略 = 不变；空字符串视为校验错误（前端未填写时应省略该字段）。
- 敏感键（`sensitive_keys`）任一出现（包括清除）均要求 elevate；否则 `403 ELEVATE_REQUIRED`。
- 成功返回完整 `SettingsResponse`。修改调度/并发/LLM/GitHub/会话/限速等参数后立即生效（下一次轮询/下一次请求读取新值）。
- 保存请求包含 `review_auto_approve_enabled` 或 `review_auto_approve_min_confidence` 时，会立即按新规则扫描现有 `draft` 审核并自动通过符合条件者；存在活动审核任务的草稿会跳过，待任务完成后判断。
- `review_auto_approve_skip_high_risk` 仅保留用于兼容旧客户端，已不再参与自动通过判断；项目风险标记（breaking/security/major）不会阻止自动通过。
- 失败审核自动重试由调度器按 `review_auto_retry_enabled`（默认开启）与 `review_auto_retry_max_rounds`（默认 `0`，表示持续重试）自动执行，无需手动触发；`0` 以外为自动重新入队轮次上限。
- 字符串键做 `strip` 后校验；URL 类键校验协议与合法性；`cookie_secure` ∈ `auto|always|never`；`timezone` 必须是有效 IANA 时区。

`POST /api/settings/llm/test`：

```json
// 请求（所有字段可选，省略使用已保存值；api_key 省略则使用已保存密钥）
{
  "base_url": "https://api.example.com/v1",
  "api_key": "sk-...",
  "model": "deepseek-chat",
  "temperature": 0.2,
  "timeout_seconds": 30,
  "max_output_tokens": 256,
  "proxy": ""
}
```

响应 `{"ok": true, "model": "...", "latency_ms": 123, "reply": "...", "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}`；上游失败返回 `502 UPSTREAM_ERROR`（`message` 可展示），未配置返回 `409 LLM_NOT_CONFIGURED`。

`POST /api/settings/github/test`：

```json
// 请求（所有字段可选；省略使用已保存值，proxy 传空字符串表示直连；不会保存任何修改）
{"proxy": "http://192.168.4.5:7897", "timeout_seconds": 20}
```

响应 `{"ok": true, "proxy": "http://***:***@host:port", "proxy_from_form": true, "timeout_seconds": 20, "checked_at": "...", "checks": [{"key": "api|web|raw|git", "label": "...", "url": "...", "ok": true, "status_code": 200, "latency_ms": 321, "error": null, "detail": null}]}`。`api` 使用已保存的 GitHub OAuth token（401 时自动匿名重试并标注），`git` 使用 `git ls-remote`；代理凭据在响应与审计日志中始终脱敏；任一项失败 `ok=false` 但仍返回 200 与逐项结果。`proxy` 非法返回 `422`，需要 TOTP 二次验证。

## 4. GitHub OAuth

GitHub OAuth 仅用于 GitHub API 授权，不是本站登录方式。

### GitHubOAuthStatus

```json
{
  "configured": true,
  "connected": true,
  "login": "zsrs2577",
  "avatar_url": "https://avatars.githubusercontent.com/...",
  "scopes": "read:user",
  "connected_at": "2026-12-17T01:40:00Z",
  "expires_at": "2026-12-19T13:00:00Z",
  "refresh_supported": true,
  "callback_url": "https://monitor.example.com/api/github/oauth/callback"
}
```

### 端点

| 方法 路径 | 说明 | 权限 |
|---|---|---|
| GET `/api/github/oauth/status` | 当前 OAuth 状态 | 会话 |
| POST `/api/github/oauth/start` | 创建 state 并返回 GitHub 授权地址，前端用 `window.open` 打开 | 会话 + CSRF + elevate；未配置 409 `GITHUB_OAUTH_NOT_CONFIGURED` |
| GET `/api/github/oauth/callback?code=&state=` | GitHub 回调：换取 token（含 refresh token/过期时间）、保存、302 到前端 `/oauth/github?github=ok\|error` | 需要当前会话 Cookie；state 必须绑定该会话且未过期；无需 CSRF |
| POST `/api/github/oauth/disconnect` | 删除 access token、refresh token 与元数据 | 会话 + CSRF + elevate |

`POST /api/github/oauth/start` 响应：`{"authorize_url": "https://github.com/login/oauth/authorize?...", "state_expires_at": "..."}`。
回调成功后浏览器跳转 `/oauth/github?github=ok`；失败跳转 `/oauth/github?github=error&message=<urlencoded>`。前端 `/oauth/github` 页面把结果 `postMessage` 给打开它的设置页（origin 限定同源）并关闭弹窗。

GitHub OAuth App 需在 GitHub 设置中登记回调地址 `callback_url`。默认 scope 为 `read:user`；私有仓库场景改 `github_oauth_scopes` 为 `read:user repo`（或等价最小权限）并重连。

若 GitHub 返回 `refresh_token`/`expires_in`，服务端会加密保存 refresh token，并在 access token 到期前 5 分钟自动续期；续期被拒或 API 返回 401 时清除失效授权、当次回退匿名 API。会在抓取前尝试续期，无需手动操作；`refresh_supported` 表示当前连接是否保存了 refresh token，旧版本建立的连接需重新授权一次。

## 5. 仓库

### RepoSummary

```json
{
  "id": 1,
  "group_id": 1,
  "sort_order": 0,
  "name": "DeepSeek Harness",
  "url": "https://github.com/deepseek-ai/deepseek-harness",
  "owner": "deepseek-ai",
  "repo": "deepseek-harness",
  "channel": "any",
  "source_strategy": "auto",
  "interval_minutes": null,
  "effective_interval_minutes": 60,
  "baseline_entries": null,
  "effective_baseline_entries": 10,
  "proxy_mode": "inherit",
  "enabled": true,
  "icon_url": "/api/repos/1/icon?v=36398beb2e6f",
  "icon_source_type": "website",
  "icon_source_url": "https://github.com/",
  "homepage_url": "https://github.com/",
  "last_version": "v0.3.0-rc.3",
  "last_checked_at": "2026-12-17T01:00:00Z",
  "last_success_at": "2026-12-17T01:00:00Z",
  "next_check_at": "2026-12-17T02:00:00Z",
  "last_error": null,
  "latest_release": {
    "version": "v0.3.0-rc.3",
    "published_at": "2026-12-16T08:23:14Z",
    "is_prerelease": true,
    "source_url": "https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.3.0-rc.3"
  },
  "pending_reviews": 2,
  "created_at": "2026-12-17T01:00:00Z",
  "updated_at": "2026-12-17T01:00:00Z"
}
```

`interval_minutes`、`baseline_entries` 为 `null` 表示跟随全局设置；`effective_*` 为解析后的实际值。`latest_release` 可为 `null`，`last_version`/`latest_release` 以**发布时间优先**判断最近版本（无发布时间的条目排在带发布时间的版本之后，兼容仓库版本号规则重置，如旧 `0.22.x` 与当前 `v0.8.x` 并存）。`pending_reviews` 为该仓库当前 draft/failed 审核数。`group_id` 指向所属分组，默认是系统分组「未分组」；`sort_order` 为分组内排序值（升序，列表按 `sort_order, id` 返回）；`icon_url` 为 `null` 表示未导入项目图标，导入后指向带内容哈希的图标地址；`icon_source_type` 为 `upload|url|website|library`（旧数据或未设置图标时为 `null`），`icon_source_url` 为原图片链接/官网地址/图标库图标链接；`homepage_url` 为仓库官网地址。

### RepoDetail

```json
{
  "...": "RepoSummary 的全部字段",
  "about": {
    "description": "项目简介（优先为中文译文）",
    "description_original": "原始 GitHub 简介",
    "translated": true,
    "translated_at": "2026-12-22T15:00:00Z",
    "model": "deepseek-chat",
    "homepage": "https://example.com",
    "topics": ["windows", "tool"],
    "language": "Rust",
    "stars": 42,
    "forks": 3,
    "license": "MIT",
    "archived": false,
    "default_branch": "main",
    "pushed_at": "2026-12-01T10:00:00Z"
  },
  "latest_packages": {
    "release_id": 10,
    "version": "v1.2.0",
    "published_at": "2026-12-16T08:23:14Z",
    "source_url": "https://github.com/...",
    "packages": [
      {
        "asset_id": 101,
        "name": "App-Setup.exe",
        "url": "https://github.com/.../releases/download/v1.2.0/App-Setup.exe",
        "size": 123456,
        "label": "Windows x64 安装包",
        "platform": "windows",
        "arch": "x64",
        "kind": "installer"
      }
    ]
  },
  "stats": {"releases": 120, "approved": 100, "draft": 3, "rejected": 2, "failed": 1, "no_audit": 14},
  "recent_runs": [ /* 最近 5 条 Run，最新在前 */ ]
}
```

`about` 可为 `null`（尚未抓取）；`description` 优先返回 LLM 翻译/清理后的简体中文，`description_original` 保留 GitHub 原文，`translated=false` 时表示尚未翻译或原文已变化、当前回退为原文；`latest_packages` 可为 `null`，它取**最新一个有匹配安装包的版本**，不是简单取最新版本；`packages` 中的 `url` 始终是 GitHub 原始下载链接。

### 端点

| 方法 路径 | 说明 | 权限 |
|---|---|---|
| GET `/api/repos` | `{"items": RepoSummary[]}`，按 `sort_order, id` 升序 | 会话 |
| POST `/api/repos` | 新增仓库 | 会话 + CSRF；重复 409 `REPO_EXISTS` |
| GET `/api/repos/{id}` | `RepoDetail` | 会话 |
| PATCH `/api/repos/{id}` | 修改名称/渠道/来源策略/间隔/基线/proxy_mode/enabled（URL 不可改） | 会话 + CSRF |
| DELETE `/api/repos/{id}` | 删除仓库及其 releases/audits/runs/相关 jobs | 会话 + CSRF + elevate |
| POST `/api/repos/{id}/check` | 立即检查（入队或复用已有 fetch 任务） | 会话 + CSRF |
| POST `/api/repos/{id}/move` | 同分组内排序：body `{"direction": "up|down", "steps": 1}`；`steps` 可一次移动多位（1–500），越界贴边，`steps=1` 时到边界返回 `moved:false` | 会话 + CSRF |
| POST `/api/repos/{id}/free-move` | 自由排序（忽略分组）全局排序：body 同上（支持 `steps`）；调整 `free_sort_order`，不影响组内顺序 | 会话 + CSRF |
| POST `/api/repos/{id}/backfill` | 彻底重新获取：重置正文缺失自动重试计数、重新抓取补全正文并为缺失/失败审核补队 | 会话 + CSRF + elevate |
| GET `/api/repos/{id}/icon` | 读取仓库项目图标（BLOB，带 `Cache-Control: private, max-age=31536000, immutable`） | 会话 |
| GET `/api/repos/{id}/versions` | 版本分页 | 会话 |
| GET `/api/repos/{id}/changelog` | 下载该仓库已通过版本的 Markdown changelog | 会话 |

### 仓库分组

| 方法 路径 | 说明 | 权限 |
|---|---|---|
| GET `/api/repo-groups` | `{"items": [{"id","name","sort_order","is_system","repo_count","created_at","updated_at"}]}`，按 `sort_order, id` 升序 | 会话 |
| POST `/api/repo-groups` | 新增分组，body `{"name": "≤50 字符"}`；重名 409 `GROUP_EXISTS`，保留名「未分组」422 | 会话 + CSRF |
| PUT `/api/repo-groups/order` | 重排分组，body `{"group_ids": [id, ...]}` 必须恰好包含全部分组；返回排序后的分组列表 | 会话 + CSRF |
| DELETE `/api/repo-groups/{id}` | 删除分组，组内仓库按原顺序追加到系统分组「未分组」末尾；系统分组返回 409 `GROUP_PROTECTED` | 会话 + CSRF |

分组返回字段另含 `sort_order`（升序）与 `is_system`。系统分组「未分组」是数据库记录（迁移 v6 创建），不可新建同名分组、不可删除，但可通过 `PUT /api/repo-groups/order` 与其他分组合并排序；新增分组默认插入在「未分组」之前。新增仓库未指定 `group_id` 或将其置为 `null` 时归入「未分组」。删除分组后组内仓库自动归入系统分组。

### 项目图标

| 方法 路径 | 说明 | 权限 |
|---|---|---|
| POST `/api/icons/resolve` | 解析图标来源并标准化：body `{"method": "url|website|library", "url": "..."}`；`url` 为图片直链/官网地址/图标库 SVG 地址；返回 `{"icon_data","mime","width","height","source_type","source_url"}` | 会话 + CSRF |
| GET `/api/icons/search` | 搜索 Iconify 图标库，参数 `q`、`limit`（1–48）；返回 `{"items":[{"id","prefix","name","preview_url","source_url"}],"total"}` | 会话 |
| GET `/api/icons/library-preview` | 由服务端代理图标库预览图，参数 `prefix`、`name` | 会话 |

- `website`：抓取官网 HTML 中的 `apple-touch-icon`/`icon`/`mask-icon`（按尺寸排序）并回退 `/favicon.ico`；`url`/`library`：下载图片链接。
- 栅格图（PNG/JPEG/WebP/GIF/ICO）统一缩放居中输出为 128×128 PNG；SVG 会清洗掉脚本、事件、外部引用与非白名单标签后保留矢量。
- 仅允许抓取公网地址；拒绝本机、内网、保留地址与带账号信息的 URL；重定向逐跳校验；配置了 `github_proxy` 时会先尝试代理、网络失败再回退直连。

创建/修改 body（都可选，除创建时 `url` 必填）：

```json
{
  "url": "https://github.com/owner/repo",
  "name": "可选名称，默认取 repo 名",
  "channel": "stable|any",
  "source_strategy": "auto|releases|tags|changelog",
  "interval_minutes": null,
  "baseline_entries": null,
  "proxy_mode": "inherit|proxy|direct",
  "enabled": true,
  "group_id": null,
  "icon_data": null,
  "icon_source_type": null,
  "icon_source_url": null,
  "homepage_url": null,
  "clear_icon": false
}
```

- `url` 仅接受 `https://github.com/<owner>/<repo>`（可带尾部 `/` 或 `.git`），owner/repo 字符按 GitHub 用户名/仓库名规则校验；403/404 等网络错误不阻止创建。
- `interval_minutes`: `null` 或 5–10080；`baseline_entries`: `null` 或 0–100。
- `group_id`: 必须为已存在分组或 `null`（归入系统分组「未分组」）；`homepage_url`: 可选官网地址，自动补全 `https://`，仅接受 http/https；`icon_data`: 由 `/api/icons/resolve` 或本地文件得到的 base64 data URL（PNG/JPEG/WebP/GIF/ICO/SVG，≤ 512 KB，保存时标准化）；`icon_source_type`: `upload|url|website|library`；`icon_source_url`: 非 `upload` 来源时必填，保存为图标来源元数据；`clear_icon`: 修改时设为 `true` 可移除已有图标；仓库未导入图标时 `icon_url` 为 `null`。
- 创建响应 201 `RepoSummary`；修改响应 200 `RepoSummary`。
- check/backfill 响应：`{"job_id": 12, "enqueued": true, "status": "queued"}`；已有活动任务时 `enqueued: false` 并返回已有 job id/status。
- `DELETE` 响应 204。

### 版本列表（`GET /api/repos/{id}/versions`）

查询参数：`page`、`page_size`、`status`（`all|no_audit|draft|approved|rejected|failed`，默认 `all`）、`q`（版本或标题/原文子串，大小写不敏感）。

```json
{
  "items": [
    {
      "id": 10,
      "version": "v1.2.0",
      "published_at": "2026-12-16T08:23:14Z",
      "is_prerelease": false,
      "is_baseline": false,
      "body_source": "api",
      "source_url": "https://github.com/owner/repo/releases/tag/v1.2.0",
      "fetched_at": "2026-12-17T01:00:00Z",
      "summary": "这个版本的核心概要……",
      "audit": {
        "id": 3, "status": "draft", "confidence": "high", "high_risk": false,
        "risk_flags": {"breaking": false, "security": false, "major": false},
        "reviewed_at": null, "model": "deepseek-chat"
      }
    }
  ],
  "total": 1, "page": 1, "page_size": 20
}
```

`audit` 可为 `null`（未审核）；排序按发布时间倒序，**无发布时间的条目排在最后**，同时间按 `id DESC`。

## 6. 版本与审核

### ReleaseDetail

```json
{
  "id": 10,
  "repo": {"id": 1, "name": "DeepSeek Harness", "owner": "deepseek-ai", "repo": "deepseek-harness", "url": "https://github.com/deepseek-ai/deepseek-harness"},
  "version": "v1.2.0",
  "published_at": "2026-12-16T08:23:14Z",
  "is_prerelease": false,
  "is_baseline": false,
  "source_url": "https://github.com/...",
  "raw_body": "原文 Markdown/HTML/文本",
  "body_source": "api",
  "raw_hash": "sha256 hex",
  "fetched_at": "2026-12-17T01:00:00Z",
  "packages": [
    {
      "asset_id": 101,
      "name": "App-Setup.exe",
      "url": "https://github.com/.../releases/download/v1.2.0/App-Setup.exe",
      "size": 123456,
      "label": "Windows x64 安装包",
      "platform": "windows",
      "arch": "x64",
      "kind": "installer"
    }
  ],
  "audit": {
    "id": 3,
    "status": "draft",
    "prompt_version": "audit_v4",
    "model": "deepseek-chat",
    "draft_json": {"summary": "这个版本的核心概要……", "no_user_visible_changes": false, "confidence": "high", "risk": {"breaking": false, "security": false, "major": false}, "items": []},
    "draft_md": "## v1.2.0 · 2026-12-16\n\n- **功能**：...",
    "final_md": null,
    "confidence": "high",
    "high_risk": false,
    "risk_flags": {"breaking": false, "security": false, "major": false},
    "tokens_in": 1200,
    "tokens_out": 300,
    "cost_usd": 0.0,
    "error": null,
    "review_note": null,
    "reviewed_at": null,
    "created_at": "2026-12-17T01:01:00Z",
    "updated_at": "2026-12-17T01:01:00Z"
  }
}
```

`audit.draft_json.summary` 是审核时一并生成的版本概要（2～4 句中文），版本详情页在「结构化审核结果」上方展示；历史审核缺失概要时，可用 `python -m app.cli summarize-audits` 补生成；`python -m app.cli reaudit-suspicious [--apply]` 可列出/重新入队「模型判定无可见变更但原文含多条变更」的疑似误判记录。

`audit` 可为 `null`。

### 端点

| 方法 路径 | 说明 | 权限 |
|---|---|---|
| GET `/api/versions/{id}` | `ReleaseDetail`（id 为 release id） | 会话 |
| PATCH `/api/versions/{id}` | 保存草稿/定稿，body `{"final_md"?: string, "draft_md"?: string}` | 会话 + CSRF |
| POST `/api/versions/{id}/approve` | 通过，body 可选 `{"final_md"?: string}` | 会话 + CSRF |
| POST `/api/versions/{id}/reject` | 驳回，body 可选 `{"note"?: string}` | 会话 + CSRF |
| POST `/api/versions/{id}/reaudit` | 重新审核（入队） | 会话 + CSRF |
| POST `/api/versions/{id}/refetch` | 重新获取正文：重置该版本自动重试计数并加入仓库回填任务 | 会话 + CSRF + elevate |
| DELETE `/api/versions/{id}` | 删除单个版本（含审核、相关任务、搜索索引），重算仓库最近版本；若仓库因版本回归被锁死则清除 `last_error` 并立即安排下一轮检查 | 会话 + CSRF + elevate |
| GET `/api/reviews` | 复核队列 | 会话 |
| POST `/api/reviews/bulk` | 批量通过/驳回/重审/重新获取正文 | 会话 + CSRF + elevate |

- PATCH/approve/reject 要求 audit 已存在，否则 `409 AUDIT_NOT_FOUND`；返回更新后的 `ReleaseDetail`。
- 单条 approve/reject/编辑/重审不要求 elevate；批量操作需要。
- reject 的 `note` 存入 `audit.review_note`。
- 自动通过的审核将原因写入 `audit.review_note`（以「系统自动通过」开头），状态直接变为 `approved`，不再出现在默认待审队列。
- 失败审核若属于已知可重试错误（LLM 输出校验失败、上游请求失败/超时/网络错误等），调度器会在任务级重试耗尽后自动重新入队；审核先转为 `draft`（不再出现在 failed 队列），成功后回到正常流转；自动重试轮次与成功/手动重审后的重置规则见设置 `review_auto_retry_max_rounds`。
- reaudit 响应 `{"job_id": 21, "enqueued": true}`；无正文 409 `NO_RELEASE_BODY`，LLM 未配置 409 `LLM_NOT_CONFIGURED`，预算耗尽 429 `LLM_BUDGET_EXHAUSTED`，已有进行中的审核任务时 `enqueued:false` 复用 job。
- refetch 响应 `{"job_id": 21, "enqueued": true, "status": "queued", "repo_id": 1, "release_id": 5}`；已有进行中的仓库抓取任务时 `enqueued:false` 并复用之。
- 删除版本（DELETE）返回 204；清理该版本的审核记录、`audit_release`/`release_packages` 任务（不影响仓库抓取任务）与 FTS 搜索索引，并按「发布时间优先、语义版本兜底」重算 `repo.last_version`。若仓库 `last_error` 以「版本回归」开头（上游删除了本地已记录的最大版本时会出现），会清空该错误并把 `next_check_at` 设为当前时间，立即解除阻塞；审计日志记录 `version.delete`（target 为 `owner/repo@version`）。适用于清理上游已删除或回滚的版本——这类条目留在库里会持续参与版本比对并阻断抓取。
- 抓取或回填发现已有版本正文发生变化时，旧审核结果立即失效并进入重新审核流程；运行记录 `meta` 中会出现 `body_changed_versions` 与 `invalidated_audits`。
- 审核完成的 `draft_md`/`final_md` 会同步更新 FTS 索引。

### 复核队列（`GET /api/reviews`）

查询参数：`page`、`page_size`、`status`（`pending`（默认，= draft + failed）| `draft` | `failed` | `failed_missing_body` | `failed_upstream` | `failed_other` | `approved` | `rejected` | `all`）、`repo_id`、`q`。

失败分类（`status` 取值与 `audit.failure_category` 字段一致）：

- `failed_missing_body`：未获取正文。原文为空（或错误以「正文为空：」开头），含自动重新获取次数耗尽后的转人工记录；空正文优先归入此类，即使错误文本是请求失败。
- `failed_upstream`：LLM 请求/配置异常。`LLM 请求失败/超时/网络错误/上游错误/响应格式异常/响应内容为空/输出校验失败`、`LLM 未配置`、`LLM 配置`非法、token 预算耗尽。
- `failed_other`：其余审核失败（非空正文且不属于上述两类）。

`status=failed` 仍返回全部失败记录（三类之和），分类筛选只影响返回子集。

```json
{
  "items": [
    {
      "release_id": 10,
      "version": "v1.2.0",
      "repo_id": 1,
      "repo_name": "DeepSeek Harness",
      "published_at": "2026-12-16T08:23:14Z",
      "source_url": "https://github.com/...",
      "audit": {
        "id": 3, "status": "draft", "confidence": "high", "high_risk": false,
        "risk_flags": {"breaking": false, "security": false, "major": false},
        "model": "deepseek-chat", "updated_at": "2026-12-17T01:01:00Z",
        "failure_category": null
      },
      "draft_md": "...", "final_md": null, "review_note": null,
      "error": null,
      "audit_job": {
        "id": 800, "status": "running", "attempts": 2,
        "last_error": "LLM 上游错误 HTTP 502: Bad Gateway",
        "updated_at": "2026-12-23T06:07:52Z", "leased_until": "2026-12-23T06:17:52Z"
      }
    }
  ],
  "total": 1, "page": 1, "page_size": 20
}
```

排序：`audit.updated_at DESC`。`error` 为审核记录自身的失败原因（最终失败时写入）；`audit.failure_category` 为失败分类（`missing_body`|`upstream`|`other`，非失败状态为 `null`），版本详情接口 `/api/versions/{id}` 的 `audit.failure_category` 同名字段一致；`audit_job` 为该版本最新一条审核任务（`audit_release`）的摘要，没有任务时为 `null`。审核任务处于排队/运行/重试中时，前端待审卡片会直接用 `audit_job.last_error` 展示最近一次失败原因，无需进入版本详情查看「审核任务记录」。

### 批量操作（`POST /api/reviews/bulk`）

```json
{"version_ids": [10, 11], "action": "approve", "note": "可选"}
```

`action` ∈ `approve|reject|reaudit|refetch`。响应：

```json
{
  "results": [
    {"version_id": 10, "ok": true, "status": "approved", "error": null},
    {"version_id": 11, "ok": false, "status": null, "error": "HIGH_RISK_MANUAL"}
  ]
}
```

- 批量 approve **跳过** `high_risk=true` 的条目（`error: "HIGH_RISK_MANUAL"`）；单条可通过。
- 批量 reject/reaudit/refetch 逐条处理；不存在的 id 返回 `ok:false, error:"NOT_FOUND"`。
- 批量 `refetch`：逐条重置对应版本的自动重试计数并入队所属仓库的回填任务（`fetch_repo`，`trigger=backfill`）；同仓库多个版本复用同一个回填任务，结果额外返回 `job_id/enqueued/repo_id/reset_attempts`；每条同时写入 `version.refetch` 审计，`reviews.bulk` 审计的 `detail.repos` 记录涉及的仓库。
- 单条失败不阻塞其他条目；操作写审计日志。

## 7. 报告与 changelog

| 方法 路径 | 说明 | 响应 |
|---|---|---|
| GET `/api/reports` | 日报日期列表 | `{"items":[{"date":"2026-12-16","count":2,"repo_count":2}]}` 按日期倒序 |
| GET `/api/reports/{date}` | 日报详情 | `{"date":"2026-12-16","markdown":"...","entries":[{"version_id":10,"repo_id":1,"repo_name":"...","version":"v1.2.0","published_at":"...","final_md":"...","source_url":"..."}]}`；无条目 404 `REPORT_NOT_FOUND` |
| GET `/api/reports/{date}/download` | 下载 Markdown | `text/markdown`，`Content-Disposition: attachment; filename="report-YYYY-MM-DD.md"` |
| GET `/api/repos/{id}/changelog` | 下载仓库 changelog | `text/markdown`，`Content-Disposition: attachment; filename="<repo>.md"` |

- 日报只包含审核通过的版本；按 `published_at` 在设置时区的日期归组（缺失时用 `fetched_at`）。
- changelog 按发布时间倒序，包含仓库内所有已通过版本。

## 8. 搜索

`GET /api/search?q=&repo_id=&date_from=&date_to=&page=&page_size=`

- `q` 必填（1–200 字符），FTS5 语法按用户输入做安全转义（不直接暴露 MATCH 语法）；
- `date_from`/`date_to` 为 `YYYY-MM-DD`（按设置时区解释，包含边界）；
- 响应：

```json
{
  "items": [
    {
      "release_id": 10,
      "version": "v1.2.0",
      "repo_id": 1,
      "repo_name": "DeepSeek Harness",
      "published_at": "2026-12-16T08:23:14Z",
      "audit_status": "approved",
      "snippet": "……匹配片段……",
      "source_url": "https://github.com/..."
    }
  ],
  "total": 1, "page": 1, "page_size": 20
}
```

索引文本：仓库名、版本号、原文、草稿 Markdown、定稿 Markdown；`snippet` 为纯文本（含省略号），前端按文本展示。

## 9. 运行记录

### Run

```json
{
  "id": 5,
  "repo_id": 1,
  "repo_name": "DeepSeek Harness",
  "trigger": "schedule",
  "status": "success",
  "started_at": "2026-12-17T01:00:00Z",
  "finished_at": "2026-12-17T01:00:05Z",
  "route": "api+git",
  "fetched_count": 30,
  "new_count": 1,
  "deferred_count": 0,
  "error": null,
  "meta": {"deferred_versions": [], "llm_auto_audit": true}
}
```

| 方法 路径 | 说明 |
|---|---|
| GET `/api/runs?repo_id=&status=&trigger=&page=&page_size=` | 分页 `Run[]`，最新在前 |
| GET `/api/runs/{id}` | 单条 `Run` |
| GET `/api/runs/summary` | 运行、审核任务与全部任务统计概览（`runs` + `audit_jobs` + `jobs`） |

`status` ∈ `success|partial|error|unchanged`；`trigger` ∈ `schedule|manual|backfill`。

`GET /api/runs/summary` 响应：

```json
{
  "runs": {
    "total": 120, "success": 98, "partial": 9, "error": 7, "unchanged": 6, "last_24h": 14
  },
  "audit_jobs": {
    "total": 240, "queued": 2, "running": 1, "done": 225, "failed": 12, "failed_last_24h": 3
  },
  "jobs": {
    "total": 860, "queued": 1, "running": 1, "done": 840, "failed": 18, "failed_last_24h": 5,
    "by_kind": {
      "fetch_repo": 380, "audit_release": 240, "release_packages": 120,
      "repo_about": 80, "repo_about_refresh": 40
    }
  }
}
```

`runs` 统计全部抓取/回填运行记录（`last_24h` 按 `started_at` 近 24 小时）；`audit_jobs` 仅统计审核任务（kind=`audit_release`）；`jobs` 统计全部后台任务（抓取、审核、安装包、简介翻译/刷新），`failed_last_24h` 按 `updated_at` 近 24 小时，`by_kind` 为各任务类型总数。

### 审核任务记录（`GET /api/audit-jobs`）

抓取运行记录（`runs`）不包含审核任务；审核任务（kind=`audit_release` 的 job）通过本接口查询：

| 方法 路径 | 说明 |
|---|---|
| GET `/api/audit-jobs?release_id=&repo_id=&status=&page=&page_size=` | 分页审核任务，按 `updated_at` 降序（最新更新在前） |
| GET `/api/audit-jobs/{id}` | 单条审核任务详情，额外返回 `kind`、`priority` 与 `payload`；不存在或非审核任务返回 404 `NOT_FOUND` |

`status` ∈ `queued|running|done|failed`。条目示例：

```json
{
  "id": 229,
  "release_id": 24,
  "version": "v0.12.0",
  "repo_id": 3,
  "repo_name": "Arke",
  "trigger": "auto_retry",
  "status": "running",
  "attempts": 3,
  "last_error": "LLM 输出校验失败：模型输出 JSON 解析失败：Invalid \\escape: ...",
  "available_at": null,
  "leased_until": "2026-12-20T15:33:20Z",
  "created_at": "2026-12-20T15:17:50Z",
  "updated_at": "2026-12-20T15:23:20Z"
}
```

版本详情页和 `/runs` 页面均展示审核任务记录；版本详情页会对进行中（`queued`/`running`）的任务给出提示。
`/runs/jobs/{id}` 使用 `GET /api/jobs/{id}` 展示完整错误与任务载荷。

### 全部后台任务记录（`GET /api/jobs`）

覆盖全部任务类型（不限于审核任务），供 `/runs/records`「全部记录」页使用：

| 方法 路径 | 说明 |
|---|---|
| GET `/api/jobs?kind=&status=&repo_id=&page=&page_size=` | 分页全部任务，按 `updated_at` 降序；`page_size` 最大 100 |
| GET `/api/jobs/{id}` | 单个任务完整详情（含 `payload`）；不存在返回 404 `NOT_FOUND` |

- `kind` ∈ `fetch_repo|audit_release|release_packages|repo_about|repo_about_refresh`；`status` ∈ `queued|running|done|failed`；`kind`/`status` 非法返回 422。
- `repo_id` 按任务载荷解析后的仓库筛选（抓取、简介任务按载荷 `repo_id`；审核/安装包任务按关联 release 所属仓库）。
- 列表项字段：`id`、`kind`、`repo_id`、`repo_name`、`release_id`、`version`、`trigger`、`status`、`attempts`、`priority`、`last_error`、`available_at`、`leased_until`、`created_at`、`updated_at`；详情额外返回 `payload`。
- `trigger` 表示触发方式：抓取/简介任务为 `schedule|manual|backfill`，审核/安装包任务为 `auto|backfill|reaudit|auto_retry`。

## 10. 全局状态

`GET /api/status`

```json
{
  "version": "0.2.0",
  "server_time": "2026-12-17T01:30:00Z",
  "scheduler": {
    "enabled": true,
    "running": true,
    "last_tick_at": "2026-12-17T01:29:58Z",
    "poll_seconds": 5,
    "active_fetch": 1,
    "active_llm": 0,
    "queue": {"queued": 2, "running": 1, "queued_fetch": 1, "queued_llm": 1, "failed_last_24h": 0},
    "last_error": null
  },
  "counts": {
    "repos": 3, "enabled_repos": 3, "releases": 120,
    "pending_reviews": 4, "draft_audits": 3, "failed_audits": 1, "approved": 100,
    "next_check_at": "2026-12-17T01:45:00Z"
  },
  "github": {"configured": true, "connected": true, "login": "zsrs2577"},
  "llm": {"configured": true, "model": "deepseek-chat"},
  "recent_runs": [ /* 最近 5 条 Run */ ]
}
```

- `pending_reviews` = draft + failed 审核数。
- 未启用调度器时 `scheduler.running` 为 false、`queue` 仍可反映手动任务。

## 11. 审计日志

`GET /api/audit-log?page=&page_size=&action=&result=`

```json
{
  "items": [
    {
      "id": 1,
      "ts": "2026-12-17T01:25:00Z",
      "session_id": "hash-prefix-or-null",
      "ip": "203.0.113.10",
      "action": "settings.update",
      "target": "llm_api_key",
      "detail": {"keys": ["llm_api_key"]},
      "result": "success"
    }
  ],
  "total": 1, "page": 1, "page_size": 20
}
```

`result` ∈ `success|failure`；敏感值不写入 `detail`。

## 12. 健康检查

`GET /healthz`（无需登录）：`{"status":"ok","version":"0.2.0"}`。容器/外部反代用它探活。

## 13. 静态资源与 SPA

- 除 `/api/*`、`/healthz` 外，非 API 的 GET 请求由前端 SPA 接管：存在静态文件则返回文件，否则返回 `frontend/dist/index.html`。
- 未匹配的 `/api/*` 返回 JSON 404（`NOT_FOUND`），不会被 SPA 吞掉。
- 应用中间件设置安全响应头（CSP、X-Content-Type-Options、Referrer-Policy、X-Frame-Options、Permissions-Policy 等）。
- 不使用 SSE；前端轮询 `/api/status`（15–30 秒）。

## 14. 实现约定（前后端共同遵守）

- 请求体/响应字段使用 snake_case；
- Pydantic 校验错误统一包装为 `VALIDATION_ERROR`；
- 所有 SQL 通过参数化查询；FTS 查询转义用户输入；
- 时间存 UTC，前端按浏览器时区或设置时区展示；
- 列表接口提供稳定排序；
- 写接口建议幂等（重复提交同一操作不产生重复数据/任务）。
