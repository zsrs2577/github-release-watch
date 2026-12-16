# 开发指南

本文覆盖本仓库的本地环境、常用命令、目录约定与版本/分支流程。项目架构与完整设计见
[PROJECT_INIT.md](PROJECT_INIT.md)，版本规则见 [../VERSION.md](../VERSION.md)。

## 1. 环境要求

| 工具 | 版本 | 说明 |
|---|---|---|
| Python | 3.12.x | 由 uv 按 `backend/.python-version` 管理；当前验证 3.12.16 |
| uv | 0.13.6（已验证） | 后端依赖、虚拟环境与锁文件；应用镜像固定同版本 |
| Node.js | `^20.19.0 \|\| >=22.12.0` | Vite 8 的最低要求；`frontend/.nvmrc` 指向 24，当前验证 24.22.1 |
| npm | 随 Node | 前端依赖管理；提交 `frontend/package-lock.json`；当前验证 12.2.1 |
| Docker + Compose v2 | 近期版本 | 仅部署与 compose 配置校验使用；当前未在本地构建镜像 |
| git | 近期版本 | 阶段 1 起后端用 `git ls-remote` 发现 tags；应用镜像已安装 `git` |

后端解释器由 `backend/.python-version`（3.12）与 `requires-python = ">=3.12,<3.13"` 共同约束。
本机尚无 3.12 时先执行 `uv python install 3.12`。

## 2. 首次准备

```bash
# 后端依赖与本地虚拟环境 backend/.venv
cd backend
uv sync

# 前端依赖（frontend/node_modules）
cd ../frontend
nvm use            # 可选：按 .nvmrc 切到 Node 24
npm ci             # 首次也可用 npm install
```

`uv sync` 默认安装开发依赖组（`pytest`、`pytest-asyncio`）。依赖声明在
`backend/pyproject.toml`，锁文件为 `backend/uv.lock`；安装/升级依赖后务必同步提交锁文件。

## 3. 本地运行

后端（默认只监听本机 8000；当前入口只有 `/healthz`）：

```bash
cd backend
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
curl http://127.0.0.1:8000/healthz
```

前端（Vite 绑定 `0.0.0.0:5173`，`/api` 与 `/healthz` 代理到 `http://127.0.0.1:8000`）：

```bash
cd frontend
npm run dev
```

生产构建：`cd frontend && npm run build`，产物在 `frontend/dist/`（已忽略），由 OpenResty 托管。
若修改后端监听端口，需要同步修改 `frontend/vite.config.ts` 的代理目标。

> 当前为 v0.1.0 初始化骨架：后端没有配置加载、数据库、认证、调度与业务 API，前端只有占位首页；
> 访问除 `/healthz` 外的接口或页面会失败。阶段 0 实现见 [PROJECT_INIT.md](PROJECT_INIT.md) 第 16 节。

## 4. 测试与校验

```bash
# 版本一致性：VERSION.md / backend/pyproject.toml / backend/uv.lock / frontend/package.json
backend/.venv/bin/python backend/tests/regression/test_version_sync.py

# 后端（当前包含 /healthz 冒烟与版本回归）
cd backend && uv run pytest

# 前端类型检查与构建
cd frontend && npm run type-check && npm run build

# 部署配置静态校验（需要先准备 deploy/.env；验证后不要保留含真实密钥的临时文件）
cd deploy && docker compose config --quiet
```

注意：`frontend/package.json` 将 TypeScript 固定在 `~6.0.3`。TypeScript 7 移除了 vue-tsc 3.4.2
依赖的 `typescript/lib/tsc` 导出，直接在 7.x 下 `npm run type-check` 会崩溃；升级 TypeScript 前
需先确认 vue-tsc 兼容。

## 5. 目录与分层约定

```text
backend/app/          FastAPI 应用（入口 app/main.py，应用对象 app.main:app）
  api/                HTTP 路由，按 auth/repos/versions/reviews/reports/search/runs/settings 拆分
  core/               配置、安全、会话、CSRF、限速、日志
  db/                 SQLAlchemy 引擎、模型、migrations/
  services/           调度、抓取、LLM 审核、报告、密钥、旧数据导入
  schemas/            Pydantic 白名单 DTO（响应不得含密钥）
  prompts/            版本化提示词（任何审核规则变更递增 prompt_version）
backend/tests/        unit / integration / regression
frontend/src/         api / components / router / stores / styles / views
deploy/               Docker Compose、app.Dockerfile、OpenResty、env.example、部署说明
data/                 运行时持久数据（已忽略，仅保留 .gitkeep）
```

设计约束：单进程 uvicorn（调度器在 app 进程内，禁止多 worker 重复调度）；Vue 只调用 `/api/*`；
后端是唯一数据源与唯一出站方；密钥只存后端且不得进入日志、错误消息与 API 响应。

## 6. 环境变量与密钥

模板是 [deploy/env.example](../deploy/env.example)，部署或本地需要时复制为 `deploy/.env` 并
`chmod 600`；`deploy/.env` 已被 `.gitignore` 忽略，不得提交。变量分组：

- 管理员密码：`APP_PASSWORD`（明文）或 `APP_PASSWORD_HASH`（Argon2 哈希，推荐）二选一；
- `APP_MASTER_KEY`：base64 编码的 32 字节随机数，用于 AES-GCM 加密 LLM key 等敏感字段；
- 会话与 elevate：`APP_SESSION_DAYS=30`、`APP_SESSION_MAX_DAYS=90`、`APP_ELEVATE_MINUTES=5`；
- 时区与路径：`APP_TZ=Asia/Shanghai`、`APP_TOTP_FILE=/data/totp_secret`。

Compose 会加载 `deploy/.env` 做 `${VAR}` 替换，同时通过 `env_file` 注入 app 容器；值中含 `$` 时
必须用单引号包裹（详见 env.example 顶部说明）。当前 v0.1.0 后端尚未读取这些变量，配置加载、
启动校验、TOTP 初始化与 CLI 均在阶段 0 实现；现在搭建部署环境时这些变量会按设计预留。

## 7. 版本与分支流程

- `dev-dev` 是唯一活跃开发分支（仅本地，不推送）；稳定后合并到 `dev`，里程碑再合并到 `main`。
  当前 `main` / `dev` 均停留于初始脚手架提交 `ecf7f1c`，`dev-dev` 承载 `0.1.0` 初始化。
- 每个提交递增修订号，并同步四处版本文件：
  `VERSION.md`、`backend/pyproject.toml`、`backend/uv.lock`、`frontend/package.json`。
- 改版本号流程：更新 `VERSION.md` 的头部与 changelog → 改 `backend/pyproject.toml` →
  改 `frontend/package.json` → 在 `backend/` 执行 `uv lock` → 运行版本一致性测试 → 提交。
- 提交信息使用 `feat:` / `fix:` / `docs:` / `test:` / `refactor:` / `chore:` 前缀并携带版本号，
  例如 `feat: 初始化项目骨架 (v0.1.0)`。只 `git add` 本次实际改动的文件，禁止 `git add -A` / `git add .`。
- 推送 `main` / `dev` 前必须得到用户确认；`dev-dev` 不推送。

完整规则与历史见 [../VERSION.md](../VERSION.md)。

## 8. 当前阶段边界（v0.1.0）

本版本只完成初始化与环境配置：

- 后端：Python 3.12 + uv 工程、依赖锁定、`app/` 分层骨架、`/healthz` 冒烟测试；无配置、认证、
  数据库、调度、抓取、审核与业务 API；
- 前端：可构建的 Vue 3 + Vite 外壳与路由占位，无登录、API 客户端与业务页面；
- 部署：Compose / Dockerfile / OpenResty / env.example 骨架已通过静态与本地替身验证，但未在
  当前环境完成真实镜像拉取、构建与上线；
- 版本管理：分支模型与四处版本同步已落地，`dev-dev` 活跃。

后续实现按 [PROJECT_INIT.md](PROJECT_INIT.md) 第 16 节阶段 0/1/2；项目治理与部署细节中的待确认项
（域名/证书、密码明文或哈希、UI 库、数据路径与数据库访问方式等）需先由用户逐项确认。
