# syntax=docker/dockerfile:1
# GitHub Release Watch · 应用镜像
#
# 构建上下文为 backend/（见 deploy/docker-compose.yml 的 build.context）；
# 本文件位于 deploy/，手动构建示例：
#   docker build -f deploy/app.Dockerfile -t github-release-watch-app:local backend
#
# 安全约定：
# - 镜像内不写入任何密钥/密码：业务密钥只在运行时由 compose 的 env_file 注入；
# - 运行阶段非 root（UID/GID 10001），配合 compose 的 read_only 根文件系统，
#   除 /data（持久卷）与 /tmp（tmpfs）外不可写；
# - 依赖严格按 backend/uv.lock 安装，不安装 dev 依赖；不使用 shell 拼接密钥。

# ---------------------------------------------------------------------------
# 构建阶段：按 uv.lock 安装第三方依赖，再安装本项目（可编辑安装指向 /app）
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

# 固定 uv 版本，避免上游更新导致构建漂移（backend/uv.lock 由同版本 uv 生成）；
# 如部署环境无法访问 ghcr.io，可换用内部镜像源或改用 pip 安装同版本 uv。
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON=/usr/local/bin/python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app

# 先只复制依赖清单，充分利用 Docker 层缓存；--no-install-project 只安装第三方依赖。
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# 再复制应用源码并安装本项目（backend/.dockerignore 已排除 .venv、tests、缓存与 .env）。
# --frozen 保证与 uv.lock 完全一致；--no-dev 不安装 pytest 等开发依赖。
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# ---------------------------------------------------------------------------
# 运行阶段：最小运行时 + 非 root 用户
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

# PYTHONDONTWRITEBYTECODE=1：根文件系统只读，不产生 .pyc 写入；
# HOME=/tmp：唯一的可写临时目录，避免第三方库尝试写只读的 /app；
# TZ 默认 Asia/Shanghai，由 compose 按 APP_TZ 覆盖；安装 tzdata 后 TZ 对 libc 与
# Python zoneinfo 均生效；git 供后端 `git ls-remote` 使用；ca-certificates 供出站 HTTPS 校验。
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH=/opt/venv/bin:$PATH \
    HOME=/tmp \
    TZ=Asia/Shanghai

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates git tzdata \
    && rm -rf /var/lib/apt/lists/*

# 固定 UID/GID 10001，与 compose 的 user: "10001:10001" 及宿主机 data/ 属主一致。
# /data 是持久卷挂载点：镜像内先建好并收紧权限，实际宿主机目录权限由部署时设置。
RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /app /data \
    && chown 10001:10001 /app /data \
    && chmod 700 /data

# 复制已装好的虚拟环境与源码。构建阶段 WORKDIR 为 /app，可编辑安装（.pth）指向 /app，
# 运行阶段源码同样位于 /app，因此无需重新安装。
COPY --from=builder --chown=10001:10001 /opt/venv /opt/venv
COPY --from=builder --chown=10001:10001 /app /app

WORKDIR /app
USER 10001:10001

EXPOSE 8000

# 使用 Python 标准库探活 /healthz（镜像内不额外安装 curl）；期望 {"status":"ok"}。
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["/opt/venv/bin/python", "-c", "import json,sys,urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4); sys.exit(0 if r.status == 200 and json.load(r).get('status') == 'ok' else 1)"]

# 单 worker：调度器在 app 进程内，多 worker 会重复调度。
# --proxy-headers + --forwarded-allow-ips=*：信任 compose 内网 OpenResty 传来的
# X-Forwarded-For / X-Forwarded-Proto；app 不发布端口，只在内部网络可达。
# 启动命令不接受任何密钥参数；密钥仅通过环境变量在运行时注入。
CMD ["/opt/venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
