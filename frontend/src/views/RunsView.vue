<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NCard, NPagination, NSelect, NSpin } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import RunTable from '../components/RunTable.vue'
import AuditJobTable from '../components/AuditJobTable.vue'
import { auditJobsApi, reposApi, runsApi } from '../api/endpoints'
import type {
  AuditJob,
  AuditJobStatus,
  RepoSummary,
  Run,
  RunStatus,
  RunsSummary,
  RunTrigger,
} from '../api/types'
import { errorText } from '../utils/feedback'
import { formatNumber } from '../utils/format'

const repos = ref<RepoSummary[]>([])
const route = useRoute()
const router = useRouter()

function queryText(key: string): string {
  const raw = route.query[key]
  return typeof raw === 'string' ? raw : ''
}

function queryNumber(key: string, fallback: number): number {
  const raw = queryText(key)
  if (/^\d+$/.test(raw) && Number(raw) > 0) return Number(raw)
  return fallback
}

const initialStatus = queryText('status')
const initialTrigger = queryText('trigger')

const runs = ref<Run[]>([])
const total = ref(0)
const page = ref(queryNumber('page', 1))
const pageSize = ref(
  [10, 20, 50, 100].includes(queryNumber('page_size', 20)) ? queryNumber('page_size', 20) : 20,
)
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')

const auditJobs = ref<AuditJob[]>([])
const auditJobsTotal = ref(0)
const auditJobsPage = ref(queryNumber('audit_page', 1))
const auditJobsPageSize = ref(
  [10, 20, 50, 100].includes(queryNumber('audit_page_size', 20))
    ? queryNumber('audit_page_size', 20)
    : 20,
)
const auditJobsLoading = ref(false)
const auditJobsError = ref('')
const initialJobStatus = queryText('job_status')
const auditJobStatusFilter = ref<AuditJobStatus | ''>(
  ['queued', 'running', 'done', 'failed'].includes(initialJobStatus)
    ? (initialJobStatus as AuditJobStatus)
    : '',
)

const summary = ref<RunsSummary | null>(null)
const summaryLoading = ref(true)
const summaryError = ref('')

const repoFilter = ref(queryNumber('repo_id', 0))
const statusFilter = ref<RunStatus | ''>(
  ['success', 'partial', 'error', 'unchanged'].includes(initialStatus) ? (initialStatus as RunStatus) : '',
)
const triggerFilter = ref<RunTrigger | ''>(
  ['schedule', 'manual', 'backfill'].includes(initialTrigger) ? (initialTrigger as RunTrigger) : '',
)

const repoOptions = computed(() => [
  { label: '全部仓库', value: 0 },
  ...repos.value.map((repo) => ({ label: repo.name, value: repo.id })),
])

function syncQuery(): void {
  const query: Record<string, string> = {}
  if (repoFilter.value > 0) query.repo_id = String(repoFilter.value)
  if (statusFilter.value) query.status = statusFilter.value
  if (triggerFilter.value) query.trigger = triggerFilter.value
  if (page.value > 1) query.page = String(page.value)
  if (pageSize.value !== 20) query.page_size = String(pageSize.value)
  if (auditJobsPage.value > 1) query.audit_page = String(auditJobsPage.value)
  if (auditJobStatusFilter.value) query.job_status = auditJobStatusFilter.value
  if (auditJobsPageSize.value !== 20) query.audit_page_size = String(auditJobsPageSize.value)
  void router.replace({ name: 'runs', query })
}

const statusOptions = [
  { label: '全部状态', value: '' },
  { label: '成功（success）', value: 'success' },
  { label: '部分成功（partial）', value: 'partial' },
  { label: '失败（error）', value: 'error' },
  { label: '无变化（unchanged）', value: 'unchanged' },
]

const triggerOptions = [
  { label: '全部触发方式', value: '' },
  { label: '定时（schedule）', value: 'schedule' },
  { label: '手动（manual）', value: 'manual' },
  { label: '回填（backfill）', value: 'backfill' },
]

const auditJobStatusOptions = [
  { label: '全部任务状态', value: '' },
  { label: '等待中（queued）', value: 'queued' },
  { label: '运行中（running）', value: 'running' },
  { label: '已完成（done）', value: 'done' },
  { label: '失败（failed）', value: 'failed' },
]

type RunTileStatus = RunStatus | ''

const runStatTiles = computed<
  { key: string; label: string; value: number | null; sub: string; tone: string; status: RunTileStatus; active: boolean }[]
>(() => {
  const counts = summary.value?.runs
  const recent = counts
    ? `无变化 ${formatNumber(counts.unchanged)} 次 · 近 24 小时 ${formatNumber(counts.last_24h)} 次`
    : '无变化与近 24 小时运行统计'
  return [
    {
      key: 'total',
      label: '运行总数',
      value: counts?.total ?? null,
      sub: recent,
      tone: '',
      status: '',
      active: statusFilter.value === '',
    },
    {
      key: 'success',
      label: '运行成功',
      value: counts?.success ?? null,
      sub: '抓取完成（success）',
      tone: 'text-success',
      status: 'success',
      active: statusFilter.value === 'success',
    },
    {
      key: 'partial',
      label: '部分成功',
      value: counts?.partial ?? null,
      sub: '部分完成（partial）',
      tone: 'text-warning',
      status: 'partial',
      active: statusFilter.value === 'partial',
    },
    {
      key: 'error',
      label: '运行失败',
      value: counts?.error ?? null,
      sub: '抓取失败（error）· 详情含完整错误',
      tone: 'text-danger',
      status: 'error',
      active: statusFilter.value === 'error',
    },
  ]
})

const jobStatTiles = computed<
  { key: AuditJobStatus; label: string; value: number | null; sub: string; tone: string }[]
>(() => {
  const counts = summary.value?.jobs
  const failedSub = counts
    ? counts.failed_last_24h > 0
      ? `近 24 小时 ${formatNumber(counts.failed_last_24h)} 次失败（failed）`
      : '近 24 小时无失败（failed）'
    : '近 24 小时失败统计'
  return [
    {
      key: 'queued',
      label: '等待中任务',
      value: counts?.queued ?? null,
      sub: '排队等待调度（queued）',
      tone: 'text-warning',
    },
    {
      key: 'running',
      label: '运行中任务',
      value: counts?.running ?? null,
      sub: '正在执行（running）',
      tone: 'text-info',
    },
    {
      key: 'done',
      label: '已完成任务',
      value: counts?.done ?? null,
      sub: '历史已完成任务（done）',
      tone: '',
    },
    {
      key: 'failed',
      label: '失败任务',
      value: counts?.failed ?? null,
      sub: failedSub,
      tone: 'text-danger',
    },
  ]
})

function selectRunStatus(status: RunTileStatus): void {
  statusFilter.value = status !== '' && statusFilter.value === status ? '' : status
}

function openJobRecords(status: AuditJobStatus = 'queued'): void {
  void router.push({ name: 'run-records', query: { tab: 'jobs', job_status: status } })
}

async function loadRepos(): Promise<void> {
  try {
    const response = await reposApi.list()
    repos.value = response.items
  } catch {
    repos.value = []
  }
}

async function loadSummary(): Promise<void> {
  summaryLoading.value = true
  try {
    summary.value = await runsApi.summary()
    summaryError.value = ''
  } catch (caught) {
    summaryError.value = errorText(caught)
  } finally {
    summaryLoading.value = false
  }
}

async function load(silent = false): Promise<void> {
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  error.value = ''
  const requestedPage = page.value
  try {
    const response = await runsApi.list({
      page: page.value,
      page_size: pageSize.value,
      repo_id: repoFilter.value > 0 ? repoFilter.value : undefined,
      status: statusFilter.value || undefined,
      trigger: triggerFilter.value || undefined,
    })
    runs.value = response.items
    total.value = response.total
    if (response.items.length === 0 && page.value > 1 && response.total > 0) {
      page.value = Math.max(1, Math.ceil(response.total / pageSize.value))
      await load(true)
    }
    if (page.value !== requestedPage) syncQuery()
  } catch (caught) {
    error.value = errorText(caught)
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

async function loadAuditJobs(silent = false): Promise<void> {
  if (!silent) auditJobsLoading.value = true
  auditJobsError.value = ''
  const requestedPage = auditJobsPage.value
  try {
    const response = await auditJobsApi.list({
      page: auditJobsPage.value,
      page_size: auditJobsPageSize.value,
      repo_id: repoFilter.value > 0 ? repoFilter.value : undefined,
      status: auditJobStatusFilter.value || undefined,
    })
    auditJobs.value = response.items
    auditJobsTotal.value = response.total
    if (response.items.length === 0 && auditJobsPage.value > 1 && response.total > 0) {
      auditJobsPage.value = Math.max(1, Math.ceil(response.total / auditJobsPageSize.value))
      await loadAuditJobs(true)
    }
    if (auditJobsPage.value !== requestedPage) syncQuery()
  } catch (caught) {
    auditJobsError.value = errorText(caught)
    auditJobs.value = []
    auditJobsTotal.value = 0
  } finally {
    auditJobsLoading.value = false
  }
}

function refreshAll(): void {
  void loadSummary()
  void load(true)
  void loadAuditJobs(true)
}

function handleAuditJobsPageChange(nextPage: number): void {
  auditJobsPage.value = nextPage
  syncQuery()
  void loadAuditJobs()
}

function handleAuditJobsPageSizeChange(nextSize: number): void {
  auditJobsPageSize.value = nextSize
  auditJobsPage.value = 1
  syncQuery()
  void loadAuditJobs()
}

function handlePageChange(nextPage: number): void {
  page.value = nextPage
  syncQuery()
  void load()
}

function handlePageSizeChange(nextSize: number): void {
  pageSize.value = nextSize
  page.value = 1
  syncQuery()
  void load()
}

function resetFilters(): void {
  repoFilter.value = 0
  statusFilter.value = ''
  triggerFilter.value = ''
  auditJobStatusFilter.value = ''
}

watch([repoFilter, statusFilter, triggerFilter], () => {
  page.value = 1
  syncQuery()
  void load()
})

watch([repoFilter, auditJobStatusFilter], () => {
  auditJobsPage.value = 1
  syncQuery()
  void loadAuditJobs()
})

onMounted(() => {
  void loadRepos()
  void loadSummary()
  void load()
  void loadAuditJobs()
})
</script>

<template>
  <div class="page">
    <PageHeader
      title="运行记录"
      description="顶部统计当前运行与全部任务情况；点击「查看全部记录」进入全部记录页查看所有任务/运行/审核任务，下方可筛选、分页并点击「查看」进入独立详情页。"
    >
      <template #actions>
        <n-button type="primary" secondary @click="router.push({ name: 'run-records' })">
          查看全部记录
        </n-button>
        <n-button :loading="refreshing || auditJobsLoading || summaryLoading" @click="refreshAll">刷新</n-button>
      </template>
    </PageHeader>

    <n-alert v-if="summaryError" type="warning" :bordered="false" class="mb-12">
      加载运行统计失败：{{ summaryError }}
      <div class="alert-actions">
        <n-button size="small" @click="loadSummary()">重试</n-button>
      </div>
    </n-alert>

    <div v-if="summary || summaryLoading" class="runs-summary">
      <div class="runs-summary-group">
        <div class="runs-summary-heading">
          <span>抓取运行</span>
          <router-link class="link small" :to="{ name: 'run-records', query: { tab: 'runs' } }">
            查看完整运行记录 →
          </router-link>
        </div>
        <div class="stat-grid stat-grid--4 runs-stat-grid">
          <button
            v-for="tile in runStatTiles"
            :key="tile.key"
            type="button"
            class="stat-card stat-card--link stat-card--button"
            :class="{ 'stat-card--active': tile.active }"
            :aria-pressed="tile.active"
            @click="selectRunStatus(tile.status)"
          >
            <span class="stat-label">{{ tile.label }}</span>
            <span class="stat-value" :class="tile.tone">
              {{ tile.value === null ? '—' : formatNumber(tile.value) }}
            </span>
            <span class="stat-sub">{{ tile.sub }}</span>
          </button>
        </div>
      </div>
      <div class="runs-summary-group">
        <div class="runs-summary-heading">
          <span>全部任务</span>
          <router-link class="link small" :to="{ name: 'run-records', query: { tab: 'jobs' } }">
            查看全部任务记录 →
          </router-link>
        </div>
        <div class="stat-grid stat-grid--4 runs-stat-grid">
          <button
            v-for="tile in jobStatTiles"
            :key="tile.key"
            type="button"
            class="stat-card stat-card--link stat-card--button"
            @click="openJobRecords(tile.key)"
          >
            <span class="stat-label">{{ tile.label }}</span>
            <span class="stat-value" :class="tile.tone">
              {{ tile.value === null ? '—' : formatNumber(tile.value) }}
            </span>
            <span class="stat-sub">{{ tile.sub }}</span>
          </button>
        </div>
      </div>
    </div>

    <div class="filter-bar filter-bar--card">
      <n-select v-model:value="repoFilter" :options="repoOptions" class="filter-select" />
      <n-select v-model:value="statusFilter" :options="statusOptions" class="filter-select" />
      <n-select v-model:value="triggerFilter" :options="triggerOptions" class="filter-select" />
      <n-button quaternary @click="resetFilters">重置筛选</n-button>
    </div>

    <div v-if="loading" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载运行记录…</p>
    </div>

    <n-alert v-else-if="error && runs.length === 0" type="error" :bordered="false" title="加载运行记录失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <template v-else>
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
        刷新运行记录失败：{{ error }}
      </n-alert>

      <p class="list-summary muted">共 {{ formatNumber(total) }} 条运行记录（最新在前）</p>

      <div class="table-card">
        <RunTable :runs="runs" :show-repo="true" link-details empty-text="暂无运行记录" />
      </div>

      <div v-if="total > 0" class="pagination-bar">
        <n-pagination
          :page="page"
          :page-size="pageSize"
          :item-count="total"
          :page-sizes="[10, 20, 50, 100]"
          show-size-picker
          @update:page="handlePageChange"
          @update:page-size="handlePageSizeChange"
        />
      </div>
    </template>

    <n-card id="audit-jobs-card" size="small" :bordered="true" class="mt-16">
      <template #header>
        <span>审核任务记录</span>
        <span class="muted small">（共 {{ formatNumber(auditJobsTotal) }} 条，最新更新在前）</span>
      </template>
      <template #header-extra>
        <div class="audit-jobs-toolbar">
          <span class="muted small">任务状态</span>
          <n-select
            v-model:value="auditJobStatusFilter"
            :options="auditJobStatusOptions"
            size="small"
            class="audit-status-select"
          />
        </div>
      </template>
      <n-alert v-if="auditJobsError" type="warning" :bordered="false" class="mb-12">
        加载审核任务记录失败：{{ auditJobsError }}
      </n-alert>
      <div v-if="auditJobsLoading && auditJobs.length === 0" class="center-state center-state--small">
        <n-spin size="small" />
        <span class="muted">正在加载审核任务…</span>
      </div>
      <div v-else class="table-card">
        <AuditJobTable :jobs="auditJobs" :show-repo="true" empty-text="暂无审核任务记录" />
      </div>
      <div v-if="auditJobsTotal > 0" class="pagination-bar">
        <n-pagination
          :page="auditJobsPage"
          :page-size="auditJobsPageSize"
          :item-count="auditJobsTotal"
          :page-sizes="[10, 20, 50, 100]"
          show-size-picker
          @update:page="handleAuditJobsPageChange"
          @update:page-size="handleAuditJobsPageSizeChange"
        />
      </div>
    </n-card>
  </div>
</template>
