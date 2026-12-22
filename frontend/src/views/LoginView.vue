<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NForm, NFormItem, NIcon, NInput } from 'naive-ui'
import type { InputInst } from 'naive-ui'
import { LockClosedOutline, ShieldCheckmarkOutline } from '@vicons/ionicons5'
import AppBrandIcon from '../components/AppBrandIcon.vue'
import { isApiError } from '../api/client'
import { useSessionStore } from '../stores/session'
import { errorText } from '../utils/feedback'
import { useAppStore } from '../stores/app'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const app = useAppStore()

const form = reactive({
  password: '',
  totp: '',
})

const submitting = ref(false)
const errorMessage = ref('')
const rateLimitUntil = ref(0)
const rateLimitRemaining = ref(0)
const passwordRef = ref<InputInst | null>(null)
let countdownTimer: number | undefined

function safeRedirect(value: unknown): string | null {
  if (typeof value !== 'string') return null
  if (!value.startsWith('/') || value.startsWith('//')) return null
  if (value === '/login' || value.startsWith('/login?') || value === '/oauth/github' || value.startsWith('/oauth/github?')) {
    return null
  }
  return value
}

function updateCountdown(): void {
  const remainingMs = rateLimitUntil.value - Date.now()
  if (remainingMs <= 0) {
    rateLimitRemaining.value = 0
    rateLimitUntil.value = 0
    if (countdownTimer !== undefined) {
      window.clearInterval(countdownTimer)
      countdownTimer = undefined
    }
    return
  }
  rateLimitRemaining.value = Math.ceil(remainingMs / 1000)
}

function startRateLimit(seconds: number): void {
  rateLimitUntil.value = Date.now() + seconds * 1000
  updateCountdown()
  if (countdownTimer === undefined) {
    countdownTimer = window.setInterval(updateCountdown, 500)
  }
}

function handleTotpInput(value: string): void {
  const digits = value.replace(/\D/g, '').slice(0, 6)
  if (digits !== form.totp) form.totp = digits
}

async function handleSubmit(): Promise<void> {
  if (submitting.value || rateLimitRemaining.value > 0) return
  errorMessage.value = ''
  const password = form.password.trim()
  const totp = form.totp.trim()
  if (!password) {
    errorMessage.value = '请输入管理员密码'
    passwordRef.value?.focus()
    return
  }
  if (!/^\d{6}$/.test(totp)) {
    errorMessage.value = '请输入认证器中的 6 位 TOTP 验证码'
    return
  }
  submitting.value = true
  try {
    await session.login(password, totp)
    const redirect = safeRedirect(route.query.redirect)
    await router.replace(redirect ?? { name: 'overview' })
  } catch (error) {
    if (isApiError(error) && error.status === 429) {
      const seconds = error.retryAfter && error.retryAfter > 0 ? error.retryAfter : 60
      startRateLimit(seconds)
      errorMessage.value = `登录尝试过于频繁，请在 ${rateLimitRemaining.value} 秒后重试`
    } else if (isApiError(error) && error.status === 401) {
      errorMessage.value = error.message || '登录失败'
      form.totp = ''
    } else {
      errorMessage.value = errorText(error)
    }
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void app.loadHealthz()
  void nextTick(() => {
    passwordRef.value?.focus()
  })
})

onBeforeUnmount(() => {
  if (countdownTimer !== undefined) {
    window.clearInterval(countdownTimer)
    countdownTimer = undefined
  }
})
</script>

<template>
  <div class="auth-page">
    <div class="auth-card">
      <div class="auth-brand">
        <div class="auth-logo">
          <app-brand-icon :size="44" />
        </div>
        <div>
          <h1 class="auth-title">GitHub Release Watch</h1>
          <p class="auth-subtitle">GitHub 版本监控 · 中文审核整理 · 管理员登录</p>
        </div>
      </div>

      <n-alert v-if="errorMessage" type="error" :bordered="false" class="auth-alert">
        {{ errorMessage }}
      </n-alert>
      <n-alert v-if="rateLimitRemaining > 0" type="warning" :bordered="false" class="auth-alert">
        登录尝试过于频繁，请在 {{ rateLimitRemaining }} 秒后重试。
      </n-alert>

      <n-form label-placement="top" size="large" @submit.prevent="handleSubmit">
        <n-form-item label="管理员密码">
          <n-input
            ref="passwordRef"
            v-model:value="form.password"
            type="password"
            show-password-on="click"
            placeholder="请输入管理员密码"
            :input-props="{
              id: 'login-password',
              name: 'password',
              autocomplete: 'current-password',
              autocapitalize: 'off',
              spellcheck: false,
            }"
            :disabled="submitting"
            @keyup.enter="handleSubmit"
          >
            <template #prefix>
              <n-icon><LockClosedOutline /></n-icon>
            </template>
          </n-input>
        </n-form-item>
        <n-form-item label="TOTP 验证码">
          <n-input
            :value="form.totp"
            placeholder="认证器 App 中的 6 位验证码"
            maxlength="6"
            :input-props="{
              id: 'login-totp',
              name: 'totp',
              autocomplete: 'one-time-code',
              inputmode: 'numeric',
              pattern: '[0-9]*',
              autocapitalize: 'off',
              spellcheck: false,
              'aria-label': 'TOTP verification code',
            }"
            :disabled="submitting"
            @update:value="handleTotpInput"
            @keyup.enter="handleSubmit"
          >
            <template #prefix>
              <n-icon><ShieldCheckmarkOutline /></n-icon>
            </template>
          </n-input>
        </n-form-item>
        <n-button
          type="primary"
          size="large"
          block
          :loading="submitting"
          :disabled="rateLimitRemaining > 0 || submitting"
          attr-type="submit"
          @click="handleSubmit"
        >
          登录
        </n-button>
      </n-form>

      <p class="auth-hint">
        本站为单管理员自用服务，需要管理员密码与 TOTP 双重验证。连续失败会触发限速，请稍后再试。
      </p>
      <p class="auth-version">前端 v{{ app.frontendVersion }} · 后端 v{{ app.backendVersion || '—' }}</p>
    </div>
  </div>
</template>
