<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { NAlert, NButton, NCard, NTag } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import { settingsApi } from '../api/endpoints'
import type { GitHubOAuthStatus } from '../api/types'
import { copyText, notifySuccess, notifyWarning } from '../utils/feedback'
import { goBackOr } from '../utils/navigation'

const router = useRouter()
const origin = window.location.origin.replace(/\/+$/, '')

const siteUrl = ref(`${origin}/`)
const callbackUrl = ref(`${origin}/api/github/oauth/callback`)
const oauthStatus = ref<GitHubOAuthStatus | null>(null)
const loadError = ref('')

const siteBase = computed(() => siteUrl.value.replace(/\/+$/, ''))

onMounted(async () => {
  try {
    const response = await settingsApi.get()
    oauthStatus.value = response.meta.github_oauth
    const base = (response.values.public_base_url.trim() || origin).replace(/\/+$/, '')
    siteUrl.value = `${base}/`
    callbackUrl.value = response.meta.github_oauth.callback_url || `${base}/api/github/oauth/callback`
  } catch {
    loadError.value = '未能读取当前设置，下面的地址按当前访问地址推导；实际请以设置页显示的回调地址为准。'
  }
})

function goSettings(): void {
  void router.push({ name: 'settings' })
}

function goBack(): void {
  goBackOr(router, { name: 'settings' })
}

async function copyCallback(): Promise<void> {
  const ok = await copyText(callbackUrl.value)
  if (ok) notifySuccess('回调地址已复制')
  else notifyWarning('复制失败，请手动选择并复制回调地址')
}
</script>

<template>
  <div class="page oauth-guide">
    <PageHeader
      title="GitHub OAuth 配置教程"
      description="在 GitHub 创建 OAuth App，取得 Client ID 与 Client Secret，回到本应用填写并完成授权。"
      :back-to="{ name: 'settings' }"
      back-label="返回设置"
    >
      <template #actions>
        <n-button
          tag="a"
          href="https://github.com/settings/developers"
          target="_blank"
          rel="noopener noreferrer"
          secondary
          type="primary"
        >
          打开 GitHub OAuth Apps ↗
        </n-button>
        <n-button type="primary" @click="goSettings">去设置填写</n-button>
      </template>
    </PageHeader>

    <n-alert type="warning" :bordered="false" title="先确认入口：不要创建 GitHub App" class="mb-16">
      如果你看到的是标题为 <strong>Create GitHub App</strong>、且包含 <strong>Webhook</strong>、
      <strong>Permissions</strong>、<strong>Setup URL</strong> 的页面，说明走错了。本项目需要的是
      <strong>OAuth App</strong>。正确路径是：
      <strong>GitHub 头像 → Settings → Developer settings → OAuth apps → New OAuth App</strong>。
      如果已经在 GitHub App 页面填了一半，直接离开即可，不需要提交 Webhook 或 Permissions。
    </n-alert>

    <n-card size="small" :bordered="true" class="guide-card">
      <template #header>本次要填的地址</template>
      <template #header-extra>
        <div v-if="oauthStatus" class="tag-group">
          <n-tag :type="oauthStatus.configured ? 'success' : 'default'" size="small" :bordered="false">
            {{ oauthStatus.configured ? 'OAuth 已配置' : 'OAuth 未配置' }}
          </n-tag>
          <n-tag :type="oauthStatus.connected ? 'success' : 'default'" size="small" :bordered="false">
            {{ oauthStatus.connected ? '已连接 GitHub' : '未连接 GitHub' }}
          </n-tag>
        </div>
      </template>
      <div class="callback-box">
        <div class="detail-label">Authorization callback URL（需登记到 GitHub OAuth App）</div>
        <div class="callback-row">
          <code class="callback-url">{{ callbackUrl }}</code>
          <n-button size="small" @click="copyCallback">复制</n-button>
        </div>
      </div>
      <p class="guide-note">
        回调地址由「对外访问地址」和当前访问地址决定。请在浏览器始终使用同一个地址打开本应用；
        如果改成用 <code class="inline-code">localhost</code>、别的 IP 或域名访问，回调地址会变化，
        GitHub OAuth App 里登记的地址也要同步修改。
      </p>
      <p class="guide-note">
        Homepage URL 可填写当前站点地址 <code class="inline-code">{{ siteUrl }}</code>，也可以填项目在 GitHub 上的主页。
        GitHub 文档提示 OAuth App 的名称、主页等信息应按公开信息处理，不要包含敏感内容。
      </p>
      <p v-if="loadError" class="guide-note guide-note--warning">{{ loadError }}</p>
    </n-card>

    <n-card title="第 1 步：在 GitHub 创建 OAuth App" size="small" :bordered="true" class="guide-card">
      <ol class="guide-steps">
        <li>
          <strong>进入正确页面：</strong>GitHub 头像 → <strong>Settings</strong> →
          <strong>Developer settings</strong> → <strong>OAuth apps</strong> →
          <strong>New OAuth App</strong>。也可以点击页面右上角的
          <a
            class="link"
            href="https://github.com/settings/developers"
            target="_blank"
            rel="noopener noreferrer"
          >GitHub OAuth Apps ↗</a>，或直接打开
          <a
            class="link"
            href="https://github.com/settings/applications/new"
            target="_blank"
            rel="noopener noreferrer"
          >New OAuth App ↗</a>。
        </li>
        <li>
          <strong>确认没有走错：</strong>OAuth App 创建页应包含 Application name、Homepage URL、
          Application description、Authorization callback URL、Expire user access tokens 和
          Enable Device Flow 等字段；若看到 Webhook、Permissions、Setup URL，则仍是 GitHub App 页面。
        </li>
        <li>按下面这张表填写并点击 <strong>Register application</strong>：</li>
      </ol>
      <div class="guide-table-wrap">
        <table class="guide-table">
          <thead>
            <tr>
              <th>GitHub 字段</th>
              <th>填写值 / 操作</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Application name</td>
              <td><code class="inline-code">GitHub Release Watch</code>（任意易识别名称；不要填敏感信息）</td>
            </tr>
            <tr>
              <td>Homepage URL</td>
              <td>
                <code class="inline-code">{{ siteUrl }}</code>
                （或项目主页；GitHub 将 OAuth App 的名称、主页等按公开信息展示，注意隐私）
              </td>
            </tr>
            <tr>
              <td>Application description</td>
              <td>可选，留空即可</td>
            </tr>
            <tr>
              <td>Authorization callback URL</td>
              <td>
                <code class="inline-code">{{ callbackUrl }}</code>
                （必须与设置页显示完全一致）
              </td>
            </tr>
            <tr>
              <td>Expire user access tokens</td>
              <td>可保持默认勾选（详见下方说明）</td>
            </tr>
            <tr>
              <td>Enable Device Flow</td>
              <td>保持不勾选（本应用使用弹窗式 Web 授权）</td>
            </tr>
          </tbody>
        </table>
      </div>
      <n-alert
        type="info"
        :bordered="false"
        class="guide-alert"
        title="Expire user access tokens 可保持勾选（本版本支持自动续期）"
      >
        当前版本会保存 refresh token，并在 access token 到期前自动续期，无需再次手动连接。
        因此可以保持 GitHub 默认勾选 “Expire user access tokens”（部分页面写作
        “Expire user authorization tokens”），让授权更安全；如果创建页允许取消勾选，取消后 token
        不过期，也同样可以正常使用。GitHub 官方文档说明：
        <strong>从 2027-01-05 起，新注册的 OAuth App 将只能使用会过期的用户访问令牌</strong>，
        本版本已支持 refresh token 自动续期，不受该变化影响。如果旧版本连接时没有保存 refresh token，
        升级后请在设置页重新连接一次以启用自动续期。
      </n-alert>
      <p class="guide-note">
        官方说明：
        <a
          class="link"
          href="https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app"
          target="_blank"
          rel="noopener noreferrer"
        >Creating an OAuth app ↗</a>
        ·
        <a
          class="link"
          href="https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps"
          target="_blank"
          rel="noopener noreferrer"
        >Authorizing OAuth apps ↗</a>
      </p>
    </n-card>

    <n-card title="第 2 步：复制 Client ID 和 Client Secret" size="small" :bordered="true" class="guide-card">
      <ol class="guide-steps">
        <li>在刚创建的 OAuth App 页面复制 <strong>Client ID</strong>。</li>
        <li>
          找到 <strong>Client secrets</strong>，点击 <strong>Generate a new client secret</strong>，立即复制生成的
          Client Secret。GitHub 通常只显示一次，离开页面后无法再次查看；操作时可能会要求再次输入 GitHub
          账号密码。
        </li>
        <li>
          不要把 Client Secret 发到聊天、Issue 或提交到 Git。如果不小心丢失，回到 GitHub OAuth App 重新生成一个 secret，
          再更新本应用的配置并重新连接即可。
        </li>
      </ol>
    </n-card>

    <n-card title="第 3 步：填回本应用并保存" size="small" :bordered="true" class="guide-card">
      <p class="guide-lead">打开本应用的 <strong>设置 → GitHub OAuth 与网络</strong>，按下面填写：</p>
      <ul class="guide-list">
        <li>
          <strong>OAuth Client ID：</strong>粘贴 GitHub OAuth App 的 Client ID。
        </li>
        <li>
          <strong>OAuth Client Secret：</strong>粘贴第 2 步的 Client Secret。该字段只写，保存后界面不会回显。
        </li>
        <li>
          <strong>授权范围（scopes）：</strong>只监控公开仓库时保持
          <code class="inline-code">read:user</code>；需要读取私有仓库时改为
          <code class="inline-code">read:user repo</code>，保存后重新连接。
          <code class="inline-code">repo</code> 是 OAuth App 的高权限 scope，会授予该 GitHub 账号有权限的公开/私有仓库读写能力，
          无法按仓库细粒度限制；只在确实需要私有仓库时使用。
        </li>
        <li>
          <strong>对外访问地址：</strong>建议填写
          <code class="inline-code">{{ siteBase }}</code>（不含结尾斜杠）。留空时按每次请求的地址推导；
          修改它后，回调地址可能变化，需要同步更新 GitHub OAuth App 的 callback URL。
        </li>
        <li>
          <strong>GitHub 抓取代理：</strong>开发机无法直接访问 GitHub 时填写，例如
          <code class="inline-code">http://192.168.4.5:7897</code>。该代理也会用于 OAuth 换取 token；
          能直连则留空。
        </li>
        <li>
          <strong>GitHub 请求超时 / 重试次数：</strong>默认 20 秒 / 2 次，通常无需修改。
        </li>
        <li>
          <strong>信任反向代理请求头：</strong>直接通过局域网 IP + HTTP 访问时保持关闭；只有在反向代理之后并设置了
          <code class="inline-code">public_base_url</code> 时才开启。
        </li>
      </ul>
      <p class="guide-note">
        点击 <strong>保存设置</strong>。如果当前会话没有通过 TOTP 二次验证，保存敏感字段会提示输入 TOTP；
        这是本应用管理员登录的 TOTP，不是 GitHub 的。看到 <strong>OAuth 已配置</strong> 后再进入下一步。
        修改 scope 或 Client 配置后，必须重新连接 GitHub，旧授权不会自动获得新权限。
      </p>
    </n-card>

    <n-card title="第 4 步：连接并验证 GitHub" size="small" :bordered="true" class="guide-card">
      <ol class="guide-steps">
        <li>回到 GitHub OAuth 与网络面板，确认上方的回调地址与 GitHub OAuth App 中登记的完全一致。</li>
        <li>点击 <strong>连接 GitHub</strong>。浏览器会打开 GitHub 授权弹窗；如果被拦截，请允许本站弹窗后重试。</li>
        <li>
          在弹窗中登录并授权。成功后弹窗会关闭，设置页自动刷新为 <strong>已连接 GitHub</strong>，
          并显示 GitHub 账号、已授予的 scopes 和连接时间。
        </li>
        <li>
          连接与断开都需要 TOTP 二次验证；如果当前会话未验证，会弹出 TOTP 输入框。
          请使用同一个浏览器和同一个本站登录会话完成操作，不要在无痕窗口或其他浏览器中打开授权页。
        </li>
        <li>
          如果 GitHub 授权页显示的权限少于你需要的权限，重新点击 <strong>重新授权 GitHub</strong> 并确认勾选所需 scope。
        </li>
      </ol>
    </n-card>

    <n-card title="常见错误排查" size="small" :bordered="true" class="guide-card">
      <ul class="guide-list">
        <li>
          <strong>redirect_uri_mismatch：</strong>GitHub 收到的回调地址与 OAuth App 中登记的不一致。
          逐项检查协议、主机/IP、端口、路径和结尾斜杠，例如 <code class="inline-code">{{ callbackUrl }}</code>；
          在 GitHub OAuth App 中更新 callback URL，或在设置页统一 <code class="inline-code">public_base_url</code>
          后保存并重新连接。
        </li>
        <li>
          <strong>incorrect_client_credentials：</strong>Client ID 或 Client Secret 不正确。
          检查复制时是否多了空格，确认是否在 GitHub 重新生成过 secret；更新后保存并重新连接。
        </li>
        <li>
          <strong>bad_verification_code：</strong>授权码无效、已过期或已被使用。
          关闭旧弹窗，从设置页重新点击连接；不要复用旧浏览器标签页。
        </li>
        <li>
          <strong>弹窗没有反应或被拦截：</strong>允许本站弹窗并关闭弹窗拦截插件后重试；
          同时确认浏览器能访问当前回调地址（例如正在使用的局域网 IP）。
        </li>
        <li>
          <strong>已连接但私有仓库读取失败：</strong>确认 scopes 已包含
          <code class="inline-code">repo</code> 并重新连接；检查 GitHub 授权页实际授予的 scopes。
        </li>
        <li>
          <strong>约 8 小时后失效 / 401：</strong>当前版本会自动保存 refresh token 并在 access token
          到期前续期。如果仍出现 401，可能是旧版本连接未保存 refresh token，或 refresh token 已过期/被撤销；
          请在设置页重新连接一次。设置页的 OAuth 面板会显示 token 到期时间与“自动续期：已启用/未启用”。
        </li>
      </ul>
      <p class="guide-note">
        排查文档：
        <a
          class="link"
          href="https://docs.github.com/en/apps/oauth-apps/maintaining-oauth-apps/troubleshooting-oauth-app-access-token-request-errors"
          target="_blank"
          rel="noopener noreferrer"
        >Troubleshooting OAuth app access token request errors ↗</a>
      </p>
    </n-card>

    <n-card title="作用范围、撤销与生产部署" size="small" :bordered="true" class="guide-card">
      <ul class="guide-list">
        <li>
          <strong>作用：</strong>GitHub OAuth 仅用于 GitHub API 授权，让抓取优先使用认证 API（更高配额、降低风控）；
          它不是本站登录方式。本站管理员登录仍使用管理员密码 + 本地 TOTP。
        </li>
        <li>
          <strong>密钥与权限：</strong>Client Secret 加密保存在服务端且只写；GitHub OAuth token 也由服务端保存。
          OAuth App 的 Client ID 不是密钥，但 Client Secret 和 token 都不能泄露。OAuth App 的名称、描述、主页可能公开展示，
          不要在名称、描述、主页里放内部信息。
        </li>
        <li>
          <strong>撤销授权：</strong>在设置页点击 <strong>断开</strong> 只会删除本应用保存的 token；要彻底撤销此 OAuth App
          对 GitHub 账号的授权，请到 GitHub 的 <strong>Settings → Applications → Authorized OAuth Apps</strong> 撤销。
        </li>
        <li>
          <strong>生产部署：</strong>建议使用 HTTPS 域名，在 GitHub OAuth App 更新回调地址为
          <code class="inline-code">https://&lt;你的域名&gt;/api/github/oauth/callback</code>，
          在设置页填写对应的 <code class="inline-code">public_base_url</code>；只有在可信反向代理后转发时才开启
          <strong>信任反向代理请求头</strong>。当前局域网 HTTP 地址仅适合开发测试。
        </li>
      </ul>
    </n-card>

    <n-card title="参考资料" size="small" :bordered="true" class="guide-card">
      <p class="guide-note">以下均为 GitHub 官方文档（编写本教程时参考）：</p>
      <ul class="guide-sources">
        <li>
          <a
            class="link"
            href="https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app"
            target="_blank"
            rel="noopener noreferrer"
          >Creating an OAuth app</a>
          — 正确创建入口、表单字段与公开信息提醒
        </li>
        <li>
          <a
            class="link"
            href="https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps"
            target="_blank"
            rel="noopener noreferrer"
          >Authorizing OAuth apps</a>
          — 授权流程、回调与过期 token
        </li>
        <li>
          <a
            class="link"
            href="https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps"
            target="_blank"
            rel="noopener noreferrer"
          >Scopes for OAuth apps</a>
          — read:user、repo 等 scope 的准确含义
        </li>
        <li>
          <a
            class="link"
            href="https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/differences-between-github-apps-and-oauth-apps"
            target="_blank"
            rel="noopener noreferrer"
          >Differences between GitHub Apps and OAuth apps</a>
          — 为什么不能在本教程中使用 GitHub App 创建页
        </li>
        <li>
          <a
            class="link"
            href="https://docs.github.com/en/apps/oauth-apps/maintaining-oauth-apps/modifying-an-oauth-app"
            target="_blank"
            rel="noopener noreferrer"
          >Modifying an OAuth app</a>
          — 之后修改回调地址等设置
        </li>
        <li>
          <a
            class="link"
            href="https://docs.github.com/en/apps/oauth-apps/maintaining-oauth-apps/troubleshooting-oauth-app-access-token-request-errors"
            target="_blank"
            rel="noopener noreferrer"
          >Troubleshooting OAuth app access token request errors</a>
          — redirect_uri_mismatch、incorrect_client_credentials 等错误
        </li>
      </ul>
    </n-card>

    <div class="guide-cta">
      <n-button type="primary" @click="goSettings">去设置填写 Client ID / Client Secret</n-button>
      <n-button @click="goBack">返回</n-button>
    </div>
  </div>
</template>

<style scoped>
.oauth-guide {
  max-width: 1120px;
}

.guide-card {
  margin-bottom: 16px;
}

.guide-steps {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding-left: 22px;
  font-size: 13px;
  line-height: 1.75;
}

.guide-steps li::marker {
  color: var(--color-accent);
  font-weight: 600;
}

.guide-lead {
  margin-bottom: 8px;
  font-size: 13px;
  line-height: 1.7;
}

.guide-note {
  margin-top: 10px;
  color: var(--color-text-muted);
  font-size: 12px;
  line-height: 1.7;
  word-break: break-word;
}

.guide-note--warning {
  color: var(--color-warning);
}

.guide-alert {
  margin-top: 12px;
}

.guide-table-wrap {
  overflow-x: auto;
}

.guide-table {
  width: 100%;
  margin-top: 10px;
  border-collapse: collapse;
  font-size: 13px;
  line-height: 1.65;
}

.guide-table th,
.guide-table td {
  padding: 8px 10px;
  border-bottom: 1px solid var(--color-border);
  text-align: left;
  vertical-align: top;
  word-break: break-word;
}

.guide-table th {
  background: var(--color-surface-muted);
  font-weight: 600;
  white-space: nowrap;
}

.guide-table tr:last-child td {
  border-bottom: none;
}

.guide-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin: 0;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.75;
}

.guide-list li::marker {
  color: var(--color-accent);
}

.guide-sources {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin: 10px 0 0;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.65;
}

.guide-sources li::marker {
  color: var(--color-accent);
}

.guide-cta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 4px;
}

@media (max-width: 640px) {
  .guide-table th {
    white-space: normal;
  }
}
</style>
