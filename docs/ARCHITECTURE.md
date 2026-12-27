# 前后端架构与通用设计（可复刻参考）

> 本文基于 GitHub Release Watch（0.52.x）的实际实现，抽取**可复刻的前后端架构与工程化设计**，
> 用于在另一个项目中快速搭建同类结构。
>
> - **不包含**本项目的业务特性（GitHub 抓取、LLM 审核、日报、搜索、图标、安装包等）——这些按新项目需要替换。
> - 保留的是：分层方式、运行时装配、数据层与迁移、设置系统、任务调度、认证与安全、前端架构、API 约定、
>   部署与 CI、测试与版本管理。
> - 新项目认证按要求改为**用户名 + 密码 + 用户权限分割**，参考 OpenList 的基础账号密码设计，
>   可直接落地的方案见 [§7](#7-认证与权限新项目账号密码--权限分割)。

---

## 1. 架构总览

```text
浏览器（Vue 3 SPA + Naive UI）
   │ HTTP（同源；TLS 由外部 Nginx/Caddy 终止，不属于应用）
   ▼
FastAPI / Uvicorn（单进程、单 worker）
   ├─ 静态托管：frontend/dist（SPA 回退 + 路径穿越防护）
   ├─ API 层：/api/*（认证、用户、设置、业务资源、任务、审计）
   ├─ 后台调度：SQLite jobs 表 + 租约 + 进程内线程池
   ├─ 业务服务层：业务逻辑、出站请求（httpx 等）
   ├─ 安全：会话、CSRF、权限、二次验证（elevate）、限速、审计日志
   └─ 密钥：AES-GCM（主密钥来自环境变量或 /data/master.key）
SQLite（WAL）+ /data（data.sq、master.key、日志、导出）
```

**核心原则**

1. 前端只消费 `/api/*`；后端是唯一数据源与唯一出站方。
2. 调度器在 app 进程内，必须**单进程 / 单 worker**（`python -m app` 或 `--workers 1`）。
3. 应用不处理 HTTPS；公网部署由外部反向代理终止 TLS，应用监听 HTTP。
4. 运行时参数集中在设置表（`settings`），保存后对后端逻辑即时生效；环境变量只作引导或初始种子。
5. 无变化不写业务记录（只记运行/任务记录）；所有列表接口可复现、可筛选、分页。
6. 所有网络 I/O 不得持有数据库写事务（SQLite 写锁教训，见 [§5.3](#53-写锁与事务纪律重要)）。

---

## 2. 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 后端语言 | Python 3.14 | 类型注解 + `from __future__ import annotations` |
| Web 框架 | FastAPI + Uvicorn | 单进程；lifespan 装配运行时与调度器 |
| 校验/序列化 | Pydantic v2 | 请求模型 + 手写 DTO 序列化白名单 |
| ORM/数据库 | SQLAlchemy 2.x + SQLite（WAL） | 连接 PRAGMA：WAL / foreign_keys / busy_timeout / synchronous=NORMAL |
| 出站请求 | httpx（同步） | 超时、重试、代理统一封装 |
| 密码/加密 | argon2-cffi、cryptography（AES-GCM）、pyotp | 密码哈希、密钥加密、TOTP |
| 日志 | 标准库 logging + 脱敏过滤器 | 轮转文件写 `/data/logs`，密钥自动打码 |
| 前端 | Vue 3 + Vite + TypeScript | `vue-tsc --noEmit` 作为构建门禁 |
| UI | Naive UI | 组件库；少量自定义样式 |
| 状态/路由 | Pinia + Vue Router（history 模式） | 懒加载视图、布局嵌套路由 |
| 工具 | dayjs、markdown-it + DOMPurify（按需） | 时间与 Markdown 渲染 |
| 依赖/版本 | uv（`uv.lock`）、npm（`package-lock.json`） | 版本号唯一硬编码源：`backend/pyproject.toml` |
| CI/CD | GitHub Actions → GHCR → `docker compose pull` | 镜像只由 CI 构建，本地/服务器只拉取 |

---

## 3. 目录结构（建议直接沿用）

```text
project/
├─ VERSION.md                    # 版本与变更记录（见 §12）
├─ Dockerfile                    # 多阶段：Node 构建前端 + Python venv + 非 root 运行时
├─ .dockerignore
├─ .github/workflows/ci.yml      # 后端测试、前端检查、镜像构建推送、镜像冒烟
├─ backend/
│  ├─ pyproject.toml / uv.lock   # 版本号唯一硬编码源 + 依赖锁
│  ├─ app/
│  │  ├─ main.py / __main__.py   # FastAPI 装配、静态托管、启动入口
│  │  ├─ cli.py                  # migrate / 管理员密码 / TOTP 等运维命令
│  │  ├─ version.py
│  │  ├─ core/                   # 配置、错误、日志、密码、TOTP、加密、限速、设置规格、时间
│  │  ├─ db/                     # engine.py、models.py、migrations/NNNN_*.py
│  │  ├─ services/               # runtime、settings、auth、jobs、scheduler、业务服务
│  │  ├─ api/                    # 路由、deps（认证/CSRF/权限）、统一错误处理
│  │  ├─ schemas/                # Pydantic 请求模型 + 响应 DTO
│  │  └─ prompts/                # （可选）版本化提示词
│  └─ tests/{unit,integration,regression}/
├─ frontend/
│  ├─ src/
│  │  ├─ api/{client,endpoints,types}.ts
│  │  ├─ stores/{index,session,app,elevate}.ts
│  │  ├─ router/index.ts
│  │  ├─ views/                  # 页面级组件（一个路由一个）
│  │  ├─ components/             # 可复用组件（布局、页头、表单行等）
│  │  ├─ composables/            # useNow 等组合式函数
│  │  ├─ utils/                  # format、labels、settingsFields、feedback
│  │  └─ styles/main.css         # 设计 token + 全局样式
│  ├─ package.json / package-lock.json
│  └─ vite.config.ts
├─ deploy/{docker-compose.yml,env.example,README.md}
├─ docs/{PROJECT_INIT,API,DEVELOPMENT,ARCHITECTURE}.md
└─ data/                         # 本地运行时数据占位（gitignore）
```

**分层规则**：`api/`（路由、依赖、DTO）→ `services/`（业务）→ `db/`（模型/会话）；`core/` 放基础设施；
路由里**不直接写 SQL**，业务逻辑不写在路由里；前端不复制业务规则，只消费 API。

---

## 4. 后端装配与请求生命周期

### 4.1 启动装配（lifespan）

`create_app()` 在 lifespan 中按顺序：

1. 读取 `AppSettings`（环境变量/测试注入）；
2. `build_runtime()`：日志 → 数据目录 → 主密钥 → SQLite 引擎 → 迁移 → 会话工厂；
3. 初始化：环境变量种子设置、初始管理员（用户名/密码哈希）、TOTP 密钥（如需）；
4. 启动 `Scheduler`（可测试时禁用线程）；
5. 关闭时：停止调度器、运行中任务回队、释放引擎。

**运行时对象 `AppRuntime`** 集中持有：`config`、`crypto`、`engine`、`session_factory`、`version`、
`rate_limiter`、`frontend_dist`、`scheduler`；提供 `runtime.session()` 上下文（自动 commit/rollback/close）。
测试通过传入隔离的 `AppSettings`（临时数据目录、mock 传输层）复用同一套装配逻辑。

### 4.2 请求生命周期

```text
HTTP 请求
 → 安全响应头中间件（CSP、X-Content-Type-Options、Referrer-Policy、X-Frame-Options 等）
 → 路由（/api/* 或静态 SPA 回退）
 → 依赖注入：runtime → db Session（每请求一个）→ require_session → require_csrf → require_permission / require_elevate
 → 路由函数：参数校验（Pydantic）→ 调用 service → 返回 DTO（dict/JSONResponse）
 → 异常处理器：AppError / 校验错误 / HTTPException / 未处理异常 → 统一错误 JSON
```

- `/api` 响应默认 `Cache-Control: no-store`；`/healthz` 返回 `{status, version}`。
- 生产环境关闭 OpenAPI 文档（`docs_url=None`、`redoc_url=None`、`openapi_url=None`）。
- 未知 `/api/*` 统一返回 404（不要把未知路径误报成 405）。
- 静态资源回退必须做**路径穿越校验**（`resolve()` 后 `relative_to(dist)`），只返回真实文件，否则回 `index.html`。

### 4.3 统一错误模型

响应体固定为：

```json
{ "error": { "code": "VALIDATION_ERROR", "message": "请求参数校验失败：…", "details": [{ "loc": "field", "message": "…" }] } }
```

| HTTP | code | 场景 |
|---|---|---|
| 401 | `UNAUTHENTICATED` / `INVALID_CREDENTIALS` | 未登录/会话失效；登录失败（统一文案，不区分用户名或密码） |
| 403 | `FORBIDDEN` | 权限不足 |
| 403 | `ELEVATE_REQUIRED` | 敏感操作需要二次验证（前端弹窗后自动重试一次） |
| 403 | `CSRF_INVALID` | CSRF 校验失败（前端刷新会话后自动重试一次） |
| 404 | `NOT_FOUND` | 资源/接口不存在 |
| 409 | `CONFLICT` | 状态冲突（如重复、受保护对象） |
| 422 | `VALIDATION_ERROR` | 请求参数/业务校验失败，`details` 给字段级原因 |
| 429 | `RATE_LIMITED` | 触发限速，带 `Retry-After` |
| 500 | `INTERNAL_ERROR` | 未处理异常（日志记录堆栈，响应不泄露细节） |

约定：业务错误用 `AppError(status, code, message, details?, headers?)` 抛出，由统一处理器包装；
前端 `client.ts` 依赖上述 code 做自动重试与跳转，因此**code 是契约的一部分**。

### 4.4 DTO 与响应约定

- 不直接返回 ORM 对象；由 `schemas/serializers.py` 组装白名单字段。
- 时间统一 ISO 8601（数据库存 UTC；展示按站点时区）；ID 用整数；分页返回
  `{ items, total, page, page_size }`（或项目内统一的等价结构）。
- 布尔字段用 `is_`/`has_` 前缀；错误字段 `error` 与业务字段不混用。
- 列表筛选/分页/排序参数写 URL query，便于分享与前进/后退复现。

---

## 5. 数据层设计

### 5.1 引擎与会话

- SQLite 文件固定在 `<data_dir>/data.sq`；连接 PRAGMA：`journal_mode=WAL`、`foreign_keys=ON`、
  `busy_timeout=30000`、`synchronous=NORMAL`。
- `sessionmaker(autoflush=False, expire_on_commit=False)`；`SessionScope` 自动 commit/rollback/close。
- API 每请求一个 Session；后台任务每个 job 一个 Session。
- 多进程/多 worker 场景请改用 PostgreSQL；SQLite 方案默认单进程。

### 5.2 迁移

- `db/migrations/` 下按序号命名模块（`0001_initial.py`、`0002_…`），每个模块暴露 `VERSION` 与
  `upgrade(conn)`（接收 SQLAlchemy `Connection`）。
- 启动时 `apply_migrations(engine)` 自动执行未应用项，写入 `schema_migrations(version, name, applied_at)`；
  CLI 提供 `migrate` 显式执行并打印结果。
- 约定：迁移只做**加法**（新增表/列/索引）；新列给默认值或允许 NULL；旧数据回填写成迁移的一部分；
  禁止在迁移里依赖应用服务层；每个迁移在测试的临时库上自动跑一遍。

### 5.3 写锁与事务纪律（重要）

SQLite 只有一个写者。本项目踩过的坑：

- **网络请求期间不得持有写事务**：先 `db.flush()`，再 `db.commit()` 释放写锁，然后做 HTTP/git 请求，
  返回后用新的写操作落库。长事务 + 出站请求会与调度线程/其他请求互相等待，表现为接口卡死。
- 后台任务与请求线程共享同一数据库时，所有写操作尽量短小；批量更新用 `flush()`，避免每行一次 commit。
- 写冲突交给 `busy_timeout` 与重试；不要在应用层用长 `sleep` 等待锁。

### 5.4 通用表（新项目可直接复用）

| 表 | 关键字段 | 用途 |
|---|---|---|
| `settings` | `key` PK、`value_json`、`updated_at` | 运行时设置（非密钥） |
| `secrets` | `name` PK、`ciphertext`、`nonce`、`meta_json`、`updated_at`、`last_used_at` | AES-GCM 加密的敏感值 |
| `sessions` | `id`(token 哈希) PK、`user_id`、`created_at`、`last_seen_at`、`expires_at`、`absolute_expires_at`、`elevated_until`、`csrf_token`、`ip`、`user_agent`、`revoked_at` | 服务端会话（可即时吊销） |
| `users` | 见 §7 | 多用户账号与权限 |
| `auth_state` | 单行：`totp_last_used_step`、`password_fingerprint` 等 | 全局认证状态/防重放 |
| `audit_log` | `ts`、`session_id`、`ip`、`action`、`target`、`detail_json`、`result` | 操作审计（索引 `ts`、`action`） |
| `jobs` | `kind`、`payload_json`、`status`、`priority`、`dedupe_key`、`attempts`、`available_at`、`leased_until`、`last_error`、时间戳 | 持久化任务队列（见 §8） |
| 业务表 | 按项目设计 | 建议：`(owner_id, …)` 唯一约束、`created_at/updated_at`、必要时 JSON 扩展字段 |

通用约定：UTC 时间；外键开启；唯一约束做幂等兜底；JSON 列存灵活扩展（payload/meta/detail）；
必要时使用 FTS5 虚表做全文检索（本项目做法，新项目按需）。

### 5.5 数据目录与权限

`/data` 下：`data.sq`（+ `-wal`/`-shm`）、`master.key`、`logs/`、导出文件等。敏感文件 0600；
容器以非 root（UID 10001）运行，`/data` 为持久卷；named volume 默认属主 root 时需先 chown 10001:10001。

---

## 6. 配置与设置系统（通用设计）

### 6.1 两层配置

| 层 | 载体 | 用途 |
|---|---|---|
| 引导配置 `AppSettings` | 环境变量 / 测试注入 | 监听地址、数据目录、主密钥、初始管理员、日志级别、上游地址等启动期参数 |
| 运行时设置 `settings` 表 | 设置页 / API | 会话时长、限速、业务参数等可在线调整的参数 |

环境变量 `APP_<SETTING_KEY>` 仅作为数据库缺失时的**初始种子**，不覆盖已保存的数据库值。
敏感设置（如外部服务密钥）不落 `settings`，落 `secrets`（AES-GCM 加密，主密钥来自 `APP_MASTER_KEY` 或
`<data>/master.key`，0600）。

### 6.2 设置规格单一来源

```python
@dataclass(frozen=True)
class SettingSpec:
    key: str
    kind: str          # int / float / bool / str / enum / url / json / ...
    default: Any
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] | None = None
    sensitive: bool = False   # 修改需要二次验证（elevate）
    secret: bool = False      # 值加密存储、接口只返回是否已配置

SETTING_SPECS: dict[str, SettingSpec]  # 所有键的唯一权威定义
```

- 更新接口接受任意子集：未知键直接 422；逐键校验类型/范围/枚举；一次性汇总字段级错误。
- 密钥字段语义：**省略 = 不变，`null` = 清除，非空字符串 = 写入**；空字符串视为错误。
- 响应返回 `{ values, defaults, secrets(configured 布尔), sensitive_keys, meta }`，**不返回明文密钥**。
- 敏感键（`sensitive`）的修改需要 `require_elevate`；前端在保存时遇到 `ELEVATE_REQUIRED` 自动弹二次验证并重试。
- 读取统一走 `get_effective_values(db)`（DB 值 → 默认值），业务代码不直接读环境变量。

### 6.3 前端设置页（声明式）

前端维护一份**仅用于渲染**的字段定义（`utils/settingsFields.ts`）：分组 + 字段（key、label、control、
min/max/step/unit、description、options）。控件类型包括 number / select / switch / text / 自定义编辑器。
后端仍是校验与默认值的权威；前端字段定义与后端规格的一致性由测试兜底（例如断言设置键数量、默认值）。
设置页右侧可加吸顶目录（滚动高亮 + 点击跳转），长按/延迟折叠等交互细节属于可选增强。

---

## 7. 认证与权限（新项目：账号密码 + 权限分割）

> 新项目要求：**用户名 + 密码登录**，并做**用户权限分割**。下面方案保留本项目已验证的会话/CSRF/限速/
> 审计基础设施，账号模型参考 OpenList 的基础设计（用户名密码、角色、权限位、可选 2FA、初始管理员随机密码、
> 登录限速、改密使旧令牌失效）。

### 7.1 本项目的认证基线（可复用部分）

- 服务端会话：随机 token 放 `HttpOnly; SameSite=Lax; Secure(按配置)` Cookie；数据库只存 token 的 SHA-256；
  支持滑动过期（`session_days`）+ 绝对过期（`session_max_days`）。
- CSRF：每个会话生成随机 `csrf_token`，写请求必须带 `X-CSRF-Token` 头；前端仅存内存、不写 localStorage。
- 二次验证（elevate）：敏感操作需要 `elevated_until` 有效；`POST /api/auth/elevate` 用 TOTP 延长。
  前端 `client.ts` 收到 `ELEVATE_REQUIRED` 时弹全局模态，成功后自动重试原请求一次。
- 登录限速：按 IP 滑动窗口（`login_max_attempts` / `login_window_seconds`），超限返回 429 + `Retry-After`。
- 密码哈希：Argon2id；初始密码可来自环境变量（明文/哈希）或首次启动自动生成（写 0600 文件并只输出一次）。
- 会话吊销：改密、重置 TOTP、禁用账号时撤销全部/该用户会话；`logout-all` 需 elevate。
- 审计：登录成功/失败、elevate、登出、改密、用户/权限变更写入 `audit_log`。
- 安全响应头 + 统一错误文案（登录失败不区分用户名/密码）。

### 7.2 新项目的账号与角色模型

建议单角色 + 权限位（简单清晰，够用；复杂项目可再扩展多角色）：

```text
users
  id                 INTEGER PK
  username           TEXT UNIQUE NOT NULL      -- 登录名（大小写不敏感存储/比较）
  password_hash      TEXT NOT NULL             -- Argon2id
  role               TEXT NOT NULL DEFAULT 'user'   -- admin / user / guest
  permissions        INTEGER NOT NULL DEFAULT 0     -- 权限位掩码（见下）
  disabled           BOOLEAN NOT NULL DEFAULT 0
  totp_secret        TEXT NULL                 -- AES-GCM 加密；启用 2FA 时写入
  totp_enabled       BOOLEAN NOT NULL DEFAULT 0
  password_changed_at DATETIME NOT NULL        -- 改密时间，用于使旧会话失效
  created_at / updated_at / last_login_at
  -- 可选：owner 范围隔离字段（如 base_path / tenant_id / project_id）
```

**角色语义**

| 角色 | 说明 |
|---|---|
| `admin` | 全部权限；可管理用户/设置；内置管理员（id=1）不可删除、不可禁用、不可降级 |
| `user` | 普通账号：按 `permissions` 位授权（最小权限原则） |
| `guest` | 可选：无密码/只读账号，仅 `VIEW` 权限（若新项目不需要共享只读，可去掉） |

**权限位（示例，按新项目裁剪）**

```python
PERM_VIEW             = 1 << 0   # 查看数据/页面
PERM_CREATE           = 1 << 1   # 新建资源
PERM_UPDATE           = 1 << 2   # 修改资源
PERM_DELETE           = 1 << 3   # 删除资源
PERM_EXECUTE          = 1 << 4   # 触发任务/执行动作
PERM_MANAGE_SETTINGS  = 1 << 5   # 修改设置
PERM_MANAGE_USERS     = 1 << 6   # 用户管理
PERM_VIEW_AUDIT       = 1 << 7   # 查看审计日志
PERM_SENSITIVE        = 1 << 8   # 敏感操作（导出/重置等）
```

- `admin` 视为拥有全部权限位；普通用户默认 `VIEW | CREATE | UPDATE | EXECUTE`（按项目调整）。
- 后端依赖：`require_permission(PERM_UPDATE)`，**每次请求都从数据库读取当前用户的 role/permissions**，
  不信任令牌里的旧声明——用户被降权、禁用或改密后立即生效（OpenList 相关安全修复也强调了这一点）。
- 前端：登录后拿到 `{ user: { id, username, role, permissions } }`，路由 `meta.permission` 守卫 +
  菜单/按钮 `can(PERM_xxx)` 隐藏；**前端隐藏只是体验，后端必须再校验**。
- 如果新项目存在"用户各自的数据"，在业务表加 `owner_id`（或 `tenant_id`）并在查询里强制过滤；
  管理员可按权限查看全部。可参考 OpenList 的 `base_path` 思路做范围隔离。

### 7.3 登录 / 会话流程

```text
POST /api/auth/login   { username, password, totp? }
  1. 按 IP + 用户名做登录限速（失败计数；超限 429 + Retry-After）
  2. 查用户（不存在时也执行一次假哈希校验，避免时间差枚举）
  3. 禁用账号 → 统一失败（或 403，避免泄露账号状态）
  4. Argon2id 校验密码；启用 2FA 时校验 TOTP（防重放：记录已用时间步）
  5. 创建会话：随机 token（Cookie，HttpOnly/SameSite=Lax/Secure）、DB 存 SHA-256、
     生成 csrf_token、设置 sliding/absolute 过期
  6. 写审计日志；返回 { user, csrf_token, elevated_until }
GET  /api/auth/me          → 当前会话 + 用户 + 权限 + csrf_token（未登录返回 authenticated:false）
POST /api/auth/logout      → 吊销当前会话、清 Cookie
POST /api/auth/logout-all  → 吊销当前用户全部会话（需 elevate）
POST /api/auth/change-password { current_password, new_password }
     → 校验旧密码 → Argon2id 新密码 → 更新 password_changed_at → 吊销其他会话
POST /api/auth/elevate     { totp } 或 { password } → 延长 elevated_until
POST /api/auth/totp/setup / enable / disable   （可选 2FA，需已登录/已 elevate）
```

**会话校验**：`require_session` 读取 Cookie → 哈希查 `sessions` → 检查未吊销、未过期、用户存在且未禁用、
`password_changed_at <= session.created_at`（改密后旧会话失效）→ 滑动续期。**不要**只在 JWT 里信任
role/权限/有效性；若必须用无状态 JWT，也必须每次查库确认用户状态与权限版本（参考 OpenList 社区安全评审
指出的"签发时刻合法 ≠ 当前仍合法"问题）。

**初始管理员**：首次启动自动创建 `admin` + 随机密码（或读环境变量 `ADMIN_USERNAME` / `ADMIN_PASSWORD`）；
随机密码只输出到控制台/写 0600 文件一次，不写日志正文；建议首登后提示修改。生产部署可预置环境变量。

**用户管理 API（仅 admin / `PERM_MANAGE_USERS`）**

```text
GET    /api/users                 列表（不返回哈希/密钥）
POST   /api/users                 创建 { username, password?, role, permissions, disabled? }
PATCH  /api/users/{id}            修改角色/权限/禁用（禁止降级/禁用内置 admin；禁止自降级）
POST   /api/users/{id}/reset-password   管理员重置（返回一次性新密码或要求用户下次改密）
DELETE /api/users/{id}            删除（保护内置 admin；级联处理其会话）
```

### 7.4 安全细节清单

- **密码**：Argon2id（参数可配；登录成功时如参数升级则 rehash）；最小长度建议 ≥ 10，拒绝超长（如 > 256）；
  不在响应/日志/审计 detail 中记录明文密码；重置密码仅展示一次。
- **限速**：登录/改密/elevate 分开计数；按 IP（+ 用户名）滑动窗口；超限 429 + `Retry-After`；
  单进程用内存限速器即可，多进程换 DB/Redis。OpenList 默认是同一 IP 连续失败 6 次封禁 30 分钟，
  本项目是"窗口内失败次数上限"，二者语义不同，按需要选择。
- **会话**：HttpOnly + SameSite=Lax + 按请求 scheme/`trust_proxy_headers` 决定 Secure；token 只存哈希；
  绝对过期兜底；登出/改密/禁用/降级即时吊销或即时生效。
- **CSRF**：仅写请求校验；`X-CSRF-Token` 来自 `/api/auth/me` 或登录响应；前端只放内存。
- **枚举防护**：登录失败统一 `INVALID_CREDENTIALS` 文案；用户不存在也执行假校验；用户管理接口仅管理员可见。
- **2FA（可选）**：TOTP 密钥加密存储；启用需验证一次；防重放记录已用 step；重置需 elevate/管理员操作。
- **敏感操作**：`PERM_SENSITIVE` 或 `sensitive` 设置项 + `elevated_until` 双重约束；前端自动弹模态重试。
- **审计**：登录成功/失败、登出、改密、elevate、用户创建/修改/禁用/重置、权限变更；记录 IP、会话前缀、
  action、target、result，不记录密码/TOTP/密钥。
- **响应**：统一错误；不泄露堆栈/内部路径；安全响应头（CSP、nosniff、Referrer-Policy、X-Frame-Options、
  Permissions-Policy、CORP）。
- **依赖**：锁文件 + 最小依赖；镜像非 root、只读根文件系统、`no-new-privileges`。

### 7.5 与 OpenList 基础设计的对照

| 维度 | OpenList（参考） | 本方案（新项目） |
|---|---|---|
| 登录 | 用户名 + 密码（前端可先做静态哈希再提交），返回 JWT（默认 48h） | 用户名 + 密码；**服务端会话 Cookie**（DB 存哈希），同源 SPA 更简单、可即时吊销 |
| 密码存储 | 加盐二次哈希（静态盐 + 用户盐） | **Argon2id**（现代抗暴力破解） |
| 角色 | admin / general / guest；role 保护内置 admin | admin / user / guest；内置 admin 保护 + 不可自降级 |
| 权限 | `permission` 位掩码 + `base_path` 路径隔离 | 权限位掩码 + 可选 `owner_id`/范围隔离 |
| 2FA | TOTP 可选 | TOTP 可选（加密存储 + 防重放） |
| 登录限速 | 同 IP 连续失败 6 次封禁 30 分钟 | 可配置窗口内失败次数上限（429 + Retry-After） |
| 改密/降权 | 改密使旧 token 失效；权限以 DB 为准 | 改密/禁用/降权即时失效（会话表 + 每请求查库） |
| 初始管理员 | 默认 `admin` + 随机密码（或环境变量） | 同：`admin` + 随机密码/环境变量，只输出一次 |

参考链接：
- OpenList 用户文档（用户名、密码、基本路径、权限、添加用户安全提示）：<https://doc.oplist.org/guide/advanced/user>
- OpenList 认证 API（`/api/auth/login`、`login/hash`、48 小时 JWT）：<https://openlist-migration.official-docs.pages.dev/guide/api/auth.html>
- OpenList 用户管理 API（角色、权限位、`base_path`、`disabled`）：<https://alistgo.com/zh/guide/api/admin/user.html>

> 建议：新项目不要照搬"客户端静态哈希 + 无状态 JWT"的组合；采用 **Argon2id + 服务端会话 + CSRF +
> 每请求查权限**，同时保留 OpenList 的角色/权限位/初始管理员/限速/改密失效等思路。

---

## 8. 任务调度与后台作业（通用）

如果新项目有"耗时任务/定时任务/重试队列"，可直接复用本项目的 DB 队列方案（单进程部署下零额外组件）。

### 8.1 数据模型（`jobs`）

| 字段 | 说明 |
|---|---|
| `kind` | 任务类型（如 fetch / audit / export） |
| `payload_json` | 任务参数（JSON） |
| `status` | `queued` / `running` / `done` / `failed` |
| `priority` | 越大越先（手动 > 回填 > 定时） |
| `dedupe_key` | 去重键：同一 key 的 queued/running 任务最多一个（入队时复用） |
| `attempts` | 已尝试次数 |
| `available_at` | 最早可执行时间（退避用） |
| `leased_until` | 运行租约到期时间（回收僵死任务） |
| `last_error` | 最近错误（单行、脱敏） |
| 时间戳 | `created_at` / `updated_at` |

索引：`(status, available_at)`、`(status, kind)`；如需并发去重唯一性，可加"活跃任务 dedupe 唯一"的迁移实现。

### 8.2 调度器（进程内）

```text
Scheduler（后台线程 + 线程池，可测试直接调 tick()）
  tick():
    1. 按业务规则入队到期任务（如定时扫描）
    2. 回收租约过期（running 且 leased_until < now）的任务 → 回队/失败
    3. 领取任务：queued、available_at <= now，按 priority/时间排序，受每类并发上限约束
       → 置 running、写 leased_until、attempts+1
    4. 提交线程池执行；任务函数使用独立 DB 会话
    5. 成功 → done；可重试错误 → 退避回队；永久错误/耗尽 → failed + 记录错误
```

- 并发池按任务类别拆分（例如抓取池、外部 API 池），并发数从设置实时读取。
- `wake()` 让入队后立即触发一轮 tick；停止时：停止领取新任务、等待在途、把仍 running 的任务回队并
  回退本次 attempts；启动时立即回收上次遗留的 running 任务（单进程假设）。
- 错误分类：`PERMANENT_ERRORS` 直接失败；`RETRYABLE_ERRORS` 按 `job_max_attempts` 退避重试；
  错误文本统一截断/脱敏，写入 `last_error` 与任务/运行记录。
- 去重语义：同 `dedupe_key` 已有 queued/running 时复用（可提升优先级/更新 payload），避免重复执行。

### 8.3 迁移到多进程/多机

- 需要多 worker 时，SQLite 换 PostgreSQL；领取任务用事务 + `SELECT … FOR UPDATE SKIP LOCKED` 或
  外部队列（Redis/Celery/RQ）；租约/心跳机制保留。
- 若新项目不需要后台任务，可整体删掉 `jobs/scheduler`，保留迁移表结构即可。

---

## 9. 前端架构

### 9.1 启动与依赖注入

```ts
// main.ts（要点）
const app = createApp(App)
app.use(pinia)
configureApiClient({
  getCsrfToken: () => session.csrfToken,         // CSRF 只在内存
  refreshSession: async () => { await session.fetchMe() },
  onUnauthorized: () => { session.applyUnauthenticated(); router.replace('/login') },
  onElevateRequired: () => elevate.request(),    // 全局二次验证模态
})
app.use(router)
app.mount('#app')
```

API 客户端不直接 import store，而是通过 `configureApiClient` 注入回调，避免循环依赖，也便于测试。

### 9.2 API 层（`src/api/`）

- `client.ts`：
  - `apiRequest<T>(path, options)`：拼 query、`credentials: 'same-origin'`、写请求自动带 `X-CSRF-Token`；
    解析 `{error:{code,message,details}}` 为 `ApiError`；
  - 特殊码自动处理：`CSRF_INVALID` → 刷新会话后重试一次；`ELEVATE_REQUIRED` → 弹模态成功后重试一次；
    401 → 清理会话并跳登录页（登录/elevate 等调用可 `skipAuthRedirect`）；
  - 204 返回 `undefined`；文件下载单独封装（解析 `Content-Disposition`）；
  - 网络异常统一 `NETWORK_ERROR`；429 解析 `Retry-After`。
- `endpoints.ts`：按资源分组的有类型函数（`authApi.login(...)`、`usersApi.list(...)`…），只做路径/参数映射。
- `types.ts`：与后端 DTO 对齐的 TypeScript 类型（SessionInfo、User、SettingValues、分页结构…）。

### 9.3 状态（Pinia）

- `session`：`loaded / authenticated / csrfToken(内存) / elevatedUntil / totpConfigured / user(新项目)`；
  动作：`fetchMe`（同时刷新 CSRF）、`login`、`logout`、`elevate`、`applyUnauthenticated`。
- `app`：前端版本（构建时注入 `__APP_VERSION__`）、后端版本（`/healthz` 静默拉取）。
- `elevate`：全局唯一二次验证模态的请求队列（返回 Promise<boolean>），供 API 客户端 `onElevateRequired` 调用。
- 约定：**不要**把会话 token/CSRF 写 localStorage；只把纯 UI 偏好（列宽、上次选中的视角等）写本地存储。

### 9.4 路由

- `createWebHistory`；布局路由（`AppLayout`）作为父级，页面为 `children`，全部动态 `import()` 懒加载。
- `meta`：`{ title, public?, permission?, activeMenu? }`；全局守卫：
  1. 首次进入 `session.fetchMe()`；
  2. 非公开页面且未登录 → 跳登录页并带 `redirect` query；
  3. 有 `permission` 的页面检查 `can(permission)`，无权限跳 403/首页；
  4. 登录页在已登录时跳回 `redirect` 或首页；
  5. `scrollBehavior` 回顶部；详情页用 `activeMenu` 让侧栏保持父级高亮。
- 详情页/列表页的筛选、分页、排序、选中视角写 URL query（可分享、可前进后退），不要只放内存。

### 9.5 布局与组件

- 本项目最终采用**纯左侧栏**：侧栏全高（品牌/导航分组/底部状态+版本+退出），内容区只保留各页自身标题
  （`PageHeader`），避免"横向顶栏 + 侧栏"重复显示品牌与页面标题。
- 窄屏（≤960px）：隐藏侧栏，显示细窄移动栏（菜单按钮 + 品牌 + 状态）+ 抽屉导航。
- 组件拆分：`views/` 页面组合；`components/` 可复用（布局、页头、表单行、标签、确认弹窗等）；
  `components/settings/` 放设置页专用组件（字段行、密钥行、目录等）。
- `composables/`：如 `useNow(interval)` 提供定时刷新的当前时间（避免每个组件各自 setInterval）；
  手势/延迟折叠等交互封装成 composable。
- 样式：单一 `styles/main.css`，以 CSS 变量做设计 token（颜色、圆角、阴影、侧栏宽度、断点）；
  `prefers-reduced-motion` 关闭平滑滚动；避免在组件里堆叠全局样式。

### 9.6 构建与开发

- `npm run dev`：Vite 代理 `/api`、`/healthz` 到本地后端（默认 127.0.0.1:8000）。
- `npm run build` = `vue-tsc --noEmit && vite build`（类型错误直接失败，CI 与 Dockerfile 都用它）。
- 生产：后端托管 `frontend/dist`，`FRONTEND_DIST` 可覆盖；`/api`、`/healthz` 由后端处理，其余路径回退 `index.html`。

---

## 10. API 约定（建议固定下来）

- 前缀 `/api`；资源名复数（`/api/users`、`/api/repos`）；动作用子路径（`/move`、`/reset-password`）。
- 方法语义：GET 查询、POST 创建/动作、PUT/PATCH 更新、DELETE 删除；204 表示无响应体。
- 认证：会话 Cookie（HttpOnly）；写请求必须带 `X-CSRF-Token`；敏感操作需 `elevated_until` 或更高权限。
- 错误：统一 `{error:{code,message,details}}`（§4.3）；校验错误 details 为 `[{loc,message}]`。
- 分页：`page`（≥1）、`page_size`（有上限）、返回 `{items,total,page,page_size}`；筛选参数全部走 query。
- 时间：ISO 8601 UTC（`Z`）；展示层按站点时区格式化。
- 响应头：`/api/*` 默认 `Cache-Control: no-store`；静态资源可缓存；生产关闭 `/docs`。
- 幂等/冲突：唯一约束冲突返回 409 `CONFLICT`；重复入队/重复创建走复用或幂等键。
- 接口文档：`docs/API.md` 维护契约表；如新项目对外提供 API，可引入 `/api/v1` 前缀与版本策略。

**新项目起步接口清单（最小集）**

```text
GET  /healthz
GET  /api/auth/me
POST /api/auth/login
POST /api/auth/logout
POST /api/auth/change-password
POST /api/auth/elevate                # 可选
GET  /api/users                       # admin
POST /api/users                       # admin
PATCH/DELETE /api/users/{id}          # admin
POST /api/users/{id}/reset-password   # admin
GET  /api/settings
PUT  /api/settings
GET  /api/jobs | GET /api/jobs/{id}   # 有后台任务时
```

---

## 11. 安全设计清单

- **传输/部署**：应用不处理 TLS；公网必须由反代终止 HTTPS；设置 `trust_proxy_headers` 时只信任可信反代，
  否则 `client_ip`/`cookie_secure` 可被伪造；`cookie_secure` 可设 auto/always/never。
- **响应头**：CSP（`default-src 'self'` 等）、`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`、
  `X-Frame-Options: DENY`、`Permissions-Policy`、`Cross-Origin-Resource-Policy: same-origin`。
- **会话**：token 只存哈希、Cookie HttpOnly/SameSite/Secure、滑动 + 绝对过期、改密/禁用/降权即时失效。
- **CSRF**：写请求必须校验；前端 CSRF 只放内存；`CSRF_INVALID` 自动刷新重试一次。
- **密码**：Argon2id；统一错误文案 + 假校验防枚举；登录/改密/elevate 限速；不记录明文。
- **权限**：后端每个请求查库校验（role + permissions + disabled + 范围）；前端隐藏只是体验。
- **密钥**：`secrets` 表 AES-GCM；主密钥来自环境变量或 `master.key`（0600）；日志脱敏过滤器注册所有密钥；
  API 只返回 `configured` 布尔；设置更新支持"省略=不变 / null=清除"。
- **审计**：认证、用户/权限、敏感设置、关键业务操作写 `audit_log`（IP、会话前缀、action、target、result）。
- **输入/输出**：Pydantic 校验 + 白名单 DTO；静态文件路径穿越防护；未知 `/api` 404；错误不泄露内部细节。
- **出站**：统一 httpx 客户端（超时/重试/代理/限速）；SSRF 防护（如允许配置外部 URL，校验协议与内网地址）；
  错误压成单行、截断、脱敏。
- **依赖/镜像**：锁定依赖；非 root UID 10001；只读根文件系统；`/data` 持久卷 700；`no-new-privileges`；
  镜像只由 CI 构建并推送，本地只 pull。

---

## 12. 部署、CI/CD 与版本管理

### 12.1 镜像（多阶段）

1. `node:24-alpine`：`npm ci` + `npm run build` 产出 `frontend/dist`；
2. `python:3.14-slim` + 固定版本 uv：按 `uv.lock` 安装依赖（`--frozen --no-dev`），安装项目；
3. 运行时：`python:3.14-slim`，复制 venv、后端代码、前端 dist 到 `/app/static`；
   `PYTHONDONTWRITEBYTECODE=1`、`HOME=/tmp`、`APP_DATA_DIR=/data`、`FRONTEND_DIST=/app/static`、
   非 root UID 10001、`ENTRYPOINT/CMD` 用 `python -m app`（单进程，内含调度器）。

### 12.2 Compose 与运行

- `deploy/docker-compose.yml` 只 `image:` 拉取 GHCR 镜像（无 `build:`）；映射端口、挂 `/data` 卷、
  `read_only: true` + `tmpfs: /tmp`、`security_opt: no-new-privileges:true`、`stop_grace_period` 等。
- `env.example` 只列引导变量（`APP_HOST`、`APP_PORT`、`APP_DATA_DIR`、`APP_TZ`、`APP_MASTER_KEY` 可选、
  初始管理员变量、`APP_DISABLE_SCHEDULER` 等），不写真实密钥。
- 升级：拉新 tag 镜像 → `docker compose up -d` → 验证 `/healthz`、容器 health、日志无 ERROR/Traceback。

### 12.3 CI（GitHub Actions）

- 触发：push `dev`/`main`、tag `v*`、PR、手动。
- Job：后端 pytest（uv --frozen）、前端 type-check/build（npm ci）、镜像构建推送 GHCR（非 PR）、
  PR 仅构建不推送、镜像冒烟（拉取刚推送的镜像，只读根文件系统运行并轮询 `/healthz`）。
- 只使用内置 `GITHUB_TOKEN`（`packages: write`/`read`），不需要额外 Secrets；默认最小权限。
- 镜像标签：分支名、版本号、`sha-短`/`sha-完整`，`main` 额外 `latest`。

### 12.4 版本与分支（可选但推荐）

- 版本号四处同步：`VERSION.md`（顶部 + 当前开发线 changelog）、`backend/pyproject.toml`（**唯一硬编码源**）、
  `backend/uv.lock`、`frontend/package.json` + `package-lock.json`；用回归测试 `test_version_sync.py` 校验。
- 分支模型：`dev-dev`（仅本地，修订/开发步进，每提交递增 Z）→ `dev`（合并并升 `X.Y.0`）→ `main`（里程碑 `X.0.0`）。
- 固定发布流程：测试通过 → 提交功能 → 合并到 `dev` 并升版本 → 推送 → 等 CI → 拉镜像替换容器 →
  验证 `/healthz`/页面/日志 → 记录发布验证（`X.Y.1` 到 `dev-dev`，不推送）。
- 提交前检查：后端 pytest、前端 type-check/build、版本回归测试；只 `git add` 本次相关文件；
  不把 `.env`、密钥、临时数据加入版本库。

---

## 13. 测试与质量

- **后端 pytest**：`unit/`（纯函数/解析/校验）、`integration/`（TestClient + 临时数据目录 + mock 出站传输）、
  `regression/`（版本同步、应用冒烟）。`conftest.py` 提供 `app_factory`（隔离配置、临时目录、mock 传输、可禁用调度线程）、
  登录/建资源/种子数据辅助函数；**禁止真实网络**。
- **前端**：`vue-tsc --noEmit` + `vite build` 作为 CI 门禁；交互可用 Playwright 脚本做本地/线上实测
  （不属于仓库依赖，按需安装）。
- **约定**：每个 bug 修复补一个回归用例；新增设置/迁移/权限点同时更新测试与文档；错误分支优先覆盖；
  测试断言写清楚业务语义，不只断言状态码。

---

## 14. 新项目落地清单（复刻步骤）

### 14.1 保留 / 改造 / 丢弃

| 类别 | 内容 |
|---|---|
| **保留**（直接复用） | 分层结构、`AppRuntime` 装配、统一错误模型、DTO 序列化、设置规格系统、SQLite WAL + 迁移、任务队列/调度器（按需）、会话/CSRF/限速/审计/加密/日志脱敏、前端 API 客户端/Store/路由/布局/设置页框架、多阶段镜像、CI、版本同步、测试夹具 |
| **改造** | 认证：单管理员 → **多用户 + 角色/权限位**（§7）；`sessions` 增加 `user_id`；`auth_state` 拆分/简化；新增 `users` 表与用户管理页；会话校验 join 用户状态；权限依赖替代/补充 elevate；业务表按新项目设计 |
| **丢弃/可选** | GitHub 抓取/OAuth、LLM 审核/提示词/额度、日报/导出、FTS 搜索、图标、安装包分类、仓库分组、长按排序、设置目录（可选保留为交互模式）等 |

### 14.2 建议实施顺序

1. 骨架：`backend/app/{main,core,db,api,services,schemas}` + `frontend/src/{api,stores,router,views,components,utils,styles}` + `deploy/` + CI。
2. 后端基础：`AppSettings`、日志/脱敏、`CryptoBox`、SQLite 引擎 + 迁移、`AppRuntime`、统一错误处理、`/healthz`、静态 SPA 托管。
3. 认证与权限：`users`/`sessions`/`auth_state`/`audit_log`、登录/登出/me/改密、限速、CSRF、会话校验、权限依赖、初始 admin（随机密码/环境变量）。
4. 设置系统：`SettingSpec` 规格、`settings`/`secrets` 表、读写校验、敏感项 elevate、前端设置页声明式渲染。
5. 前端壳：API 客户端（CSRF/401/elevate 重试）、session store、路由守卫、登录页、布局（左侧栏 + 移动端抽屉）、页头。
6. 第一条业务纵切：一个资源（列表/详情/创建/编辑/删除）+ 权限控制 + 分页/筛选 + 测试，验证全链路。
7. 后台任务（如有）：`jobs` 表、调度器、去重/租约/重试/优雅停止、任务状态页。
8. 部署与发布：Dockerfile、compose、CI（测试/镜像/冒烟）、版本同步、文档（PROJECT_INIT/API/DEVELOPMENT/ARCHITECTURE）。
9. 安全复核：§11 清单逐项核对；用 Playwright/接口脚本验证登录、权限不足、CSRF、限速、改密失效。

### 14.3 起步配置建议（settings 键）

```text
session_days            7      会话滑动过期（天）
session_max_days        30     会话绝对过期（天）
elevate_minutes         10     敏感操作二次验证有效期（分钟）
login_max_attempts      5      窗口内登录失败上限
login_window_seconds    300    登录失败统计窗口（秒）
trust_proxy_headers     false  是否信任反代转发头（决定 client_ip/cookie_secure）
cookie_secure           auto   auto/always/never
timezone                Asia/Shanghai
```

（以上键在新项目可按需改名，但建议沿用"设置规格单一来源 + 前端声明式字段"的做法。）

---

## 15. 常见坑（来自本项目的实际教训）

1. **SQLite 写锁**：网络请求前 `commit()` 释放写事务；否则调度线程与请求互相等待，接口假死。
2. **单进程**：调度器在 app 进程内；多 worker 会重复领取任务，必须单 worker 或换外部队列。
3. **CSRF token 不放 localStorage**：只存内存；收到 `CSRF_INVALID` 先 `/api/auth/me` 刷新再重试一次。
4. **错误码是契约**：`CSRF_INVALID`、`ELEVATE_REQUIRED`、`UNAUTHENTICATED` 等被前端依赖，改名要同步前端。
5. **未知 `/api/*` 返回 404**：不要把方法不匹配误报为 405，避免暴露接口存在性/误导调试。
6. **静态回退防穿越**：`/..` 等路径必须解析后校验在 dist 目录内。
7. **密钥永不进日志/响应/审计 detail**：日志脱敏过滤器 + 设置接口只返回 `configured`。
8. **改密/禁用/降权即时生效**：会话表 + 每请求查库（或 JWT + 权限版本号），不要信任签发时的声明。
9. **设置双端声明一致性**：后端规格是权威，前端字段定义用于渲染；加测试保证键集合/默认值一致。
10. **迁移只做加法**：新列给默认值/NULL；旧数据回填写进迁移；启动自动执行 + CLI 显式执行。
11. **版本号四处同步**：用回归测试校验，避免发布后版本漂移。
12. **镜像只由 CI 构建**：本地验证用 `docker pull` 拉 CI 产物，避免环境差异与供应链问题。

---

## 16. 附：参考实现文件索引（本项目）

- 装配/生命周期：`backend/app/main.py`、`backend/app/services/runtime.py`
- 运行时配置：`backend/app/core/config.py`
- 统一错误：`backend/app/core/errors.py`、`backend/app/api/errors.py`
- 设置规格/服务：`backend/app/core/settings_specs.py`、`backend/app/services/settings.py`
- 加密/密码/限速/日志：`backend/app/core/{crypto,passwords,ratelimit,logging,totp}.py`
- 数据库/迁移：`backend/app/db/{engine,models}.py`、`backend/app/db/migrations/`
- 任务/调度：`backend/app/services/{jobs,scheduler}.py`、`backend/app/db/models.py`（`Job`）
- 认证与依赖：`backend/app/services/auth.py`、`backend/app/api/{auth,deps}.py`
- 前端 API 客户端：`frontend/src/api/{client,endpoints,types}.ts`
- 前端状态/路由/入口：`frontend/src/stores/`、`frontend/src/router/index.ts`、`frontend/src/main.ts`
- 布局与样式：`frontend/src/components/AppLayout.vue`、`frontend/src/styles/main.css`
- 设置页：`frontend/src/views/SettingsView.vue`、`frontend/src/utils/settingsFields.ts`、`frontend/src/components/settings/`
- 部署/CI：`Dockerfile`、`deploy/docker-compose.yml`、`.github/workflows/ci.yml`
- 测试：`backend/tests/{conftest.py,unit,integration,regression}`

---

*本文档只描述架构与通用设计；具体业务接口与数据模型请参考 `docs/API.md` 与 `docs/PROJECT_INIT.md`。*
