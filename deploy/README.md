# GitHub Release Watch · 部署说明（deploy/）

本项目是一个**标准 HTTP 服务**：应用自身同时提供 `/api/*`、`/healthz` 与前端静态文件（SPA），
容器内监听 `8000`。**HTTPS、域名与反向代理由外部独立进程负责**，本项目不提供相关配置
（不含 OpenResty、证书或 TLS 终止配置），只负责发布 app 的 HTTP 端口。

镜像**只由 GitHub Actions 构建并推送到 GHCR**；本地与服务器通过 `docker compose pull` /
`docker pull` 拉取远端镜像，**不在本地或服务器执行 `docker build` / `docker compose build`**。

| 文件 | 作用 |
|---|---|
| [`docker-compose.yml`](docker-compose.yml) | 仅含 `app` 服务；从 GHCR 拉取远端镜像，不含 `build` |
| [`env.example`](env.example) | 引导环境变量模板；复制为 `deploy/.env` 后按需填写（`.env` 本身可选） |
| [`../Dockerfile`](../Dockerfile) | 应用镜像：Node 24 构建前端、Python 3.14 + uv 0.13.6 安装后端、非 root UID 10001 运行 |
| [`../.github/workflows/ci.yml`](../.github/workflows/ci.yml) | GitHub Actions：后端 pytest、前端 type-check/build、构建并推送 GHCR、镜像 `/healthz` 冒烟 |
| [`../.dockerignore`](../.dockerignore) | 根构建上下文忽略规则（排除 data/、deploy/、.env、docs 等） |

以下命令默认在**仓库根目录**执行（`docker compose -f deploy/docker-compose.yml ...`）；
如果已 `cd deploy`，可省略 `-f deploy/docker-compose.yml`。

## 架构与路径

```text
浏览器 ──HTTP──> app 容器 :8000（应用同时提供 /api/*、/healthz 与前端 SPA）
                  │
                  ├─ /data（持久卷）：SQLite、TOTP 密钥、主密钥文件、初始密码文件、日志、导出
                  ├─ /tmp（tmpfs）
                  └─ 出站：GitHub API / git ls-remote / LLM API（代理在设置页配置）
可选：外部独立进程负责 HTTPS/域名/反向代理，转发到 app 发布的 HTTP 端口（不在本项目内）
```

Compose 中路径均相对 `deploy/` 解析：

| 宿主机（仓库内） | 容器内 | 说明 |
|---|---|---|
| `../data`（仓库根 `data/`） | `/data` | 唯一持久数据卷（SQLite WAL、TOTP 密钥、主密钥文件、日志等） |
| 宿主机 `${APP_PORT:-34423}` | 容器 `8000` | 应用发布的 HTTP 端口（默认宿主机 34423） |
| `deploy/.env`（可选） | 环境变量 | 引导变量；同时用于 Compose 的 `${VAR}` 替换 |

`app` 以 UID/GID `10001:10001` 运行，根文件系统只读（`read_only: true`），只允许写 `/data` 卷
与 `/tmp` tmpfs。镜像内前端构建产物位于 `/app/static`（`FRONTEND_DIST=/app/static`）。

## 1. 前置条件

- **镜像已由 GitHub Actions 构建并推送**：向 `dev`、`main` 推送或推送 `v*` 标签后，
  [`ci.yml`](../.github/workflows/ci.yml) 会测试、构建并推送到 GHCR；也可在 Actions 页面手动
  `workflow_dispatch` 触发（PR 只构建镜像、不推送）。镜像地址：
  `ghcr.io/zsrs2577/github-release-watch`。
- **Docker Engine 23+ 与 Docker Compose v2.24+**：本仓库 Compose 使用 `env_file` 的长语法
  `required: false` 让 `deploy/.env` 成为可选项，需要 Compose v2.24 及以上；
  用 `docker compose version` 确认。旧版 Compose 无法解析该字段，请先升级。
- **本机/服务器能访问 GHCR**（或能按第 4 节配置代理、预拉镜像）。镜像包若为私有，
  需要先登录 GHCR。
- **app 能出站访问 GitHub 与 LLM API**；需要代理时在登录后的设置页配置 `github_proxy` /
  `llm_proxy`（见第 5.4 节）。
- 宿主机准备 `data/` 目录（第 3 节）和可选的 `deploy/.env`。
- 对外访问端口可用：默认宿主机 `34423`（可用 `APP_PORT` 修改）；若对外暴露到公网，
  HTTPS/域名/反向代理由外部独立进程负责。

## 2. 确认/拉取镜像（GHCR）

### 2.1 镜像标签规则

镜像标签由 `.github/workflows/ci.yml` 自动生成，版本号读取自 `backend/pyproject.toml`：

| 触发 | 推送的镜像标签 |
|---|---|
| push `dev` | `dev`、`<版本号>`、`sha-<短 SHA>`、`sha-<完整 SHA>` |
| push `main` | `main`、`latest`、`<版本号>`、`sha-<短 SHA>`、`sha-<完整 SHA>` |
| push 标签 `vX.Y.Z` | `vX.Y.Z`、`<版本号>`、`sha-<短 SHA>`、`sha-<完整 SHA>` |
| `workflow_dispatch` | 当前分支名（或 tag 名）、`<版本号>`、`sha-<短 SHA>`、`sha-<完整 SHA>`；在 `main` 上额外有 `latest` |

- `<版本号>` 形如 `0.2.0`（以当前 VERSION.md 为准）；`sha-<短 SHA>` 为 7 位，`sha-<完整 SHA>` 为 40 位。
- `dev`、`main`、`latest` 是**移动标签**；生产部署建议固定为**版本标签**（`vX.Y.Z` 或 `X.Y.Z`）
  或**完整 sha 标签**（`sha-<40 位 SHA>`），以便回滚与复现。
- `deploy/docker-compose.yml` 默认使用 `ghcr.io/zsrs2577/github-release-watch:${IMAGE_TAG:-dev}`；
  用 `IMAGE_TAG` 选择标签。仓库 fork 后请同步修改 compose 中的镜像名。

### 2.2 GHCR 访问权限

- 若 GHCR 包为 **public**：无需登录，直接 `docker pull` / `docker compose pull`。
- 若 GHCR 包为 **private**：需要先登录（PAT 需具备 `read:packages`）：

  ```bash
  # 用户名填 GitHub 用户名；PAT 用 classic token 勾选 read:packages，
  # 或 fine-grained token 授予 Packages: Read。不要使用账号密码。
  echo "<YOUR_GHCR_PAT>" | docker login ghcr.io -u <github-username> --password-stdin
  # 用完后可退出登录（凭据保存在 ~/.docker/config.json）
  docker logout ghcr.io
  ```

- GitHub Actions 流程内使用内置 `GITHUB_TOKEN` 登录 GHCR，不需要配置任何 GitHub Secrets；
  首次推送后可在 GitHub 仓库的 Packages 页面设置包的可见性（public/private）与访问权限。
  仓库可见性与包可见性相互独立；仓库为 public 时包可直接匿名拉取，改为 private 后按上一节登录。
- 登录凭据只保存在运行 Docker 命令的用户下；不要把 PAT 写入 `deploy/.env`、脚本或仓库。

### 2.3 拉取并启动

```bash
# 仓库根目录；先备份（见第 6.3 节），再指定标签拉取
export IMAGE_TAG=v0.2.0          # 也可写入 deploy/.env 的 IMAGE_TAG=...
docker compose -f deploy/docker-compose.yml pull
docker compose -f deploy/docker-compose.yml up -d
```

也可以把 `IMAGE_TAG` 写入 `deploy/.env`，之后直接执行 `up -d`。查看状态：

```bash
docker compose -f deploy/docker-compose.yml ps
docker inspect --format '{{.State.Health.Status}}' release-watch-app   # 应为 healthy
curl -fsS http://127.0.0.1:34423/healthz   # 默认宿主机端口 34423；改过 APP_PORT 请替换
# 期望：{"status":"ok","version":"..."}（version 字段以实际实现为准）
```

- compose 文件**没有 `build` 字段**；`docker compose up -d` 只使用远端镜像。
  不要执行 `docker compose build`、`docker compose up --build` 或 `docker build`。
- 只发布 app 的 HTTP 端口（`${APP_PORT:-34423}:8000`）；没有其他服务或端口。
- 停止并保留数据：`docker compose -f deploy/docker-compose.yml down`（`data/` 与 `.env` 保留）。

### 2.4 本地直接验证镜像（不使用 Compose）

```bash
# 宿主机 data/ 需属于 10001:10001 且权限 700（见第 3 节）
docker run --rm \
  --name release-watch-local \
  --read-only --tmpfs /tmp \
  --user 10001:10001 \
  --security-opt no-new-privileges:true \
  -v "$PWD/data:/data" \
  -p 34423:8000 \
  -e APP_HOST=0.0.0.0 -e APP_PORT=8000 \
  -e APP_DATA_DIR=/data -e FRONTEND_DIST=/app/static \
  -e TZ=Asia/Shanghai -e APP_TZ=Asia/Shanghai \
  ghcr.io/zsrs2577/github-release-watch:v0.2.0

# 另一个终端
curl -fsS http://127.0.0.1:34423/healthz
docker inspect --format '{{.State.Health.Status}}' release-watch-local
```

镜像内已定义 `HEALTHCHECK`（Python 标准库访问 `http://127.0.0.1:8000/healthz`，要求 HTTP 200
且 `status == "ok"`）；等待约 30 秒后容器状态应变为 `healthy`。`/app` 只读，日志写入
`/data/logs`，`HOME=/tmp`。

## 3. 准备宿主机数据目录与 deploy/.env

### 3.1 数据目录权限（必须）

```bash
# 仓库根目录
mkdir -p data
sudo chown -R 10001:10001 data
sudo chmod 700 data
```

- 容器以 `10001:10001` 运行且根文件系统只读，**无法**修复宿主机目录属主；`data/` 属主不是
  10001 时，首次启动会因无法写 SQLite、TOTP 密钥、主密钥、初始密码文件或日志而失败。
- 权限保持 `700`（只有属主可读写）；`data/` 中已有文件也要一并 `chown -R`，例如旧版备份恢复后。
- 镜像内 `/data` 也预设为 `10001:10001`、权限 `700`；挂载宿主机目录后会以宿主机权限为准。

### 3.2 deploy/.env（可选）

`deploy/.env` 是**可选的**：不创建时全部使用默认值（宿主机端口 34423、时区 `Asia/Shanghai`、镜像标签
`dev`），首次启动由应用在 `/data` 自动生成管理员密码、TOTP 密钥与主密钥文件。

需要自定义（固定镜像标签、修改端口、指定 `APP_MASTER_KEY`、自定义管理员密码等）时：

```bash
cp deploy/env.example deploy/.env
chmod 600 deploy/.env
# 编辑 deploy/.env；不要把真实密钥提交到 Git（根 .gitignore 已忽略 deploy/.env）
```

- 变量含义与默认值见 [`env.example`](env.example)；完整引导变量清单在设计文档
  [`docs/PROJECT_INIT.md`](../docs/PROJECT_INIT.md) 第 6.4 节。
- `deploy/.env` 同时承担两个角色：
  1. Compose 从 `deploy/` 加载 `.env` 做 `${IMAGE_TAG}`、`${APP_PORT}`、`${APP_TZ}` 变量替换；
  2. 通过 `env_file` 注入 app 容器。
  修改 `.env` 后要执行 `docker compose -f deploy/docker-compose.yml up -d` 重建容器才生效
  （仅 `restart` 不会重新注入环境变量）。
- **`APP_PORT` 的含义**：在 Compose 中它只是**宿主机发布端口**（`ports: "${APP_PORT:-34423}:8000"`）；
  容器内应用端口由 compose 固定为 `8000`，与镜像 `HEALTHCHECK` 和端口映射目标一致。
  修改 `APP_PORT=9000` 后访问 `http://<host>:9000/`。
- **`$` 值必须用单引号包裹**：例如 `APP_PASSWORD_HASH='$argon2id$v=19$...'`。未加引号时
  Compose 会把 `$argon2id` 等当成变量替换为空，破坏哈希并打印
  `The "argon2id" variable is not set` 警告。
- `APP_TZ` 会同时设置容器 `TZ` 与后端 `APP_TZ`；`APP_HOST` 保持 `0.0.0.0`。
- 不要提交 `deploy/.env`；`.gitignore` 也已忽略 `release-watch-backup-*.tar.gz` 备份归档。

## 4. 受限网络与 Docker 代理

镜像拉取受限（无法直连 GHCR）时，使用代理 `http://192.168.4.5:7897`。注意区分两类网络：

- **CI runner（GitHub 托管）**：直接访问 GHCR/PyPI/npm，**不使用**该内网代理，也无需任何 Secrets。
- **本机/服务器上的 Docker 守护进程**：`docker pull` / `docker compose pull` 由守护进程发起，
  必须给 **dockerd** 配置代理，或使用预拉 + `docker load`。

### 4.1 系统 Docker 守护进程（systemd drop-in，需要 sudo）

```bash
sudo mkdir -p /etc/systemd/system/docker.service.d
sudo tee /etc/systemd/system/docker.service.d/http-proxy.conf >/dev/null <<'EOF'
[Service]
Environment="HTTP_PROXY=http://192.168.4.5:7897"
Environment="HTTPS_PROXY=http://192.168.4.5:7897"
Environment="NO_PROXY=localhost,127.0.0.1,::1"
EOF
sudo systemctl daemon-reload
sudo systemctl restart docker
docker info | grep -i proxy    # 应显示 HTTP Proxy / HTTPS Proxy
```

- `systemctl restart docker` 会重启守护进程并短暂中断容器（配置了 `restart: unless-stopped`
  的容器会重新拉起），请安排在维护窗口执行。
- 若已有 `/etc/systemd/system/docker.service.d/` 下的配置文件，合并 `Environment=` 行而不是覆盖。
- 该 drop-in 配置的是 **dockerd 拉取/推送镜像**使用的代理；容器内应用访问 GitHub / LLM 的代理
  不由此生效，请在应用设置页配置 `github_proxy` / `llm_proxy`（见第 5.4 节）。

### 4.2 Rootless Docker

Rootless 模式使用用户级 systemd：

```bash
mkdir -p ~/.config/systemd/user/docker.service.d
cat > ~/.config/systemd/user/docker.service.d/http-proxy.conf <<'EOF'
[Service]
Environment="HTTP_PROXY=http://192.168.4.5:7897"
Environment="HTTPS_PROXY=http://192.168.4.5:7897"
Environment="NO_PROXY=localhost,127.0.0.1,::1"
EOF
systemctl --user daemon-reload
systemctl --user restart docker
systemctl --user show docker --property=Environment | grep -i proxy
```

若服务名不是 `docker`，用 `systemctl --user list-units | grep -i docker` 确认实际单元名。

### 4.3 关于 HTTP_PROXY/HTTPS_PROXY 与预拉镜像

- 在 shell 中 `export HTTP_PROXY=...` **不会**改变已经运行的 Docker 守护进程的拉取行为；
  它只对 curl、git、npm 等识别代理的客户端有效。拉取镜像请使用 4.1 / 4.2 的守护进程配置。
- 若无法修改守护进程配置，可在能直连 GHCR 的机器上预拉后导出，再传到目标机导入：

  ```bash
  # 可访问 GHCR 的机器
  docker pull ghcr.io/zsrs2577/github-release-watch:v0.2.0
  docker save ghcr.io/zsrs2577/github-release-watch:v0.2.0 | gzip > gw-image-v0.2.0.tar.gz

  # 目标机器（文件传到后执行）
  gunzip -c gw-image-v0.2.0.tar.gz | docker load
  docker image ls ghcr.io/zsrs2577/github-release-watch
  ```

  导入后按第 2.3 节 `up -d` 即可（本地已有镜像时不会重新拉取；若 Compose 仍尝试联网，
  可在 `up -d` 加 `--pull never`）。若环境提供可代理 GHCR 的 registry mirror，也可按该
  mirror 的说明配置（Docker 的 `registry-mirrors` 通常只对 Docker Hub 生效，GHCR 等仓库
  往往需要在 containerd/registry 的 `hosts.toml` 或代理中显式配置；不确定时优先用上面的
  守护进程代理或 `docker load` 方案）。
- 校验代理可用性（在宿主机上）：

  ```bash
  curl -x http://192.168.4.5:7897 -sSI https://ghcr.io/v2/ | head -n 3
  ```

## 5. 首次启动与登录

### 5.1 首次启动自动生成的内容

在 `/data` 下（按实际实现逐步生成）：

- SQLite 数据库（WAL）；
- TOTP 密钥文件 `/data/totp_secret`（0600）；
- 未通过 `APP_MASTER_KEY` 提供主密钥时的 `/data/master.key`（0600）；
- 未通过 `APP_PASSWORD` / `APP_PASSWORD_HASH` 指定管理员密码时的初始密码明文文件
  `/data/admin_password`（0600）；
- 日志目录 `/data/logs/`。

若你在 `deploy/.env` 中提供了 `APP_PASSWORD` 或 `APP_PASSWORD_HASH`，则使用你提供的密码，
不会生成初始密码文件（或不再使用该文件）。

### 5.2 获取自动生成的初始管理员密码

推荐用 CLI 查看（不把明文写入日志/聊天）：

```bash
# 容器运行中
docker exec release-watch-app python -m app.cli password show
```

也可以直接读取文件（文件权限 0600，属主 10001；宿主机上需 `sudo`）：

```bash
docker exec release-watch-app cat /data/admin_password
sudo cat data/admin_password
```

把密码存入密码管理器后，可以删除该明文文件；数据库只保存 Argon2 哈希，不会因此丢失登录能力。
不要将密码或文件内容粘贴到 Issue、聊天工具或日志中。

若要在启动前自定义密码（可写进 `deploy/.env`）：

- 推荐 `APP_PASSWORD_HASH`（Argon2 哈希）：在仓库根目录生成哈希并单引号写入 `.env`：

  ```bash
  cd backend && uv run python -m app.cli password hash   # 本地有 uv 环境时；别名 password-hash 也可用
  # 或使用镜像（需已拉取镜像与可用的 /data）：
  docker compose -f deploy/docker-compose.yml run --rm app python -m app.cli password hash
  ```

  写入示例：`APP_PASSWORD_HASH='$argon2id$v=19$...'`。
- 临时可用 `APP_PASSWORD`（明文，长度不足 12 位会拒绝启动）；明文会出现在 `docker inspect`
  与容器环境中，不推荐长期使用。
- 修改管理员密码/哈希后应用会撤销全部现有会话，需要重新登录。

### 5.3 获取 TOTP 密钥并登录

```bash
docker exec -it release-watch-app python -m app.cli totp show
```

命令标准输出两行：第 1 行为 Base32 密钥，第 2 行为 `otpauth://totp/...` URI；把密钥或 URI 添加到
认证器（如 Bitwarden）。TOTP 为强制第二因素（本版本不提供关闭选项）；
`totp reset` 会重置密钥并撤销全部会话：

```bash
docker exec -it release-watch-app python -m app.cli totp reset
```

随后在浏览器打开 `http://<宿主机>:34423/`（默认端口；改过 `APP_PORT` 则用对应端口；也可使用
外部独立反代提供的 HTTPS 地址），
使用管理员密码 + TOTP 登录。

### 5.4 登录后的设置页配置

首次登录后，在设置页完成：

- **LLM**：填写 OpenAI 兼容的 base URL（如 `https://api.openai.com/v1`）、API key、模型名；
  仅支持 chat completions 协议，API key 加密存储。需要代理时填写 `llm_proxy`
  （如 `http://192.168.4.5:7897`）。
- **GitHub OAuth App**：在 GitHub 创建 OAuth App，把 Authorization callback URL 填为
  `<public_base_url>/api/github/oauth/callback`；在设置页填写 Client ID / Client Secret 并连接授权。
  默认 scope `read:user`；需要私有仓库时改为包含 `repo` 后重新连接。
- **`public_base_url`**：对外访问地址（协议 + 域名，如 `https://monitor.example.com`），用于 OAuth
  回调地址与 Secure Cookie 判断。若由外部独立进程提供 HTTPS，请确保其传递
  `X-Forwarded-Proto` / `X-Forwarded-Host` 等头，并在设置页开启 `trust_proxy_headers`；
  仅本机/内网 HTTP 访问时可留空。
- **代理**：`github_proxy`（GitHub API / Atom / `git ls-remote`）与 `llm_proxy`（LLM 请求），
  受限网络下填 `http://192.168.4.5:7897`。这些是设置页敏感项，不走环境变量。
- **调度**：仓库默认检查间隔 60 分钟，可按仓库覆盖；其余并发、审核、认证参数可在设置页调整，
  保存后实时生效。
- 首次可设置 `APP_PUBLIC_BASE_URL`（见 `env.example`）作为 `public_base_url` 的初始值；
  设置页保存后以数据库中的设置为准。

## 6. 升级、回滚与备份恢复

### 6.1 升级

1. 先备份（第 6.3 节），尤其是升级前。容器升级/停止时，调度器会把仍处于 `running` 的任务立即回队（不消耗失败重试次数），新容器启动时会立即回收上次遗留的 `running` 任务；compose 已设置 `stop_grace_period: 30s`，请不要改用更短的停止宽限，以免中断状态持久化。
2. 拉取并启动新标签（数据库迁移通常在后端启动时自动执行；也可先手动执行
   `docker exec release-watch-app python -m app.cli migrate`，以实际实现为准）：

   ```bash
   # 修改 deploy/.env 的 IMAGE_TAG，或在命令行覆盖
   export IMAGE_TAG=v0.2.0
   docker compose -f deploy/docker-compose.yml pull
   docker compose -f deploy/docker-compose.yml up -d
   ```

3. 等待容器 `healthy`，执行 `/healthz` 检查，并登录验证页面与数据。
4. 如需清理旧镜像可执行 `docker image prune`；注意保留可能需要回滚的旧标签镜像。

- 镜像依赖由 `backend/uv.lock` 锁定（`uv sync --frozen --no-dev`），前端在镜像构建阶段用
  `npm ci` 构建；不要在服务器上重新构建前端或后端。

### 6.2 回滚

- 把 `IMAGE_TAG` 改回旧版本/旧 sha 标签，执行 `docker compose -f deploy/docker-compose.yml pull`
  与 `up -d`。
- 数据库迁移是向前的；如果新版本已经修改了数据库结构，旧镜像可能无法读取新库。**升级前备份**
  并在需要回滚时先恢复对应备份（下节），不要只切换镜像而忽略数据库状态。
- 恢复后确认 `/healthz`、登录、仓库与版本数据正常。

### 6.3 备份与恢复

**需要备份的内容**（全部含敏感信息，必须加密保存、限制访问）：

- `data/`：SQLite 数据库（含 WAL 文件）、`totp_secret`、自动生成的 `master.key`、
  初始密码文件 `admin_password`（若仍存在）、日志与导出文件；
- `deploy/.env`（若存在）：可能含 `APP_MASTER_KEY`、`APP_PASSWORD` / `APP_PASSWORD_HASH`、
  `IMAGE_TAG` 等；
- **主密钥**：若由 `APP_MASTER_KEY` 提供，它在 `deploy/.env` 中；若留空自动生成，则在
  `data/master.key` 中。主密钥必须与数据库一起/配套保存；丢失后已加密的 LLM API key、
  GitHub OAuth 凭据等无法解密，只能重新录入。

推荐的一致性备份（先停止 app，保证 SQLite WAL 一致）：

```bash
# 仓库根目录
docker compose -f deploy/docker-compose.yml stop app
backup="release-watch-backup-$(date +%F-%H%M).tar.gz"
if [ -f deploy/.env ]; then
  sudo tar -czf "$backup" data deploy/.env
else
  sudo tar -czf "$backup" data
fi
docker compose -f deploy/docker-compose.yml start app
ls -l "$backup"   # 该文件名已被 .gitignore 忽略；建议移到加密存储介质，不要留在仓库内
```

- 归档包含密钥与密码明文/哈希，必须加密保存；如另行单独保存主密钥，注意与备份分开存放。
- 不能停机时，可对 `data/` 下的 SQLite 主库使用在线备份（如 `sqlite3 <db> ".backup ..."`），
  并同时备份 `totp_secret`、`master.key` 等文件；数据库文件名以后端实现为准。
- 建议至少做一次恢复演练。

**恢复**：

```bash
# 仓库根目录；先停容器
docker compose -f deploy/docker-compose.yml down

# 将归档中的 data/（以及 deploy/.env，如有）恢复回仓库根目录（先保留当前现场）
# sudo tar -xzf release-watch-backup-YYYY-MM-DD-HHMM.tar.gz

sudo chown -R 10001:10001 data
sudo chmod 700 data
chmod 600 deploy/.env 2>/dev/null || true

docker compose -f deploy/docker-compose.yml up -d
```

恢复后执行 `/healthz` 与登录验证；确认 `APP_MASTER_KEY` / `data/master.key` 与备份匹配，
否则敏感字段无法解密。外部反代与域名配置属于外部环境，不在本备份范围内。

## 7. 日志、健康检查与故障排查

### 7.1 日志与健康

```bash
# 应用日志（Docker 捕获 stdout/stderr）
docker compose -f deploy/docker-compose.yml logs -f --tail=200 app
# 应用自己写入的轮转日志（位于持久卷内）
sudo ls -l data/logs
# 健康状态与健康检查
docker inspect --format '{{.State.Health.Status}}' release-watch-app
curl -fsS http://127.0.0.1:34423/healthz   # 默认宿主机端口 34423；改过 APP_PORT 请替换
```

- 镜像健康检查探测 `http://127.0.0.1:8000/healthz`（HTTP 200 且 `"status":"ok"`），
  间隔 30s、启动宽限 30s、重试 3 次；compose 不重复定义 healthcheck。
- 日志驱动为 `json-file`，限制 `max-size=10m`、`max-file=3`；日志中不应出现密钥、密码、
  TOTP 密钥。如发现请按安全事件处理并轮换相关凭据。`APP_LOG_LEVEL` 可调日志级别。

### 7.2 故障排查

| 现象 | 处理 |
|---|---|
| `docker compose` 报 `env_file` 的 `required` 字段错误 | Compose 版本低于 v2.24：升级 Docker Compose；本 compose 依赖可选的 `env_file` 长语法 |
| `pull access denied` / `unauthorized` / `denied: requested access to the resource is denied` | 包为私有或未登录/无权限：按第 2.2 节 `docker login ghcr.io`（PAT 需 `read:packages`），或把包设为 public；确认镜像名与标签存在 |
| 拉取超时、`TLS handshake timeout`、`dial tcp` 失败 | 网络受限：按第 4 节为 Docker 守护进程配置代理 `http://192.168.4.5:7897`，用 `docker info \| grep -i proxy` 验证；或预拉后 `docker load` |
| `proxyconnect tcp ...` 或代理连接失败 | 代理地址不可达：在宿主机 `curl -x http://192.168.4.5:7897 -sSI https://ghcr.io/v2/` 验证；检查 drop-in 路径与 `systemctl restart docker` |
| 容器 `unhealthy` / 反复重启 / 启动失败 | 先看 `docker compose -f deploy/docker-compose.yml logs --tail=200 app`：常见为 `/data` 权限错误、`APP_MASTER_KEY` 格式错误（必须 base64 32 字节）、`APP_PASSWORD` 长度不足 12、端口被占用或环境变量格式错误 |
| `PermissionError` / `unable to open database file`（`/data` 下） | 宿主机 `data/` 属主不是 10001：`sudo chown -R 10001:10001 data && sudo chmod 700 data` 后 `up -d` |
| `Bind for 0.0.0.0:34423 failed: port is already allocated` | 宿主机 34423 被占用：在 `deploy/.env` 设置 `APP_PORT=9000` 后 `up -d`（容器内仍为 8000）；注意 shell 中导出的 `APP_PORT` 优先于 `.env` |
| 修改 `.env` 后容器环境变量没变 | 需要 `docker compose -f deploy/docker-compose.yml up -d` 重建容器；`restart` 不会重新注入环境变量 |
| `The "argon2id" variable is not set` 警告且 `APP_PASSWORD_HASH` 被截断 | `.env` 中含 `$` 的值未加单引号：改为 `APP_PASSWORD_HASH='$argon2id$...'` |
| 登录后 OAuth 回调错误 / `redirect_uri` 不匹配 | 检查设置页 `public_base_url` 与 GitHub OAuth App 的回调地址是否为 `<public_base_url>/api/github/oauth/callback`；外部 HTTPS 反代需传递 `X-Forwarded-Proto`/`X-Forwarded-Host` 并开启 `trust_proxy_headers` |
| 应用无法访问 GitHub / LLM API | 容器内出站受限：在设置页配置 `github_proxy` / `llm_proxy`（`http://192.168.4.5:7897`）；查看 app 日志确认网络/超时错误 |
| 健康检查长时间 `starting` | 首次启动要初始化数据库/密钥/TOTP，稍等；持续不健康时看 `docker logs` 与 `data/logs`，确认没有因必填配置错误退出 |
| 升级后功能异常 | 回滚镜像标签或恢复升级前备份（第 6.2/6.3 节），再检查数据库迁移与版本标签 |

> 排查时不要将 `docker compose config`、`docker inspect` 或 `.env` 内容粘贴到公共渠道——其中包含
> 真实环境变量值。

## 8. CI/CD 说明

- **工作流**：[`.github/workflows/ci.yml`](../.github/workflows/ci.yml)
  - 触发：push 到 `dev` / `main`、push 标签 `v*`、`pull_request`、`workflow_dispatch`。
  - `backend`：`actions/setup-python@v7`（Python 3.14）+ `pip install uv==0.13.6`，在 `backend/`
    执行 `uv sync --frozen` 与 `uv run --frozen pytest`。
  - `frontend`：`actions/setup-node@v7`（Node 24，npm 缓存）执行 `npm ci`、`npm run type-check`、
    `npm run build`。
  - `image`：非 PR 且 `dev`/`main`/`v*`/`workflow_dispatch` 时运行；需要 `backend` 与 `frontend`
    通过；用 `docker/setup-buildx-action@v4`、`docker/login-action@v4`（`GITHUB_TOKEN`）、
    `docker/metadata-action@v6`、`docker/build-push-action@v7`，上下文 `.`、`file: Dockerfile`、
    `platforms: linux/amd64`、`cache-from/to: type=gha`，推送到
    `ghcr.io/<owner>/<repo>`（本仓库为 `ghcr.io/zsrs2577/github-release-watch`）。
  - `image-pr`：PR 时仅构建镜像、不登录、不推送，提前验证 Dockerfile 与前后端构建。
  - `smoke`：`needs: image`，用 `GITHUB_TOKEN` 登录 GHCR，按**版本标签**与**完整 sha 标签**拉取刚
    推送的镜像；创建 named volume 并先用一次性 root 容器把卷内 `/data` 交给 `10001:10001`，
    再以 `--read-only --tmpfs /tmp --user 10001:10001 --security-opt no-new-privileges:true`
    启动容器，轮询 `http://127.0.0.1:34423/healthz` 直到 HTTP 200 且 `status == "ok"`；
    失败时打印容器日志，最后清理容器与卷。
- 权限：工作流默认 `contents: read`；`image` 额外 `packages: write`，`smoke` 额外 `packages: read`；
  全程只用内置 `GITHUB_TOKEN`，**不需要任何 GitHub Secrets**。
- 镜像由 Actions 构建并推送 GHCR，**不要在本地/服务器执行 `docker build`**。本地做静态校验即可：

  ```bash
  docker compose -f deploy/docker-compose.yml config --quiet    # 不需要 deploy/.env
  docker compose -f deploy/docker-compose.yml config --images   # 确认镜像与标签
  python3 -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))"
  ```

- 标签规则见第 2.1 节；版本号来自 `backend/pyproject.toml`（唯一硬编码版本源）。
- 分支推送规则见 [`VERSION.md`](../VERSION.md)：`dev`/`main` 推送前需用户确认；`dev-dev` 不推送。
  因此工作流触发前请按项目流程合并与确认。
- 当前只构建 `linux/amd64`，不包含 `linux/arm64`；ARM 主机需自行扩展工作流（增加 QEMU 与
  `platforms`），当前不在交付范围。

## 9. 安全说明

- **容器**：非 root（`10001:10001`）、根文件系统只读、`/tmp` tmpfs、`no-new-privileges`；
  只发布 HTTP 端口。默认发布到宿主机所有网卡；若外部反代与 app 同机，可把 compose 的
  `ports` 改为 `"127.0.0.1:${APP_PORT:-34423}:8000"` 以仅监听本机（自行修改，当前交付按
  `${APP_PORT:-34423}:8000` 发布）。
- **镜像**：不包含任何密钥、密码或 `.env` 文件；业务变量只在运行时通过 `.env`/环境变量注入；依赖按
  `backend/uv.lock` 与 `frontend/package-lock.json` 锁定，不安装 dev 依赖。
- **数据**：`data/` 权限 700、属主 10001；`deploy/.env` 权限 600 且不入库；初始密码文件与 TOTP
  密钥文件（0600）只在 `/data` 内；主密钥不进入镜像与数据库。
- **外部 HTTPS**：若对外暴露到公网，务必由外部独立进程终止 TLS；应用只监听 HTTP。启用
  `public_base_url`、`trust_proxy_headers` 与 `cookie_secure` 时确保只有可信反代能访问 app 端口。
- **凭据**：GHCR PAT 仅授予 `read:packages`；Linux 上建议使用 `docker login` 后及时
  `docker logout`；不要把密码、TOTP 密钥、哈希或备份归档发到聊天/Issue/日志。
- **备份**：包含全部敏感数据，必须加密保存并做恢复演练；`release-watch-backup-*.tar.gz` 已在
  `.gitignore` 中忽略，但仍应移到仓库外保存。

## 10. 配置校验与已知限制

```bash
# Compose 配置校验（deploy/.env 可选；如需临时 .env 验证，验证后立即删除，不要保留真实密钥）
docker compose -f deploy/docker-compose.yml config --quiet
docker compose -f deploy/docker-compose.yml config --images
docker compose -f deploy/docker-compose.yml config | grep -E 'image:|published:|APP_PORT:'

# YAML 语法校验
python3 - <<'PY'
import yaml
yaml.safe_load(open('deploy/docker-compose.yml', encoding='utf-8'))
yaml.safe_load(open('.github/workflows/ci.yml', encoding='utf-8'))
print('YAML OK')
PY
```

已知限制与约定：

- 需要 Docker Compose v2.24+（可选 `env_file` 的 `required: false` 字段）；
- 镜像仅 `linux/amd64`，未构建 `linux/arm64`；
- `APP_PORT` 在 Compose 中只影响宿主机发布端口（默认 34423），容器内固定监听 `8000`；
- 本项目只提供标准 HTTP 服务；HTTPS、域名、反向代理与证书由外部独立进程负责，不提供其配置；
- CLI 已实现：`migrate`、`password show|reset|hash`（别名 `password-hash`）、
  `totp show|reset`、`import-legacy <dir>`、`export <dir>`；`totp show` 输出 Base32 密钥与 otpauth URI 两行，
  可用 `python -m app.cli --help` 查看；
- 不提供本地镜像构建；镜像只由 GitHub Actions 构建并推送 GHCR。
