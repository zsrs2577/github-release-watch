<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  NAlert,
  NButton,
  NCheckbox,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NSelect,
  NSwitch,
  NTabPane,
  NTabs,
  NTag,
} from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import { iconsApi, repoGroupsApi, reposApi, settingsApi } from '../api/endpoints'
import type {
  IconLibraryItem,
  IconSourceType,
  ProxyMode,
  RepoChannel,
  RepoCreatePayload,
  RepoGroup,
  RepoSummary,
  RepoUpdatePayload,
  SourceStrategy,
} from '../api/types'
import { useNow } from '../composables/useNow'
import { confirmAction, errorText, notifyError, notifyInfo, notifySuccess } from '../utils/feedback'
import { formatDateTime, formatRelative } from '../utils/format'
import {
  channelOptions,
  proxyModeOptions,
  sourceStrategyOptions,
} from '../utils/labels'

const GITHUB_REPO_URL = /^https:\/\/github\.com\/[A-Za-z0-9-]+\/[A-Za-z0-9._-]+\/?$/
const COLLAPSE_STORAGE_KEY = 'grw:repo-groups-collapsed'
const ICON_MAX_BYTES = 512 * 1024
const ICON_TYPES = new Set([
  'image/png',
  'image/jpeg',
  'image/webp',
  'image/gif',
  'image/x-icon',
  'image/vnd.microsoft.icon',
  'image/svg+xml',
])

interface RepoGroupView {
  key: string
  id: number | null
  name: string
  isSystem: boolean
  repos: RepoSummary[]
}

const router = useRouter()
const now = useNow(30_000)

const repos = ref<RepoSummary[]>([])
const groups = ref<RepoGroup[]>([])
/** 新建仓库的默认渠道/来源策略：跟随设置页「仓库与调度」的全局默认。 */
const newRepoDefaults = reactive({
  channel: 'stable' as RepoChannel,
  source_strategy: 'auto' as SourceStrategy,
})
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')

const checkingId = ref<number | null>(null)
const togglingId = ref<number | null>(null)
const deletingId = ref<number | null>(null)
const movingRepoKey = ref<string | null>(null)

const modalVisible = ref(false)
const modalMode = ref<'create' | 'edit'>('create')
const editingId = ref<number | null>(null)
const saving = ref(false)
const formError = ref('')
const iconPreview = ref<string | null>(null)
const iconData = ref<string | null>(null)
const iconSourceType = ref<IconSourceType | null>(null)
const iconSourceUrl = ref<string | null>(null)
const iconCleared = ref(false)

const iconPickerVisible = ref(false)
const iconPickerTab = ref<string>('website')
const iconResolving = ref(false)
const iconPickerError = ref('')
const iconUrlInput = ref('')
const iconWebsiteInput = ref('')
const iconFileInput = ref<HTMLInputElement | null>(null)
const libraryQuery = ref('')
const libraryLoading = ref(false)
const libraryItems = ref<IconLibraryItem[]>([])
const libraryError = ref('')
const librarySearched = ref(false)

const groupModalVisible = ref(false)
const groupName = ref('')
const groupSaving = ref(false)
const groupError = ref('')
const deletingGroupId = ref<number | null>(null)
const reorderLoading = ref(false)
const collapsedGroups = ref<Record<string, boolean>>(readCollapsedGroups())
const expandedErrorIds = ref<Set<number>>(new Set())

const form = reactive({
  url: '',
  name: '',
  channel: newRepoDefaults.channel as RepoChannel,
  source_strategy: newRepoDefaults.source_strategy as SourceStrategy,
  followGlobalInterval: true,
  interval_minutes: null as number | null,
  followGlobalBaseline: true,
  baseline_entries: null as number | null,
  proxy_mode: 'inherit' as ProxyMode,
  enabled: true,
  group_id: 0,
  homepage_url: '',
})

const defaultGroupId = computed(() => groups.value.find((group) => group.is_system)?.id ?? null)
const customGroupCount = computed(() => groups.value.filter((group) => !group.is_system).length)
const groupSelectOptions = computed(() =>
  groups.value.map((group) => ({ label: group.name, value: group.id })),
)
const iconSourceLabel = computed(() => {
  if (!iconPreview.value) return ''
  if (iconSourceType.value === 'website') return `官网：${iconSourceUrl.value ?? ''}`
  if (iconSourceType.value === 'url') return `图片链接：${iconSourceUrl.value ?? ''}`
  if (iconSourceType.value === 'library') return `图标库：${iconSourceUrl.value ?? ''}`
  if (iconSourceType.value === 'upload') return '本地上传'
  return '已有图标'
})

const groupedRepos = computed<RepoGroupView[]>(() => {
  const knownGroupIds = new Set(groups.value.map((group) => group.id))
  const result: RepoGroupView[] = groups.value.map((group) => ({
    key: `group:${group.id}`,
    id: group.id,
    name: group.name,
    isSystem: group.is_system,
    repos: repos.value.filter((repo) => repo.group_id === group.id),
  }))
  const fallbackRepos = repos.value.filter(
    (repo) => repo.group_id === null || !knownGroupIds.has(repo.group_id),
  )
  if (fallbackRepos.length > 0) {
    let fallbackGroup = result.find((group) => group.isSystem)
    if (!fallbackGroup) {
      fallbackGroup = {
        key: 'ungrouped',
        id: null,
        name: '未分组',
        isSystem: true,
        repos: [],
      }
      result.push(fallbackGroup)
    }
    fallbackGroup.repos.push(...fallbackRepos)
  }
  return result
})

function readCollapsedGroups(): Record<string, boolean> {
  try {
    const parsed = JSON.parse(localStorage.getItem(COLLAPSE_STORAGE_KEY) || '{}')
    return parsed && typeof parsed === 'object' ? (parsed as Record<string, boolean>) : {}
  } catch {
    return {}
  }
}

function persistCollapsedGroups(): void {
  try {
    localStorage.setItem(COLLAPSE_STORAGE_KEY, JSON.stringify(collapsedGroups.value))
  } catch {
    // localStorage 不可用时仅保留本次页面内折叠状态。
  }
}

function isGroupCollapsed(key: string): boolean {
  return Boolean(collapsedGroups.value[key])
}

function toggleGroup(key: string): void {
  collapsedGroups.value = {
    ...collapsedGroups.value,
    [key]: !collapsedGroups.value[key],
  }
  persistCollapsedGroups()
}

function isErrorExpanded(repoId: number): boolean {
  return expandedErrorIds.value.has(repoId)
}

function toggleError(repoId: number): void {
  const next = new Set(expandedErrorIds.value)
  if (next.has(repoId)) {
    next.delete(repoId)
  } else {
    next.add(repoId)
  }
  expandedErrorIds.value = next
}

async function load(silent = false): Promise<void> {
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  try {
    const [repoResponse, groupResponse, settingsResponse] = await Promise.all([
      reposApi.list(),
      repoGroupsApi.list(),
      // 设置读取失败不阻断仓库列表；退回后端默认值。
      settingsApi.get().catch(() => null),
    ])
    repos.value = repoResponse.items
    groups.value = groupResponse.items
    // 只保留仍然存在错误的仓库展开状态，避免错误恢复后再次出现时自动展开。
    const errorIds = new Set(
      repoResponse.items.filter((item) => item.last_error).map((item) => item.id),
    )
    expandedErrorIds.value = new Set(
      [...expandedErrorIds.value].filter((repoId) => errorIds.has(repoId)),
    )
    if (settingsResponse) {
      const values = settingsResponse.values
      newRepoDefaults.channel = (values.default_channel ?? 'stable') as RepoChannel
      newRepoDefaults.source_strategy = (values.default_source_strategy ?? 'auto') as SourceStrategy
    }
    error.value = ''
  } catch (caught) {
    error.value = errorText(caught)
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

function openCreate(): void {
  modalMode.value = 'create'
  editingId.value = null
  form.url = ''
  form.name = ''
  form.channel = newRepoDefaults.channel
  form.source_strategy = newRepoDefaults.source_strategy
  form.followGlobalInterval = true
  form.interval_minutes = null
  form.followGlobalBaseline = true
  form.baseline_entries = null
  form.proxy_mode = 'inherit'
  form.enabled = true
  form.group_id = defaultGroupId.value ?? 0
  form.homepage_url = ''
  iconPreview.value = null
  iconData.value = null
  iconSourceType.value = null
  iconSourceUrl.value = null
  iconCleared.value = false
  formError.value = ''
  modalVisible.value = true
}

function openEdit(repo: RepoSummary): void {
  modalMode.value = 'edit'
  editingId.value = repo.id
  form.url = repo.url
  form.name = repo.name
  form.channel = repo.channel
  form.source_strategy = repo.source_strategy
  form.followGlobalInterval = repo.interval_minutes === null
  form.interval_minutes = repo.interval_minutes
  form.followGlobalBaseline = repo.baseline_entries === null
  form.baseline_entries = repo.baseline_entries
  form.proxy_mode = repo.proxy_mode
  form.enabled = repo.enabled
  form.group_id = repo.group_id ?? defaultGroupId.value ?? 0
  form.homepage_url = repo.homepage_url ?? ''
  iconPreview.value = repo.icon_url
  iconData.value = null
  iconSourceType.value = repo.icon_source_type
  iconSourceUrl.value = repo.icon_source_url
  iconCleared.value = false
  formError.value = ''
  modalVisible.value = true
}

async function handleSave(): Promise<void> {
  if (saving.value) return
  formError.value = ''
  const url = form.url.trim()
  const name = form.name.trim()

  if (modalMode.value === 'create' && !GITHUB_REPO_URL.test(url)) {
    formError.value = '请输入合法的 GitHub 仓库地址，例如 https://github.com/owner/repo'
    return
  }

  let interval: number | null = null
  if (!form.followGlobalInterval) {
    if (form.interval_minutes === null || !Number.isInteger(form.interval_minutes) || form.interval_minutes < 5 || form.interval_minutes > 10080) {
      formError.value = '检查间隔需为 5–10080 之间的整数分钟（或勾选「跟随全局」）'
      return
    }
    interval = form.interval_minutes
  }

  let baseline: number | null = null
  if (!form.followGlobalBaseline) {
    if (form.baseline_entries === null || !Number.isInteger(form.baseline_entries) || form.baseline_entries < 0 || form.baseline_entries > 100) {
      formError.value = '基线条目数需为 0–100 之间的整数（或勾选「跟随全局」）'
      return
    }
    baseline = form.baseline_entries
  }

  saving.value = true
  const homepageUrl = form.homepage_url.trim() || null
  const groupId = form.group_id > 0 ? form.group_id : null
  const iconPayload = iconData.value
    ? {
        icon_data: iconData.value,
        icon_source_type: iconSourceType.value ?? ('upload' as IconSourceType),
        icon_source_url:
          iconSourceType.value && iconSourceType.value !== 'upload' ? iconSourceUrl.value : null,
      }
    : {}
  try {
    if (modalMode.value === 'create') {
      const payload: RepoCreatePayload = {
        url,
        channel: form.channel,
        source_strategy: form.source_strategy,
        interval_minutes: interval,
        baseline_entries: baseline,
        proxy_mode: form.proxy_mode,
        enabled: form.enabled,
        group_id: groupId,
        homepage_url: homepageUrl,
        ...iconPayload,
      }
      if (name) payload.name = name
      const created = await reposApi.create(payload)
      notifySuccess(`已添加仓库「${created.name}」`)
    } else if (editingId.value !== null) {
      const payload: RepoUpdatePayload = {
        channel: form.channel,
        source_strategy: form.source_strategy,
        interval_minutes: interval,
        baseline_entries: baseline,
        proxy_mode: form.proxy_mode,
        enabled: form.enabled,
        group_id: groupId,
        homepage_url: homepageUrl,
        ...iconPayload,
      }
      if (name) payload.name = name
      if (!iconData.value && iconCleared.value) payload.clear_icon = true
      const updated = await reposApi.update(editingId.value, payload)
      notifySuccess(`已更新仓库「${updated.name}」`)
    }
    modalVisible.value = false
    await load(true)
  } catch (caught) {
    formError.value = errorText(caught)
  } finally {
    saving.value = false
  }
}

function clearIcon(): void {
  iconPreview.value = null
  iconData.value = null
  iconSourceType.value = null
  iconSourceUrl.value = null
  iconCleared.value = true
}

function openIconPicker(): void {
  iconPickerError.value = ''
  iconUrlInput.value =
    iconSourceType.value === 'url' || iconSourceType.value === 'library'
      ? iconSourceUrl.value ?? ''
      : ''
  iconWebsiteInput.value =
    iconSourceType.value === 'website'
      ? iconSourceUrl.value ?? ''
      : form.homepage_url.trim()
  libraryQuery.value = ''
  libraryItems.value = []
  libraryError.value = ''
  librarySearched.value = false
  if (iconSourceType.value === 'url' || iconSourceType.value === 'library') {
    iconPickerTab.value = 'url'
  } else if (iconSourceType.value === 'website') {
    iconPickerTab.value = 'website'
  } else if (iconSourceType.value === 'upload' || iconPreview.value) {
    iconPickerTab.value = 'upload'
  } else {
    iconPickerTab.value = 'website'
  }
  iconPickerVisible.value = true
}

function applyIcon(dataUrl: string, sourceType: IconSourceType, sourceUrl: string | null): void {
  iconData.value = dataUrl
  iconPreview.value = dataUrl
  iconSourceType.value = sourceType
  iconSourceUrl.value = sourceUrl
  iconCleared.value = false
  formError.value = ''
  iconPickerError.value = ''
  iconPickerVisible.value = false
}

async function resolveIconFrom(method: 'url' | 'website'): Promise<void> {
  if (iconResolving.value) return
  const url = (method === 'website' ? iconWebsiteInput.value : iconUrlInput.value).trim()
  if (!url) {
    iconPickerError.value = method === 'website' ? '请输入官网地址' : '请输入图片链接'
    return
  }
  iconPickerError.value = ''
  iconResolving.value = true
  try {
    const result = await iconsApi.resolve({ method, url })
    applyIcon(result.icon_data, result.source_type, result.source_url)
  } catch (caught) {
    iconPickerError.value = errorText(caught)
  } finally {
    iconResolving.value = false
  }
}

function triggerIconFilePick(): void {
  iconFileInput.value?.click()
}

function onIconFilePicked(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!ICON_TYPES.has(file.type)) {
    iconPickerError.value = '项目图标仅支持 PNG / JPEG / WebP / GIF / ICO / SVG 图片'
    return
  }
  if (file.size > ICON_MAX_BYTES) {
    iconPickerError.value = '项目图标大小不能超过 512 KB'
    return
  }
  iconPickerError.value = ''
  const reader = new FileReader()
  reader.onload = () => {
    const result = typeof reader.result === 'string' ? reader.result : ''
    if (!result.startsWith('data:image/')) {
      iconPickerError.value = '项目图标读取失败，请重新选择图片'
      return
    }
    applyIcon(result, 'upload', null)
  }
  reader.onerror = () => {
    iconPickerError.value = '项目图标读取失败，请重新选择图片'
  }
  reader.readAsDataURL(file)
}

async function searchLibrary(): Promise<void> {
  if (libraryLoading.value) return
  const keyword = libraryQuery.value.trim()
  if (!keyword) {
    libraryError.value = '请输入图标搜索关键词（建议使用英文）'
    return
  }
  libraryLoading.value = true
  libraryError.value = ''
  try {
    const result = await iconsApi.search(keyword)
    libraryItems.value = result.items
    librarySearched.value = true
    if (result.items.length === 0) {
      libraryError.value = '没有找到匹配图标，换个关键词试试'
    }
  } catch (caught) {
    libraryItems.value = []
    librarySearched.value = true
    libraryError.value = errorText(caught)
  } finally {
    libraryLoading.value = false
  }
}

function searchLibraryKeyword(keyword: string): void {
  libraryQuery.value = keyword
  void searchLibrary()
}

async function useLibraryIcon(item: IconLibraryItem): Promise<void> {
  if (iconResolving.value) return
  iconPickerError.value = ''
  iconResolving.value = true
  try {
    const result = await iconsApi.resolve({ method: 'library', url: item.source_url })
    applyIcon(result.icon_data, result.source_type, result.source_url)
  } catch (caught) {
    iconPickerError.value = errorText(caught)
  } finally {
    iconResolving.value = false
  }
}

async function moveGroup(group: RepoGroupView, direction: -1 | 1): Promise<void> {
  if (reorderLoading.value || group.id === null) return
  const ordered = groups.value.slice()
  const index = ordered.findIndex((item) => item.id === group.id)
  const target = index + direction
  if (index < 0 || target < 0 || target >= ordered.length) return
  const [moved] = ordered.splice(index, 1)
  ordered.splice(target, 0, moved)
  reorderLoading.value = true
  try {
    await repoGroupsApi.reorder(ordered.map((item) => item.id))
    await load(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    reorderLoading.value = false
  }
}

async function moveRepo(repo: RepoSummary, direction: 'up' | 'down'): Promise<void> {
  if (movingRepoKey.value !== null) return
  movingRepoKey.value = `${repo.id}:${direction}`
  try {
    const result = await reposApi.move(repo.id, direction)
    if (result.moved) await load(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    movingRepoKey.value = null
  }
}

function openCreateGroup(): void {
  groupName.value = ''
  groupError.value = ''
  groupModalVisible.value = true
}

async function handleSaveGroup(): Promise<void> {
  if (groupSaving.value) return
  groupError.value = ''
  const name = groupName.value.trim()
  if (!name) {
    groupError.value = '请输入分组名称'
    return
  }
  if (name.length > 50) {
    groupError.value = '分组名称不能超过 50 个字符'
    return
  }
  if (name === '未分组') {
    groupError.value = '「未分组」为系统保留分组，请使用其它名称'
    return
  }
  if (groups.value.some((group) => group.name.toLowerCase() === name.toLowerCase())) {
    groupError.value = '分组已存在'
    return
  }
  groupSaving.value = true
  try {
    const created = await repoGroupsApi.create({ name })
    notifySuccess(`已新增分组「${created.name}」`)
    groupModalVisible.value = false
    await load(true)
  } catch (caught) {
    groupError.value = errorText(caught)
  } finally {
    groupSaving.value = false
  }
}

async function handleDeleteGroup(group: RepoGroupView): Promise<void> {
  if (group.id === null || group.isSystem || deletingGroupId.value !== null) return
  const confirmed = await confirmAction({
    title: `删除分组「${group.name}」`,
    content:
      group.repos.length > 0
        ? `该分组内有 ${group.repos.length} 个仓库；删除分组后，这些仓库会自动移入不可删除的「未分组」，仓库本身不会被删除。`
        : '删除后该分组将消失；分组内仓库（如有）会归入不可删除的「未分组」。',
    positiveText: '删除分组',
    negativeText: '取消',
    type: 'warning',
  })
  if (!confirmed) return
  deletingGroupId.value = group.id
  try {
    await repoGroupsApi.remove(group.id)
    notifySuccess(
      group.repos.length > 0
        ? `已删除分组「${group.name}」，分组内仓库已移入「未分组」`
        : `已删除分组「${group.name}」`,
    )
    await load(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    deletingGroupId.value = null
  }
}

async function handleCheck(repo: RepoSummary): Promise<void> {
  if (checkingId.value !== null) return
  checkingId.value = repo.id
  try {
    const result = await reposApi.check(repo.id)
    if (result.enqueued) {
      notifySuccess(`已加入检查队列（任务 #${result.job_id}）`)
    } else {
      notifyInfo(`已有进行中的检查任务（#${result.job_id}${result.status ? `，状态 ${result.status}` : ''}）`)
    }
    await load(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    checkingId.value = null
  }
}

async function handleToggle(repo: RepoSummary): Promise<void> {
  if (togglingId.value !== null) return
  togglingId.value = repo.id
  try {
    await reposApi.update(repo.id, { enabled: !repo.enabled })
    notifySuccess(repo.enabled ? `已停用仓库「${repo.name}」` : `已启用仓库「${repo.name}」`)
    await load(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    togglingId.value = null
  }
}

async function handleDelete(repo: RepoSummary): Promise<void> {
  if (deletingId.value !== null) return
  const confirmed = await confirmAction({
    title: `删除仓库「${repo.name}」`,
    content:
      '将同时删除该仓库的全部版本、审核记录、运行记录与相关任务，且不可恢复。该操作需要 TOTP 二次验证。',
    positiveText: '确认删除',
    negativeText: '取消',
    type: 'error',
  })
  if (!confirmed) return
  deletingId.value = repo.id
  try {
    await reposApi.remove(repo.id)
    notifySuccess(`已删除仓库「${repo.name}」`)
    await load(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    deletingId.value = null
  }
}

function goDetail(repo: RepoSummary): void {
  void router.push({ name: 'repo-detail', params: { id: repo.id } })
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="page">
    <PageHeader title="仓库" description="管理监控的 GitHub 仓库：分组、新增、编辑、启停、手动检查与删除。">
      <template #actions>
        <n-button :loading="refreshing" @click="load(true)">刷新</n-button>
        <n-button @click="openCreateGroup">新增分组</n-button>
        <n-button type="primary" @click="openCreate">新增仓库</n-button>
      </template>
    </PageHeader>

    <div v-if="loading" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载仓库列表…</p>
    </div>

    <n-alert v-else-if="error && repos.length === 0" type="error" :bordered="false" title="加载仓库列表失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <template v-else>
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-16">
        刷新仓库列表失败：{{ error }}
      </n-alert>

      <div v-if="repos.length === 0 && customGroupCount === 0" class="empty-card">
        <n-empty description="还没有监控任何仓库">
          <template #extra>
            <n-button type="primary" @click="openCreate">新增第一个仓库</n-button>
          </template>
        </n-empty>
      </div>

      <template v-else>
        <p class="list-summary muted">
          共 {{ repos.length }} 个仓库，启用 {{ repos.filter((item) => item.enabled).length }} 个，{{ customGroupCount }} 个分组
        </p>
        <section v-for="(group, groupIndex) in groupedRepos" :key="group.key" class="repo-group">
          <div class="repo-group-head">
            <button
              type="button"
              class="repo-group-toggle"
              :aria-expanded="!isGroupCollapsed(group.key)"
              @click="toggleGroup(group.key)"
            >
              <span class="repo-group-arrow" aria-hidden="true">{{ isGroupCollapsed(group.key) ? '▸' : '▾' }}</span>
              <span class="repo-group-name">{{ group.name }}</span>
              <span class="repo-group-count">{{ group.repos.length }}</span>
            </button>
            <div class="repo-group-actions">
              <n-button
                size="tiny"
                quaternary
                :disabled="groupIndex === 0 || reorderLoading || group.id === null"
                title="上移分组"
                aria-label="上移分组"
                @click="moveGroup(group, -1)"
              >
                ↑
              </n-button>
              <n-button
                size="tiny"
                quaternary
                :disabled="groupIndex === groupedRepos.length - 1 || reorderLoading || group.id === null"
                title="下移分组"
                aria-label="下移分组"
                @click="moveGroup(group, 1)"
              >
                ↓
              </n-button>
              <n-button
                v-if="group.id !== null && !group.isSystem"
                size="tiny"
                quaternary
                type="error"
                :loading="deletingGroupId === group.id"
                :disabled="deletingGroupId !== null && deletingGroupId !== group.id"
                @click="handleDeleteGroup(group)"
              >
                删除分组
              </n-button>
              <span v-else class="muted small">默认分组，不可删除</span>
            </div>
          </div>
          <div v-show="!isGroupCollapsed(group.key)">
            <div v-if="group.repos.length > 0" class="repo-grid">
              <article v-for="(repo, repoIndex) in group.repos" :key="repo.id" class="repo-card">
            <div class="repo-card-head">
              <div class="repo-card-head-main">
                <img
                  v-if="repo.icon_url"
                  class="repo-icon-card"
                  :src="repo.icon_url"
                  :alt="`${repo.name} 图标`"
                  loading="lazy"
                />
                <div class="repo-card-title">
                  <router-link class="link-strong repo-name" :to="{ name: 'repo-detail', params: { id: repo.id } }">
                    {{ repo.name }}
                  </router-link>
                  <div class="repo-slug small">
                    <a
                      class="link repo-slug-link"
                      :href="repo.url"
                      target="_blank"
                      rel="noopener noreferrer"
                      :title="`在 GitHub 打开 ${repo.owner}/${repo.repo}`"
                    >{{ repo.owner }}/{{ repo.repo }}</a>
                    <a
                      v-if="repo.homepage_url"
                      class="repo-homepage-link"
                      :href="repo.homepage_url"
                      target="_blank"
                      rel="noopener noreferrer"
                      title="打开官网"
                      aria-label="打开官网"
                    >
                      <svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true">
                        <path
                          fill="currentColor"
                          d="M10 1h5v5h-2V3.41L7.7 8.71 6.29 7.3 11.59 2H10V1ZM2 3h5v2H4v7h7V9h2v6H2V3Z"
                        />
                      </svg>
                    </a>
                  </div>
                </div>
              </div>
              <div class="repo-card-head-right">
                <div class="tag-group">
                  <n-tag :type="repo.enabled ? 'success' : 'default'" size="small" :bordered="false">
                    {{ repo.enabled ? '已启用' : '已停用' }}
                  </n-tag>
                  <router-link
                    v-if="repo.pending_reviews > 0"
                    class="link"
                    :to="{ name: 'review', query: { repo_id: repo.id } }"
                  >
                    <n-tag type="warning" size="small" :bordered="false">待审 {{ repo.pending_reviews }}</n-tag>
                  </router-link>
                  <button
                    v-if="repo.last_error"
                    type="button"
                    class="repo-error-toggle"
                    :aria-expanded="isErrorExpanded(repo.id)"
                    :title="isErrorExpanded(repo.id) ? '收起错误详情' : '查看错误详情'"
                    @click="toggleError(repo.id)"
                  >
                    <n-tag type="error" size="small" :bordered="false">
                      错误 {{ isErrorExpanded(repo.id) ? '▴' : '▾' }}
                    </n-tag>
                  </button>
                </div>
              </div>
            </div>

            <div class="repo-info">
              <div class="repo-info-row">
                <span class="info-label">最近版本</span>
                <span class="info-value">
                  {{ repo.last_version || '—' }}
                  <template v-if="repo.latest_release?.published_at">
                    · {{ formatDateTime(repo.latest_release.published_at) }}
                  </template>
                </span>
              </div>
              <div class="repo-info-row">
                <span class="info-label">上次检查</span>
                <span class="info-value">{{ formatDateTime(repo.last_checked_at) }}</span>
              </div>
              <div class="repo-info-row">
                <span class="info-label">下次检查</span>
                <span class="info-value">
                  <template v-if="repo.next_check_at">
                    {{ formatDateTime(repo.next_check_at) }}（{{ formatRelative(repo.next_check_at, now) }}）
                  </template>
                  <template v-else>—</template>
                </span>
              </div>
            </div>

            <n-alert
              v-if="repo.last_error && isErrorExpanded(repo.id)"
              type="error"
              :bordered="false"
              class="repo-error"
            >
              最近错误：{{ repo.last_error }}
            </n-alert>

            <div class="repo-actions">
              <n-button size="small" type="primary" secondary @click="goDetail(repo)">详情</n-button>
              <n-button size="small" :loading="checkingId === repo.id" :disabled="checkingId !== null && checkingId !== repo.id" @click="handleCheck(repo)">
                手动检查
              </n-button>
              <n-button size="small" :loading="togglingId === repo.id" :disabled="togglingId !== null && togglingId !== repo.id" @click="handleToggle(repo)">
                {{ repo.enabled ? '停用' : '启用' }}
              </n-button>
              <n-button size="small" @click="openEdit(repo)">编辑</n-button>
              <n-button
                size="small"
                quaternary
                :loading="movingRepoKey === `${repo.id}:up`"
                :disabled="repoIndex === 0 || movingRepoKey !== null"
                title="上移一位"
                aria-label="上移一位"
                @click="moveRepo(repo, 'up')"
              >
                ↑
              </n-button>
              <n-button
                size="small"
                quaternary
                :loading="movingRepoKey === `${repo.id}:down`"
                :disabled="repoIndex === group.repos.length - 1 || movingRepoKey !== null"
                title="下移一位"
                aria-label="下移一位"
                @click="moveRepo(repo, 'down')"
              >
                ↓
              </n-button>
              <n-button size="small" type="error" ghost :loading="deletingId === repo.id" :disabled="deletingId !== null && deletingId !== repo.id" @click="handleDelete(repo)">
                删除
              </n-button>
            </div>
              </article>
            </div>
            <div v-else class="repo-group-empty muted">该分组暂无仓库</div>
          </div>
        </section>
      </template>
    </template>

    <n-modal
      v-model:show="modalVisible"
      preset="card"
      :title="modalMode === 'create' ? '新增仓库' : '编辑仓库'"
      class="form-modal"
      :mask-closable="!saving"
      :closable="!saving"
    >
      <n-alert v-if="formError" type="error" :bordered="false" class="mb-12">{{ formError }}</n-alert>
      <n-form label-placement="top" :disabled="saving">
        <n-form-item label="仓库地址（URL）" required>
          <n-input
            v-model:value="form.url"
            :disabled="modalMode === 'edit'"
            placeholder="https://github.com/owner/repo"
            autocomplete="off"
          />
          <template #feedback>
            <span class="form-hint">
              {{ modalMode === 'edit' ? '仓库 URL 创建后不可修改。' : '仅支持 https://github.com/<owner>/<repo>（可带尾部 / 或 .git）。' }}
            </span>
          </template>
        </n-form-item>

        <n-form-item label="显示名称">
          <n-input v-model:value="form.name" placeholder="留空默认取仓库名" maxlength="100" />
        </n-form-item>

        <n-form-item label="官网地址">
          <n-input
            v-model:value="form.homepage_url"
            placeholder="https://example.com（选填）"
            maxlength="512"
            clearable
            autocomplete="off"
          />
          <template #feedback>
            <span class="form-hint">设置后，仓库卡片中的仓库名旁会显示官网跳转小图标。</span>
          </template>
        </n-form-item>

        <div class="form-grid-2">
          <n-form-item label="分组">
            <n-select v-model:value="form.group_id" :options="groupSelectOptions" />
            <template #feedback>
              <span class="form-hint">未选择时归入不可删除的「未分组」。</span>
            </template>
          </n-form-item>
          <n-form-item label="项目图标">
            <div class="repo-icon-editor">
              <div v-if="iconPreview" class="repo-icon-preview">
                <img :src="iconPreview" alt="项目图标预览" />
              </div>
              <div v-else class="repo-icon-empty muted small">未导入</div>
              <div class="repo-icon-actions">
                <n-button size="small" :disabled="saving" @click="openIconPicker">
                  {{ iconPreview ? '更换图标' : '设置图标' }}
                </n-button>
                <n-button
                  v-if="iconPreview"
                  size="small"
                  quaternary
                  type="error"
                  :disabled="saving"
                  @click="clearIcon"
                >
                  移除
                </n-button>
              </div>
            </div>
            <template #feedback>
              <span class="form-hint">支持官网自动获取、图片链接、本地上传或图标库；不设置则不显示。</span>
              <span v-if="iconSourceLabel" class="form-hint form-hint--block">当前来源：{{ iconSourceLabel }}</span>
            </template>
          </n-form-item>
        </div>

        <div class="form-grid-2">
          <n-form-item label="渠道（channel）">
            <n-select v-model:value="form.channel" :options="channelOptions" />
            <template #feedback>
              <span class="form-hint">stable 过滤预发布版本；any 保留全部。</span>
            </template>
          </n-form-item>
          <n-form-item label="来源策略（source_strategy）">
            <n-select v-model:value="form.source_strategy" :options="sourceStrategyOptions" />
          </n-form-item>
        </div>

        <n-form-item label="检查间隔（分钟）">
          <div class="inline-control">
            <n-checkbox v-model:checked="form.followGlobalInterval">跟随全局默认</n-checkbox>
            <n-input-number
              v-model:value="form.interval_minutes"
              :disabled="form.followGlobalInterval"
              :min="5"
              :max="10080"
              :show-button="false"
              clearable
              placeholder="5–10080"
              class="inline-number"
            />
          </div>
          <template #feedback>
            <span class="form-hint">留空/勾选跟随全局表示使用设置页的默认检查间隔；范围 5–10080 分钟。</span>
          </template>
        </n-form-item>

        <n-form-item label="首次抓取基线条目数">
          <div class="inline-control">
            <n-checkbox v-model:checked="form.followGlobalBaseline">跟随全局默认</n-checkbox>
            <n-input-number
              v-model:value="form.baseline_entries"
              :disabled="form.followGlobalBaseline"
              :min="0"
              :max="100"
              :show-button="false"
              clearable
              placeholder="0–100"
              class="inline-number"
            />
          </div>
          <template #feedback>
            <span class="form-hint">范围 0–100；留空/勾选跟随全局表示使用设置页的默认值。</span>
          </template>
        </n-form-item>

        <div class="form-grid-2">
          <n-form-item label="代理模式（proxy_mode）">
            <n-select v-model:value="form.proxy_mode" :options="proxyModeOptions" />
          </n-form-item>
          <n-form-item label="启用监控">
            <n-switch v-model:value="form.enabled" />
          </n-form-item>
        </div>
      </n-form>

      <template #footer>
        <div class="modal-footer">
          <n-button :disabled="saving" @click="modalVisible = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="handleSave">
            {{ modalMode === 'create' ? '创建仓库' : '保存修改' }}
          </n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="groupModalVisible"
      preset="card"
      title="新增分组"
      class="form-modal"
      :mask-closable="!groupSaving"
      :closable="!groupSaving"
    >
      <n-alert v-if="groupError" type="error" :bordered="false" class="mb-12">{{ groupError }}</n-alert>
      <n-form label-placement="top" :disabled="groupSaving">
        <n-form-item label="分组名称" required>
          <n-input
            v-model:value="groupName"
            maxlength="50"
            placeholder="例如：核心项目"
            autocomplete="off"
            @keyup.enter="handleSaveGroup"
          />
          <template #feedback>
            <span class="form-hint">最多 50 个字符；「未分组」为系统保留分组，不能新建或删除。</span>
          </template>
        </n-form-item>
      </n-form>

      <template #footer>
        <div class="modal-footer">
          <n-button :disabled="groupSaving" @click="groupModalVisible = false">取消</n-button>
          <n-button type="primary" :loading="groupSaving" @click="handleSaveGroup">创建分组</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="iconPickerVisible"
      preset="card"
      title="设置项目图标"
      class="icon-picker-modal"
      :mask-closable="!iconResolving"
      :closable="!iconResolving"
    >
      <div v-if="iconPreview" class="icon-picker-current">
        <img :src="iconPreview" alt="当前项目图标" />
        <div>
          <div class="icon-picker-current-title">当前图标</div>
          <div v-if="iconSourceLabel" class="muted small">{{ iconSourceLabel }}</div>
        </div>
      </div>
      <n-alert v-if="iconPickerError" type="error" :bordered="false" class="mb-12">
        {{ iconPickerError }}
      </n-alert>
      <n-tabs v-model:value="iconPickerTab" type="line" animated>
        <n-tab-pane name="website" tab="官网获取">
          <p class="form-hint mb-12">
            输入官网地址，自动抓取站点 favicon 并转换为标准图标（栅格统一为 128×128 PNG）。
          </p>
          <div class="icon-picker-row">
            <n-input
              v-model:value="iconWebsiteInput"
              placeholder="https://example.com"
              autocomplete="off"
              @keyup.enter="resolveIconFrom('website')"
            />
            <n-button type="primary" :loading="iconResolving" @click="resolveIconFrom('website')">
              抓取图标
            </n-button>
          </div>
        </n-tab-pane>
        <n-tab-pane name="url" tab="图片链接">
          <p class="form-hint mb-12">
            输入图片直链（PNG/JPEG/WebP/GIF/ICO/SVG），自动下载缓存；以后回到这里修改链接并重新导入即可更换图标。
          </p>
          <div class="icon-picker-row">
            <n-input
              v-model:value="iconUrlInput"
              placeholder="https://example.com/logo.png"
              autocomplete="off"
              @keyup.enter="resolveIconFrom('url')"
            />
            <n-button type="primary" :loading="iconResolving" @click="resolveIconFrom('url')">
              下载图标
            </n-button>
          </div>
        </n-tab-pane>
        <n-tab-pane name="upload" tab="本地上传">
          <p class="form-hint mb-12">
            选择本地图片；保存时栅格图转为 128×128 标准 PNG，SVG 清洗后保留矢量。
          </p>
          <n-button @click="triggerIconFilePick">选择本地图片</n-button>
          <input
            ref="iconFileInput"
            class="repo-icon-input"
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif,image/x-icon,.ico,image/svg+xml,.svg"
            @change="onIconFilePicked"
          />
        </n-tab-pane>
        <n-tab-pane name="library" tab="图标库">
          <p class="form-hint mb-12">
            搜索并选择 Iconify 图标库中的图标，下载后转为标准图标并缓存。
          </p>
          <div class="icon-picker-row">
            <n-input
              v-model:value="libraryQuery"
              placeholder="搜索图标，如 github、docker、python"
              autocomplete="off"
              @keyup.enter="searchLibrary"
            />
            <n-button type="primary" :loading="libraryLoading" @click="searchLibrary">搜索</n-button>
          </div>
          <div class="icon-library-quick">
            <n-button
              v-for="keyword in ['github', 'docker', 'python', 'typescript', 'react', 'vue', 'rust', 'go']"
              :key="keyword"
              size="tiny"
              quaternary
              @click="searchLibraryKeyword(keyword)"
            >
              {{ keyword }}
            </n-button>
          </div>
          <n-alert v-if="libraryError" type="warning" :bordered="false" class="mb-12">
            {{ libraryError }}
          </n-alert>
          <div v-if="libraryLoading" class="icon-library-loading muted small">正在搜索图标库…</div>
          <div v-else-if="libraryItems.length > 0" class="icon-library-grid">
            <button
              v-for="item in libraryItems"
              :key="item.id"
              type="button"
              class="icon-library-item"
              :title="item.id"
              :disabled="iconResolving"
              @click="useLibraryIcon(item)"
            >
              <img :src="item.preview_url" :alt="item.id" loading="lazy" />
              <span>{{ item.name }}</span>
            </button>
          </div>
        </n-tab-pane>
      </n-tabs>
      <template #footer>
        <div class="modal-footer">
          <n-button :disabled="iconResolving" @click="iconPickerVisible = false">关闭</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>
