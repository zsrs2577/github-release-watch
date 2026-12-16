# github-release-watch

自用 GitHub 项目版本监控与中文审核整理站：持续检查关注仓库的新版本，抓取完整发布说明原文，
由大模型逐条审核并整理成中文核心变更，经人工复核后沉淀为可搜索的版本日志与每日报告。

> **当前状态（v0.1.0）**：仅完成项目初始化、工具链环境与目录骨架，业务功能尚未实现。
> 后端当前只提供 `/healthz`，前端只有占位首页；实现按 [docs/PROJECT_INIT.md](docs/PROJECT_INIT.md)
> 第 16 节的阶段 0/1/2 推进，架构以该设计文档为准。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.12 + FastAPI + Uvicorn + SQLAlchemy 2.x + SQLite（WAL） |
| 前端 | Vue 3 + Vite + TypeScript + Vue Router + Pinia + markdown-it + DOMPurify + dayjs |
| 认证 | 管理员密码（Argon2）+ TOTP 双因素；服务端会话 Cookie + CSRF；敏感操作 elevate |
| 采集 | GitHub Releases Atom / Release HTML / `git ls-remote` tags / CHANGELOG |
| 审核 | OpenAI 兼容 LLM API，结构化 JSON 输出，人工复核后定稿 |
| 部署 | Docker Compose（app + OpenResty）；TLS、只读根文件系统、`/data` 持久卷 |
| 版本 | 见 [VERSION.md](VERSION.md)；`backend/pyproject.toml` 为唯一硬编码版本源 |

## 目录结构

```text
.
├─ backend/                     # 后端：Python 3.12 + uv + FastAPI
│  ├─ app/
│  │  ├─ main.py                # 当前仅含 /healthz 骨架
│  │  ├─ api/                   # HTTP 路由层（阶段 0 起实现）
│  │  ├─ core/                  # 配置、认证、会话、CSRF、限速、日志
│  │  ├─ db/                    # SQLAlchemy 引擎、模型与迁移
│  │  ├─ services/              # 调度、抓取、审核、报告、密钥、导入
│  │  ├─ schemas/               # Pydantic 白名单 DTO
│  │  └─ prompts/               # 版本化 LLM 提示词
│  ├─ tests/{unit,integration,regression}/
│  ├─ pyproject.toml / uv.lock  # 依赖与唯一硬编码版本源
│  └─ .python-version           # 3.12
├─ frontend/                    # 前端：Vue 3 + Vite + TypeScript
│  ├─ src/{api,components,router,stores,styles,views}/
│  ├─ package.json              # 版本号与前端依赖
│  └─ .nvmrc                    # 推荐 Node 24（engines 允许 20.19+/22.12+）
├─ deploy/                      # Compose、app.Dockerfile、OpenResty、env.example
│  ├─ openresty/default.conf    # TLS + 静态托管 + /api 反代
│  └─ certs/                    # 证书目录（gitignore）
├─ docs/
│  ├─ PROJECT_INIT.md           # 设计定稿：架构、数据模型、API、部署、阶段
│  ├─ DEVELOPMENT.md            # 环境准备、命令、版本与分支流程
│  └─ README.md                 # 文档索引
├─ data/                        # 持久数据卷占位（SQLite、TOTP 密钥、导出）
├─ VERSION.md                   # 版本管理规则与变更记录
├─ .editorconfig / .gitignore
└─ README.md / LICENSE
```

## 快速开始

环境要求见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。最短路径：

```bash
# 1. 后端：uv 会按 backend/.python-version 使用 Python 3.12
cd backend
uv sync
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 2. 前端（另一个终端；Node 需满足 frontend/package.json 的 engines）
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173，/api 与 /healthz 代理到 8000
```

验证后端：

```bash
curl http://127.0.0.1:8000/healthz   # {"status":"ok"}
```

## 测试与校验

```bash
# 版本一致性（VERSION.md / backend/pyproject.toml / backend/uv.lock / frontend/package.json）
backend/.venv/bin/python backend/tests/regression/test_version_sync.py

# 后端
cd backend && uv run pytest

# 前端
cd frontend && npm run type-check && npm run build

# 部署配置（需要已有 deploy/.env）
cd deploy && docker compose config --quiet
```

## 部署

生产部署由 OpenResty 终止 TLS、托管前端构建产物，并将 `/api/*` 与 `/healthz` 反代到仅在内网可达的
app 容器。完整步骤（前端构建、证书、`deploy/.env`、Compose、TOTP CLI、升级与备份）见
[deploy/README.md](deploy/README.md)。

> 当前为初始化阶段：后端 CLI（TOTP 查看/重置、密码哈希生成、数据迁移与导入）尚未实现，
> 业务接口与页面也尚未实现；部署配置为可校验的骨架。

## 版本与分支

- 唯一活跃开发分支是仅本地的 `dev-dev`；稳定后合并到 `dev`，里程碑再合并到 `main`。
- 每个提交递增修订号并同步四处版本文件；`dev` / `main` 推送远端前需用户确认。
- 当前版本 **0.1.0**，规则与变更记录见 [VERSION.md](VERSION.md)。

## 文档

- [项目初期说明（设计定稿）](docs/PROJECT_INIT.md)
- [开发指南](docs/DEVELOPMENT.md)
- [部署说明](deploy/README.md)
- [版本规则](VERSION.md)

## 许可

[MIT](LICENSE)
