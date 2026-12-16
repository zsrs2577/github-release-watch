# syntax=docker/dockerfile:1
# =============================================================================
# GitHub Release Watch · 应用镜像（构建上下文：仓库根目录）
# =============================================================================
# 镜像只由 GitHub Actions 构建并推送到 GHCR（见 .github/workflows/ci.yml）；
# 本地/服务器通过 `docker compose pull` 或 `docker pull` 拉取远端镜像，不执行本地构建。
#
# 多阶段：
#   1. frontend-build：node:24-alpine 构建 frontend/dist（npm ci + npm run build）
#   2. backend-build ：python:3.14-slim + uv 0.13.6 按 backend/uv.lock 安装依赖（--frozen --no-dev）
#   3. runtime       ：python:3.14-slim，复制 venv / 后端代码 / 前端产物，非 root UID 10001
#
# 安全与运行约定：
# - 镜像内不写入任何密钥、密码或 .env；所有业务变量只在运行时通过环境变量注入；
# - 运行阶段非 root（UID/GID 10001），配合 compose 的 read_only 根文件系统，
#   除 /data（持久卷）与 /tmp（tmpfs）外不可写；
# - 日志写 /data/logs，HOME=/tmp，PYTHONDONTWRITEBYTECODE=1，兼容只读根文件系统；
# - 单 worker：调度器在 app 进程内，必须由 `python -m app` 单进程启动（app/__main__.py）。
# =============================================================================

# ---------------------------------------------------------------------------
# 阶段 1：构建前端（Node 24；Vite 8 / vue-tsc / rolldown 的原生依赖在 lock 中已含 musl）
# 注意：build 脚本为 `vue-tsc --noEmit && vite build`，类型错误会直接令镜像构建失败。
# ---------------------------------------------------------------------------
FROM node:24-alpine AS frontend-build

WORKDIR /frontend

# 先只复制依赖清单，利用 Docker 层缓存；npm ci 严格按 package-lock.json 安装。
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

# 复制前端源码（.dockerignore 已排除 node_modules、dist、.env* 与 Markdown）。
COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# 阶段 2：按 backend/uv.lock 安装后端依赖并安装本项目（可编辑安装指向 /app）
# ---------------------------------------------------------------------------
FROM python:3.14-slim AS backend-build

# 固定 uv 版本（与 backend/uv.lock 生成版本一致），避免上游更新导致构建漂移。
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON=/usr/local/bin/python3.14 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app

# 先只复制依赖清单，充分利用层缓存；--no-install-project 只安装第三方依赖。
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# 复制后端源码并安装本项目：uv sync 默认以可编辑方式安装（.pth 指向 /app），
# 运行阶段代码同样位于 /app/app，因此 `python -m app` 与导入 app.* 均可直接工作。
COPY backend/app ./app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# ---------------------------------------------------------------------------
# 阶段 3：最小运行时（非 root、只读根文件系统兼容）
# ---------------------------------------------------------------------------
FROM python:3.14-slim AS runtime

# PYTHONDONTWRITEBYTECODE=1：根文件系统只读，运行时不写 .pyc；
# HOME=/tmp：唯一可写临时目录，避免第三方库尝试写只读的 /app；
# PYTHONPATH=/app：与可编辑安装互为兜底，保证 `python -m app` 可在 /app 启动；
# TZ 默认 Asia/Shanghai（compose 可经 APP_TZ 覆盖；已安装 tzdata）；
# APP_DATA_DIR=/data、FRONTEND_DIST=/app/static 与 compose 的卷/静态文件布局一致。
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH=/opt/venv/bin:$PATH \
    HOME=/tmp \
    TZ=Asia/Shanghai \
    APP_DATA_DIR=/data \
    FRONTEND_DIST=/app/static

# git：后端用 `git ls-remote` 发现 tags；ca-certificates：出站 HTTPS 校验；
# tzdata：容器 TZ 与 Python zoneinfo 时区生效。
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates \
        git \
        tzdata \
    && rm -rf /var/lib/apt/lists/*

# 固定 UID/GID 10001；/data 是持久卷挂载点（镜像内权限 700，宿主机目录属主由部署时设置）。
RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /app /data \
    && chown 10001:10001 /app /data \
    && chmod 700 /data

# 复制虚拟环境、后端代码与前端构建产物（后端只含 app/ 包，运行时不需要测试与 uv.lock）。
COPY --from=backend-build --chown=10001:10001 /opt/venv /opt/venv
COPY --from=backend-build --chown=10001:10001 /app/app /app/app
COPY --from=frontend-build --chown=10001:10001 /frontend/dist /app/static

WORKDIR /app
USER 10001:10001

EXPOSE 8000

# 使用镜像内 Python 标准库探活 /healthz（不额外安装 curl）；期望 HTTP 200 且 status == "ok"。
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["/opt/venv/bin/python", "-c", "import json, sys, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4); sys.exit(0 if r.status == 200 and json.load(r).get('status') == 'ok' else 1)"]

# 入口约定：`python -m app`（后端 app/__main__.py 以单 worker 启动 Uvicorn）。
# 不接受任何密钥参数；密码/主密钥等仅通过运行时环境变量或 /data 文件提供。
CMD ["python", "-m", "app"]
