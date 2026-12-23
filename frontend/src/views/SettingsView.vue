<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { NAlert, NButton, NCard, NModal, NSpin, NTag } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import SettingFieldRow from '../components/settings/SettingFieldRow.vue'
import SecretFieldRow from '../components/settings/SecretFieldRow.vue'
import GithubOAuthPanel from '../components/settings/GithubOAuthPanel.vue'
import QuietHoursEditor from '../components/settings/QuietHoursEditor.vue'
import SettingsToc from '../components/settings/SettingsToc.vue'
import { authApi, githubOAuthApi, settingsApi } from '../api/endpoints'
import type {
  GitHubOAuthStatus,
  GithubTestRequest,
  GithubTestResult,
  LlmTestRequest,
  LlmTestResponse,
  QuietHoursStatus,
  QuietHoursValue,
  SettingsResponse,
  SettingsUpdatePayload,
  TimezoneMeta,
} from '../api/types'
import { useAppStore } from '../stores/app'
import { isElevatedUntil, useSessionStore } from '../stores/session'
import { useNow } from '../composables/useNow'
import {
  confirmAction,
  copyText,
  errorText,
  notifyError,
  notifyInfo,
  notifySuccess,
  notifyWarning,
} from '../utils/feedback'
import { formatDateTime } from '../utils/format'
import { passwordSourceLabels } from '../utils/labels'
import {
  buildExtraFields,
  settingGroups,
  validateFieldValue,
  type SettingFieldDef,
  type SettingGroupDef,
  type SettingsFormValue,
} from '../utils/settingsFields'

const router = useRouter()
const session = useSessionStore()
const app = useAppStore()
const now = useNow(15_000)

function groupOf(key: SettingGroupDef['key']): SettingGroupDef {
  const group = settingGroups.find((item) => item.key === key)
  if (!group) throw new Error(`missing setting group: ${key}`)
  return group
}

const repoGroup = groupOf('repo')
const githubGroup = groupOf('github')
const llmGroup = groupOf('llm')
const packagesGroup = groupOf('packages')
const reviewGroup = groupOf('review')
const authGroup = groupOf('auth')
const miscGroup = groupOf('misc')

interface SettingsTocGroup {
  key: string
  title: string
  targetId: string
  fields: { key: string; label: string }[]
}

function tocFields(fields: SettingFieldDef[]): { key: string; label: string }[] {
  return fields.map((field) => ({ key: field.key, label: field.label }))
}

const tocGroups: SettingsTocGroup[] = [
  { key: 'repo', title: repoGroup.title, targetId: 'settings-repo', fields: tocFields(repoGroup.fields) },
  { key: 'github', title: githubGroup.title, targetId: 'github-oauth', fields: tocFields(githubGroup.fields) },
  { key: 'llm', title: llmGroup.title, targetId: 'llm-settings', fields: tocFields(llmGroup.fields) },
  { key: 'packages', title: packagesGroup.title, targetId: 'settings-packages', fields: tocFields(packagesGroup.fields) },
  { key: 'review', title: reviewGroup.title, targetId: 'settings-review', fields: tocFields(reviewGroup.fields) },
  {
    key: 'auth',
    title: authGroup.title,
    targetId: 'settings-auth',
    fields: [
      ...tocFields(authGroup.fields),
      { key: 'admin', label: '管理员密码' },
      { key: 'totp_status', label: 'TOTP 双因素状态' },
    ],
  },
  { key: 'misc', title: miscGroup.title, targetId: 'settings-misc', fields: tocFields(miscGroup.fields) },
]

const settings = ref<SettingsResponse | null>(null)
const loading = ref(true)
const refreshing = ref(false)
const saving = ref(false)
const error = ref('')

const form = reactive<Record<string, SettingsFormValue>>({})
const originalValues = ref<Record<string, SettingsFormValue>>({})
const secretInputs = reactive<Record<string, string>>({})
const secretClear = reactive<Record<string, boolean>>({})

const oauthStatus = ref<GitHubOAuthStatus | null>(null)
const oauthRefreshing = ref(false)

const llmTesting = ref(false)
const llmTestResult = ref<LlmTestResponse | null>(null)
const llmTestError = ref('')
const githubTesting = ref(false)
const githubTestResult = ref<GithubTestResult | null>(null)
const githubTestError = ref('')

const rotating = ref(false)
const passwordModalVisible = ref(false)
const newPassword = ref('')
const passwordCopied = ref(false)
const leaving = ref(false)

const elevatedActive = computed(() => isElevatedUntil(session.elevatedUntil, now.value))

const sensitiveKeys = computed(() => new Set(settings.value?.sensitive_keys ?? []))

const extraFields = computed(() => {
  if (!settings.value) return { valueFields: [] as SettingFieldDef[], secretFields: [] as SettingFieldDef[] }
  return buildExtraFields(
    settings.value.values as unknown as Record<string, unknown>,
    settings.value.secrets as Record<string, unknown>,
  )
})

const allValueDefs = computed<SettingFieldDef[]>(() => [
  ...settingGroups.flatMap((group) => group.fields.filter((field) => !field.secret)),
  ...extraFields.value.valueFields,
])

const miscFields = computed<SettingFieldDef[]>(() => [...miscGroup.fields, ...extraFields.value.valueFields])

const timezoneMeta = computed<TimezoneMeta | null>(() => settings.value?.meta.timezone ?? null)
const quietStatus = computed<QuietHoursStatus | null>(() => settings.value?.meta.quiet_hours ?? null)

const quietTimezoneNote = computed(() => {
  const meta = timezoneMeta.value
  if (!meta) return ''
  if (meta.same_as_container) {
    return `与容器时区一致（${meta.container}）；时间段按该时区的自然日与 00:00–24:00 判定。`
  }
  return `站点时区 ${meta.name} 与容器时区 ${meta.container || '未知'} 不同；时间段按站点时区 ${meta.name} 判定，请确认符合预期。`
})

function quietHoursValue(): QuietHoursValue | null {
  const value = form['llm_quiet_hours']
  if (value && typeof value === 'object' && !Array.isArray(value) && 'days' in value) {
    return value as QuietHoursValue
  }
  return null
}

const adminMeta = computed(() => {
  const meta = settings.value?.meta
  if (!meta) return null
  return {
    passwordSource: meta.password_source,
    envOverride: meta.password_env_override,
    rotateAllowed: meta.password_rotate_allowed,
    fileExists: meta.password_file_exists,
    totpConfigured: meta.totp_configured,
    llmConfigured: meta.llm_configured,
    version: meta.version,
    dataDir: meta.data_dir,
    listening: meta.listening,
  }
})

const oauth = computed<GitHubOAuthStatus | null>(
  () => oauthStatus.value ?? settings.value?.meta.github_oauth ?? null,
)

function isSecretKey(key: string): boolean {
  return settings.value ? Object.prototype.hasOwnProperty.call(settings.value.secrets, key) : false
}

function isSensitive(key: string): boolean {
  return sensitiveKeys.value.has(key) || isSecretKey(key)
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isFormValue(value: unknown): value is SettingsFormValue {
  return (
    typeof value === 'string'
    || typeof value === 'number'
    || typeof value === 'boolean'
    || value === null
    || Array.isArray(value)
    || isPlainObject(value)
  )
}

function cloneFormValue(value: SettingsFormValue): SettingsFormValue {
  if (Array.isArray(value)) return value.map((item) => ({ ...item }))
  if (isPlainObject(value)) return JSON.parse(JSON.stringify(value)) as SettingsFormValue
  return value
}

function defaultFor(key: string): SettingsFormValue | undefined {
  const defaults = settings.value?.defaults as Record<string, unknown> | undefined
  if (!defaults) return undefined
  const value = defaults[key]
  return isFormValue(value) ? value : undefined
}

function isValueChanged(key: string): boolean {
  return JSON.stringify(form[key] ?? null) !== JSON.stringify(originalValues.value[key] ?? null)
}

function isSecretChanged(key: string): boolean {
  const configured = Boolean(settings.value?.secrets[key])
  const typed = (secretInputs[key] ?? '').trim() !== ''
  const cleared = configured && Boolean(secretClear[key])
  return typed || cleared
}

const changedKeys = computed<string[]>(() => {
  const keys = Object.keys(originalValues.value).filter((key) => isValueChanged(key))
  for (const key of Object.keys(secretInputs)) {
    if (isSecretChanged(key)) keys.push(key)
  }
  return keys
})

const sensitiveChangedKeys = computed(() => changedKeys.value.filter((key) => isSensitive(key)))
const isDirty = computed(() => changedKeys.value.length > 0)

const oauthConfigDirty = computed(
  () =>
    isValueChanged('github_oauth_client_id') ||
    isValueChanged('github_oauth_scopes') ||
    isSecretChanged('github_oauth_client_secret'),
)

function setValue(key: string, value: SettingsFormValue): void {
  form[key] = value
}

function setSecretInput(key: string, value: string): void {
  secretInputs[key] = value
}

function setSecretClear(key: string, value: boolean): void {
  secretClear[key] = value
  if (value) secretInputs[key] = ''
}

function stringValue(key: string): string {
  const value = form[key]
  return typeof value === 'string' ? value : ''
}

function numberValueOrNull(key: string): number | null {
  const value = form[key]
  return typeof value === 'number' && !Number.isNaN(value) ? value : null
}

function applySettings(response: SettingsResponse): void {
  settings.value = response
  const nextValues: Record<string, SettingsFormValue> = {}
  for (const [key, value] of Object.entries(response.values)) {
    if (isFormValue(value)) nextValues[key] = cloneFormValue(value)
  }
  for (const key of Object.keys(form)) delete form[key]
  Object.assign(form, nextValues)
  originalValues.value = Object.fromEntries(
    Object.entries(nextValues).map(([key, value]) => [key, cloneFormValue(value)]),
  )

  for (const key of Object.keys(secretInputs)) delete secretInputs[key]
  for (const key of Object.keys(secretClear)) delete secretClear[key]
  for (const key of Object.keys(response.secrets)) {
    secretInputs[key] = ''
    secretClear[key] = false
  }
  oauthStatus.value = response.meta.github_oauth
}

async function loadSettings(silent = false): Promise<void> {
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  try {
    const response = await settingsApi.get()
    applySettings(response)
    error.value = ''
  } catch (caught) {
    error.value = errorText(caught)
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

async function refreshSettings(): Promise<void> {
  if (isDirty.value) {
    const confirmed = await confirmAction({
      title: '放弃未保存的修改？',
      content: '重新加载服务端设置会丢弃当前尚未保存的修改。',
      positiveText: '放弃并刷新',
      negativeText: '取消',
      type: 'warning',
    })
    if (!confirmed) return
  }
  await loadSettings(true)
}

async function refreshOAuthStatus(): Promise<void> {
  if (oauthRefreshing.value) return
  oauthRefreshing.value = true
  try {
    const status = await githubOAuthApi.status()
    oauthStatus.value = status
    if (settings.value) settings.value.meta.github_oauth = status
  } catch (caught) {
    notifyError(caught)
  } finally {
    oauthRefreshing.value = false
  }
}

function buildPayload(): SettingsUpdatePayload {
  const payload: SettingsUpdatePayload = {}
  for (const key of Object.keys(originalValues.value)) {
    if (!isValueChanged(key)) continue
    const value = form[key]
    if (value === null || value === undefined) continue
    payload[key] = value
  }
  for (const key of Object.keys(secretInputs)) {
    const configured = Boolean(settings.value?.secrets[key])
    const typed = (secretInputs[key] ?? '').trim()
    if (typed) {
      payload[key] = typed
    } else if (configured && secretClear[key]) {
      payload[key] = null
    }
  }
  return payload
}

async function handleSave(): Promise<void> {
  if (!settings.value || saving.value) return
  if (!isDirty.value) {
    notifyInfo('没有需要保存的修改')
    return
  }
  for (const def of allValueDefs.value) {
    const message = validateFieldValue(def, form[def.key] ?? null)
    if (message) {
      notifyWarning(message)
      return
    }
  }
  for (const key of Object.keys(secretInputs)) {
    if (secretClear[key] && (secretInputs[key] ?? '').trim() !== '') {
      notifyWarning('请勿同时清除已保存的密钥并填写新值')
      return
    }
  }
  const payload = buildPayload()
  if (Object.keys(payload).length === 0) {
    notifyInfo('没有需要保存的修改')
    return
  }
  const touchesSensitive = Object.keys(payload).some((key) => isSensitive(key))
  const autoApproveApplied =
    Object.keys(payload).some((key) => key.startsWith('review_auto_approve_')) &&
    Boolean(form.review_auto_approve_enabled)
  saving.value = true
  try {
    const response = await settingsApi.update(payload)
    applySettings(response)
    const savedMessage = touchesSensitive
      ? '设置已保存并立即生效（敏感设置已通过二次验证）'
      : '设置已保存并立即生效'
    notifySuccess(
      autoApproveApplied ? `${savedMessage}；现有待审队列已按自动通过规则处理` : savedMessage,
    )
  } catch (caught) {
    notifyError(caught)
  } finally {
    saving.value = false
  }
}

async function restoreDefaults(): Promise<void> {
  if (!settings.value) return
  const confirmed = await confirmAction({
    title: '恢复默认值',
    content:
      '将把表单中的非密钥设置填写为代码内置默认值（尚未保存），点击「保存设置」后才会生效。已填写的密钥输入与清除标记会被清空。是否继续？',
    positiveText: '填入默认值',
    negativeText: '取消',
    type: 'warning',
  })
  if (!confirmed) return
  const defaults = settings.value.defaults as Record<string, unknown>
  let applied = 0
  for (const def of allValueDefs.value) {
    if (!Object.prototype.hasOwnProperty.call(defaults, def.key)) continue
    const value = defaults[def.key]
    if (isFormValue(value)) {
      form[def.key] = cloneFormValue(value)
      applied += 1
    }
  }
  for (const key of Object.keys(secretInputs)) {
    secretInputs[key] = ''
    secretClear[key] = false
  }
  llmTestResult.value = null
  llmTestError.value = ''
  githubTestResult.value = null
  githubTestError.value = ''
  notifyInfo(applied > 0 ? '已按默认值填充表单，点击「保存设置」后生效' : '服务端未返回可用的默认值')
}

async function testLlm(): Promise<void> {
  if (llmTesting.value) return
  llmTesting.value = true
  llmTestResult.value = null
  llmTestError.value = ''
  try {
    const payload: LlmTestRequest = {}
    const baseUrl = stringValue('llm_base_url').trim()
    if (baseUrl) payload.base_url = baseUrl
    const apiKey = (secretInputs['llm_api_key'] ?? '').trim()
    if (apiKey) payload.api_key = apiKey
    const model = stringValue('llm_model').trim()
    if (model) payload.model = model
    const temperature = numberValueOrNull('llm_temperature')
    if (temperature !== null) payload.temperature = temperature
    const timeout = numberValueOrNull('llm_timeout_seconds')
    if (timeout !== null) payload.timeout_seconds = timeout
    const maxTokens = numberValueOrNull('llm_max_output_tokens')
    if (maxTokens !== null) payload.max_output_tokens = maxTokens
    const proxy = stringValue('llm_proxy').trim()
    if (proxy) payload.proxy = proxy
    const response = await settingsApi.testLlm(payload)
    llmTestResult.value = response
    if (response.ok) notifySuccess('LLM 测试成功')
  } catch (caught) {
    llmTestError.value = errorText(caught)
  } finally {
    llmTesting.value = false
  }
}

async function testGithub(): Promise<void> {
  if (githubTesting.value) return
  githubTesting.value = true
  githubTestResult.value = null
  githubTestError.value = ''
  try {
    const payload: GithubTestRequest = {
      proxy: stringValue('github_proxy').trim(),
    }
    const timeout = numberValueOrNull('github_request_timeout_seconds')
    if (timeout !== null) payload.timeout_seconds = timeout
    const response = await settingsApi.testGithub(payload)
    githubTestResult.value = response
    if (response.ok) notifySuccess('GitHub 连通性测试全部通过')
    else notifyWarning('GitHub 连通性测试存在失败项，请查看展开结果')
  } catch (caught) {
    githubTestError.value = errorText(caught)
  } finally {
    githubTesting.value = false
  }
}

async function rotatePassword(): Promise<void> {
  if (!settings.value || rotating.value) return
  const confirmed = await confirmAction({
    title: '生成新管理员密码',
    content:
      '将生成新的管理员密码并撤销全部会话（包括当前会话）。新密码只在成功后显示一次，请立即保存到密码管理器；随后需要使用新密码 + TOTP 重新登录。',
    positiveText: '生成新密码',
    negativeText: '取消',
    type: 'error',
  })
  if (!confirmed) return
  rotating.value = true
  try {
    const response = await authApi.rotatePassword()
    newPassword.value = response.password
    passwordCopied.value = false
    passwordModalVisible.value = true
    leaving.value = true
  } catch (caught) {
    notifyError(caught)
  } finally {
    rotating.value = false
  }
}

async function copyNewPassword(): Promise<void> {
  if (!newPassword.value) return
  const ok = await copyText(newPassword.value)
  passwordCopied.value = ok
  if (ok) notifySuccess('新密码已复制到剪贴板')
  else notifyWarning('复制失败，请手动选择并复制新密码')
}

function finishPasswordRotation(): void {
  passwordModalVisible.value = false
  newPassword.value = ''
  leaving.value = true
  session.applyUnauthenticated()
  notifyInfo('会话已撤销，请使用新密码与 TOTP 重新登录')
  void router.replace({ name: 'login' })
}

function handleBeforeUnload(event: BeforeUnloadEvent): void {
  if (leaving.value || !isDirty.value) return
  event.preventDefault()
  event.returnValue = ''
}

onBeforeRouteLeave(async () => {
  if (leaving.value || !isDirty.value) return true
  return confirmAction({
    title: '有未保存的修改',
    content: '离开设置页后，尚未保存的修改将丢失。',
    positiveText: '离开',
    negativeText: '留在此页',
    type: 'warning',
  })
})

onMounted(() => {
  window.addEventListener('beforeunload', handleBeforeUnload)
  void loadSettings()
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', handleBeforeUnload)
})
</script>

<template>
  <div class="page">
    <PageHeader
      title="设置"
      description="分组配置仓库与调度、GitHub OAuth、LLM、安装包目标、待审自动通过、认证与会话等运行参数；保存后立即生效。敏感字段保存需要 TOTP 二次验证。"
    >
      <template #actions>
        <n-button :loading="refreshing" :disabled="saving" @click="refreshSettings">刷新</n-button>
        <n-button :disabled="saving" @click="restoreDefaults">恢复默认</n-button>
        <n-button type="primary" :loading="saving" :disabled="!settings || !isDirty" @click="handleSave">保存设置</n-button>
      </template>
    </PageHeader>

    <div v-if="loading && !settings" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载设置…</p>
    </div>

    <n-alert v-else-if="error && !settings" type="error" :bordered="false" title="加载设置失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="loadSettings()">重试</n-button>
      </div>
    </n-alert>

    <template v-else-if="settings">
      <div class="settings-layout">
        <div class="settings-main">
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
        刷新设置失败：{{ error }}
      </n-alert>

      <div class="settings-toolbar">
        <div class="settings-toolbar-info">
          <template v-if="isDirty">
            <span class="text-warning"><strong>有未保存的修改</strong>（{{ changedKeys.length }} 项）</span>
            <span class="muted small">
              · 包含 {{ sensitiveChangedKeys.length }} 个敏感字段，保存时将{{ elevatedActive ? '直接生效（当前已二次验证）' : '要求 TOTP 二次验证' }}
            </span>
          </template>
          <span v-else class="muted">所有设置均已保存</span>
        </div>
        <div class="settings-toolbar-actions">
          <n-button size="small" :disabled="saving || !isDirty" @click="restoreDefaults">恢复默认</n-button>
          <n-button size="small" type="primary" :loading="saving" :disabled="!isDirty" @click="handleSave">
            保存设置
          </n-button>
        </div>
      </div>

      <n-alert :type="elevatedActive ? 'success' : 'info'" :bordered="false" class="mb-16">
        <template v-if="elevatedActive">
          当前会话已通过 TOTP 二次验证（有效至 {{ formatDateTime(session.elevatedUntil) }}），保存敏感设置时无需再次输入验证码。
        </template>
        <template v-else>
          涉及敏感字段（如 LLM API Key、Base URL、代理、GitHub OAuth Client Secret、对外访问地址、Cookie 策略等）的保存会要求 TOTP 二次验证：服务端返回 ELEVATE_REQUIRED 后自动弹出验证模态，成功后自动重试保存。
        </template>
      </n-alert>

      <!-- 仓库与调度 -->
      <n-card :title="repoGroup.title" size="small" :bordered="true" class="settings-card" id="settings-repo">
        <p class="settings-group-desc muted">{{ repoGroup.description }}</p>
        <div class="settings-fields">
          <template v-for="field in repoGroup.fields" :key="field.key">
            <setting-field-row
              :def="field"
              :anchor-id="'setting-' + field.key"
              :value="form[field.key] ?? null"
              :default-value="defaultFor(field.key)"
              :sensitive="isSensitive(field.key)"
              :changed="isValueChanged(field.key)"
              :disabled="saving"
              @update:value="(value) => setValue(field.key, value)"
            />
          </template>
        </div>
        <div class="card-footer-links">
          <router-link class="link" :to="{ name: 'repos' }">前往仓库列表 →</router-link>
        </div>
      </n-card>

      <!-- GitHub OAuth 与网络 -->
      <n-card :title="githubGroup.title" size="small" :bordered="true" class="settings-card" id="github-oauth">
        <template #header-extra>
          <span class="muted small">
            {{ oauth ? `${oauth.configured ? '已配置' : '未配置'} / ${oauth.connected ? '已连接' : '未连接'}` : '—' }}
          </span>
        </template>
        <p class="settings-group-desc muted">{{ githubGroup.description }}</p>
        <GithubOAuthPanel
          v-if="oauth"
          :status="oauth"
          :config-dirty="oauthConfigDirty"
          :elevated="elevatedActive"
          @refresh="refreshOAuthStatus"
        />
        <div class="settings-fields">
          <template v-for="field in githubGroup.fields" :key="field.key">
            <secret-field-row
              v-if="field.secret"
              :def="field"
              :anchor-id="'setting-' + field.key"
              :configured="Boolean(settings.secrets[field.key])"
              :model-value="secretInputs[field.key] ?? ''"
              :clear="Boolean(secretClear[field.key])"
              :sensitive="isSensitive(field.key)"
              :changed="isSecretChanged(field.key)"
              :disabled="saving"
              @update:model-value="(value) => setSecretInput(field.key, value)"
              @update:clear="(value) => setSecretClear(field.key, value)"
            />
            <setting-field-row
              v-else
              :def="field"
              :anchor-id="'setting-' + field.key"
              :value="form[field.key] ?? null"
              :default-value="defaultFor(field.key)"
              :sensitive="isSensitive(field.key)"
              :changed="isValueChanged(field.key)"
              :disabled="saving"
              @update:value="(value) => setValue(field.key, value)"
            />
          </template>
        </div>

        <div class="github-test-panel">
          <div class="llm-test-head">
            <div>
              <strong>GitHub 连通性测试</strong>
              <p class="muted small">
                使用当前表单中的 GitHub 抓取代理与超时时间，依次测试 GitHub API、网页、Raw 内容与 git 访问；未改动的字段使用已保存值，留空表示直连。测试需要 TOTP 二次验证。
              </p>
            </div>
            <n-button type="primary" secondary :loading="githubTesting" :disabled="saving" @click="testGithub">
              测试 GitHub 连通性
            </n-button>
          </div>
          <n-alert v-if="githubTestError" type="error" :bordered="false" class="mt-12" title="GitHub 连通性测试失败">
            {{ githubTestError }}
          </n-alert>
          <div v-if="githubTestResult" class="llm-test-result">
            <div class="tag-group">
              <n-tag :type="githubTestResult.ok ? 'success' : 'warning'" size="small" :bordered="false">
                {{ githubTestResult.ok ? '全部通过' : '存在失败项' }}
              </n-tag>
              <span class="muted small">
                代理：{{ githubTestResult.proxy || '直连' }}
                <template v-if="githubTestResult.proxy_from_form">（表单值，未保存）</template>
                · 超时：{{ githubTestResult.timeout_seconds }} 秒
              </span>
            </div>
            <div class="github-check-list">
              <div v-for="item in githubTestResult.checks" :key="item.key" class="github-check-row">
                <div class="github-check-main">
                  <span class="github-check-label">{{ item.label }}</span>
                  <n-tag :type="item.ok ? 'success' : 'error'" size="small" :bordered="false">
                    {{ item.ok ? '可用' : '失败' }}
                  </n-tag>
                  <span class="muted small">
                    {{ item.status_code ? `HTTP ${item.status_code} · ` : '' }}{{ item.latency_ms }} ms
                  </span>
                </div>
                <div class="github-check-url muted small">{{ item.url }}</div>
                <div v-if="item.error || item.detail" class="small" :class="item.ok ? 'muted' : 'text-danger'">
                  {{ item.error || item.detail }}
                </div>
              </div>
            </div>
            <p class="muted small">
              测试结果不保存任何表单修改；完成时间：{{ formatDateTime(githubTestResult.checked_at) }}
            </p>
          </div>
        </div>
      </n-card>

      <!-- LLM -->
      <n-card :title="llmGroup.title" size="small" :bordered="true" class="settings-card" id="llm-settings">
        <template #header-extra>
          <n-tag :type="adminMeta?.llmConfigured ? 'success' : 'default'" size="small" :bordered="false">
            {{ adminMeta?.llmConfigured ? 'LLM 已配置' : 'LLM 未配置' }}
          </n-tag>
        </template>
        <p class="settings-group-desc muted">{{ llmGroup.description }}</p>
        <div class="settings-fields">
          <template v-for="field in llmGroup.fields" :key="field.key">
            <secret-field-row
              v-if="field.secret"
              :def="field"
              :anchor-id="'setting-' + field.key"
              :configured="Boolean(settings.secrets[field.key])"
              :model-value="secretInputs[field.key] ?? ''"
              :clear="Boolean(secretClear[field.key])"
              :sensitive="isSensitive(field.key)"
              :changed="isSecretChanged(field.key)"
              :disabled="saving"
              @update:model-value="(value) => setSecretInput(field.key, value)"
              @update:clear="(value) => setSecretClear(field.key, value)"
            />
            <div
              v-else-if="field.control === 'quiet_hours'"
              :id="'setting-' + field.key"
              class="setting-item setting-item--wide"
              :class="{ 'setting-item--changed': isValueChanged(field.key) }"
            >
              <div class="setting-item-info">
                <div class="setting-item-label">
                  <span>{{ field.label }}</span>
                  <n-tag v-if="isValueChanged(field.key)" type="info" size="small" :bordered="false">已修改</n-tag>
                </div>
                <p v-if="field.description" class="setting-item-desc">{{ field.description }}</p>
                <p class="setting-item-meta muted small">
                  时区：{{ timezoneMeta?.name ?? '—' }}（{{ timezoneMeta?.utc_offset ?? '—' }}）
                  <template v-if="timezoneMeta"> · 当前 {{ timezoneMeta.local_time ?? '—' }}</template>
                  <template v-if="timezoneMeta && !timezoneMeta.same_as_container">
                    · 容器时区 {{ timezoneMeta.container || '未知' }}
                  </template>
                  <template v-if="quietStatus"> · {{ quietStatus.blocked ? '当前处于禁止时段' : '当前允许审核' }}</template>
                </p>
              </div>
              <quiet-hours-editor
                :value="quietHoursValue()"
                :enabled="Boolean(form['llm_quiet_hours_enabled'])"
                :timezone-name="timezoneMeta?.name ?? 'Asia/Shanghai'"
                :timezone-note="quietTimezoneNote"
                :disabled="saving"
                @update:value="(value) => setValue('llm_quiet_hours', value)"
              />
            </div>
            <setting-field-row
              v-else
              :def="field"
              :anchor-id="'setting-' + field.key"
              :value="form[field.key] ?? null"
              :default-value="defaultFor(field.key)"
              :sensitive="isSensitive(field.key)"
              :changed="isValueChanged(field.key)"
              :disabled="saving"
              @update:value="(value) => setValue(field.key, value)"
            />
          </template>
        </div>

        <div class="llm-test-panel">
          <div class="llm-test-head">
            <div>
              <strong>LLM 连通性测试</strong>
              <p class="muted small">
                使用当前表单中的非空配置发起测试；未填写的字段使用已保存值，未填写 API Key 时使用已保存密钥。测试请求需要 TOTP 二次验证。
              </p>
            </div>
            <n-button type="primary" secondary :loading="llmTesting" :disabled="saving" @click="testLlm">
              测试 LLM 连接
            </n-button>
          </div>
          <n-alert v-if="llmTestError" type="error" :bordered="false" class="mt-12" title="LLM 测试失败">
            {{ llmTestError }}
          </n-alert>
          <div v-if="llmTestResult" class="llm-test-result">
            <div class="tag-group">
              <n-tag :type="llmTestResult.ok ? 'success' : 'error'" size="small" :bordered="false">
                {{ llmTestResult.ok ? '测试成功' : '测试失败' }}
              </n-tag>
              <span class="muted small">
                模型：{{ llmTestResult.model || stringValue('llm_model') || '—' }} · 耗时：{{ llmTestResult.latency_ms ?? '—' }} ms
              </span>
            </div>
            <pre v-if="llmTestResult.reply" class="test-reply">{{ llmTestResult.reply }}</pre>
            <p v-else class="muted small">（服务端未返回回复文本）</p>
            <div v-if="llmTestResult.usage" class="muted small">
              Token 用量：输入 {{ llmTestResult.usage.prompt_tokens ?? '—' }} · 输出
              {{ llmTestResult.usage.completion_tokens ?? '—' }} · 合计 {{ llmTestResult.usage.total_tokens ?? '—' }}
            </div>
          </div>
        </div>
      </n-card>

      <!-- 安装包目标 -->
      <n-card :title="packagesGroup.title" size="small" :bordered="true" class="settings-card" id="settings-packages">
        <p class="settings-group-desc muted">{{ packagesGroup.description }}</p>
        <div class="settings-fields">
          <template v-for="field in packagesGroup.fields" :key="field.key">
            <setting-field-row
              :def="field"
              :anchor-id="'setting-' + field.key"
              :value="form[field.key] ?? null"
              :default-value="defaultFor(field.key)"
              :sensitive="isSensitive(field.key)"
              :changed="isValueChanged(field.key)"
              :disabled="saving"
              @update:value="(value) => setValue(field.key, value)"
            />
          </template>
        </div>
      </n-card>

      <!-- 待审与自动通过 -->
      <n-card :title="reviewGroup.title" size="small" :bordered="true" class="settings-card" id="settings-review">
        <p class="settings-group-desc muted">{{ reviewGroup.description }}</p>
        <n-alert type="info" :bordered="false" class="mb-12">
          启用后，新完成的审核只按置信度门槛自动通过；项目自身的破坏性、安全或重大变更标记不会阻止自动通过。
          保存本组规则时也会立即对现有待审队列执行一次。
          失败审核的自动重试也会按已知可重试错误自动执行，轮次上限设为 0 时持续重试。
          原文为空的版本不会自动通过；正文缺失版本会按设置自动重新获取，耗尽后进入失败待审队列交人工处理。
        </n-alert>
        <div class="settings-fields">
          <template v-for="field in reviewGroup.fields" :key="field.key">
            <setting-field-row
              :def="field"
              :anchor-id="'setting-' + field.key"
              :value="form[field.key] ?? null"
              :default-value="defaultFor(field.key)"
              :sensitive="isSensitive(field.key)"
              :changed="isValueChanged(field.key)"
              @update:value="(value) => setValue(field.key, value)"
            />
          </template>
        </div>
      </n-card>

      <!-- 认证与会话 -->
      <n-card :title="authGroup.title" size="small" :bordered="true" class="settings-card" id="settings-auth">
        <p class="settings-group-desc muted">{{ authGroup.description }}</p>
        <div class="settings-fields">
          <template v-for="field in authGroup.fields" :key="field.key">
            <setting-field-row
              :def="field"
              :anchor-id="'setting-' + field.key"
              :value="form[field.key] ?? null"
              :default-value="defaultFor(field.key)"
              :sensitive="isSensitive(field.key)"
              :changed="isValueChanged(field.key)"
              :disabled="saving"
              @update:value="(value) => setValue(field.key, value)"
            />
          </template>
        </div>
      </n-card>

      <div class="settings-subcards">
        <n-card title="管理员密码" size="small" :bordered="true" id="setting-admin">
          <div class="info-list">
            <div class="info-row">
              <span class="info-label">密码来源</span>
              <span class="info-value">
                {{ adminMeta ? passwordSourceLabels[adminMeta.passwordSource] ?? adminMeta.passwordSource : '—' }}
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">环境变量覆盖</span>
              <span class="info-value">
                <n-tag :type="adminMeta?.envOverride ? 'warning' : 'default'" size="small" :bordered="false">
                  {{ adminMeta?.envOverride ? '是（APP_PASSWORD / APP_PASSWORD_HASH）' : '否' }}
                </n-tag>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">允许在本页生成新密码</span>
              <span class="info-value">
                <n-tag :type="adminMeta?.rotateAllowed ? 'success' : 'warning'" size="small" :bordered="false">
                  {{ adminMeta?.rotateAllowed ? '允许' : '不允许（环境变量覆盖时不可生成）' }}
                </n-tag>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">自动生成的密码文件</span>
              <span class="info-value">
                {{ adminMeta?.fileExists ? '存在' : '不存在' }}
                <span class="muted small">（数据目录下 admin_password，权限 0600；仅生成模式下存在）</span>
              </span>
            </div>
          </div>
          <div class="admin-actions">
            <n-button
              type="error"
              :loading="rotating"
              :disabled="!adminMeta?.rotateAllowed || saving"
              @click="rotatePassword"
            >
              生成新密码
            </n-button>
            <span class="muted small">
              生成新密码需要 TOTP 二次验证并撤销全部会话；新密码只显示一次。环境变量覆盖密码时不可用（请改用环境变量或 CLI）。
            </span>
          </div>
        </n-card>

        <n-card title="TOTP 双因素状态" size="small" :bordered="true" id="setting-totp_status">
          <div class="info-list">
            <div class="info-row">
              <span class="info-label">TOTP 配置</span>
              <span class="info-value">
                <n-tag :type="adminMeta?.totpConfigured ? 'success' : 'error'" size="small" :bordered="false">
                  {{ adminMeta?.totpConfigured ? '已配置' : '未配置' }}
                </n-tag>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">当前会话二次验证</span>
              <span class="info-value">
                <n-tag :type="elevatedActive ? 'success' : 'default'" size="small" :bordered="false">
                  {{ elevatedActive ? `有效至 ${formatDateTime(session.elevatedUntil)}` : '未提升 / 已过期' }}
                </n-tag>
              </span>
            </div>
          </div>
          <n-alert type="info" :bordered="false" class="mt-12">
            TOTP 为强制第二因素，不提供关闭选项；TOTP 密钥重置只能通过宿主机 CLI
            <code class="inline-code">totp reset</code> 完成（会撤销全部会话），本页不提供重置接口。
          </n-alert>
        </n-card>
      </div>

      <!-- 其他 -->
      <n-card :title="miscGroup.title" size="small" :bordered="true" class="settings-card" id="settings-misc">
        <p class="settings-group-desc muted">{{ miscGroup.description }}</p>
        <div class="settings-fields">
          <template v-for="field in miscFields" :key="field.key">
            <setting-field-row
              :def="field"
              :anchor-id="'setting-' + field.key"
              :value="form[field.key] ?? null"
              :default-value="defaultFor(field.key)"
              :sensitive="isSensitive(field.key)"
              :changed="isValueChanged(field.key)"
              :disabled="saving"
              @update:value="(value) => setValue(field.key, value)"
            />
          </template>
          <template v-for="field in extraFields.secretFields" :key="field.key">
            <secret-field-row
              :def="field"
              :anchor-id="'setting-' + field.key"
              :configured="Boolean(settings.secrets[field.key])"
              :model-value="secretInputs[field.key] ?? ''"
              :clear="Boolean(secretClear[field.key])"
              :sensitive="isSensitive(field.key)"
              :changed="isSecretChanged(field.key)"
              :disabled="saving"
              @update:model-value="(value) => setSecretInput(field.key, value)"
              @update:clear="(value) => setSecretClear(field.key, value)"
            />
          </template>
        </div>

        <div class="settings-readonly">
          <h4 class="settings-readonly-title">系统信息（只读）</h4>
          <div class="info-list">
            <div class="info-row">
              <span class="info-label">版本</span>
              <span class="info-value">
                后端 <code class="inline-code">v{{ adminMeta?.version || '—' }}</code> · 前端
                <code class="inline-code">v{{ app.frontendVersion }}</code>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">数据目录</span>
              <span class="info-value"><code class="inline-code">{{ adminMeta?.dataDir || '—' }}</code></span>
            </div>
            <div class="info-row">
              <span class="info-label">监听地址</span>
              <span class="info-value">
                <code class="inline-code">
                  {{ adminMeta ? `${adminMeta.listening.host}:${adminMeta.listening.port}` : '—' }}
                </code>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">LLM 配置</span>
              <span class="info-value">
                <n-tag :type="adminMeta?.llmConfigured ? 'success' : 'default'" size="small" :bordered="false">
                  {{ adminMeta?.llmConfigured ? '已配置' : '未配置' }}
                </n-tag>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">GitHub OAuth</span>
              <span class="info-value">
                {{ oauth ? `${oauth.configured ? '已配置' : '未配置'} / ${oauth.connected ? '已连接' : '未连接'}` : '—' }}
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">管理员密码来源</span>
              <span class="info-value">
                {{ adminMeta ? passwordSourceLabels[adminMeta.passwordSource] ?? adminMeta.passwordSource : '—' }}
              </span>
            </div>
          </div>
        </div>
      </n-card>

      <div class="settings-bottom-actions">
        <n-button :disabled="saving" @click="refreshSettings">刷新</n-button>
        <n-button :disabled="saving" @click="restoreDefaults">恢复默认</n-button>
        <n-button type="primary" size="large" :loading="saving" :disabled="!isDirty" @click="handleSave">
          保存设置
        </n-button>
      </div>
        </div>
        <SettingsToc :groups="tocGroups" />
      </div>
    </template>

    <n-modal
      v-model:show="passwordModalVisible"
      preset="card"
      title="新的管理员密码"
      class="form-modal form-modal--small"
      :mask-closable="false"
      :closable="false"
      :close-on-esc="false"
    >
      <n-alert type="warning" :bordered="false" class="mb-12">
        新密码只显示这一次。全部会话已被撤销，请立即复制并保存到密码管理器，然后使用新密码 + TOTP 重新登录。
      </n-alert>
      <div class="new-password-box">
        <code class="new-password-value">{{ newPassword }}</code>
      </div>
      <p class="muted small">
        新密码也会写入服务器数据目录中的密码文件（仅生成模式下，权限 0600）；仍建议立即保存到密码管理器。
      </p>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="copyNewPassword">{{ passwordCopied ? '已复制 ✓' : '复制新密码' }}</n-button>
          <n-button type="primary" @click="finishPasswordRotation">我已保存，前往登录</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>
