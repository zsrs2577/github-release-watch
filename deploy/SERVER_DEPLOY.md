# GitHub Release Watch · 服务器 Docker Compose 部署

适用镜像版本：`0.25.0`  
部署形态：单个 app 容器 + SQLite 数据目录；HTTPS 由外部反向代理负责。

---

## 0. 先准备什么

服务器需要：

- Linux + Docker Engine
- Docker Compose v2（`docker compose version`）
- 一个可写目录，例如 `/opt/release-watch`
- 可选：域名 + HTTPS 反向代理（OAuth 回调需要）
- 可选：GitHub 抓取代理（服务器能直连 GitHub 时不需要）

建议配置：1 vCPU / 512 MB–1 GB 内存 / 1 GB 以上磁盘。

> 说明：镜像本身约 121 MB；SQLite 数据随时间增长，主要空间在 `/data`。

---

## 1. 最快部署：独立 Compose

如果服务器上已经 clone 了本仓库，也可以直接使用 `deploy/docker-compose.yml`；它默认把数据放在
仓库根目录的 `../data`，`.env` 放在 `deploy/`。下面用 `/opt/release-watch` 独立目录，避免路径混淆。

在服务器上创建目录：

```bash
sudo mkdir -p /opt/release-watch/data
sudo chown -R 10001:10001 /opt/release-watch/data
sudo chmod 700 /opt/release-watch/data
cd /opt/release-watch
```

创建 `compose.yml`，内容如下：

```yaml
name: github-release-watch

services:
  app:
    image: ghcr.io/zsrs2577/github-release-watch:${IMAGE_TAG:-0.25.0}
    container_name: release-watch-app
    user: "10001:10001"
    environment:
      APP_PORT: "8000"
      APP_DATA_DIR: /data
      FRONTEND_DIST: /app/static
      TZ: ${APP_TZ:-Asia/Shanghai}
      APP_TZ: ${APP_TZ:-Asia/Shanghai}
    ports:
      - "${APP_PORT:-34423}:8000"
    volumes:
      - ./data:/data
    read_only: true
    tmpfs:
      - /tmp
    security_opt:
      - no-new-privileges:true
    restart: unless-stopped
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

创建 `.env`：

```bash
cat > .env <<'EOF'
IMAGE_TAG=0.25.0
APP_PORT=34423
APP_TZ=Asia/Shanghai
EOF
chmod 600 .env
```

说明：

- `APP_PORT` 是宿主机端口，容器内始终是 `8000`
- `./data` 是持久数据目录，必须属于 `10001:10001`
- 升级时只改 `IMAGE_TAG`
- 不要把真实密钥写进 `compose.yml`

启动：

```bash
docker compose pull
docker compose up -d
docker compose ps
```

验证：

```bash
curl -fsS http://127.0.0.1:34423/healthz
```

应返回类似：

```json
{"status":"ok","version":"0.25.0"}
```

查看日志：

```bash
docker compose logs -f --tail=100 app
```

---

## 2. 首次启动后获取三个本地密钥

首次启动时，应用会在 `/data` 自动生成：

| 文件 | 用途 |
|---|---|
| `admin_*` | 首次登录用的管理员密码 |
| `totp_secret` | 登录二次验证的 TOTP 密钥 |
| `master.key` | 加密保存 LLM Key、GitHub OAuth Secret 等敏感设置 |

> 以下命令会输出明文密钥。请在私人终端执行，不要把输出贴到聊天、日志或提交记录里。

### 2.1 管理员密码

自动生成的管理员密码通常在：

```bash
docker compose exec app sh -c 'cat /data/admin_*'
```

也可以查看 CLI 帮助，找到当前版本的管理员密码命令：

```bash
docker compose exec app python -m app.cli --help
```

登录方式：**管理员密码 + TOTP 六位码**，没有额外用户名。

把密码存入密码管理器后，建议删除明文文件，减少泄露面：

```bash
docker compose exec app rm -f /data/admin_*
```

> 删除明文文件不影响已有登录；但以后需要再次查看时，应使用 CLI 重置密码，而不是期待自动重新生成。

### 2.2 TOTP 密钥

```bash
docker compose exec app python -m app.cli totp show
```

会输出 Base32 密钥和 `otpauth://` URI。用支持 TOTP 的认证器：

- 扫描/粘贴 `otpauth://` URI
- 或手动输入 Base32 密钥
-  issuer/label 按输出内容填写

如果密钥丢失或需要更换：

```bash
docker compose exec app python -m app.cli totp reset
```

这会生成新密钥并撤销全部会话，需要重新绑定认证器。

### 2.3 主密钥

```bash
docker compose exec app cat /data/master.key
```

它用于加密：

- LLM API Key
- GitHub OAuth Client Secret / token
- 其他敏感设置

**必须和数据一起备份，但不要和备份放在同一位置。**

如果丢失主密钥，已有加密字段无法解密，只能重新录入。

也可以显式指定主密钥：生成后写入 `.env` 的 `APP_MASTER_KEY`，并在 compose 中传入容器。使用固定主密钥时，**不要**再让应用自动生成另一个；两者必须一致。

生成方式：

```bash
openssl rand -base64 32
```

在 `compose.yml` 的 `environment` 中增加：

```yaml
      APP_MASTER_KEY: ${APP_MASTER_KEY}
```

> 已经运行过并产生加密数据后，不要随意更换主密钥；否则旧密文会解不开。

---

## 3. 拉取镜像的 GHCR 密钥

先直接尝试：

```bash
docker compose pull
```

GHCR 包公开时可匿名拉取，不需要登录。若提示 `unauthorized` / `denied`：

1. GitHub → Settings → Developer settings → Personal access tokens
2. 创建 token：
   - Classic token：勾选 `read:packages`
   - 或 fine-grained token：授予 Packages 读取权限
3. 登录：

```bash
docker login ghcr.io -u <你的 GitHub 用户名>
# 粘贴 PAT 作为密码
```

注意：

- PAT 只用于 `docker login`，不要写进 `.env` 或 compose
- 如果 Docker 由 root 运行，登录也要用 `sudo docker login`
- `docker logout ghcr.io` 可清理凭据

---

## 4. 登录后配置 LLM Key

进入设置页 → **LLM**：

| 字段 | 说明 |
|---|---|
| Base URL | OpenAI 兼容接口，例如 `https://api.deepseek.com/v1` |
| Model | 服务商提供的模型名 |
| API Key | 从模型服务商控制台获取 |
| 温度 / 输出上限 | 按需调整 |

LLM API Key 的获取方式取决于服务商：

- DeepSeek：DeepSeek 控制台的 API Keys 页面
- OpenAI：OpenAI Platform 的 API keys 页面
- 其他 OpenAI 兼容服务：对应控制台的 API Key 页面

保存后点“测试连接”。

- Key 加密保存在数据库，不由接口返回明文
- 更换主密钥后需要重新录入
- 不要把 Key 写进 `compose.yml` / `.env`

---

## 5. GitHub OAuth App（用于提高 API 额度）

不连接 OAuth 也能匿名抓取，但只有 60 次/小时，容易被限流。建议连接。

创建的是 **OAuth App**，不是 GitHub App：

1. GitHub → Settings → Developer settings → OAuth Apps → **New OAuth App**
2. 填写：
   - Application name：任意，例如 `Release Watch`
   - Homepage URL：`https://你的域名`
   - Authorization callback URL：
     ```
     https://你的域名/api/github/oauth/callback
     ```
3. 创建后获取：
   - **Client ID**
   - **Client Secret**（生成后只显示一次）
4. 回到本应用设置页 → **GitHub OAuth**：
   - 填入 Client ID
   - 填入 Client Secret
   - scopes 默认 `read:user`
   - 如需读取私有仓库，改为 `read:user repo`（或等价最小权限）
5. 点击连接 GitHub，完成授权

注意：

- 回调地址必须与 GitHub OAuth App 中填写的**完全一致**
- 使用 HTTPS 域名时，先配置好反向代理和 `public_base_url`
- Client Secret 只写不读，加密保存

---

## 6. GitHub 抓取代理

本应用访问 GitHub 的出站请求由设置页的：

**GitHub → GitHub 抓取代理**

控制，和 Docker 拉镜像的代理是两回事。

如果服务器能访问这个内网代理：

```text
http://local.zsrs1234.cn:43501
```

就在设置页填入。它解析到 `10.8.25.148`，**只在同一内网/VPN 可达**；换到别的服务器要先测试：

```bash
docker compose exec app python - <<'PY'
import httpx
r = httpx.get(
    "https://api.github.com/rate_limit",
    proxy="http://local.zsrs1234.cn:43501",
    timeout=15,
)
print(r.status_code)
PY
```

返回 `200` 才说明服务器能用这个代理。

如果服务器不在该内网：

- 能直连 GitHub：留空
- 不能直连：填服务器所在网络可用的代理
- 代理需要认证时：
  ```text
  http://用户名:密码@代理地址:端口
  ```
  密码含特殊字符时要做 URL 编码；该设置会加密保存

代理只影响 GitHub 抓取，不影响 Docker 拉镜像。Docker 拉取失败时，需要单独给 Docker daemon 配代理，或先在有网络的环境拉取/导入镜像。

---

## 7. HTTPS 反向代理

生产环境建议用 Nginx/Caddy 终止 HTTPS，app 只监听本机端口。

Nginx 示例：

```nginx
server {
    listen 80;
    server_name release.example.com;

    client_max_body_size 20m;

    location / {
        proxy_pass http://127.0.0.1:34423;
        proxy_http_version 1.1;

        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-Host $host;
    }
}
```

用 certbot 或 Caddy 配好证书后，在应用设置页填写：

| 设置 | 值 |
|---|---|
| 对外访问地址 `public_base_url` | `https://release.example.com` |
| 信任反向代理请求头 | 开启 |
| Session Cookie Secure 策略 | `always`（HTTPS 稳定后） |

然后把 compose 的端口从：

```yaml
- "${APP_PORT:-34423}:8000"
```

改成只绑定本机：

```yaml
- "127.0.0.1:${APP_PORT:-34423}:8000"
```

再执行：

```bash
docker compose up -d
```

OAuth 回调最终为：

```text
https://release.example.com/api/github/oauth/callback
```

---

## 8. 升级

升级前先备份（见下一节）。

修改 `.env`：

```bash
sed -i 's/^IMAGE_TAG=.*/IMAGE_TAG=0.25.0/' .env
```

把 `0.25.0` 换成目标版本，然后：

```bash
docker compose pull
docker compose up -d
```

验证：

```bash
curl -fsS http://127.0.0.1:34423/healthz
docker compose logs --tail=100 app
```

不要在生产环境长期使用 `dev` 标签；固定版本或 `sha-...` 标签。

---

## 9. 备份与恢复

### 备份

SQLite 使用 WAL，最稳妥是短暂停容器再打包：

```bash
cd /opt/release-watch
docker compose stop app
tar czf "release-watch-$(date +%F-%H%M).tar.gz" data .env
docker compose start app
```

备份中必须包含：

- `data/data.sq`、`data/data.sq-wal`、`data/data.sq-shm`
- `data/master.key`
- `data/totp_secret`
- `data/admin_*`（如果尚未删除）
- `.env`（如果使用了固定 `APP_MASTER_KEY`）

建议把 `master.key` 单独加密保存到密码管理器，不要只和数据库备份放在一起。

### 恢复

```bash
docker compose stop app
sudo tar xzf release-watch-YYYY-MM-DD-HHMM.tar.gz
sudo chown -R 10001:10001 data
sudo chmod 700 data
docker compose start app
```

恢复后必须使用原来的 `master.key`，否则 LLM Key、GitHub OAuth Secret 等密文无法解密。

---

## 10. 密钥速查表

| 密钥 | 用途 | 从哪里获取/生成 | 存放位置 |
|---|---|---|---|
| GHCR PAT | 拉私有镜像 | GitHub PAT，`read:packages` | `docker login`，不写 compose |
| 管理员密码 | 登录 | 首次启动自动生成 | `/data/admin_*` 或密码管理器 |
| TOTP 密钥 | 登录二次验证 | 首次启动自动生成 | `/data/totp_secret`，认证器 |
| 主密钥 | 加密敏感设置 | 自动生成或 `openssl rand -base64 32` | `/data/master.key` 或 `APP_MASTER_KEY` |
| LLM API Key | 审核 | 模型服务商控制台 | 设置页，加密 |
| GitHub OAuth Client ID | GitHub API 授权 | GitHub OAuth App | 设置页 |
| GitHub OAuth Client Secret | GitHub API 授权 | GitHub OAuth App | 设置页，加密 |
| 代理账号密码 | 出站代理 | 代理服务商/自建代理 | 设置页，加密 |

---

## 11. 常见问题

### 容器起不来

```bash
docker compose logs --tail=200 app
```

重点看：

- `/data` 权限是否 `10001:10001`、`700`
- 端口 `34423` 是否被占用
- 镜像架构是否匹配（amd64/arm64）

### `/healthz` 不通

```bash
docker compose ps
curl -v http://127.0.0.1:34423/healthz
```

### GHCR 拉取 401/403

按第 3 节创建 PAT 并 `docker login ghcr.io`。

### GitHub API 403

- 是否连接了 OAuth（设置页 → GitHub OAuth）
- 代理出口 IP 是否被共享限流
- 换直连或换代理后重试

### OAuth 回调失败

检查：

- `public_base_url` 是否为 HTTPS 域名
- GitHub OAuth App 回调是否完全一致
- 反向代理是否传递 `X-Forwarded-Proto` / `X-Forwarded-Host`

### TOTP 验证失败

- 服务器时间是否准确（建议启用 NTP）
- 重新执行 `totp show` 核对密钥
- 确实丢失时执行 `totp reset`，再重新绑定

### 修改主密钥后旧设置读不出来

这是预期行为：旧密文只能用旧主密钥解密。恢复原 `master.key`，或重新录入 LLM / GitHub OAuth / 代理凭据。

---

## 12. 最短命令清单

```bash
cd /opt/release-watch
docker compose pull
docker compose up -d
docker compose ps
curl -fsS http://127.0.0.1:34423/healthz

# 首次密钥
docker compose exec app sh -c 'cat /data/admin_*'
docker compose exec app python -m app.cli totp show
docker compose exec app cat /data/master.key

# 日志
docker compose logs -f --tail=100 app

# 升级
# 修改 .env 的 IMAGE_TAG 后：
docker compose pull
docker compose up -d
```
