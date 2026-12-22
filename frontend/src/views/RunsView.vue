<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NCard, NSelect, NSpin } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import RunTable from '../components/RunTable.vue'
import AuditJobTable from '../components/AuditJobTable.vue'
import { auditJobsApi, reposApi, runsApi } from '../api/endpoints'
import type { AuditJob, RepoSummary, Run, RunStatus, RunTrigger } from '../api/types'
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
const pageSize = ref([10, 20, 50].includes(queryNumber('page_size', 20)) ? queryNumber('page_size', 20) : 20)
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')

const auditJobs = ref<AuditJob[]>([])
const auditJobsTotal = ref(0)
const auditJobsPage = ref(queryNumber('audit_page', 1))
const auditJobsPageSize = 10
const auditJobsLoading = ref(false)
const auditJobsError = ref('')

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

async function loadRepos(): Promise<void> {
  try {
    const response = await reposApi.list()
    repos.value = response.items
  } catch {
    repos.value = []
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
      page_size: auditJobsPageSize,
      repo_id: repoFilter.value > 0 ? repoFilter.value : undefined,
    })
    auditJobs.value = response.items
    auditJobsTotal.value = response.total
    if (response.items.length === 0 && auditJobsPage.value > 1 && response.total > 0) {
      auditJobsPage.value = Math.max(1, Math.ceil(response.total / auditJobsPageSize))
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
  void load(true)
  void loadAuditJobs(true)
}

function handleAuditJobsPageChange(nextPage: number): void {
  auditJobsPage.value = nextPage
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
}

watch([repoFilter, statusFilter, triggerFilter], () => {
  page.value = 1
  syncQuery()
  void load()
})

watch(repoFilter, () => {
  auditJobsPage.value = 1
  syncQuery()
  void loadAuditJobs()
})

onMounted(() => {
  void loadRepos()
  void load()
  void loadAuditJobs()
})
</script>

<template>
  <div class="page">
    <PageHeader
      title="运行记录"
      description="每次抓取/回填尝试的运行记录，以及审核任务（排队/运行/完成/失败、尝试次数与最近错误）的记录。"
    >
      <template #actions>
        <n-button :loading="refreshing || auditJobsLoading" @click="refreshAll">刷新</n-button>
      </template>
    </PageHeader>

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
        <RunTable :runs="runs" :show-repo="true" expandable empty-text="暂无运行记录" />
      </div>

      <div v-if="total > 0" class="pagination-bar">
        <n-pagination
          :page="page"
          :page-size="pageSize"
          :item-count="total"
          :page-sizes="[10, 20, 50]"
          show-size-picker
          @update:page="handlePageChange"
          @update:page-size="handlePageSizeChange"
        />
      </div>
    </template>

    <n-card size="small" :bordered="true" class="mt-16">
      <template #header>
        <span>审核任务记录</span>
        <span class="muted small">（共 {{ formatNumber(auditJobsTotal) }} 条，最新更新在前）</span>
      </template>
      <template #header-extra>
        <span class="muted small">仅随仓库筛选变化</span>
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
          @update:page="handleAuditJobsPageChange"
        />
      </div>
    </n-card>
  </div>
</template>
