<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NResult, NSpace } from 'naive-ui'

const route = useRoute()
const router = useRouter()

const ok = computed(() => route.query.github === 'ok')
const message = computed(() => (typeof route.query.message === 'string' ? route.query.message : ''))

const isPopup = ref(false)
const closeNotice = ref('')
let closeTimer: number | undefined

function notifyOpener(): boolean {
  if (!window.opener || window.opener.closed) return false
  try {
    // 仅向同源设置页发送结果（origin 限定为当前站点 origin）。
    window.opener.postMessage(
      { type: 'github-oauth', ok: ok.value, message: message.value },
      window.location.origin,
    )
    return true
  } catch {
    return false
  }
}

onMounted(() => {
  const hasOpener = Boolean(window.opener && !window.opener.closed)
  isPopup.value = hasOpener
  if (!hasOpener) return
  if (notifyOpener()) {
    closeNotice.value = ok.value ? '已通知设置页，正在关闭窗口…' : '已通知设置页，正在关闭窗口…'
    closeTimer = window.setTimeout(() => {
      window.close()
    }, 900)
  }
})

onBeforeUnmount(() => {
  if (closeTimer !== undefined) {
    window.clearTimeout(closeTimer)
    closeTimer = undefined
  }
})

function closeWindow(): void {
  window.close()
}

function backToSettings(): void {
  void router.replace({ name: 'settings' })
}
</script>

<template>
  <div class="auth-page">
    <div class="auth-card oauth-card">
      <n-result
        :status="ok ? 'success' : 'error'"
        :title="ok ? 'GitHub 授权成功' : 'GitHub 授权失败'"
        :description="
          ok
            ? '已完成 GitHub 授权，可以关闭此窗口并返回设置页。'
            : message || '授权未完成，请返回设置页重试，或检查 OAuth Client ID / Secret 与回调地址配置。'
        "
      >
        <template #footer>
          <div class="oauth-actions">
            <p v-if="closeNotice" class="oauth-close-notice">{{ closeNotice }}</p>
            <p v-else-if="!isPopup" class="oauth-close-notice">
              当前不是通过设置页弹窗打开的页面；可点击「返回设置」继续操作。
            </p>
            <n-space justify="center">
              <n-button @click="closeWindow">关闭窗口</n-button>
              <n-button type="primary" @click="backToSettings">返回设置</n-button>
            </n-space>
          </div>
        </template>
      </n-result>
    </div>
  </div>
</template>
