# GitHub Release Watch · 部署说明（deploy/）

本目录是部署配置骨架，不包含应用业务代码：

| 文件 | 作用 |
|---|---|
| `app.Dockerfile` | 后端镜像：python:3.12-slim + uv 锁定依赖（`uv sync --frozen --no-dev`），非 root UID 10001，`/healthz` 健康检查，uvicorn 单 worker |
| `docker-compose.yml` | `app`（仅内部 8000，不发布端口）+ `openresty`（发布 80/443，静态托管前端并反代后端） |
| `openresty/default.conf` | TLS、80→443 跳转、登录/API 限速、SPA `try_files`、`/api/`、`/api/auth/login`、`/healthz` 反代、安全头与 CSP |
| `env.example` | 环境变量模板（不含真实密钥）；复制为 `deploy/.env` 后填写 |
| `certs/.gitkeep` | 占位目录，TLS 证书放到 `deploy/certs/` |

> **当前阶段说明**：项目处于初始化阶段。后端目前只有 `/healthz` 骨架，登录、会话、TOTP 初始化与 CLI（`totp show|reset`、`password-hash`、`migrate`、`import-legacy`、`export`）**尚未实现**；前端为骨架。本文档描述目标部署流程，涉及尚未实现功能的地方已标注。**在 CLI 实现前，首次登录与 TOTP 查看暂不可用。**

以下命令默认在**仓库根目录**执行（`docker compose -f deploy/docker-compose.yml ...`）；如已 `cd deploy`，可省略 `-f deploy/docker-compose.yml`。

## 架构与路径

```
Browser ──HTTPS 443──> openresty ──/api/*、/healthz──> app:8000（仅 Docker 内网）
                         └─ 静态资源：frontend/dist → /usr/share/nginx/html
app（uvicorn 单 worker，UID 10001，只读根文件系统，/data 持久卷）
  └─ 出站：github.com、LLM API（Docker bridge 网络 NAT，未设 internal）
```

Compose 中路径均相对 `deploy/` 解析：

| 宿主机（仓库内） | 容器内 | 说明 |
|---|---|---|
| `../data`（仓库根 `data/`） | `/data` | SQLite（WAL）、`totp_secret`、导出文件；唯一持久数据卷 |
| `./certs/fullchain.pem`、`./certs/privkey.pem` | `/etc/nginx/certs/`（ro） | TLS 证书与私钥 |
| `./openresty/` | `/etc/nginx/conf.d/`（ro） | OpenResty 站点配置 |
| `../frontend/dist` | `/usr/share/nginx/html`（ro） | 前端构建产物 |
| `../backend` | 构建上下文 | 镜像构建上下文（`backend/.dockerignore` 排除 `.venv/`、`tests/`、缓存、`.env`） |

`app` 只 `expose` 8000，不发布端口；公网只暴露 `openresty` 的 80/443。`app` 仍需出站访问 GitHub 与 LLM API，因此网络未设为 `internal: true`。

## 1. 前置条件

- Docker Engine 23+ 与 Docker Compose v2（镜像构建使用 BuildKit 的 cache mount）。
- 域名已解析到服务器；防火墙/安全组放行 80、443（80 用于跳转，ACME HTTP-01 也需要 80）。
- 服务器能访问 PyPI（构建时安装锁定依赖）和容器镜像仓库（`python:3.12-slim`、`ghcr.io/astral-sh/uv:0.13.6`、`openresty/openresty:1.27-alpine`）。
- app 能出站访问 GitHub / LLM API；若服务器必须经代理出站，见「待确认事项」。
- 准备管理员密码（或 Argon2 哈希）与 `openssl`。

## 2. 构建前端

前端构建产物不随仓库分发（`frontend/dist/` 在 `.gitignore` 中），需在部署机本地构建：

```bash
cd frontend
npm ci
npm run build
```

产物应包含 `frontend/dist/index.html` 与 `frontend/dist/assets/`。当前前端使用 npm（有 `package-lock.json`）；如改用其他包管理器，请相应替换命令。

## 3. 准备宿主机目录与权限

```bash
# 仓库根目录
sudo mkdir -p data
sudo chown -R 10001:10001 data
sudo chmod 700 data
install -d -m 755 deploy/certs
```

- `data/` 必须属于 UID/GID **10001**：app 以 `10001:10001` 运行且根文件系统只读，容器内无法修复宿主机目录权限；权限不对会导致 SQLite / TOTP 密钥写入失败。
- TOTP 密钥文件 `data/totp_secret` 由后端首次启动生成（设计权限 0600），无需手工创建。
- 将证书放入 `deploy/certs/`（见下节）；证书文件已被根 `.gitignore` 忽略。

## 4. 域名与 TLS 证书

1. 修改 `deploy/openresty/default.conf` 中**两处** `server_name monitor.example.com;`（80 与 443 的 server 块）为实际域名。当前 `monitor.example.com` 是占位符。
2. 准备证书并放到：
   - `deploy/certs/fullchain.pem`（含中间链的完整证书）
   - `deploy/certs/privkey.pem`（私钥；建议 `chmod 600`，OpenResty master 以 root 读取）
3. 如文件名不同，同步修改 `default.conf` 中 `ssl_certificate` / `ssl_certificate_key`。

**证书方式待用户确认**（见「待确认事项」）。可选：

- **acme.sh / certbot（DNS-01）**：不依赖 80 端口，推荐；续期后的 reload 命令可用
  `docker compose -f deploy/docker-compose.yml exec openresty nginx -s reload`。
- **ACME HTTP-01**：需要 80 端口可公网访问。当前 80 的 server 仅做 301 跳转，**尚未添加** challenge location；如选这种方式，需要在该 server 增加 `/.well-known/acme-challenge/` 的静态 location 并挂载 webroot（或改用 standalone 模式时临时停 openresty）。
- **云厂商托管证书 / 已有证书**：直接下载/复制为上述两个文件；续期后同样 reload OpenResty。

注意：当前 `limit_req` 按 `$binary_remote_addr` 限速，默认**不信任任何前置代理**。如果在 OpenResty 前还有 CDN、云 WAF 或负载均衡，需要配置 `set_real_ip_from` / `real_ip_header`，否则所有请求会被算作代理 IP，登录限速可能误伤或失效。

## 5. 配置环境变量（deploy/.env）

```bash
cd deploy
cp env.example .env
chmod 600 .env
openssl rand -base64 32     # 输出填入 APP_MASTER_KEY
```

编辑 `deploy/.env`：

- **管理员密码（二选一，只填一个，另一个留空）**：
  - 推荐 `APP_PASSWORD_HASH`：Argon2 哈希，`docker inspect` / 容器环境变量中不出现明文。
    生成（`app/cli` 实现后）：`cd backend && uv run python -m app.cli password-hash`，或构建镜像后：
    `docker compose -f deploy/docker-compose.yml run --rm app python -m app.cli password-hash`。
    把输出用**单引号**包裹写入：`APP_PASSWORD_HASH='$argon2id$...'`。
  - 临时/应急可用 `APP_PASSWORD`（明文）：注意其会出现在 `docker inspect` 与容器环境中，请仅在 CLI 实现前临时使用，并确保 `.env` 权限 600。
  - **当前 `app/cli.py` 与 `password-hash` 尚未实现**，首次启动若要用明文，请先临时设置 `APP_PASSWORD`；待 CLI 落地后改为哈希并重新 `up -d`（后端会因密码指纹变化撤销全部会话）。
- **`APP_MASTER_KEY`（必填）**：base64 编码的 32 字节随机数，用于 AES-GCM 加密存储 LLM API key 等。丢失后已加密字段无法解密，只能重新录入；请不要与数据备份放在一起，单独加密备份。
- 其余默认值：`APP_SESSION_DAYS=30`、`APP_SESSION_MAX_DAYS=90`、`APP_ELEVATE_MINUTES=5`、`APP_TZ=Asia/Shanghai`、`APP_TOTP_FILE=/data/totp_secret`，一般无需修改。`APP_TZ` 会由 compose 同时设置容器的 `TZ`。
- **含 `$` 的值必须用单引号包裹**（尤其 `APP_PASSWORD_HASH` 与含 `$` 的密码）：Compose 会对 `.env` 做 `${VAR}` 变量替换，未加引号的 `$argon2id$...` 会被破坏并打印 `The "argon2id" variable is not set` 警告。详见 `env.example` 顶部说明。
- `deploy/.env` 同时承担两个角色：Compose 的自动变量替换来源（`TZ: ${APP_TZ:-Asia/Shanghai}` 等）和 app 容器的 `env_file`。修改 `.env` 后执行 `docker compose -f deploy/docker-compose.yml up -d` 使 app 容器重建生效。
- 不要提交 `deploy/.env`（根 `.gitignore` 已忽略）。

## 6. 启动

```bash
# 仓库根目录
docker compose -f deploy/docker-compose.yml up -d --build
```

- 首次会构建 `github-release-watch-app:local`（`uv sync --frozen --no-dev` 安装锁定依赖，不安装 dev 依赖）并拉取 `openresty/openresty:1.27-alpine`。
- 只发布 OpenResty 的 80/443；app 不发布端口。
- OpenResty 通过 `depends_on: condition: service_healthy` 等待 app 健康检查通过（app 的 `HEALTHCHECK` 定义在镜像内，探测 `http://127.0.0.1:8000/healthz`）。
- 查看状态：`docker compose -f deploy/docker-compose.yml ps`（app 应为 `healthy`）。
- 停止并保留数据：`docker compose -f deploy/docker-compose.yml down`（`data/` 与 `.env` 不会被删除）。

## 7. 首次启动与 TOTP（CLI 尚未实现）

设计流程：后端首次启动时在 `/data/totp_secret` 生成随机 TOTP 密钥（0600），日志只提示「TOTP 已初始化，请运行 CLI 查看」，**不打印密钥**；在宿主机执行 CLI 查看/重置：

```bash
docker exec -it release-watch-app python -m app.cli totp show
docker exec -it release-watch-app python -m app.cli totp reset
```

将 `totp show` 输出的密钥录入 TOTP 应用（如 Bitwarden）。密钥本身不是一次性的，每 30 秒变化的 6 位验证码才是一次性的；TOTP 重置会撤销所有会话。

**当前限制（必须知悉）**：

- 后端处于初始化骨架阶段，只有 `/healthz`；`app/cli.py` 尚未创建，`totp show|reset`、`password-hash`、`migrate`、`import-legacy`、`export` 子命令**均未实现**。
- 在当前阶段启动容器，不会生成 `data/totp_secret`，登录页面/接口也尚不存在；需等后端阶段 0 实现后再执行首次登录与 TOTP 初始化。
- 待后端生成 `data/totp_secret` 且 CLI 尚未落地时，如确需取码，可由宿主机管理员临时读取该文件（`sudo cat data/totp_secret`）；该文件含 TOTP 密钥，**不得**写入日志、聊天记录、工单或提交历史，CLI 可用后应改用 `totp show`。

## 8. 健康检查与冒烟测试

```bash
# 公网健康检查（返回 {"status":"ok"}）
curl -fsS https://monitor.example.com/healthz

# 容器健康状态（应输出 healthy）
docker inspect --format '{{.State.Health.Status}}' release-watch-app

# HTTP 应 301 跳转到 HTTPS
curl -sI http://monitor.example.com | head -n 3

# 证书信息与有效期
openssl s_client -connect monitor.example.com:443 -servername monitor.example.com </dev/null 2>/dev/null \
  | openssl x509 -noout -subject -issuer -dates
```

- `/healthz` 由 OpenResty 反代到 `app:8000`，不限速、不记访问日志。
- 登录实现后做冒烟测试：HTTPS 打开站点 → 密码 + TOTP 登录 → 刷新页面会话保持 → 退出登录。
- 也可做容器内探活：`docker compose -f deploy/docker-compose.yml exec app /opt/venv/bin/python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/healthz').read().decode())"`。

## 9. 日常运维

### 日志

```bash
docker compose -f deploy/docker-compose.yml logs -f app
docker compose -f deploy/docker-compose.yml logs -f openresty
```

- 两个服务都使用 `json-file` 日志驱动并限制 `max-size=10m`、`max-file=3`，避免日志无限增长。
- 日志中不应出现密钥、密码、TOTP 密钥；如发现请按安全事件处理并轮换相关凭据。

### 重启与配置变更

```bash
# 修改 .env 后（up -d 会重建 app 使环境变量生效）
docker compose -f deploy/docker-compose.yml up -d

# 重启单个服务
docker compose -f deploy/docker-compose.yml restart app
docker compose -f deploy/docker-compose.yml restart openresty

# 修改 openresty/default.conf 后：先校验再热加载
docker compose -f deploy/docker-compose.yml exec openresty nginx -t
docker compose -f deploy/docker-compose.yml exec openresty nginx -s reload
```

- OpenResty 使用 Docker 内置 DNS（`127.0.0.11`，`valid=10s`）动态解析 `app`；**app 容器重建换 IP 后通常无需手动 reload OpenResty**，最多约 10 秒生效。
- 修改 `server_name`、证书路径或限速配置后需要 reload/recreate OpenResty 才生效。

### 升级

1. 先备份（见下节）。
2. 更新代码/版本；如前端有改动，重新执行 `cd frontend && npm ci && npm run build`。
3. 重新构建并启动：`docker compose -f deploy/docker-compose.yml up -d --build`。
4. 数据库迁移（设计命令，**CLI 尚未实现**）：
   `docker compose -f deploy/docker-compose.yml run --rm app python -m app.cli migrate`。
   后端实现迁移 CLI 后，升级步骤以它为准；升级前务必备份。
5. 健康检查 + 登录冒烟测试（见第 8 节）。
6. 清理旧镜像（可选）：`docker image prune`（注意不要误删正在使用的镜像）。

- 后端依赖由 `backend/uv.lock` 锁定；升级依赖后需重新 `uv lock` 并提交，Dockerfile 使用 `uv sync --frozen --no-dev`，不会在构建时擅自解析新版本。
- Dockerfile 固定 `ghcr.io/astral-sh/uv:0.13.6`，OpenResty 固定 `openresty/openresty:1.27-alpine`；升级前请查看对应版本的变更与兼容性（尤其是 `uv.lock` 格式）。

### 备份

需要备份的内容：

- `data/`：SQLite 数据库（WAL）、`data/totp_secret`、导出文件等；
- `deploy/.env`：含 `APP_MASTER_KEY` 与管理员密码/哈希；
- 备份**包含全部敏感信息**，必须加密保存、限制访问，并至少做一次恢复演练。证书可重签，可单独备份。

推荐的一致性备份（停 app 后复制，保证 SQLite WAL 一致）：

```bash
docker compose -f deploy/docker-compose.yml stop app
sudo tar -czf "release-watch-backup-$(date +%F-%H%M).tar.gz" data deploy/.env
docker compose -f deploy/docker-compose.yml start app
```

- 若不能停 app，可使用 SQLite 在线备份：`sqlite3 data/<db>.db ".backup '/path/to/backup.db'"`（数据库文件名以后端实现为准）。
- 恢复：停止 app → 将备份解包回 `data/`（属主恢复为 `10001:10001`，权限 700）与 `deploy/.env`（权限 600）→ 启动 → 健康检查与登录验证。`APP_MASTER_KEY` 必须与备份匹配，否则已加密的 LLM key 等无法解密。
- 恢复演练时建议在不影响正式环境的目录/主机进行。

## 10. 安全说明

- **app 容器**：不发布端口（仅 `expose`），只经 Compose 内网被 OpenResty 访问；`user: "10001:10001"`；`read_only: true` + `tmpfs: ["/tmp"]`；`security_opt: ["no-new-privileges:true"]`。除 `/data` 与 `/tmp` 外不可写。
- **镜像**：不包含任何密钥/构建参数；业务变量只在运行时通过 `env_file` 注入。镜像内安装 `git`（供后端 `git ls-remote`）、`ca-certificates`、`tzdata`，不安装 dev 依赖。
- **OpenResty**：TLS 1.2/1.3、HSTS、CSP、`X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff`、`Referrer-Policy`、`Permissions-Policy`；只反代 `/api/` 与 `/healthz`；FastAPI 文档（`/docs`、`/redoc`、`/openapi.json`）由后端在生产关闭；`server_tokens off`。
- **限速**：登录 `5r/m`（`burst=3`），API `30r/s`（`burst=60`），超限返回 429；后端另有登录限速与 TOTP 防重放。
- **CSP**：`img-src 'self' data:`，不加载 release 正文中的远程图片；Markdown 渲染的 XSS 消毒由前端 DOMPurify 与后端输出策略共同保证。
- **代理信任**：app 的 uvicorn 启用 `--proxy-headers` 且 `--forwarded-allow-ips '*'`，信任 Compose 内网 OpenResty 传入的 `X-Forwarded-For` / `X-Forwarded-Proto`。这是基于 app 未发布端口、仅在内部网络可达的前提；**不要把 app 端口发布到公网**，也不要让不受信任的容器加入 `rw-net`。若改变网络拓扑，请收紧该信任范围。
- **宿主机**：`deploy/.env` 权限 600 且不入库；`deploy/certs/privkey.pem` 限制为 root 可读；`data/` 属主 10001、权限 700。避免用 `docker inspect`、`docker compose config` 的输出排查问题并粘贴到公共渠道（这些输出含环境变量值）。
- **明文密码**：优先 `APP_PASSWORD_HASH`，避免 `docker inspect` 暴露明文密码；必要时才临时使用 `APP_PASSWORD`。

## 11. 待用户确认事项

1. **域名与证书方式**：使用哪个域名（替换 `monitor.example.com`）；证书采用 acme.sh（DNS-01 推荐 / HTTP-01）、云厂商证书还是已有证书，以及自动续期与 reload 方式。若用 HTTP-01，需要确认是否在 80 端口增加 challenge location 或挂载 webroot。
2. **密码来源**：使用 `APP_PASSWORD_HASH`（推荐）还是 `APP_PASSWORD`（明文）；影响 `password-hash` CLI 可用前的首次启动方式。
3. **网络拓扑**：80/443 是否直接暴露公网，或前面有 CDN / 云 WAF / 负载均衡？若有，需要配置 `set_real_ip_from` 与真实 IP 头，限速才能按真实客户端生效；是否只开 443、80 仅用于 ACME。
4. **出站代理**：服务器访问 GitHub / LLM API 是否需要代理？当前 compose 未注入 `HTTP(S)_PROXY` 等代理环境变量，出站为直连；代理配置按设计由后端设置页承担（阶段 1）。
5. **CLI 与迁移**：`totp show|reset`、`password-hash`、`migrate`、`import-legacy`、`export` 尚未实现；首次上线/升级时这些步骤的具体命令以后端实现为准。
6. **数据库文件名与备份自动化**：当前设计未固定数据库文件名；备份脚本与定时任务待后端与用户确认后补充。
7. **OpenResty 加固**：当前 OpenResty 容器未启用 `read_only`（避免官方镜像写日志/PID 等路径问题）；如需进一步加固（只读根文件系统 + tmpfs、非 root worker 等）需按镜像行为单独验证。
8. **日志与审计留存**：当前 json-file 10MB × 3 轮转；如需集中日志、长期审计或告警再调整。
9. **前端包管理器**：当前固定 npm（有 `package-lock.json`）；如改用 pnpm/yarn 请同步更新构建命令。
10. **站点名称与证书 `server_name`**：如需同时支持多个域名或 IP 访问，需要补充 `server_name` 与证书 SAN。

## 12. 故障排查

| 现象 | 处理 |
|---|---|
| `env file .../.env not found` 或 `docker compose config` 失败 | 尚未创建 `deploy/.env`：`cp deploy/env.example deploy/.env` 并填写；`docker compose config` 也要求 `.env` 存在 |
| `nginx: [emerg] cannot load certificate ...` | 确认 `deploy/certs/fullchain.pem` 与 `privkey.pem` 存在、路径与 `default.conf` 一致、私钥可读；改完后 `nginx -t` / 重启 OpenResty |
| 访问返回 502 Bad Gateway | app 未就绪或崩溃：查看 `docker compose -f deploy/docker-compose.yml logs app` 与 `docker inspect --format '{{.State.Health.Status}}' release-watch-app`；app 重建后最多约 10 秒由 DNS 重新解析 |
| `PermissionError` / `unable to open database file`（`/data`） | 宿主机 `data/` 属主不是 10001：`sudo chown -R 10001:10001 data && sudo chmod 700 data` 后重启 app |
| 登录请求返回 429 | 触发登录限速（`5r/m`，`burst=3`）：等待后重试；重启 OpenResty 会清空共享内存中的限速计数。若前面有代理，按第 4 节配置真实 IP |
| 页面 404 / 空白 | 确认已构建前端且 `frontend/dist/index.html` 存在；compose 将 `../frontend/dist` 只读挂载到 `/usr/share/nginx/html` |
| 构建时 `uv sync` 失败 | 确认服务器可访问 PyPI，且 `backend/uv.lock` 与 `backend/pyproject.toml` 一致（不要在 Dockerfile 中解除 `--frozen`）；`uv.lock` requires-python 为 3.12 |
| `docker compose config` 警告 `The "argon2id" variable is not set` 且哈希被截断 | `.env` 中 `APP_PASSWORD_HASH` 未用单引号包裹：改为 `APP_PASSWORD_HASH='$argon2id$...'` |
| 修改 `APP_TZ` 后容器 `TZ` 未变 | 确认修改的是 `deploy/.env` 并执行 `up -d`（仅 `restart` 不会重新注入新环境变量）；Compose 从 compose 文件所在目录读取 `.env` |
| `docker compose up` 后 app 长时间 `health: starting`、OpenResty 不启动 | 健康检查 `interval=30s`、`start-period=30s`，耐心等待并查看 app 日志；若一直不健康，检查 app 是否因缺少必填环境变量（密码/主密钥）拒绝启动 |
| site 使用了 IP 或非 `monitor.example.com` 的 Host | 修改 `default.conf` 两处 `server_name`，必要时增加 `default_server`；HTTP 跳转使用 `$host` |

## 13. 配置校验（本地）

```bash
# 需要 deploy/.env 存在（可用临时 .env，验证后删除；不要保留含真实密钥的临时文件）
docker compose -f deploy/docker-compose.yml config --quiet

# 仅校验 YAML 语法
python3 -c "import yaml; yaml.safe_load(open('deploy/docker-compose.yml'))"

# 修改 OpenResty 配置后（容器运行中）
docker compose -f deploy/docker-compose.yml exec openresty nginx -t
```

## 14. 已知限制与备注

- `openresty/default.conf` 中 `proxy_pass $app_upstream$request_uri` 采用变量 + `resolver 127.0.0.11` 动态解析，替代设计文档中的静态 `proxy_pass http://app:8000`，以避免 app 容器重建后 OpenResty 缓存旧 IP；功能等价（路径、查询串与请求头均原样转发）。
- 反代读超时设为 `150s`（设计参考值为 60s），以覆盖设计中的 LLM 调用 120s 超时场景（如设置页测试 LLM）。
- `http2 on;` 为 nginx ≥ 1.25.1 的写法（OpenResty 1.27 基于 nginx 1.27.1，支持该写法），替代 `listen 443 ssl http2;`。
- 登录限速 `5r/m + burst=3` 下，连续第 5 次快速请求起返回 429（前 4 次放行），符合 `limit_req` 的 burst 语义。
- 健康检查使用 Python 标准库访问 `/healthz`，不依赖 curl；`--forwarded-allow-ips '*'` 仅因 app 不对外发布端口才可接受。
- 镜像中的 `uv` 与 OpenResty 版本均为固定值；升级前请核对 `uv.lock` 格式与 OpenResty 配置兼容性。
