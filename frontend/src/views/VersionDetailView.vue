<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter, type RouteLocationRaw } from 'vue-router'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NInput,
  NModal,
  NRadioButton,
  NRadioGroup,
  NSpin,
  NTag,
} from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import MarkdownView from '../components/MarkdownView.vue'
import AuditStatusTag from '../components/AuditStatusTag.vue'
import AuditJobTable from '../components/AuditJobTable.vue'
import ConfidenceTag from '../components/ConfidenceTag.vue'
import PackageLinks from '../components/PackageLinks.vue'
import RiskTags from '../components/RiskTags.vue'
import { isApiError } from '../api/client'
import { auditJobsApi, versionsApi } from '../api/endpoints'
import type { ApprovePayload, AuditJob, ReleaseDetail, RejectPayload } from '../api/types'
import { confirmAction, errorText, notifyError, notifyInfo, notifySuccess, notifyWarning } from '../utils/feedback'
import { formatCost, formatDateTime, formatNumber } from '../utils/format'
import {
  auditFailureCategoryLabel,
  auditJobStatusLabels,
  bodySourceLabel,
} from '../utils/labels'
import { goBackOr } from '../utils/navigation'

const route = useRoute()
const router = useRouter()
const versionId = computed(() => Number(route.params.id))

const detail = ref<ReleaseDetail | null>(null)
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')
const notFound = ref(false)

const layoutMode = ref<'side' | 'stack'>('side')
const contentTab = ref<'draft' | 'final'>('draft')

const draftEditing = ref(false)
const draftDraft = ref('')
const savingDraft = ref(false)
const finalEditing = ref(false)
const finalDraft = ref('')
const savingFinal = ref(false)

const approving = ref(false)
const approveModalVisible = ref(false)
const approveFinalInput = ref('')

const rejecting = ref(false)
const rejectModalVisible = ref(false)
const rejectNoteInput = ref('')

const reauditing = ref(false)
const refetching = ref(false)
const deleting = ref(false)
const auditJobs = ref<AuditJob[]>([])
const auditJobsLoading = ref(false)
const auditJobsError = ref('')

const audit = computed(() => detail.value?.audit ?? null)
const activeAuditJob = computed(
  () => auditJobs.value.find((job) => job.status === 'queued' || job.status === 'running') ?? null,
)
const draftJson = computed(() => audit.value?.draft_json ?? null)
const versionSummary = computed(() => (draftJson.value?.summary ?? '').trim())
const auditItems = computed(() => draftJson.value?.items ?? [])
const rawBodyLength = computed(() => (detail.value?.raw_body ?? '').length)

const draftDirty = computed(() => draftEditing.value && draftDraft.value !== (audit.value?.draft_md ?? ''))
const finalDirty = computed(() => finalEditing.value && finalDraft.value !== (audit.value?.final_md ?? ''))
const hasUnsavedEdits = computed(() => draftDirty.value || finalDirty.value)

const backTarget: RouteLocationRaw = { name: 'review' }

function goBack(): void {
  goBackOr(router, backTarget)
}

function applyDetail(updated: ReleaseDetail, options: { resetDraftEditor?: boolean; resetFinalEditor?: boolean } = {}): void {
  detail.value = updated
  const nextAudit = updated.audit
  if (options.resetDraftEditor) {
    draftEditing.value = false
    draftDraft.value = nextAudit?.draft_md ?? ''
  } else if (!draftEditing.value) {
    draftDraft.value = nextAudit?.draft_md ?? ''
  }
  if (options.resetFinalEditor) {
    finalEditing.value = false
    finalDraft.value = nextAudit?.final_md ?? ''
  } else if (!finalEditing.value) {
    finalDraft.value = nextAudit?.final_md ?? ''
  }
}

async function loadDetail(silent = false, resetEditors = true): Promise<void> {
  const id = versionId.value
  if (!Number.isFinite(id) || id <= 0) {
    error.value = '无效的版本 ID'
    notFound.value = true
    loading.value = false
    return
  }
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  try {
    const response = await versionsApi.get(id)
    if (id !== versionId.value) return
    applyDetail(response, { resetDraftEditor: resetEditors, resetFinalEditor: resetEditors })
    error.value = ''
    notFound.value = false
  } catch (caught) {
    if (id !== versionId.value) return
    error.value = errorText(caught)
    notFound.value = isApiError(caught) && caught.status === 404
  } finally {
    if (id === versionId.value) {
      loading.value = false
      refreshing.value = false
    }
  }
}

async function loadAuditJobs(silent = false): Promise<void> {
  const id = versionId.value
  if (!Number.isFinite(id) || id <= 0) return
  if (!silent) auditJobsLoading.value = true
  auditJobsError.value = ''
  try {
    const response = await auditJobsApi.list({ release_id: id, page_size: 10 })
    if (id !== versionId.value) return
    auditJobs.value = response.items
  } catch (caught) {
    if (id !== versionId.value) return
    auditJobsError.value = errorText(caught)
    auditJobs.value = []
  } finally {
    if (id === versionId.value) auditJobsLoading.value = false
  }
}

async function refreshDetail(): Promise<void> {
  if (hasUnsavedEdits.value) {
    const confirmed = await confirmAction({
      title: '放弃未保存的修改？',
      content: '草稿或定稿有未保存的修改，刷新后将丢失。',
      positiveText: '放弃并刷新',
      negativeText: '取消',
      type: 'warning',
    })
    if (!confirmed) return
  }
  await loadDetail(true)
  await loadAuditJobs(true)
}

function startDraftEdit(): void {
  if (!audit.value) return
  draftDraft.value = audit.value.draft_md ?? ''
  draftEditing.value = true
  contentTab.value = 'draft'
}

function cancelDraftEdit(): void {
  draftEditing.value = false
  draftDraft.value = audit.value?.draft_md ?? ''
}

async function saveDraft(): Promise<void> {
  if (!detail.value || !audit.value || savingDraft.value) return
  savingDraft.value = true
  try {
    const updated = await versionsApi.patch(detail.value.id, { draft_md: draftDraft.value })
    applyDetail(updated, { resetDraftEditor: true })
    notifySuccess('草稿已保存')
  } catch (caught) {
    notifyError(caught)
  } finally {
    savingDraft.value = false
  }
}

function startFinalEdit(): void {
  if (!audit.value) return
  finalDraft.value = audit.value.final_md ?? audit.value.draft_md ?? ''
  finalEditing.value = true
  contentTab.value = 'final'
}

function cancelFinalEdit(): void {
  finalEditing.value = false
  finalDraft.value = audit.value?.final_md ?? ''
}

async function saveFinal(): Promise<void> {
  if (!detail.value || !audit.value || savingFinal.value) return
  savingFinal.value = true
  try {
    const updated = await versionsApi.patch(detail.value.id, { final_md: finalDraft.value })
    applyDetail(updated, { resetFinalEditor: true })
    notifySuccess('定稿已保存')
  } catch (caught) {
    notifyError(caught)
  } finally {
    savingFinal.value = false
  }
}

function openApproveModal(): void {
  const current = detail.value?.audit
  if (!current) {
    notifyWarning('该版本还没有审核记录，无法通过；可先点击「开始审核」')
    return
  }
  approveFinalInput.value = current.final_md ?? current.draft_md ?? ''
  approveModalVisible.value = true
}

async function submitApprove(): Promise<void> {
  if (!detail.value || !audit.value || approving.value) return
  const current = audit.value
  const baseline = current.final_md ?? current.draft_md ?? ''
  const value = approveFinalInput.value
  const payload: ApprovePayload = {}
  if (value.trim() !== '' && value !== baseline) {
    payload.final_md = value
  }
  approving.value = true
  try {
    const updated = await versionsApi.approve(detail.value.id, payload)
    applyDetail(updated, { resetDraftEditor: true, resetFinalEditor: true })
    approveModalVisible.value = false
    notifySuccess('版本已通过审核')
  } catch (caught) {
    notifyError(caught)
  } finally {
    approving.value = false
  }
}

function openRejectModal(): void {
  const current = detail.value?.audit
  if (!current) {
    notifyWarning('该版本还没有审核记录，无法驳回')
    return
  }
  rejectNoteInput.value = current.review_note ?? ''
  rejectModalVisible.value = true
}

async function submitReject(): Promise<void> {
  if (!detail.value || !audit.value || rejecting.value) return
  const note = rejectNoteInput.value.trim()
  const payload: RejectPayload = note ? { note } : {}
  rejecting.value = true
  try {
    const updated = await versionsApi.reject(detail.value.id, payload)
    applyDetail(updated, { resetDraftEditor: true, resetFinalEditor: true })
    rejectModalVisible.value = false
    notifySuccess('已驳回该版本')
  } catch (caught) {
    notifyError(caught)
  } finally {
    rejecting.value = false
  }
}

async function handleReaudit(): Promise<void> {
  if (!detail.value || reauditing.value) return
  const hasAudit = Boolean(detail.value.audit)
  const confirmed = await confirmAction({
    title: hasAudit ? '重新审核' : '开始审核',
    content: hasAudit
      ? '将把该版本重新加入 LLM 审核队列，可能产生调用费用，并更新现有草稿内容。是否继续？'
      : '将把该版本加入 LLM 审核队列，由模型生成中文草稿。是否继续？',
    positiveText: hasAudit ? '重新审核' : '开始审核',
    negativeText: '取消',
    type: 'warning',
  })
  if (!confirmed) return
  reauditing.value = true
  try {
    const response = await versionsApi.reaudit(detail.value.id)
    if (response.enqueued) {
      notifySuccess(`已加入审核队列（任务 #${response.job_id}），审核完成后请刷新查看`)
    } else {
      notifyInfo(`已有进行中的审核任务（任务 #${response.job_id}），状态见下方「审核任务记录」`)
    }
    await loadDetail(true, !hasUnsavedEdits.value)
    await loadAuditJobs(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    reauditing.value = false
  }
}

async function handleRefetch(): Promise<void> {
  if (!detail.value || refetching.value) return
  const confirmed = await confirmAction({
    title: '重新获取版本正文',
    content:
      '将重新抓取该仓库的全部版本信息，重置当前版本的自动重试计数，并补全缺失的正文。该操作需要 TOTP 二次验证。',
    positiveText: '重新获取',
    negativeText: '取消',
    type: 'warning',
  })
  if (!confirmed) return
  refetching.value = true
  try {
    const response = await versionsApi.refetch(detail.value.id)
    if (response.enqueued) {
      notifySuccess(`重新获取任务已入队（任务 #${response.job_id}），完成后请刷新查看`)
    } else {
      notifyInfo(`已有进行中的抓取任务（任务 #${response.job_id}）`)
    }
    await loadDetail(true, !hasUnsavedEdits.value)
    await loadAuditJobs(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    refetching.value = false
  }
}

async function handleDelete(): Promise<void> {
  if (!detail.value || deleting.value) return
  const current = detail.value
  const confirmed = await confirmAction({
    title: `删除版本「${current.version}」`,
    content:
      '将删除该版本及其审核记录、相关任务与搜索索引，且不可恢复。适用于上游已删除/回滚的版本；删除后会重算仓库最近版本并解除版本回归阻塞。该操作需要 TOTP 二次验证。',
    positiveText: '确认删除',
    negativeText: '取消',
    type: 'error',
  })
  if (!confirmed) return
  deleting.value = true
  try {
    await versionsApi.remove(current.id)
    notifySuccess(`已删除版本「${current.version}」`)
    void router.push({ name: 'repo-detail', params: { id: current.repo.id } })
  } catch (caught) {
    notifyError(caught)
  } finally {
    deleting.value = false
  }
}

function handleContentTabChange(value: 'draft' | 'final'): void {
  contentTab.value = value
}

onBeforeRouteLeave(async () => {
  if (!hasUnsavedEdits.value) return true
  return confirmAction({
    title: '放弃未保存的修改？',
    content: '草稿或定稿有未保存的修改，离开后修改将丢失。',
    positiveText: '离开',
    negativeText: '留在此页',
    type: 'warning',
  })
})

watch(
  () => route.params.id,
  () => {
    if (route.name !== 'version-detail') return
    draftEditing.value = false
    finalEditing.value = false
    contentTab.value = 'draft'
    detail.value = null
    auditJobs.value = []
    void loadDetail()
    void loadAuditJobs()
  },
)

onMounted(() => {
  void loadDetail()
  void loadAuditJobs()
})

</script>

<template>
  <div class="page">
    <PageHeader
      :title="detail ? `${detail.version}` : '版本详情'"
      :description="detail ? `${detail.repo.name} · ${detail.repo.owner}/${detail.repo.repo}` : '查看原文与中文草稿/定稿对照，编辑定稿并完成审核。'"
      :back-to="backTarget"
      back-label="返回待审队列"
    >
      <template v-if="detail" #actions>
        <n-button
          v-if="detail.source_url"
          tag="a"
          :href="detail.source_url"
          target="_blank"
          rel="noopener noreferrer"
          secondary
          type="primary"
        >
          GitHub 发布页 ↗
        </n-button>
        <n-button :loading="refreshing" @click="refreshDetail">刷新</n-button>
        <n-button :loading="refetching" @click="handleRefetch">重新获取正文</n-button>
        <n-button type="primary" :disabled="!audit" @click="openApproveModal">通过</n-button>
        <n-button type="error" secondary :disabled="!audit" @click="openRejectModal">驳回</n-button>
        <n-button type="warning" secondary :loading="reauditing" @click="handleReaudit">
          {{ audit ? '重新审核' : '开始审核' }}
        </n-button>
        <n-button type="error" secondary :loading="deleting" @click="handleDelete">删除版本</n-button>
      </template>
    </PageHeader>

    <div v-if="loading && !detail" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载版本详情…</p>
    </div>

    <div v-else-if="error && !detail" class="empty-card">
      <n-empty :description="notFound ? '版本不存在或已被删除' : `加载版本详情失败：${error}`">
        <template #extra>
          <n-button @click="goBack">返回</n-button>
          <n-button v-if="!notFound" type="primary" @click="loadDetail()">重试</n-button>
        </template>
      </n-empty>
    </div>

    <template v-else-if="detail">
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
        刷新版本详情失败：{{ error }}
      </n-alert>

      <n-alert v-if="activeAuditJob" type="info" :bordered="false" class="mb-12" title="审核任务正在处理">
        任务 #{{ activeAuditJob.id }} 正在处理该版本（{{ auditJobStatusLabels[activeAuditJob.status] }}），已尝试
        {{ activeAuditJob.attempts }} 次。
        <template v-if="activeAuditJob.last_error">最近错误：{{ activeAuditJob.last_error }}</template>
      </n-alert>

      <n-alert v-if="audit?.high_risk" type="error" :bordered="false" title="高风险版本" class="mb-12">
        该版本被标记为高风险（破坏性变更 / 安全相关 / 重要变更）。批量通过会跳过它，请核对原文后单条人工确认。
      </n-alert>

      <n-alert v-if="!audit" type="warning" :bordered="false" title="尚未生成审核草稿" class="mb-12">
        该版本还没有审核记录，无法通过、驳回或编辑草稿。可点击右上角「开始审核」加入 LLM 审核队列（需要已配置 LLM 且该版本有原文正文）。
      </n-alert>

      <n-alert v-if="!detail.has_body" type="warning" :bordered="false" title="该版本缺少原文正文" class="mb-12">
        没有原文正文的版本不会被自动审核通过。系统会按设置自动重新获取（当前已自动重试
        {{ detail.refetch_attempts }} 次），超过次数后转入失败待审队列交由人工处理；也可以点击右上角
        「重新获取正文」立即重试。
      </n-alert>

      <n-card size="small" :bordered="true" class="mb-16">
        <div class="version-overview">
          <div class="version-overview-main">
            <div class="version-overview-head">
              <span class="version-number version-number--large">{{ detail.version }}</span>
              <audit-status-tag :status="audit?.status ?? null" size="medium" />
              <n-tag v-if="detail.is_prerelease" type="warning" size="small" :bordered="false">预发布</n-tag>
              <n-tag v-if="detail.is_baseline" type="default" size="small" :bordered="false">基线</n-tag>
              <confidence-tag v-if="audit?.confidence" :confidence="audit.confidence" />
              <risk-tags :flags="audit?.risk_flags" :high-risk="audit?.high_risk" show-none />
            </div>
            <div class="version-overview-meta muted small">
              <span>
                仓库：
                <router-link class="link" :to="{ name: 'repo-detail', params: { id: detail.repo.id } }">
                  {{ detail.repo.name }}
                </router-link>
                （{{ detail.repo.owner }}/{{ detail.repo.repo }}）
              </span>
              <span>发布时间：{{ formatDateTime(detail.published_at) }}</span>
              <span>抓取时间：{{ formatDateTime(detail.fetched_at) }}</span>
              <span>正文来源：{{ bodySourceLabel(detail.body_source) }}</span>
              <span v-if="detail.raw_hash" :title="detail.raw_hash">原文哈希：<code class="inline-code">{{ detail.raw_hash.slice(0, 12) }}…</code></span>
            </div>
          </div>
        </div>

        <n-alert
          v-if="audit?.error"
          type="error"
          :bordered="false"
          class="mt-12"
          :title="audit.failure_category ? `审核失败 · ${auditFailureCategoryLabel(audit.failure_category)}` : '审核失败'"
        >
          {{ audit.error }}
        </n-alert>
        <n-alert v-if="audit?.review_note" type="info" :bordered="false" class="mt-12" title="审核备注">
          {{ audit.review_note }}
        </n-alert>

        <div v-if="audit" class="audit-meta-grid">
          <div class="audit-meta-item">
            <span class="detail-label">模型 / 提示词</span>
            <span>{{ audit.model || '—' }} / {{ audit.prompt_version || '—' }}</span>
          </div>
          <div class="audit-meta-item">
            <span class="detail-label">Token 用量</span>
            <span>
              输入 {{ formatNumber(audit.tokens_in) }} · 输出 {{ formatNumber(audit.tokens_out) }} · 成本
              {{ formatCost(audit.cost_usd) }}
            </span>
          </div>
          <div class="audit-meta-item">
            <span class="detail-label">审核时间</span>
            <span>更新 {{ formatDateTime(audit.updated_at) }} · 复核 {{ formatDateTime(audit.reviewed_at) }}</span>
          </div>
          <div class="audit-meta-item">
            <span class="detail-label">状态 / 置信度</span>
            <span>
              <audit-status-tag :status="audit.status" />
              <confidence-tag v-if="audit.confidence" :confidence="audit.confidence" />
            </span>
          </div>
        </div>
      </n-card>

      <n-card v-if="audit" size="small" :bordered="true" class="mb-16" title="版本概要">
        <template #header-extra>
          <span class="muted small">{{ versionSummary ? 'AI 总结' : '尚未生成' }}</span>
        </template>
        <p v-if="versionSummary" class="version-summary">{{ versionSummary }}</p>
        <div v-else class="muted small">
          当前审核记录尚无版本概要；使用新版审核重新生成后会在此自动展示。
        </div>
      </n-card>

      <n-card v-if="detail.packages.length" size="small" :bordered="true" class="mb-16" title="安装包">
        <template #header-extra>
          <span class="muted small">{{ detail.packages.length }} 个</span>
        </template>
        <PackageLinks :packages="detail.packages" />
      </n-card>

      <n-card v-if="audit" size="small" :bordered="true" class="mb-16" title="结构化审核结果">
        <template #header-extra>
          <span class="muted small">
            {{ draftJson?.no_user_visible_changes ? '无明显用户可见变更' : `${auditItems.length} 条变更` }}
          </span>
        </template>
        <div v-if="!draftJson" class="muted">该审核记录没有结构化 JSON 数据（可能为人工编辑或历史数据）。</div>
        <template v-else>
          <n-alert v-if="draftJson.no_user_visible_changes" type="info" :bordered="false" class="mb-12">
            模型判断：该版本无明显用户可见变更。若左侧原文明显包含多条功能/修复条目，可能是旧版提示词、
            条目末尾的 @用户名 或长文本截断导致的误判，请点击「重新审核」应用新版提示词。
          </n-alert>
          <n-empty v-if="auditItems.length === 0 && !draftJson.no_user_visible_changes" description="没有结构化变更条目" size="small" />
          <div v-else class="audit-items">
            <div v-for="(item, index) in auditItems" :key="index" class="audit-item">
              <div class="audit-item-head">
                <n-tag size="small" type="info" :bordered="false">{{ item.category || '其他' }}</n-tag>
                <span class="audit-item-text">{{ item.text_zh || '（无描述）' }}</span>
              </div>
              <div v-if="item.evidence" class="audit-item-evidence">
                <span class="detail-label">证据</span>
                <span>{{ item.evidence }}</span>
              </div>
            </div>
          </div>
          <p v-if="draftJson.notes" class="audit-notes"><span class="detail-label">模型备注</span>{{ draftJson.notes }}</p>
        </template>
      </n-card>

      <n-card size="small" :bordered="true">
        <template #header>
          <span>原文与中文内容对照</span>
        </template>
        <template #header-extra>
          <div class="compare-tools">
            <n-radio-group v-model:value="layoutMode" size="small">
              <n-radio-button value="side">并排</n-radio-button>
              <n-radio-button value="stack">上下</n-radio-button>
            </n-radio-group>
          </div>
        </template>

        <div class="compare-grid" :class="{ 'compare-grid--stack': layoutMode === 'stack' }">
          <section class="compare-pane">
            <div class="pane-head">
              <div class="pane-title">原文</div>
              <div class="pane-tools muted small">
                <span>{{ bodySourceLabel(detail.body_source) }} · {{ formatNumber(rawBodyLength) }} 字符</span>
              </div>
            </div>
            <div class="compare-pane-body">
              <MarkdownView
                :source="detail.raw_body"
                empty-text="该版本没有原文正文（例如 tag-only 版本或 CHANGELOG 中缺失对应段落）"
              />
            </div>
          </section>

          <section class="compare-pane">
            <div class="pane-head">
              <div class="pane-title">中文内容</div>
              <div class="pane-tools">
                <n-radio-group
                  :value="contentTab"
                  size="small"
                  @update:value="handleContentTabChange"
                >
                  <n-radio-button value="draft">草稿</n-radio-button>
                  <n-radio-button value="final">定稿</n-radio-button>
                </n-radio-group>
                <template v-if="contentTab === 'draft'">
                  <n-button v-if="!draftEditing" size="small" :disabled="!audit" @click="startDraftEdit">编辑草稿</n-button>
                  <template v-else>
                    <n-button size="small" :disabled="savingDraft" @click="cancelDraftEdit">取消</n-button>
                    <n-button size="small" type="primary" :loading="savingDraft" @click="saveDraft">保存草稿</n-button>
                  </template>
                </template>
                <template v-else>
                  <n-button v-if="!finalEditing" size="small" :disabled="!audit" @click="startFinalEdit">编辑定稿</n-button>
                  <template v-else>
                    <n-button size="small" :disabled="savingFinal" @click="cancelFinalEdit">取消</n-button>
                    <n-button size="small" type="primary" :loading="savingFinal" @click="saveFinal">保存定稿</n-button>
                  </template>
                </template>
              </div>
            </div>
            <div class="compare-pane-body">
              <template v-if="contentTab === 'draft'">
                <template v-if="draftEditing">
                  <n-alert v-if="draftDirty" type="warning" :bordered="false" class="mb-8">草稿有未保存的修改，保存后生效。</n-alert>
                  <n-input
                    v-model:value="draftDraft"
                    type="textarea"
                    placeholder="草稿 Markdown 内容…"
                    :autosize="{ minRows: 14, maxRows: 40 }"
                    :disabled="savingDraft"
                    class="editor-textarea"
                  />
                </template>
                <MarkdownView
                  v-else
                  :source="audit?.draft_md"
                  :empty-text="audit ? '暂无草稿内容' : '尚未生成审核草稿'"
                />
              </template>
              <template v-else>
                <template v-if="finalEditing">
                  <n-alert v-if="finalDirty" type="warning" :bordered="false" class="mb-8">定稿有未保存的修改，保存后生效。</n-alert>
                  <n-input
                    v-model:value="finalDraft"
                    type="textarea"
                    placeholder="定稿 Markdown 内容…"
                    :autosize="{ minRows: 14, maxRows: 40 }"
                    :disabled="savingFinal"
                    class="editor-textarea"
                  />
                </template>
                <template v-else-if="audit?.final_md">
                  <MarkdownView :source="audit.final_md" />
                </template>
                <template v-else-if="audit?.draft_md">
                  <n-alert type="info" :bordered="false" class="mb-8">
                    尚未保存独立定稿，以下为草稿预览；通过时默认使用草稿，也可以在通过弹窗中编辑定稿。
                  </n-alert>
                  <MarkdownView :source="audit.draft_md" />
                </template>
                <MarkdownView v-else source="" :empty-text="audit ? '暂无定稿或草稿内容' : '尚未生成审核草稿'" />
              </template>
            </div>
          </section>
        </div>
      </n-card>

      <n-card size="small" :bordered="true" class="mt-16">
        <template #header>
          <span>审核任务记录</span>
          <span class="muted small">（最近 {{ auditJobs.length }} 条）</span>
        </template>
        <template #header-extra>
          <n-button size="small" :loading="auditJobsLoading" @click="loadAuditJobs(true)">刷新任务</n-button>
        </template>
        <n-alert v-if="auditJobsError" type="warning" :bordered="false" class="mb-12">
          加载审核任务失败：{{ auditJobsError }}
        </n-alert>
        <div v-if="auditJobsLoading && auditJobs.length === 0" class="center-state center-state--small">
          <n-spin size="small" />
          <span class="muted">正在加载审核任务…</span>
        </div>
        <AuditJobTable v-else :jobs="auditJobs" :show-repo="false" empty-text="暂无审核任务记录" />
      </n-card>
    </template>

    <n-modal
      v-model:show="approveModalVisible"
      preset="card"
      title="通过审核"
      class="form-modal"
      :mask-closable="!approving"
      :closable="!approving"
    >
      <n-alert v-if="audit?.high_risk" type="error" :bordered="false" class="mb-12">
        高风险版本：请确认已人工核对原文与草稿；批量通过会跳过此类版本。
      </n-alert>
      <p class="mb-12">
        通过后该版本会进入仓库 changelog 与日报。可以直接确认；也可以在下方修改定稿内容（将随通过请求一并保存）。留空则沿用当前定稿或草稿。
      </p>
      <n-input
        v-model:value="approveFinalInput"
        type="textarea"
        placeholder="定稿 Markdown（可选）"
        :autosize="{ minRows: 10, maxRows: 28 }"
        :disabled="approving"
        class="editor-textarea"
      />
      <template #footer>
        <div class="modal-footer">
          <n-button :disabled="approving" @click="approveModalVisible = false">取消</n-button>
          <n-button type="primary" :loading="approving" @click="submitApprove">确认通过</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="rejectModalVisible"
      preset="card"
      title="驳回版本"
      class="form-modal form-modal--small"
      :mask-closable="!rejecting"
      :closable="!rejecting"
    >
      <p class="mb-12">驳回后可填写备注说明原因（可选），备注会保存到审核记录中。</p>
      <n-input
        v-model:value="rejectNoteInput"
        type="textarea"
        placeholder="驳回原因（可选），例如：摘要遗漏关键变更 / 与原文不符"
        :autosize="{ minRows: 3, maxRows: 8 }"
        :disabled="rejecting"
      />
      <template #footer>
        <div class="modal-footer">
          <n-button :disabled="rejecting" @click="rejectModalVisible = false">取消</n-button>
          <n-button type="error" :loading="rejecting" @click="submitReject">确认驳回</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>
