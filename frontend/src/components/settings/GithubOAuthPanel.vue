<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { NAlert, NAvatar, NButton, NTag } from 'naive-ui'
import { githubOAuthApi } from '../../api/endpoints'
import type { GitHubOAuthStatus } from '../../api/types'
import { confirmAction, copyText, notifyError, notifyInfo, notifySuccess, notifyWarning } from '../../utils/feedback'
import { formatDateTime } from '../../utils/format'

const props = withDefaults(
  defineProps<{
    status: GitHubOAuthStatus
    /** GitHub OAuth 相关字段（Client ID / Secret / scopes）是否有未保存修改。 */
    configDirty?: boolean
    elevated?: boolean
  }>(),
  {
    configDirty: false,
    elevated: false,
  },
)

const emit = defineEmits<{
  refresh: []
}>()

const router = useRouter()
const connecting = ref(false)
const disconnecting = ref(false)

let popupWindow: Window | null = null
let popupInterval: number | undefined
let popupHandled = false

function cleanupPopup(): void {
  if (popupInterval !== undefined) {
    window.clearInterval(popupInterval)
    popupInterval = undefined
  }
  popupWindow = null
  popupHandled = false
}

function handleOAuthMessage(event: MessageEvent): void {
  if (event.origin !== window.location.origin) return
  const data = event.data as { type?: unknown; ok?: unknown; message?: unknown } | null
  if (!data || data.type !== 'github-oauth') return
  popupHandled = true
  if (data.ok === true) {
    notifySuccess('GitHub 授权成功，已连接')
  } else {
    const detail = typeof data.message === 'string' && data.message ? `：${data.message}` : ''
    notifyError(new Error(`GitHub 授权失败${detail}`))
  }
  cleanupPopup()
  emit('refresh')
}

function watchPopup(popup: Window): void {
  cleanupPopup()
  popupWindow = popup
  popupHandled = false
  popupInterval = window.setInterval(() => {
    if (popupWindow && !popupWindow.closed) return
    const handled = popupHandled
    cleanupPopup()
    if (!handled) emit('refresh')
  }, 800)
}

async function connect(): Promise<void> {
  if (connecting.value) return
  if (!props.status.configured) {
    notifyWarning('请先填写并保存 GitHub OAuth Client ID 与 Client Secret，并把回调地址登记到 GitHub OAuth App')
    return
  }
  if (props.configDirty) {
    notifyWarning('GitHub OAuth 相关配置有未保存的修改，请先保存设置后再连接 GitHub')
    return
  }
  // 在用户点击手势内同步打开弹窗（先占位），避免异步获取授权地址后被浏览器拦截。
  const popup = window.open('about:blank', 'github-oauth', 'width=960,height=720,popup=yes')
  if (!popup) {
    notifyError(new Error('授权弹窗被浏览器拦截，请允许本站弹出窗口后重试'))
    return
  }
  connecting.value = true
  try {
    const response = await githubOAuthApi.start()
    if (popup.closed) {
      notifyWarning('授权窗口已被关闭，请重新点击「连接 GitHub」')
      return
    }
    popup.location.href = response.authorize_url
    watchPopup(popup)
    notifyInfo('已打开 GitHub 授权窗口，请在弹窗中完成授权')
  } catch (error) {
    try {
      popup.close()
    } catch {
      // 忽略关闭弹窗失败。
    }
    notifyError(error)
  } finally {
    connecting.value = false
  }
}

async function disconnect(): Promise<void> {
  if (disconnecting.value) return
  const confirmed = await confirmAction({
    title: '断开 GitHub 授权',
    content: '断开后将删除已保存的 GitHub access token，抓取会回退到未认证方式。该操作需要 TOTP 二次验证。',
    positiveText: '断开',
    negativeText: '取消',
    type: 'warning',
  })
  if (!confirmed) return
  disconnecting.value = true
  try {
    await githubOAuthApi.disconnect()
    notifySuccess('已断开 GitHub 授权')
    emit('refresh')
  } catch (error) {
    notifyError(error)
  } finally {
    disconnecting.value = false
  }
}

async function copyCallback(): Promise<void> {
  const ok = await copyText(props.status.callback_url)
  if (ok) notifySuccess('回调地址已复制')
  else notifyWarning('复制失败，请手动选择并复制回调地址')
}

function openGuide(): void {
  void router.push({ name: 'github-oauth-guide' })
}

onMounted(() => {
  window.addEventListener('message', handleOAuthMessage)
})

onBeforeUnmount(() => {
  window.removeEventListener('message', handleOAuthMessage)
  cleanupPopup()
})
</script>

<template>
  <div class="oauth-panel">
    <div class="oauth-status">
      <div class="oauth-identity">
        <n-avatar
          v-if="props.status.connected && props.status.avatar_url"
          round
          :size="40"
          :src="props.status.avatar_url"
        />
        <div>
          <div class="tag-group">
            <n-tag :type="props.status.configured ? 'success' : 'default'" size="small" :bordered="false">
              {{ props.status.configured ? 'OAuth 已配置' : 'OAuth 未配置' }}
            </n-tag>
            <n-tag :type="props.status.connected ? 'success' : 'default'" size="small" :bordered="false">
              {{ props.status.connected ? '已连接 GitHub' : '未连接 GitHub' }}
            </n-tag>
          </div>
          <div v-if="props.status.connected" class="muted small mt-4">
            账号：
            <a
              v-if="props.status.login"
              class="link"
              :href="`https://github.com/${props.status.login}`"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ props.status.login }}
            </a>
            <span v-else>—</span>
            · scopes：{{ props.status.scopes || '—' }} · 连接时间：{{ formatDateTime(props.status.connected_at) }}
            <template v-if="props.status.expires_at"> · token 到期：{{ formatDateTime(props.status.expires_at) }}</template>
            · 自动续期：{{ props.status.refresh_supported ? '已启用' : '未启用' }}
          </div>
          <div v-else class="muted small mt-4">
            未连接时抓取使用未认证公开接口；连接后优先使用 GitHub OAuth 授权的 REST API（更高配额、降低风控）。
          </div>
        </div>
      </div>
      <div class="oauth-actions">
        <n-button secondary @click="openGuide">配置教程</n-button>
        <n-button
          type="primary"
          :loading="connecting"
          :disabled="!props.status.configured || disconnecting"
          @click="connect"
        >
          {{ props.status.connected ? '重新授权 GitHub' : '连接 GitHub' }}
        </n-button>
        <n-button
          v-if="props.status.connected"
          type="error"
          secondary
          :loading="disconnecting"
          :disabled="connecting"
          @click="disconnect"
        >
          断开
        </n-button>
      </div>
    </div>

    <div class="callback-box">
      <div class="detail-label">回调地址（Callback URL，需登记到 GitHub OAuth App）</div>
      <div class="callback-row">
        <code class="callback-url">{{ props.status.callback_url }}</code>
        <n-button size="small" @click="copyCallback">复制</n-button>
      </div>
    </div>

    <n-alert v-if="!props.status.configured" type="info" :bordered="false">
      请先填写并保存下方 Client ID 与 Client Secret，然后把上方回调地址登记到 GitHub OAuth App，再点击「连接 GitHub」。
    </n-alert>
    <n-alert v-else-if="!props.status.connected" type="info" :bordered="false">
      OAuth 已配置但尚未连接。点击「连接 GitHub」会弹窗打开 GitHub 授权页，授权成功后自动刷新状态。
    </n-alert>
    <n-alert v-else type="success" :bordered="false">
      已连接 GitHub（{{ props.status.login || '—' }}），抓取将优先使用认证 API。
    </n-alert>

    <p class="muted small">
      连接与断开需要 TOTP 二次验证{{ props.elevated ? '（当前会话已通过二次验证）' : '（未通过时自动弹出 TOTP 模态）' }}。
      scope 由上方「授权范围（scopes）」控制；修改 scope 或 Client 配置后需重新连接。
    </p>
  </div>
</template>
