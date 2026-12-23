<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NPagination, NSelect, NSpin, NTabPane, NTabs } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import AuditJobTable from '../components/AuditJobTable.vue'
import JobTable from '../components/JobTable.vue'
import RunTable from '../components/RunTable.vue'
import { auditJobsApi, jobsApi, reposApi, runsApi } from '../api/endpoints'
import type {
  AuditJob,
  AuditJobStatus,
  JobItem,
  RepoSummary,
  Run,
  RunStatus,
  RunTrigger,
} from '../api/types'
import { errorText } from '../utils/feedback'
import { formatNumber } from '../utils/format'
import { jobKindOptions } from '../utils/labels'

type RecordsTab = 'jobs' | 'runs' | 'audit'
const TABS: RecordsTab[] = ['jobs', 'runs', 'audit']
const PAGE_SIZES = [10, 20, 50, 100]
const JOB_STATUSES: AuditJobStatus[] = ['queued', 'running', 'done', 'failed']
const RUN_STATUSES: RunStatus[] = ['success', 'partial', 'error', 'unchanged']
const RUN_TRIGGERS: RunTrigger[] = ['schedule', 'manual', 'backfill']
const JOB_KINDS = [
  'fetch_repo',
  'audit_release',
  'release_packages',
  'repo_about',
  'repo_about_refresh',
]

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

function initialPageSize(key: string): number {
  const value = queryNumber(key, 20)
  return PAGE_SIZES.includes(value) ? value : 20
}

const initialTab = queryText('tab') as RecordsTab
const activeTab = ref<RecordsTab>(TABS.includes(initialTab) ? initialTab : 'jobs')
const repoFilter = ref(queryNumber('repo_id', 0))
const repos = ref<RepoSummary[]>([])
const repoOptions = computed(() => [
  { label: '全部仓库', value: 0 },
  ...repos.value.map((repo) => ({ label: repo.name, value: repo.id })),
])

const initialJobStatus = queryText('job_status')
const jobKindFilter = ref(
  JOB_KINDS.includes(queryText('kind')) ? queryText('kind') : '',
)
const jobStatusFilter = ref<AuditJobStatus | ''>(
  JOB_STATUSES.includes(initialJobStatus as AuditJobStatus) ? (initialJobStatus as AuditJobStatus) : '',
)
const jobPage = ref(queryNumber('job_page', 1))
const jobPageSize = ref(initialPageSize('job_page_size'))
const jobs = ref<JobItem[]>([])
const jobsTotal = ref(0)
const jobsLoading = ref(true)
const jobsError = ref('')
const jobsLoaded = ref(false)

const initialRunStatus = queryText('run_status')
const initialRunTrigger = queryText('run_trigger')
const runStatusFilter = ref<RunStatus | ''>(
  RUN_STATUSES.includes(initialRunStatus as RunStatus) ? (initialRunStatus as RunStatus) : '',
)
const runTriggerFilter = ref<RunTrigger | ''>(
  RUN_TRIGGERS.includes(initialRunTrigger as RunTrigger) ? (initialRunTrigger as RunTrigger) : '',
)
const runPage = ref(queryNumber('run_page', 1))
const runPageSize = ref(initialPageSize('run_page_size'))
const runs = ref<Run[]>([])
const runsTotal = ref(0)
const runsLoading = ref(true)
const runsError = ref('')
const runsLoaded = ref(false)

const initialAuditStatus = queryText('audit_status')
const auditStatusFilter = ref<AuditJobStatus | ''>(
  JOB_STATUSES.includes(initialAuditStatus as AuditJobStatus)
    ? (initialAuditStatus as AuditJobStatus)
    : '',
)
const auditPage = ref(queryNumber('audit_page', 1))
const auditPageSize = ref(initialPageSize('audit_page_size'))
const auditJobs = ref<AuditJob[]>([])
const auditJobsTotal = ref(0)
const auditJobsLoading = ref(true)
const auditJobsError = ref('')
const auditJobsLoaded = ref(false)

const jobStatusOptions = [
  { label: '全部任务状态', value: '' },
  { label: '等待中（queued）', value: 'queued' },
  { label: '运行中（running）', value: 'running' },
  { label: '已完成（done）', value: 'done' },
  { label: '失败（failed）', value: 'failed' },
]

const runStatusOptions = [
  { label: '全部运行状态', value: '' },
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

const auditStatusOptions = [
  { label: '全部审核任务状态', value: '' },
  { label: '等待中（queued）', value: 'queued' },
  { label: '运行中（running）', value: 'running' },
  { label: '已完成（done）', value: 'done' },
  { label: '失败（failed）', value: 'failed' },
]

const refreshing = computed(() => jobsLoading.value || runsLoading.value || auditJobsLoading.value)

function syncQuery(): void {
  const query: Record<string, string> = {}
  if (activeTab.value !== 'jobs') query.tab = activeTab.value
  if (repoFilter.value > 0) query.repo_id = String(repoFilter.value)
  if (jobKindFilter.value) query.kind = jobKindFilter.value
  if (jobStatusFilter.value) query.job_status = jobStatusFilter.value
  if (jobPage.value > 1) query.job_page = String(jobPage.value)
  if (jobPageSize.value !== 20) query.job_page_size = String(jobPageSize.value)
  if (runStatusFilter.value) query.run_status = runStatusFilter.value
  if (runTriggerFilter.value) query.run_trigger = runTriggerFilter.value
  if (runPage.value > 1) query.run_page = String(runPage.value)
  if (runPageSize.value !== 20) query.run_page_size = String(runPageSize.value)
  if (auditStatusFilter.value) query.audit_status = auditStatusFilter.value
  if (auditPage.value > 1) query.audit_page = String(auditPage.value)
  if (auditPageSize.value !== 20) query.audit_page_size = String(auditPageSize.value)
  void router.replace({ name: 'run-records', query })
}

async function loadRepos(): Promise<void> {
  try {
    const response = await reposApi.list()
    repos.value = response.items
  } catch {
    repos.value = []
  }
}

async function loadJobs(silent = false): Promise<void> {
  if (!silent) jobsLoading.value = true
  jobsError.value = ''
  const requestedPage = jobPage.value
  try {
    const response = await jobsApi.list({
      page: jobPage.value,
      page_size: jobPageSize.value,
      kind: jobKindFilter.value || undefined,
      status: jobStatusFilter.value || undefined,
      repo_id: repoFilter.value > 0 ? repoFilter.value : undefined,
    })
    jobs.value = response.items
    jobsTotal.value = response.total
    jobsLoaded.value = true
    if (response.items.length === 0 && jobPage.value > 1 && response.total > 0) {
      jobPage.value = Math.max(1, Math.ceil(response.total / jobPageSize.value))
      await loadJobs(true)
    }
    if (jobPage.value !== requestedPage) syncQuery()
  } catch (caught) {
    jobsError.value = errorText(caught)
    jobs.value = []
    jobsTotal.value = 0
  } finally {
    jobsLoading.value = false
  }
}

async function loadRuns(silent = false): Promise<void> {
  if (!silent) runsLoading.value = true
  runsError.value = ''
  const requestedPage = runPage.value
  try {
    const response = await runsApi.list({
      page: runPage.value,
      page_size: runPageSize.value,
      status: runStatusFilter.value || undefined,
      trigger: runTriggerFilter.value || undefined,
      repo_id: repoFilter.value > 0 ? repoFilter.value : undefined,
    })
    runs.value = response.items
    runsTotal.value = response.total
    runsLoaded.value = true
    if (response.items.length === 0 && runPage.value > 1 && response.total > 0) {
      runPage.value = Math.max(1, Math.ceil(response.total / runPageSize.value))
      await loadRuns(true)
    }
    if (runPage.value !== requestedPage) syncQuery()
  } catch (caught) {
    runsError.value = errorText(caught)
    runs.value = []
    runsTotal.value = 0
  } finally {
    runsLoading.value = false
  }
}

async function loadAuditJobs(silent = false): Promise<void> {
  if (!silent) auditJobsLoading.value = true
  auditJobsError.value = ''
  const requestedPage = auditPage.value
  try {
    const response = await auditJobsApi.list({
      page: auditPage.value,
      page_size: auditPageSize.value,
      status: auditStatusFilter.value || undefined,
      repo_id: repoFilter.value > 0 ? repoFilter.value : undefined,
    })
    auditJobs.value = response.items
    auditJobsTotal.value = response.total
    auditJobsLoaded.value = true
    if (response.items.length === 0 && auditPage.value > 1 && response.total > 0) {
      auditPage.value = Math.max(1, Math.ceil(response.total / auditPageSize.value))
      await loadAuditJobs(true)
    }
    if (auditPage.value !== requestedPage) syncQuery()
  } catch (caught) {
    auditJobsError.value = errorText(caught)
    auditJobs.value = []
    auditJobsTotal.value = 0
  } finally {
    auditJobsLoading.value = false
  }
}

function refreshAll(): void {
  void loadRepos()
  void loadJobs(true)
  void loadRuns(true)
  void loadAuditJobs(true)
}

function resetJobFilters(): void {
  jobKindFilter.value = ''
  jobStatusFilter.value = ''
  repoFilter.value = 0
}

function resetRunFilters(): void {
  runStatusFilter.value = ''
  runTriggerFilter.value = ''
  repoFilter.value = 0
}

function resetAuditFilters(): void {
  auditStatusFilter.value = ''
  repoFilter.value = 0
}

function handleJobsPageChange(nextPage: number): void {
  jobPage.value = nextPage
  syncQuery()
  void loadJobs()
}

function handleJobsPageSizeChange(nextSize: number): void {
  jobPageSize.value = nextSize
  jobPage.value = 1
  syncQuery()
  void loadJobs()
}

function handleRunsPageChange(nextPage: number): void {
  runPage.value = nextPage
  syncQuery()
  void loadRuns()
}

function handleRunsPageSizeChange(nextSize: number): void {
  runPageSize.value = nextSize
  runPage.value = 1
  syncQuery()
  void loadRuns()
}

function handleAuditPageChange(nextPage: number): void {
  auditPage.value = nextPage
  syncQuery()
  void loadAuditJobs()
}

function handleAuditPageSizeChange(nextSize: number): void {
  auditPageSize.value = nextSize
  auditPage.value = 1
  syncQuery()
  void loadAuditJobs()
}

watch(activeTab, (tab) => {
  syncQuery()
  if (tab === 'jobs' && !jobsLoaded.value) void loadJobs()
  if (tab === 'runs' && !runsLoaded.value) void loadRuns()
  if (tab === 'audit' && !auditJobsLoaded.value) void loadAuditJobs()
})

watch([jobKindFilter, jobStatusFilter], () => {
  jobPage.value = 1
  syncQuery()
  void loadJobs()
})

watch([runStatusFilter, runTriggerFilter], () => {
  runPage.value = 1
  syncQuery()
  void loadRuns()
})

watch(auditStatusFilter, () => {
  auditPage.value = 1
  syncQuery()
  void loadAuditJobs()
})

watch(repoFilter, () => {
  jobPage.value = 1
  runPage.value = 1
  auditPage.value = 1
  syncQuery()
  void loadJobs()
  void loadRuns()
  void loadAuditJobs()
})

onMounted(() => {
  void loadRepos()
  void loadJobs()
  void loadRuns()
  void loadAuditJobs()
})
</script>

<template>
  <div class="page">
    <PageHeader
      title="全部记录"
      description="集中查看全部后台任务（抓取、审核、安装包分类、简介翻译/刷新）与全部抓取运行、审核任务记录；支持筛选、分页和独立详情页。"
      :back-to="{ name: 'runs' }"
      back-label="返回运行记录"
    >
      <template #actions>
        <n-button :loading="refreshing" @click="refreshAll">刷新</n-button>
      </template>
    </PageHeader>

    <div class="records-tabs">
      <n-tabs v-model:value="activeTab" type="line">
        <n-tab-pane name="jobs" :tab="`全部任务（${formatNumber(jobsTotal)}）`">
          <div class="filter-bar filter-bar--card">
            <n-select v-model:value="jobKindFilter" :options="jobKindOptions" class="filter-select" />
            <n-select v-model:value="jobStatusFilter" :options="jobStatusOptions" class="filter-select" />
            <n-select v-model:value="repoFilter" :options="repoOptions" class="filter-select" />
            <n-button quaternary @click="resetJobFilters">重置筛选</n-button>
          </div>

          <div v-if="jobsLoading && jobs.length === 0" class="center-state">
            <n-spin size="medium" />
            <p class="muted">正在加载全部任务记录…</p>
          </div>

          <n-alert v-else-if="jobsError && jobs.length === 0" type="error" :bordered="false" title="加载任务记录失败">
            {{ jobsError }}
            <div class="alert-actions">
              <n-button size="small" @click="loadJobs()">重试</n-button>
            </div>
          </n-alert>

          <template v-else>
            <n-alert v-if="jobsError" type="warning" :bordered="false" class="mb-12">
              刷新任务记录失败：{{ jobsError }}
            </n-alert>
            <p class="list-summary muted">共 {{ formatNumber(jobsTotal) }} 条任务记录（最新更新在前，含全部任务类型）</p>
            <div class="table-card">
              <JobTable :jobs="jobs" empty-text="当前筛选下暂无任务记录" />
            </div>
            <div v-if="jobsTotal > 0" class="pagination-bar">
              <n-pagination
                :page="jobPage"
                :page-size="jobPageSize"
                :item-count="jobsTotal"
                :page-sizes="PAGE_SIZES"
                show-size-picker
                @update:page="handleJobsPageChange"
                @update:page-size="handleJobsPageSizeChange"
              />
            </div>
          </template>
        </n-tab-pane>

        <n-tab-pane name="runs" :tab="`抓取运行（${formatNumber(runsTotal)}）`">
          <div class="filter-bar filter-bar--card">
            <n-select v-model:value="runStatusFilter" :options="runStatusOptions" class="filter-select" />
            <n-select v-model:value="runTriggerFilter" :options="triggerOptions" class="filter-select" />
            <n-select v-model:value="repoFilter" :options="repoOptions" class="filter-select" />
            <n-button quaternary @click="resetRunFilters">重置筛选</n-button>
          </div>

          <div v-if="runsLoading && runs.length === 0" class="center-state">
            <n-spin size="medium" />
            <p class="muted">正在加载全部运行记录…</p>
          </div>

          <n-alert v-else-if="runsError && runs.length === 0" type="error" :bordered="false" title="加载运行记录失败">
            {{ runsError }}
            <div class="alert-actions">
              <n-button size="small" @click="loadRuns()">重试</n-button>
            </div>
          </n-alert>

          <template v-else>
            <n-alert v-if="runsError" type="warning" :bordered="false" class="mb-12">
              刷新运行记录失败：{{ runsError }}
            </n-alert>
            <p class="list-summary muted">共 {{ formatNumber(runsTotal) }} 条运行记录（最新在前）</p>
            <div class="table-card">
              <RunTable :runs="runs" :show-repo="true" link-details empty-text="当前筛选下暂无运行记录" />
            </div>
            <div v-if="runsTotal > 0" class="pagination-bar">
              <n-pagination
                :page="runPage"
                :page-size="runPageSize"
                :item-count="runsTotal"
                :page-sizes="PAGE_SIZES"
                show-size-picker
                @update:page="handleRunsPageChange"
                @update:page-size="handleRunsPageSizeChange"
              />
            </div>
          </template>
        </n-tab-pane>

        <n-tab-pane name="audit" :tab="`审核任务（${formatNumber(auditJobsTotal)}）`">
          <div class="filter-bar filter-bar--card">
            <n-select v-model:value="auditStatusFilter" :options="auditStatusOptions" class="filter-select" />
            <n-select v-model:value="repoFilter" :options="repoOptions" class="filter-select" />
            <n-button quaternary @click="resetAuditFilters">重置筛选</n-button>
          </div>

          <div v-if="auditJobsLoading && auditJobs.length === 0" class="center-state">
            <n-spin size="medium" />
            <p class="muted">正在加载审核任务记录…</p>
          </div>

          <n-alert
            v-else-if="auditJobsError && auditJobs.length === 0"
            type="error"
            :bordered="false"
            title="加载审核任务记录失败"
          >
            {{ auditJobsError }}
            <div class="alert-actions">
              <n-button size="small" @click="loadAuditJobs()">重试</n-button>
            </div>
          </n-alert>

          <template v-else>
            <n-alert v-if="auditJobsError" type="warning" :bordered="false" class="mb-12">
              刷新审核任务记录失败：{{ auditJobsError }}
            </n-alert>
            <p class="list-summary muted">共 {{ formatNumber(auditJobsTotal) }} 条审核任务记录（最新更新在前）</p>
            <div class="table-card">
              <AuditJobTable :jobs="auditJobs" :show-repo="true" empty-text="当前筛选下暂无审核任务记录" />
            </div>
            <div v-if="auditJobsTotal > 0" class="pagination-bar">
              <n-pagination
                :page="auditPage"
                :page-size="auditPageSize"
                :item-count="auditJobsTotal"
                :page-sizes="PAGE_SIZES"
                show-size-picker
                @update:page="handleAuditPageChange"
                @update:page-size="handleAuditPageSizeChange"
              />
            </div>
          </template>
        </n-tab-pane>
      </n-tabs>
    </div>
  </div>
</template>
