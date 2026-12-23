<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  NAlert,
  NButton,
  NCheckbox,
  NEmpty,
  NInput,
  NModal,
  NPagination,
  NSelect,
  NSpin,
  NTag,
} from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import AuditStatusTag from '../components/AuditStatusTag.vue'
import ConfidenceTag from '../components/ConfidenceTag.vue'
import RiskTags from '../components/RiskTags.vue'
import { reposApi, reviewsApi, versionsApi } from '../api/endpoints'
import type {
  BulkAction,
  BulkResultItem,
  RepoSummary,
  ReviewFilterStatus,
  ReviewItem,
} from '../api/types'
import { confirmAction, errorText, notifyError, notifySuccess, notifyWarning } from '../utils/feedback'
import { formatDateTime, markdownToPlainText } from '../utils/format'
import {
  auditFailureCategoryLabel,
  auditFailureCategoryTagType,
  auditJobStatusLabels,
  bulkErrorLabel,
  reviewFilterOptions,
} from '../utils/labels'
import { resolveCheckboxSelection } from '../utils/selection'

const route = useRoute()
const router = useRouter()

const repos = ref<RepoSummary[]>([])
const items = ref<ReviewItem[]>([])
const total = ref(0)
const page = ref(resolveInitialPage())
const pageSize = ref(resolveInitialPageSize())
const loading = ref(true)
const error = ref('')

const statusFilter = ref<ReviewFilterStatus>(resolveInitialStatus())
const repoFilter = ref<number>(resolveInitialRepoId())
const qInput = ref(resolveInitialQ())
const appliedQ = ref(resolveInitialQ())

const selectedIds = ref<number[]>([])
/** 区间选择的锚点：最近一次普通/Ctrl 点击的条目。 */
const selectionAnchor = ref<number | null>(null)
const batchRunning = ref<BulkAction | null>(null)
const batchFailures = ref<{ action: string; items: BulkResultItem[] } | null>(null)
const quickApproving = ref<number | null>(null)

const rejectModalVisible = ref(false)
const rejectNote = ref('')
const rejectSubmitting = ref(false)

const selectedSet = computed(() => new Set(selectedIds.value))
const orderedIds = computed(() => items.value.map((item) => item.release_id))
const allChecked = computed(
  () => items.value.length > 0 && items.value.every((item) => selectedSet.value.has(item.release_id)),
)
const indeterminate = computed(() => {
  if (items.value.length === 0) return false
  const count = items.value.filter((item) => selectedSet.value.has(item.release_id)).length
  return count > 0 && count < items.value.length
})
const repoOptions = computed(() => [
  { label: '全部仓库', value: 0 },
  ...repos.value.map((repo) => ({ label: repo.name, value: repo.id })),
])

function clearSelection(): void {
  selectedIds.value = []
  selectionAnchor.value = null
}

function resolveInitialStatus(): ReviewFilterStatus {
  const raw = route.query.status
  if (typeof raw === 'string' && reviewFilterOptions.some((option) => option.value === raw)) {
    return raw as ReviewFilterStatus
  }
  return 'pending'
}

function resolveInitialRepoId(): number {
  const raw = route.query.repo_id
  if (typeof raw === 'string' && /^\d+$/.test(raw)) return Number(raw)
  return 0
}

function resolveInitialPage(): number {
  const raw = route.query.page
  if (typeof raw === 'string' && /^\d+$/.test(raw) && Number(raw) > 0) return Number(raw)
  return 1
}

function resolveInitialPageSize(): number {
  const raw = route.query.page_size
  if (raw === '10' || raw === '20' || raw === '50') return Number(raw)
  return 20
}

function resolveInitialQ(): string {
  const raw = route.query.q
  return typeof raw === 'string' ? raw : ''
}

function syncQuery(): void {
  const query: Record<string, string> = {}
  if (statusFilter.value !== 'pending') query.status = statusFilter.value
  if (repoFilter.value > 0) query.repo_id = String(repoFilter.value)
  if (appliedQ.value) query.q = appliedQ.value
  if (page.value > 1) query.page = String(page.value)
  if (pageSize.value !== 20) query.page_size = String(pageSize.value)
  void router.replace({ name: 'review', query })
}

function summaryOf(item: ReviewItem): string {
  const source = item.final_md || item.draft_md
  if (!source) return item.error || extraJobError(item) ? '（无草稿内容，请查看失败原因）' : '（暂无草稿或定稿内容）'
  return markdownToPlainText(source, 280) || '（内容为空）'
}

/** 待审/失败版本的最近审核任务错误（重试中也会保留上一次失败原因）。 */
function latestJobError(item: ReviewItem): string {
  const job = item.audit_job
  if (!job || !job.last_error) return ''
  const status = item.audit?.status
  if (status !== 'draft' && status !== 'failed') return ''
  return job.last_error
}

function extraJobError(item: ReviewItem): string {
  const jobError = latestJobError(item)
  if (!jobError) return ''
  const auditError = item.error
  if (auditError && (auditError === jobError || auditError.includes(jobError) || jobError.includes(auditError))) {
    return ''
  }
  return jobError
}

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
  error.value = ''
  const requestedPage = page.value
  try {
    const response = await reviewsApi.list({
      page: page.value,
      page_size: pageSize.value,
      status: statusFilter.value,
      repo_id: repoFilter.value > 0 ? repoFilter.value : undefined,
      q: appliedQ.value || undefined,
    })
    items.value = response.items
    total.value = response.total
    selectedIds.value = selectedIds.value.filter((id) => response.items.some((item) => item.release_id === id))
    if (selectionAnchor.value !== null && !orderedIds.value.includes(selectionAnchor.value)) {
      selectionAnchor.value = null
    }
    if (response.items.length === 0 && page.value > 1 && response.total > 0) {
      page.value = Math.max(1, Math.ceil(response.total / pageSize.value))
      await load(true)
    }
    if (page.value !== requestedPage) syncQuery()
  } catch (caught) {
    error.value = errorText(caught)
  } finally {
    loading.value = false
  }
}

function applyFilters(): void {
  appliedQ.value = qInput.value.trim()
  page.value = 1
  clearSelection()
  batchFailures.value = null
  syncQuery()
  void load()
}

function clearSearch(): void {
  if (!qInput.value && !appliedQ.value) return
  qInput.value = ''
  appliedQ.value = ''
  page.value = 1
  clearSelection()
  syncQuery()
  void load()
}

function handleStatusChange(value: ReviewFilterStatus): void {
  statusFilter.value = value
  page.value = 1
  clearSelection()
  batchFailures.value = null
  syncQuery()
  void load()
}

function handleRepoChange(value: number): void {
  repoFilter.value = value
  page.value = 1
  clearSelection()
  batchFailures.value = null
  syncQuery()
  void load()
}

function handlePageChange(nextPage: number): void {
  page.value = nextPage
  clearSelection()
  syncQuery()
  void load()
}

function handlePageSizeChange(nextSize: number): void {
  pageSize.value = nextSize
  page.value = 1
  clearSelection()
  syncQuery()
  void load()
}

function toggleItem(releaseId: number, event?: MouseEvent | KeyboardEvent): void {
  const next = resolveCheckboxSelection(
    selectedIds.value,
    selectionAnchor.value,
    releaseId,
    orderedIds.value,
    { ctrl: Boolean(event?.ctrlKey || event?.metaKey), shift: Boolean(event?.shiftKey) },
  )
  selectedIds.value = next.selected
  selectionAnchor.value = next.anchor
}

function toggleAll(checked: boolean): void {
  if (checked) {
    const merged = new Set(selectedIds.value)
    for (const item of items.value) merged.add(item.release_id)
    selectedIds.value = [...merged]
    selectionAnchor.value = null
  } else {
    const pageIds = new Set(items.value.map((item) => item.release_id))
    selectedIds.value = selectedIds.value.filter((id) => !pageIds.has(id))
    selectionAnchor.value = null
  }
}

/** 快速通过：单条通过当前草稿/定稿；高风险版本需二次确认（与批量通过的安全规则一致）。 */
function quickApproveDisabled(item: ReviewItem): boolean {
  return quickApproveReason(item) !== ''
}

function quickApproveReason(item: ReviewItem): string {
  const audit = item.audit
  if (!audit) return '该版本还没有审核记录，无法快速通过'
  if (audit.status === 'failed') return '审核失败，请先重新审核或进入详情处理'
  if (audit.status !== 'draft') return '该版本已审核完成，无需再次通过'
  if (!(item.final_md || item.draft_md || '').trim()) return '没有可用的草稿内容，无法快速通过'
  return ''
}

async function quickApprove(item: ReviewItem): Promise<void> {
  if (quickApproving.value !== null) return
  const audit = item.audit
  if (!audit || quickApproveDisabled(item)) {
    notifyWarning(quickApproveReason(item) || '该版本暂时无法快速通过')
    return
  }
  if (audit.high_risk) {
    const confirmed = await confirmAction({
      title: '快速通过高风险版本',
      content: `版本 ${item.version} 被标记为高风险（破坏性变更 / 安全相关 / 重要变更），请确认已核对原文，是否直接通过？`,
      positiveText: '确认通过',
      negativeText: '取消',
      type: 'warning',
    })
    if (!confirmed) return
  }
  quickApproving.value = item.release_id
  try {
    await versionsApi.approve(item.release_id)
    selectedIds.value = selectedIds.value.filter((id) => id !== item.release_id)
    if (selectionAnchor.value === item.release_id) selectionAnchor.value = null
    notifySuccess(`${item.version} 已通过审核`)
    await load(true)
    if (items.value.length === 0 && page.value > 1 && total.value > 0) {
      page.value = Math.max(1, Math.ceil(total.value / pageSize.value))
      await load(true)
    }
  } catch (caught) {
    notifyError(caught)
  } finally {
    quickApproving.value = null
  }
}

function goVersion(releaseId: number): void {
  void router.push({ name: 'version-detail', params: { id: releaseId } })
}

async function runBulk(action: BulkAction, note?: string): Promise<boolean> {
  if (batchRunning.value || selectedIds.value.length === 0) return false
  const ids = [...selectedIds.value]
  const actionLabel =
    action === 'approve'
      ? '批量通过'
      : action === 'reject'
        ? '批量驳回'
        : action === 'reaudit'
          ? '批量重审'
          : '批量重新获取正文'
  batchRunning.value = action
  batchFailures.value = null
  try {
    const response = await reviewsApi.bulk({
      version_ids: ids,
      action,
      ...(note && note.trim() ? { note: note.trim() } : {}),
    })
    const successes = response.results.filter((result) => result.ok)
    const failures = response.results.filter((result) => !result.ok)
    clearSelection()
    if (failures.length === 0) {
      notifySuccess(`${actionLabel}完成：成功处理 ${successes.length} 项`)
    } else {
      notifyWarning(`${actionLabel}完成：成功 ${successes.length} 项，失败 ${failures.length} 项`)
      batchFailures.value = { action: actionLabel, items: failures }
    }
    await load(true)
    if (items.value.length === 0 && page.value > 1 && total.value > 0) {
      page.value = Math.max(1, Math.ceil(total.value / pageSize.value))
      await load(true)
    }
    return true
  } catch (caught) {
    notifyError(caught)
    return false
  } finally {
    batchRunning.value = null
  }
}

async function askBulkApprove(): Promise<void> {
  if (selectedIds.value.length === 0 || batchRunning.value) return
  const count = selectedIds.value.length
  const confirmed = await confirmAction({
    title: '批量通过',
    content: `将尝试通过已选的 ${count} 个版本。标记为高风险的版本会被自动跳过（需要单条人工确认）。该操作需要 TOTP 二次验证，是否继续？`,
    positiveText: '批量通过',
    negativeText: '取消',
    type: 'warning',
  })
  if (!confirmed) return
  await runBulk('approve')
}

async function askBulkReaudit(): Promise<void> {
  if (selectedIds.value.length === 0 || batchRunning.value) return
  const count = selectedIds.value.length
  const confirmed = await confirmAction({
    title: '批量重审',
    content: `将把已选的 ${count} 个版本重新加入 LLM 审核队列，可能产生调用费用并更新草稿内容。该操作需要 TOTP 二次验证，是否继续？`,
    positiveText: '批量重审',
    negativeText: '取消',
    type: 'warning',
  })
  if (!confirmed) return
  await runBulk('reaudit')
}

async function askBulkRefetch(): Promise<void> {
  if (selectedIds.value.length === 0 || batchRunning.value) return
  const count = selectedIds.value.length
  const confirmed = await confirmAction({
    title: '批量重新获取正文',
    content: `将重新抓取已选 ${count} 个版本所在仓库的版本信息，重置这些版本的自动重试计数并补全缺失正文。该操作需要 TOTP 二次验证，是否继续？`,
    positiveText: '批量重新获取',
    negativeText: '取消',
    type: 'warning',
  })
  if (!confirmed) return
  await runBulk('refetch')
}

function openRejectModal(): void {
  if (selectedIds.value.length === 0 || batchRunning.value) return
  rejectNote.value = ''
  rejectModalVisible.value = true
}

async function submitReject(): Promise<void> {
  if (rejectSubmitting.value) return
  rejectSubmitting.value = true
  try {
    const ok = await runBulk('reject', rejectNote.value)
    if (ok) rejectModalVisible.value = false
  } finally {
    rejectSubmitting.value = false
  }
}

function failureSummary(item: BulkResultItem): string {
  return `#${item.version_id}：${bulkErrorLabel(item.error)}${item.error ? `（${item.error}）` : ''}`
}

onMounted(() => {
  void loadRepos()
  void load()
})

</script>

<template>
  <div class="page">
    <PageHeader
      title="待审队列"
      description="审阅 LLM 生成的草稿：可多选批量通过 / 驳回 / 重审，或进入详情逐条核对原文并编辑定稿。"
    >
      <template #actions>
        <n-button @click="load(true)">刷新</n-button>
      </template>
    </PageHeader>

    <div class="filter-bar filter-bar--card">
      <n-select
        :value="statusFilter"
        :options="reviewFilterOptions"
        class="filter-select"
        @update:value="handleStatusChange"
      />
      <n-select
        :value="repoFilter"
        :options="repoOptions"
        class="filter-select"
        placeholder="全部仓库"
        @update:value="handleRepoChange"
      />
      <div class="filter-search">
        <n-input
          v-model:value="qInput"
          placeholder="搜索版本号 / 标题 / 原文 / 草稿"
          clearable
          @keyup.enter="applyFilters"
        />
        <n-button type="primary" secondary @click="applyFilters">查询</n-button>
        <n-button v-if="appliedQ || qInput" quaternary @click="clearSearch">重置</n-button>
      </div>
    </div>

    <n-alert
      type="info"
      :bordered="false"
      class="mb-12"
      title="批量操作提示"
    >
      批量通过会自动跳过标记为高风险（红色标签）的版本，这些版本需要进入详情页单条人工确认；批量操作需要 TOTP 二次验证。
    </n-alert>

    <div class="batch-bar">
      <n-checkbox
        :checked="allChecked"
        :indeterminate="indeterminate"
        :disabled="items.length === 0 || loading"
        @update:checked="toggleAll"
      >
        全选当前页
      </n-checkbox>
      <span class="muted small">
        已选 {{ selectedIds.length }} 项 · 共 {{ total }} 条
        <span class="selection-hint">Ctrl 点击多选 · Shift 点击区间</span>
      </span>
      <div class="batch-actions">
        <n-button
          size="small"
          type="success"
          secondary
          :disabled="selectedIds.length === 0 || batchRunning !== null"
          :loading="batchRunning === 'approve'"
          @click="askBulkApprove"
        >
          批量通过
        </n-button>
        <n-button
          size="small"
          type="error"
          secondary
          :disabled="selectedIds.length === 0 || batchRunning !== null"
          :loading="batchRunning === 'reject'"
          @click="openRejectModal"
        >
          批量驳回
        </n-button>
        <n-button
          size="small"
          type="warning"
          secondary
          :disabled="selectedIds.length === 0 || batchRunning !== null"
          :loading="batchRunning === 'reaudit'"
          @click="askBulkReaudit"
        >
          批量重审
        </n-button>
        <n-button
          size="small"
          type="primary"
          secondary
          :disabled="selectedIds.length === 0 || batchRunning !== null"
          :loading="batchRunning === 'refetch'"
          @click="askBulkRefetch"
        >
          批量重新获取正文
        </n-button>
        <n-button v-if="selectedIds.length > 0" size="small" quaternary @click="clearSelection">
          取消选择
        </n-button>
      </div>
    </div>

    <n-alert
      v-if="batchFailures"
      type="warning"
      :bordered="false"
      closable
      class="mb-12"
      :title="`${batchFailures.action}：以下 ${batchFailures.items.length} 项未成功`"
      @close="batchFailures = null"
    >
      <ul class="failure-list">
        <li v-for="item in batchFailures.items" :key="item.version_id">{{ failureSummary(item) }}</li>
      </ul>
    </n-alert>

    <div v-if="loading" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载待审队列…</p>
    </div>

    <n-alert v-else-if="error && items.length === 0" type="error" :bordered="false" title="加载待审队列失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <template v-else>
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
        刷新待审队列失败：{{ error }}
      </n-alert>

      <div v-if="items.length === 0" class="empty-card">
        <n-empty description="当前筛选条件下没有待审版本">
          <template #extra>
            <n-button v-if="statusFilter !== 'pending' || repoFilter !== 0 || appliedQ" @click="statusFilter = 'pending'; repoFilter = 0; qInput = ''; applyFilters()">
              查看默认待审队列
            </n-button>
          </template>
        </n-empty>
      </div>

      <template v-else>
        <div class="review-list">
          <article
            v-for="item in items"
            :key="item.release_id"
            class="review-card"
            :class="{ 'review-card--high-risk': item.audit?.high_risk }"
          >
            <div class="review-card-head">
              <n-checkbox
                :checked="selectedSet.has(item.release_id)"
                :disabled="batchRunning !== null"
                :aria-label="`选择 ${item.version}`"
                @update:checked="(_checked, event) => toggleItem(item.release_id, event)"
              />
              <div class="review-card-title">
                <router-link class="link-strong version-number" :to="{ name: 'version-detail', params: { id: item.release_id } }">
                  {{ item.version }}
                </router-link>
                <span class="muted">· {{ item.repo_name }}</span>
                <audit-status-tag :status="item.audit?.status ?? null" />
                <n-tag
                  v-if="item.audit?.failure_category"
                  size="small"
                  :type="auditFailureCategoryTagType(item.audit.failure_category)"
                  :bordered="false"
                >
                  {{ auditFailureCategoryLabel(item.audit.failure_category) }}
                </n-tag>
                <confidence-tag v-if="item.audit?.confidence" :confidence="item.audit.confidence" />
                <risk-tags :flags="item.audit?.risk_flags" :high-risk="item.audit?.high_risk" />
              </div>
              <div class="review-card-side">
                <n-button
                  size="small"
                  type="success"
                  secondary
                  class="review-quick-approve"
                  :loading="quickApproving === item.release_id"
                  :disabled="quickApproving !== null || batchRunning !== null || quickApproveDisabled(item)"
                  :title="quickApproveReason(item) || '立即通过当前草稿/定稿（高风险需确认）'"
                  @click="quickApprove(item)"
                >
                  快速通过
                </n-button>
                <n-button size="small" type="primary" secondary @click="goVersion(item.release_id)">审阅</n-button>
              </div>
            </div>

            <div class="review-card-meta muted small">
              <span>发布时间：{{ formatDateTime(item.published_at) }}</span>
              <span>审核更新：{{ formatDateTime(item.audit?.updated_at) }}</span>
              <span v-if="item.audit?.model">模型：{{ item.audit.model }}</span>
              <a
                v-if="item.source_url"
                class="link"
                :href="item.source_url"
                target="_blank"
                rel="noopener noreferrer"
              >
                发布页 ↗
              </a>
            </div>

            <n-alert
              v-if="item.error || extraJobError(item)"
              type="error"
              :bordered="false"
              class="review-error"
            >
              <div v-if="item.error">
                <template v-if="item.audit?.failure_category">
                  [{{ auditFailureCategoryLabel(item.audit.failure_category) }}]
                </template>
                审核失败原因：{{ item.error }}
              </div>
              <div v-if="extraJobError(item)">
                <template v-if="item.audit_job">
                  最近审核任务 #{{ item.audit_job.id }}（{{
                    auditJobStatusLabels[item.audit_job.status] ?? item.audit_job.status
                  }}，第 {{ item.audit_job.attempts }} 次尝试）：
                </template>
                {{ extraJobError(item) }}
              </div>
            </n-alert>
            <p v-if="item.review_note" class="review-note">审核备注：{{ item.review_note }}</p>
            <p class="review-summary">{{ summaryOf(item) }}</p>
            <div class="review-card-foot">
              <span class="muted small">
                {{ item.final_md ? '摘要来自定稿' : item.draft_md ? '摘要来自草稿' : '无摘要' }} · 点击「审阅」查看原文对照并编辑定稿
              </span>
            </div>
          </article>
        </div>

        <div class="pagination-bar">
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
    </template>

    <n-modal
      v-model:show="rejectModalVisible"
      preset="card"
      title="批量驳回"
      class="form-modal form-modal--small"
      :mask-closable="!rejectSubmitting"
      :closable="!rejectSubmitting"
    >
      <p class="mb-12">
        将驳回已选的 {{ selectedIds.length }} 个版本。可填写统一的驳回备注（可选），备注会保存到每个版本的审核记录中。
      </p>
      <n-input
        v-model:value="rejectNote"
        type="textarea"
        placeholder="驳回原因（可选），例如：摘要遗漏关键变更 / 与原文不符"
        :autosize="{ minRows: 3, maxRows: 6 }"
        :disabled="rejectSubmitting"
      />
      <template #footer>
        <div class="modal-footer">
          <n-button :disabled="rejectSubmitting" @click="rejectModalVisible = false">取消</n-button>
          <n-button type="error" :loading="rejectSubmitting" @click="submitReject">确认驳回</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>
