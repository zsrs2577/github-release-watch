# GitHub Release Watch · 项目初期说明

> 版本：v0.1（设计定稿）
> 更新日期：2026-12-16
> 状态：设计完成，待进入阶段 0 实现

---

## 1. 项目概述

**GitHub Release Watch** 是一个单管理员自用的「GitHub 项目版本监控 + 中文审核整理」Web 服务。它持续检查指定仓库的新版本，抓取完整的发布说明原文，由大模型逐条审核并整理成中文核心变更，再经过人工复核后沉淀为可搜索的版本日志与每日报告。

### 1.1 目标

- 监控任意 GitHub 仓库的版本发布（Releases / tags / CHANGELOG），**保证版本完整**（不只依赖 Atom 的最近 10 条）。
- 用大模型把冗长的发布说明整理成**只保留核心变更的中文摘要**，剔除安装命令、致谢、宣传语等噪声。
- 提供网页端：查看版本时间线、原文对照、审核通过 / 编辑、搜索、每日报告、运行状态与设置。
- 纯自用：密码 + TOTP 双因素登录，所有数据与密钥由后端集中处理，前端只拿允许暴露的字段。

### 1.2 非目标

- 多用户 / RBAC / 注册 / 团队协作。
- 云端控制面 + 本地 runner 与密钥下发。
- 本地模型推理（LLM 全部走外部 API）。
- 对外提供公共 API、Webhook 出站订阅。
- 原生移动端 App。

### 1.3 与现有脚本版（release-watch）的关系

现有 `文档/DayWork/release-watch` 是定时任务驱动的脚本版，已稳定运行并积累了大量数据（`state.json`、`changelogs/*.md`、`reports/*.md`、`raw/`）。本服务化版本：

- 继承其抓取完整性策略、审核硬规则、Markdown 产物格式。
- 将状态与配置迁入 SQLite，产物仍可导出为 Markdown。
- 阶段 0 可直接导入现有数据作为只读展示；服务稳定后再停用旧定时任务，避免双写。

---

## 2. 已确认的关键决策

| 项 | 决定 |
|---|---|
| 使用范围 | 纯自用，单管理员；无注册、无多租户 |
| 入口 | 自建 OpenResty 反向代理，绑定域名并开放 443（TLS） |
| 后端 | Python 3.12 + FastAPI，所有抓取 / LLM / 密钥处理都在服务端 |
| 前端 | Vue 3 + Vite + TypeScript，只调用 `/api/*`；不直连 GitHub / LLM |
| 登录 | **密码（环境变量）+ TOTP** 双因素；首次登录需两者；成功后服务端会话 cookie，同浏览器后续免登录 |
| TOTP 密钥 | 容器内首次启动生成，存放 `/data/totp_secret`（持久卷，宿主可见），0600；不打印到日志；通过 `docker exec` CLI 查看 |
| 敏感操作 | **强制再次输入当前有效 TOTP**（服务端 `elevated_until` 5 分钟窗口） |
| 密钥 | LLM key 等只存后端（加密字段）；任何 API 不可读出；前端不持有 |
| LLM | 外部 API（OpenAI 兼容优先），不跑本地模型 |
| 存储 | SQLite（WAL）+ `/data` 卷 |
| 审核规则 | 模型逐条阅读判断，禁止关键词过滤；完整版本；版本幂等；不编造原文没有的变更 |

---

## 3. 总体架构

```
Browser (Vue 3 SPA)
   │ HTTPS 443
OpenResty ── 静态资源：Vue dist（try_files）
   │  /api/* → 反代到 app（仅 Docker 内网）
FastAPI (uvicorn, 单 worker, asyncio)
   ├─ API 层：auth / repos / versions / reviews / reports / search / runs / settings
   ├─ 调度器：DB jobs 表 + 租约；每仓库 interval + 抖动
   ├─ 抓取器：git ls-remote（tags）/ Atom / Release HTML / CHANGELOG；proxy→direct 降级
   ├─ 审核器：LLM 审核 + 结构化 JSON 输出 + 重试/降级
   ├─ 报告器：版本日志、每日报告（Markdown / JSON 导出）
   ├─ 密钥管理：AES-GCM 加解密（主密钥来自环境变量或 `/data/master.key`）
   └─ SQLite(WAL) + /data（原文、totp_secret、导出）
出站：github.com、LLM API、可配置出站代理（如 192.168.4.5:7897）
```

设计要点：

- **前后端分离**：Vue 只消费受控 API；后端是唯一数据源与唯一出站方。
- **app 不发布端口**：只通过 Docker 内网被 OpenResty 访问。
- **单进程**：调度器在 app 进程内，避免重复调度；抓取与 LLM 调用以 asyncio 并发。
- **无变化不写**：版本号作为幂等键；无新版本的运行只记录一条 `unchanged` 运行日志。

---

## 4. 技术栈

**后端**

- FastAPI + Uvicorn + Pydantic v2
- SQLAlchemy 2.x + SQLite（WAL）；简单迁移脚本（`app/cli.py migrate`）
- `httpx`（出站请求）、`lxml` / `BeautifulSoup`（HTML 解析）
- `pyotp`（TOTP）、`argon2-cffi`（密码哈希）、`cryptography`（AES-GCM）
- `subprocess` 调用 `git ls-remote`（参数数组，不拼 shell）
- APScheduler 或自写调度循环（推荐自写：DB jobs + 租约，便于恢复）
- `logging` + 脱敏过滤器

**前端**

- Vue 3 + Vite + TypeScript
- vue-router、Pinia（仅存会话信息与 CSRF token）
- Markdown：`markdown-it`（或 `marked`）+ `DOMPurify`
- UI 库可选（Naive UI / Element Plus）
- dayjs

**反代与部署**

- OpenResty（TLS、HSTS、限速、安全头、静态资源、反代）
- Docker Compose：`openresty` + `app`
- 证书：acme.sh / 云厂商 / 已有证书，自动续期

**测试**

- pytest + httpx TestClient
- 关键不变量测试：密钥不外泄、TOTP 重放拒绝、版本幂等、敏感接口必须有 elevate

---

## 5. 目录结构

```
github-release-watch/
├─ backend/
│  ├─ app/
│  │  ├─ main.py                 # 创建 app、生命周期（建库/生成 TOTP/启动调度）
│  │  ├─ cli.py                  # totp show|reset、password-hash、import-legacy、export、migrate
│  │  ├─ api/                    # auth.py repos.py versions.py reviews.py reports.py search.py runs.py settings.py
│  │  ├─ core/                   # config.py security.py sessions.py csrf.py rate_limit.py logging.py
│  │  ├─ db/                     # engine.py models.py migrations/
│  │  ├─ services/               # scheduler.py fetcher.py audit.py llm.py reporter.py secrets.py importer.py
│  │  └─ schemas/                # Pydantic DTO（白名单）
│  ├─ tests/
│  └─ pyproject.toml
├─ frontend/
│  ├─ src/{main.ts, router/, stores/, api/, views/, components/, styles/}
│  ├─ vite.config.ts  package.json
├─ deploy/
│  ├─ docker-compose.yml  app.Dockerfile  openresty/  env.example
└─ docs/
   ├─ PROJECT_INIT.md            # 本文档
   └─ DESIGN.md                  # 后续细化设计（可选）
```

---

## 6. 认证、会话与敏感操作

### 6.1 凭据来源

- **密码**：`APP_PASSWORD`（明文，启动时 Argon2 哈希到内存）或 `APP_PASSWORD_HASH`（推荐，直接使用哈希）。为空或过短拒绝启动；不写日志、不回显、不入库。
- **TOTP 密钥**：`/data/totp_secret`（文件权限 0600，位于映射到宿主的持久卷）。首启不存在时生成随机 Base32 密钥（≥20 字节），**不打印到日志**，只记录「TOTP 已初始化，请运行 CLI 查看」。支持 CLI 重置后热加载。

CLI（在宿主机执行）：

```bash
docker exec -it release-watch-app python -m app.cli totp show      # 显示密钥与 otpauth:// URI
docker exec -it release-watch-app python -m app.cli totp reset     # 生成新密钥并撤销所有会话
docker exec -it release-watch-app python -m app.cli password-hash  # 生成 Argon2 哈希
```

> 说明：TOTP 密钥填进 Bitwarden 的 TOTP 字段后可一键自动填入 6 位验证码。密钥不是一次性的，一次性的是每 30 秒变化的验证码。

### 6.2 登录流程

`POST /api/auth/login {password, totp}`：

1. 限速检查（OpenResty `limit_req` + 后端计数）。
2. Argon2 校验密码。
3. `pyotp` 校验 TOTP（允许 ±1 个 30 秒时间步），并校验 `auth_state.totp_last_used_step` 未使用过该时间步（防重放），成功后更新。
4. 签发会话：32 字节随机 token，数据库只存 `sha256(token)`；写入 cookie `rw_session`：`HttpOnly; Secure; SameSite=Lax; Path=/`。
5. 登录成功即设置 `elevated_until = now + APP_ELEVATE_MINUTES`（默认 5 分钟）。
6. 响应返回 `csrf_token`（存于会话行，前端放内存即可）。
7. 失败统一返回「登录失败」，不区分密码错 / TOTP 错；记录审计日志（IP、UA、结果）。

### 6.3 会话策略

- `expires_at` 滑动续期（活跃则延至 30 天），`absolute_expires_at` 上限 90 天。
- `POST /api/auth/logout` 撤销当前会话；`POST /api/auth/logout-all` 撤销全部（需 elevate）。
- 启动时比较当前密码哈希指纹，若与上次不同则撤销全部会话。
- 会话 cookie 只存 token，不存任何用户信息。

### 6.4 敏感操作二次验证（elevate）

- 接口：`POST /api/auth/elevate {totp}`。校验 TOTP（同样防重放）成功后，令当前会话 `elevated_until = now + 5min`。
- 敏感接口通过统一依赖 `require_elevated` 检查，过期返回：

```json
{"error": {"code": "ELEVATE_REQUIRED", "message": "需要重新验证 TOTP"}}
```

- 前端拦截该错误，弹出 TOTP 输入框，成功后重试原请求。
- **需要 elevate 的操作**：
  - 写入 / 删除 LLM 密钥、测试 LLM、修改通知凭据、修改出站代理
  - 删除仓库、backfill（回填 / 重抓正文）、批量审核操作、批量重审
  - 导出全量数据、`logout-all`
- **不需要 elevate**：浏览、搜索、单版本编辑 / 通过 / 驳回、单仓库手动检查。
- TOTP 重置 / 密码变更只通过宿主 CLI，不提供 HTTP API；重置会撤销全部会话。

### 6.5 CSRF 与限速

- 除登录和静态资源外，所有状态变更接口要求 `X-CSRF-Token` 与当前会话中的 CSRF token 一致。
- 登录接口在 OpenResty 和 FastAPI 两处限速，失败指数退避。
- 统一失败文案，不泄露「密码正确但 TOTP 错误」之类的差异信息。

---

## 7. 数据模型（SQLite）

| 表 | 关键字段 |
|---|---|
| `repos` | id, name, url UNIQUE, owner, repo, channel(stable/any), baseline_entries(默认10), interval_minutes(默认240), source_strategy(auto/releases/tags/changelog), proxy_mode(inherit/proxy/direct), enabled, last_version, last_checked_at, last_success_at, next_check_at, created_at, updated_at |
| `releases` | id, repo_id FK, version, published_at, is_prerelease, source_url, raw_body, raw_hash, body_source(atom/html/changelog/none), is_baseline, fetched_at；`UNIQUE(repo_id, version)`；索引 `(repo_id, published_at desc)` |
| `audits` | id, release_id UNIQUE FK, prompt_version, model, draft_json, draft_md, final_md, status(draft/approved/rejected/failed), confidence, tokens_in, tokens_out, cost_usd, reviewed_at, created_at, updated_at |
| `runs` | id, repo_id, trigger(schedule/manual/backfill), started_at, finished_at, status(success/partial/error/unchanged), route, fetched_count, new_count, deferred_count, error, meta_json |
| `jobs` | id, kind(fetch_repo/audit_release/report), payload_json, status(queued/running/done/failed), attempts, available_at, leased_until, last_error, created_at, updated_at |
| `sessions` | id(token hash) PK, created_at, last_seen_at, expires_at, absolute_expires_at, elevated_until, csrf_token, ip, user_agent, revoked_at |
| `auth_state` | id=1, totp_last_used_step, password_fingerprint |
| `secrets` | name PK(llm_api_key/notify_webhook…), ciphertext, nonce, updated_at, last_used_at |
| `settings` | key PK, value_json, updated_at（非密：llm_base_url、llm_model_audit、llm_model_light、auto_audit、github_proxy 等） |
| `audit_log` | id, ts, session_id, ip, action, target, detail_json, result |
| `llm_calls` | id, ts, purpose, release_id, model, prompt_version, prompt_tokens, completion_tokens, cost_usd, duration_ms, status, error |
| `search_fts` | FTS5：repo、version、text（final_md / draft_md / raw 摘要） |

补充约定：

- 版本号是幂等键；同一版本不重复入库。
- 原始正文入库不裁剪（超过上限显式截断并在元数据中标记）。
- 报告可实时生成，也可落表缓存。

---

## 8. 抓取与调度

### 8.1 调度

- 启动恢复：过期的 `running` 任务重新排队（租约 10 分钟，心跳续约）。
- 每仓库维护 `next_check_at`；到点入队 `fetch_repo`；间隔加 ±5% 抖动，避免整点撞车。
- 手动检查立即入队并刷新下次检查时间。
- 每仓库并发 1；全局 fetch 并发 2；LLM 并发 2（可配）；LLM 失败退避重试（3 次）。

### 8.2 版本发现

- `releases`：Atom 取最近 10 条；`git ls-remote --tags --refs` 枚举全部 tag 找缺失版本，保证完整历史。
- `tags`：只有 tag 没有 release body（body 为空，仍记录版本）。
- `changelog`：解析仓库 `CHANGELOG.md`。
- `channel`：`stable` 过滤预发布；`any` 全部保留。
- **首次检查**：取最新 `baseline_entries`（默认 10）个版本入库并标记 `is_baseline`，按配置自动审核。
- **缺口**：缺失版本超过上限（默认 300）时只取最新一段，其余标记 deferred，run 置 `partial`，下次继续。

### 8.3 正文与网络

- 正文获取顺序：Atom content → Release 页面 HTML（提取 `data-test-selector="body-content"` 之类的内容区块）→ 失败标记 `partial/deferred` 下次重试；单次 run 内先重试一轮。
- 每仓库 / 全局代理配置；代理失败切直连并在 run 中记录 route。
- 请求细节：`--http1.1`、超时、User-Agent、1.5 秒重试间隔。
- GitHub API 尽量少用（无 token 时 60 次/小时）；`git ls-remote` 无 API 限制。
- `partial/deferred` 与「第二次重试」机制继承现有实现。

### 8.4 幂等与错误处理

- `UNIQUE(repo_id, version)`；已存在版本不重写。
- 无新版本时 run 记 `unchanged`，不产生任何文件 / 记录变更。
- 单版本正文失败不阻塞其他版本；run 记 partial 与 deferred 列表；首页展示顺延数量。

---

## 9. LLM 审核

### 9.1 触发与输入

- 每个新 release 入队 `audit_release`（`auto_audit` 默认开启）。
- 输入：仓库、版本、发布时间、是否预发布、原文（默认截断 40,000 字符并带截断标记）。
- prompt 版本化管理（如 `prompts/audit_v1.txt`），prompt 版本记入 `audits.prompt_version`。

### 9.2 审核规则（写入系统提示的硬性要求）

- 逐条阅读原文并判断，**禁止用关键词过滤代替判断**。
- 只保留核心变更；剔除：安装 / 下载命令、自动更新说明、致谢与 `@用户名`、Full Changelog 链接、文档导航、宣传语、中英重复段落。
- 输出只用中文（专有名词、参数、命令可保留原文）。
- 不得编造原文没有的变更；不确定时降低 confidence 并交由人工复核。
- 无用户可见变更时返回 `no_user_visible_changes: true`。

### 9.3 结构化输出

```json
{
  "no_user_visible_changes": false,
  "confidence": "high|medium|low",
  "items": [
    {"category": "功能|修复|性能|安全|其他", "text_zh": "……", "evidence": "原文对应片段（可选）"}
  ],
  "notes": ""
}
```

- Pydantic 校验；失败带校验错误信息重试一次；仍失败置 `audits.status=failed`，UI 可手动重试。
- 渲染为 Markdown（最新在上），存入 `audits.draft_md`，`status=draft` 进入复核队列。

### 9.4 复核与产物

- 默认「草稿 → 一键通过」；大版本 / 含安全修复 / 破坏性变更需要强制人工确认（页面标红）。
- `PATCH /api/versions/{id}` 保存编辑后的 `final_md`；`approve` / `reject` 记录审核状态；`reaudit` 重新调用。
- 通过后的版本进入最终版本日志与每日报告；未通过不进入报告。
- 导出格式延续现有习惯：`changelogs/<repo>.md`（全部版本，最新在上）、`reports/YYYY-MM-DD.md`（当天累计报告）。

---

## 10. LLM 通道

- 设置：`llm_base_url`、`llm_model_audit`、`llm_model_light`、`llm_api_key`（加密存储）；兼容 OpenAI Chat Completions 协议，后续可加 Anthropic 适配。
- 调用：异步 job；超时 120s；最大输出约 4k token；temperature 0.2；失败指数退避重试 3 次。
- 预算：每日 token / 费用上限（默认关闭，设置后生效）；超限暂停自动审核并告警，队列保留。
- 缓存：key = `sha256(prompt_version + model + 输入哈希 + schema 版本)`，命中直接复用。
- 安全：release 正文是不可信输入——模型不接工具、无网络、不能修改配置；正文包裹在明确分隔符中；只接受 JSON schema；保留原文以便回查。
- 用量：`llm_calls` 记录模型、token、费用估算、耗时；设置页展示统计。
- 代理：`llm_proxy` 独立于 GitHub 代理配置。

---

## 11. API 一览（前缀 `/api`）

| 方法 路径 | 说明 | 需要 elevate |
|---|---|---|
| POST `/auth/login` | 密码 + TOTP 登录 | 否（限速） |
| POST `/auth/logout` | 退出当前会话 | 否 |
| POST `/auth/logout-all` | 撤销全部会话 | 是 |
| POST `/auth/elevate` | 提交 TOTP，提升 5 分钟 | — |
| GET `/auth/me` | 当前会话、csrf_token、elevated_until | 否 |
| GET `/repos` / POST `/repos` | 列表 / 新增 | 否 |
| GET/PATCH `/repos/{id}` | 详情 / 修改配置 | 否 |
| DELETE `/repos/{id}` | 删除仓库 | 是 |
| POST `/repos/{id}/check` | 立即检查 | 否 |
| POST `/repos/{id}/backfill` | 回填历史 / 重抓正文 | 是 |
| GET `/repos/{id}/versions` | 版本分页 | 否 |
| GET `/versions/{id}` | 原文 + 草稿 + 定稿 + 链接 | 否 |
| PATCH `/versions/{id}` | 保存定稿 / 草稿 | 否 |
| POST `/versions/{id}/approve` \| `/reject` \| `/reaudit` | 单条审核动作 | 否 |
| POST `/reviews/bulk` | 批量通过 / 驳回 / 重审 | 是 |
| GET `/reports`、`/reports/{date}`、`/reports/{date}/download` | 每日报告 | 否 |
| GET `/search?q=&repo=&date_from=&date_to=` | 全文搜索 | 否 |
| GET `/runs`、`/runs/{id}` | 运行记录 | 否 |
| GET `/status` | 全局概览（当前版本、待审数、顺延、下次检查） | 否 |
| GET `/settings` | 非密配置（含 LLM 是否已配置、模型名、代理） | 否 |
| PUT / DELETE `/settings/llm` | 写 / 删 LLM key（写入后只读元数据） | 是 |
| POST `/settings/llm/test` | 用后端 key 试调用 | 是 |
| PUT `/settings/outbound`、`/settings/notify` | 代理 / 通知（含凭据） | 是 |
| GET `/audit-log` | 审计日志分页 | 否 |

通用约定：

- 错误格式：`{"error": {"code": "...", "message": "..."}}`。
- GET 数据响应 `Cache-Control: no-store`。
- 状态变更接口必须带 `X-CSRF-Token`。
- DTO 白名单序列化，任何响应不得包含密钥（有自动化测试覆盖）。
- 服务端明确不提供：通用 URL 抓取 / 代理接口、任意文件读取、可执行 shell、配置对象直出。

---

## 12. 前端（Vue 3）

### 12.1 页面

- `/login`：密码 + TOTP 登录；限速与失败提示。
- `/` 总览：每仓库卡片（当前版本、上次检查、下次检查、状态、待审数）、今日新增、最近运行、快捷「检查」。
- `/repos`：仓库管理（新增 / 编辑 / 停用 / 删除、channel、baseline、间隔、代理模式）。
- `/repos/:id`：版本时间线 + 状态筛选 + 手动检查 / 回填。
- `/review`：待审队列，支持批量通过。
- `/versions/:id`：原文与中文草稿对照，编辑、通过、驳回、重审；显示置信度与证据。
- `/reports`、`/reports/:date`：每日报告；下载 Markdown。
- `/search`：全文搜索。
- `/runs`：运行记录、失败原因、顺延数量。
- `/settings`：LLM（只写式表单）、代理、通知、会话信息、退出所有会话、审计日志入口。

### 12.2 交互约定

- 启动 `GET /api/auth/me`；401 → `/login`。
- API 客户端：`credentials: 'include'`，自动附带 `X-CSRF-Token`；遇到 `ELEVATE_REQUIRED` 弹 TOTP 模态，`POST /auth/elevate` 后重试原请求。
- 不在 localStorage 存 token / 密钥；Pinia 只存会话信息与 CSRF。
- Markdown 统一走 `MarkdownView.vue`（DOMPurify 消毒，限制外链图片加载）。
- 列表页轮询 `/api/status`（15–30s）即可，无需 SSE。
- 构建产物 `dist/` 由 OpenResty 托管；开发时 Vite proxy 到后端。

---

## 13. 部署与运维

### 13.1 Docker Compose（参考）

```yaml
services:
  app:
    build: ./backend
    environment:
      APP_PASSWORD: "${APP_PASSWORD}"        # 或 APP_PASSWORD_HASH
      APP_MASTER_KEY: "${APP_MASTER_KEY}"    # base64 32 字节，用于加密 LLM key
      APP_SESSION_DAYS: "30"
      APP_SESSION_MAX_DAYS: "90"
      APP_ELEVATE_MINUTES: "5"
      APP_TZ: "Asia/Shanghai"
      APP_TOTP_FILE: "/data/totp_secret"
    volumes:
      - ./data:/data
    expose: ["8000"]
    user: "10001:10001"
    read_only: true
    tmpfs: ["/tmp"]
    security_opt: ["no-new-privileges:true"]
    restart: unless-stopped

  openresty:
    image: openresty/openresty:1.27-alpine
    ports: ["80:80", "443:443"]
    volumes:
      - ./openresty:/etc/nginx/conf.d:ro
      - ./certs:/etc/nginx/certs:ro
      - ./frontend/dist:/usr/share/nginx/html:ro
    depends_on: [app]
    restart: unless-stopped
```

### 13.2 OpenResty 配置要点

```nginx
limit_req_zone $binary_remote_addr zone=login:10m rate=5r/m;
limit_req_zone $binary_remote_addr zone=api:10m  rate=30r/s;

server {
  listen 443 ssl http2;
  server_name monitor.example.com;
  ssl_certificate     /etc/nginx/certs/fullchain.pem;
  ssl_certificate_key /etc/nginx/certs/privkey.pem;
  ssl_protocols TLSv1.2 TLSv1.3;
  add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
  add_header X-Content-Type-Options nosniff always;
  add_header Referrer-Policy strict-origin-when-cross-origin always;
  add_header X-Frame-Options DENY always;
  add_header Content-Security-Policy "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'" always;
  client_max_body_size 4m;

  root /usr/share/nginx/html;
  location / { try_files $uri /index.html; }
  location /api/ {
    limit_req zone=api burst=60 nodelay;
    proxy_pass http://app:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 60s;
  }
  location = /api/auth/login {
    limit_req zone=login burst=3 nodelay;
    proxy_pass http://app:8000;
  }
  location = /healthz { proxy_pass http://app:8000; access_log off; }
}

server {
  listen 80;
  server_name monitor.example.com;
  return 301 https://$host$request_uri;
}
```

- 生产环境关闭 FastAPI 的 `/docs`、`/redoc`、`/openapi.json`。
- `set_real_ip_from` 只信任自家前置；访问日志不记录敏感 query（本设计密钥只放 POST body）。
- 应用容器不发布端口。

### 13.3 初始化

1. 写入环境变量：`APP_PASSWORD`（或 `APP_PASSWORD_HASH`）、`APP_MASTER_KEY`（`openssl rand -base64 32`）。
2. `docker compose up -d`。
3. 首次启动日志只提示「TOTP 已初始化，请运行 CLI 查看」。
4. 执行 `docker exec -it release-watch-app python -m app.cli totp show` 取得密钥，填入 Bitwarden。
5. 打开站点登录；按需导入旧数据：`python -m app.cli import-legacy /path/to/release-watch`。

### 13.4 备份与升级

- 备份 `/data`（SQLite、`totp_secret`、导出文件）与 `env`（或 `master.key`），加密保存。
- 升级流程：备份 → 拉镜像 → `python -m app.cli migrate` → `/healthz` 与登录冒烟测试。
- 恢复演练至少做一次。

### 13.5 健康检查

`GET /healthz` 返回 `{"status":"ok"}`，无敏感信息。

---

## 14. 安全设计清单

- 认证：密码 Argon2 哈希、TOTP 防重放、登录限速与退避、统一失败提示、会话轮换、绝对 / 空闲过期、`logout-all`。
- 授权：除 `/api/auth/login`、`/healthz` 外全部需要会话；敏感接口需 `elevated_until`；无注册入口。
- 秘密：仅后端；DB 加密；写 / 删 / 状态三态接口；日志脱敏；响应扫描测试；主密钥不进镜像 / DB。
- 输入：仓库 URL 仅接受 `https://github.com/<owner>/<repo>`；tag 名格式校验；LLM `base_url` 仅管理员可改且校验 https / 非内网；所有出站有超时与大小限制；禁止重定向到内网（SSRF）。
- 输出：Markdown 消毒（防 XSS）；CSP；release 中的远程图片默认不加载。
- 外部内容：提示注入隔离（无工具、无网络、schema 校验、原文对照）。
- 基础设施：最小权限容器、只读根文件系统、`no-new-privileges`、依赖锁定、定期安全更新。
- 审计：登录 / 失败、elevate、敏感操作、LLM 调用、抓取 run。

---

## 15. 容量与性能

- 现有量级：3–5 仓库、约 1,500+ 版本；每天最多约 100 个版本；SQLite 完全足够（MB 级）。
- 抓取：`git ls-remote` 一次约 1 秒；Atom / HTML 串行 + 重试；建议每仓库 4 小时、错峰。
- LLM：外部 API 为主，服务端 CPU 压力低；每版本 1 次调用，长发布按字符截断。
- 单进程 asyncio；DB 写少；备份秒级。

---

## 16. 实施阶段与验收

### 阶段 0（基础 + 只读）

- compose + OpenResty 配置 + FastAPI 骨架 + 双因素登录 + CLI `totp show` + 会话 / CSRF / elevate。
- 导入现有 release-watch 数据，提供只读时间线、报告、搜索页面。
- 验收：公网域名 HTTPS 可访问；无密码 + TOTP 进不去；同浏览器免登录；TOTP reset 后旧码失效且会话撤销；现有历史全部可浏览。

### 阶段 1（服务化核心）

- repos 管理、调度器、抓取流水线（tags / Atom / HTML、代理降级、基线 10、partial/deferred）、runs 状态。
- LLM 设置与审核 job、复核队列、approve / reject、Markdown 导出、`/status`。
- 验收：新增仓库自动抓取并生成草稿；无变化不新增记录；抓取失败标记 partial 且下次重试；LLM key 无法通过任何 API 读出；敏感接口无 elevate 一律 403。

### 阶段 2（增强）

- FTS 搜索、审计日志页面、批量操作、导出全量、备份 / 恢复脚本、通知（Telegram / 飞书 / Webhook）。
- 验收：重启后任务 / 会话 / 数据一致；备份可恢复；非法请求 / CSRF / SSRF 测试通过。

---

## 17. 默认配置汇总（可改）

- 会话：30 天 / 绝对 90 天；elevate 窗口 5 分钟。
- 仓库检查间隔：240 分钟 + 抖动；`baseline_entries=10`；`auto_audit=true`。
- 每仓库最大新版本 300（超出 partial/deferred）；正文上限 40,000 字符。
- LLM 审核：模型 `llm_model_audit`，温度 0.2，超时 120s，重试 3 次；每日预算默认关闭，设置后生效。
- 报告日期按 `Asia/Shanghai`。

---

## 18. 待确认事项

1. 域名 / 证书方式（acme.sh、云厂商或已有证书）与站点名。
2. `APP_PASSWORD` 直接放环境变量，还是用 `APP_PASSWORD_HASH`（建议后者，`docker inspect` 不暴露明文）。
3. 旧数据导入口径：历史已审核过的标 `approved`，原文缺失的标 `draft`（建议）。
4. 阶段 2 是否需要通知通道（Telegram / 飞书 / Webhook），以及默认渠道。

---

## 19. 与现有 release-watch 的数据映射

| 现有文件 | 服务化后 | 说明 |
|---|---|---|
| `repos.json` 的 `repos[]` | `repos` 表 | 保留 proxy / fallback_direct / request 等网络配置到 `settings` |
| `state.json` | `repos.last_version` 等 + `releases` | 状态更新到最新版本 |
| `changelogs/*.md` | `audits.final_md` + `releases` | 已审核段落标 `approved`；解析版本号、日期、发布页链接 |
| `reports/*.md` | 可由 `releases` / `audits` 重新生成 | 历史报告可保留为附件 / 只读文本 |
| `raw/` | `releases.raw_body`、`raw_hash` | 原文回填；缺失的标 draft |
| `PROMPT.md` | `prompts/audit_v1.txt` | 审核规则迁入 prompt 版本管理 |

导入命令：`python -m app.cli import-legacy <release-watch 目录>`，导入前备份数据库。

---

## 20. 维护约定

- 设计变更先更新本文档，再改代码。
- prompt 版本化，任何审核规则变更递增 `prompt_version`。
- 数据库结构变更必须通过 `migrations/`，并保证升级可回滚（备份优先）。
- 密钥、TOTP、密码不得出现在日志、错误消息、提交历史与任何 API 响应中。
