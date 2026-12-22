<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NInput,
  NPagination,
  NSelect,
  NSpin,
  NTag,
} from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import AuditStatusTag from '../components/AuditStatusTag.vue'
import ConfidenceTag from '../components/ConfidenceTag.vue'
import PackageLinks from '../components/PackageLinks.vue'
import RiskTags from '../components/RiskTags.vue'
import RunTable from '../components/RunTable.vue'
import { isApiError } from '../api/client'
import { reposApi } from '../api/endpoints'
import type { RepoDetail, VersionFilterStatus, VersionListItem } from '../api/types'
import { useNow } from '../composables/useNow'
import { confirmAction, errorText, notifyError, notifyInfo, notifySuccess } from '../utils/feedback'
import { formatDateTime, formatNumber, formatRelative } from '../utils/format'
import { goBackOr } from '../utils/navigation'
import {
  bodySourceLabel,
  channelLabels,
  proxyModeLabels,
  sourceStrategyLabels,
  versionFilterOptions,
} from '../utils/labels'

const route = useRoute()
const router = useRouter()
const now = useNow(30_000)

const repoId = computed(() => Number(route.params.id))

function resolveInitialVersionStatus(): VersionFilterStatus {
  const raw = route.query.status
  if (typeof raw === 'string' && versionFilterOptions.some((option) => option.value === raw)) {
    return raw as VersionFilterStatus
  }
  return 'all'
}

function resolveInitialVersionPage(): number {
  const raw = route.query.page
  if (typeof raw === 'string' && /^\d+$/.test(raw) && Number(raw) > 0) return Number(raw)
  return 1
}

function resolveInitialVersionPageSize(): number {
  const raw = route.query.page_size
  if (raw === '10' || raw === '20' || raw === '50') return Number(raw)
  return 20
}

function resolveInitialVersionQ(): string {
  const raw = route.query.q
  return typeof raw === 'string' ? raw : ''
}

function syncVersionQuery(): void {
  const query: Record<string, string> = {}
  if (statusFilter.value !== 'all') query.status = statusFilter.value
  if (appliedQ.value) query.q = appliedQ.value
  if (page.value > 1) query.page = String(page.value)
  if (pageSize.value !== 20) query.page_size = String(pageSize.value)
  void router.replace({ name: 'repo-detail', params: { id: repoId.value }, query })
}

const repo = ref<RepoDetail | null>(null)
const loading = ref(true)
const refreshing = ref(false)
const detailError = ref('')
const notFound = ref(false)

const versions = ref<VersionListItem[]>([])
const versionsLoading = ref(true)
const versionsError = ref('')
const total = ref(0)
const page = ref(resolveInitialVersionPage())
const pageSize = ref(resolveInitialVersionPageSize())
const statusFilter = ref<VersionFilterStatus>(resolveInitialVersionStatus())
const qInput = ref(resolveInitialVersionQ())
const appliedQ = ref(resolveInitialVersionQ())

const checking = ref(false)
const backfilling = ref(false)
const downloading = ref(false)
const showAboutOriginal = ref(false)
const aboutHomepage = computed(() => {
  const value = repo.value?.about?.homepage?.trim() ?? ''
  return /^https?:\/\//i.test(value) ? value : ''
})

async function loadDetail(silent = false): Promise<void> {
  const id = repoId.value
  if (!Number.isFinite(id) || id <= 0) {
    detailError.value = '无效的仓库 ID'
    notFound.value = true
    loading.value = false
    return
  }
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  try {
    const result = await reposApi.get(id)
    if (id !== repoId.value) return
    repo.value = result
    detailError.value = ''
    notFound.value = false
  } catch (caught) {
    if (id !== repoId.value) return
    detailError.value = errorText(caught)
    notFound.value = isApiError(caught) && caught.status === 404
  } finally {
    if (id === repoId.value) {
      loading.value = false
      refreshing.value = false
    }
  }
}

async function loadVersions(silent = false): Promise<void> {
  const id = repoId.value
  if (!Number.isFinite(id) || id <= 0) {
    versionsLoading.value = false
    return
  }
  if (!silent) versionsLoading.value = true
  versionsError.value = ''
  const requestedPage = page.value
  try {
    const response = await reposApi.versions(id, {
      page: page.value,
      page_size: pageSize.value,
      status: statusFilter.value,
      q: appliedQ.value || undefined,
    })
    if (id !== repoId.value) return
    versions.value = response.items
    total.value = response.total
    if (response.items.length === 0 && page.value > 1 && response.total > 0) {
      page.value = Math.max(1, Math.ceil(response.total / pageSize.value))
      await loadVersions(true)
    }
    if (page.value !== requestedPage) syncVersionQuery()
  } catch (caught) {
    if (id !== repoId.value) return
    versionsError.value = errorText(caught)
  } finally {
    versionsLoading.value = false
  }
}

function applyFilters(): void {
  appliedQ.value = qInput.value.trim()
  page.value = 1
  syncVersionQuery()
  void loadVersions()
}

function clearSearch(): void {
  qInput.value = ''
  appliedQ.value = ''
  page.value = 1
  syncVersionQuery()
  void loadVersions()
}

function handleStatusChange(value: VersionFilterStatus): void {
  statusFilter.value = value
  page.value = 1
  syncVersionQuery()
  void loadVersions()
}

function handlePageChange(nextPage: number): void {
  page.value = nextPage
  syncVersionQuery()
  void loadVersions()
}

function handlePageSizeChange(nextSize: number): void {
  pageSize.value = nextSize
  page.value = 1
  syncVersionQuery()
  void loadVersions()
}

async function refreshAll(): Promise<void> {
  await Promise.all([loadDetail(true), loadVersions(true)])
}

async function handleCheck(): Promise<void> {
  if (checking.value || !repo.value) return
  checking.value = true
  try {
    const result = await reposApi.check(repo.value.id)
    if (result.enqueued) {
      notifySuccess(`已加入检查队列（任务 #${result.job_id}）`)
    } else {
      notifyInfo(`已有进行中的检查任务（#${result.job_id}${result.status ? `，状态 ${result.status}` : ''}）`)
    }
    await loadDetail(true)
    await loadVersions(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    checking.value = false
  }
}

async function handleBackfill(): Promise<void> {
  if (backfilling.value || !repo.value) return
  const confirmed = await confirmAction({
    title: '彻底重新获取版本正文与补审',
    content:
      '将重新抓取并补全该仓库已存在版本的正文/时间/URL，重置缺失正文版本的自动重试计数，并为可审核版本补队审核。该操作需要 TOTP 二次验证。',
    positiveText: '开始重新获取',
    negativeText: '取消',
    type: 'warning',
  })
  if (!confirmed) return
  backfilling.value = true
  try {
    const result = await reposApi.backfill(repo.value.id)
    if (result.enqueued) {
      notifySuccess(`重新获取任务已入队（任务 #${result.job_id}）`)
    } else {
      notifyInfo(`已有进行中的抓取任务（#${result.job_id}${result.status ? `，状态 ${result.status}` : ''}）`)
    }
    await loadDetail(true)
  } catch (caught) {
    notifyError(caught)
  } finally {
    backfilling.value = false
  }
}

async function handleDownloadChangelog(): Promise<void> {
  if (!repo.value) return
  downloading.value = true
  try {
    const fallback = `${repo.value.owner}-${repo.value.repo}-changelog.md`
    const filename = await reposApi.downloadChangelog(repo.value.id, fallback)
    notifySuccess(`已开始下载 changelog：${filename}`)
  } catch (caught) {
    notifyError(caught)
  } finally {
    downloading.value = false
  }
}

function goVersion(versionId: number): void {
  void router.push({ name: 'version-detail', params: { id: versionId } })
}

function reloadForRoute(): void {
  page.value = 1
  statusFilter.value = 'all'
  qInput.value = ''
  appliedQ.value = ''
  syncVersionQuery()
  repo.value = null
  versions.value = []
  void loadDetail()
  void loadVersions()
}

watch(
  () => route.params.id,
  () => {
    if (route.name === 'repo-detail') reloadForRoute()
  },
)

onMounted(() => {
  void loadDetail()
  void loadVersions()
})
</script>

<template>
  <div class="page">
    <PageHeader
      :title="repo?.name ?? '仓库详情'"
      :description="repo ? `${repo.owner}/${repo.repo} · ${repo.url}` : '查看仓库配置、版本时间线与运行记录。'"
      :back-to="{ name: 'repos' }"
      back-label="返回仓库列表"
    >
      <template v-if="repo" #actions>
        <n-button :loading="checking" @click="handleCheck">立即检查</n-button>
        <n-button :loading="backfilling" @click="handleBackfill">彻底重新获取（需二次验证）</n-button>
        <n-button :loading="downloading" @click="handleDownloadChangelog">下载 Changelog</n-button>
        <n-button :loading="refreshing" @click="refreshAll">刷新</n-button>
      </template>
    </PageHeader>

    <div v-if="loading && !repo" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载仓库信息…</p>
    </div>

    <div v-else-if="detailError && !repo" class="empty-card">
      <n-empty :description="notFound ? '仓库不存在或已被删除' : `加载仓库信息失败：${detailError}`">
        <template #extra>
          <n-button @click="goBackOr(router, { name: 'repos' })">返回</n-button>
          <n-button v-if="!notFound" type="primary" @click="loadDetail()">重试</n-button>
        </template>
      </n-empty>
    </div>

    <template v-else-if="repo">
      <n-alert v-if="detailError" type="warning" :bordered="false" class="mb-16">
        刷新仓库信息失败：{{ detailError }}
      </n-alert>

      <div class="overview-grid">
        <n-card title="配置摘要" size="small" :bordered="true">
          <div class="info-list">
            <div class="info-row">
              <span class="info-label">状态</span>
              <span class="info-value tag-group">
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
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">仓库地址</span>
              <span class="info-value">
                <a class="link" :href="repo.url" target="_blank" rel="noopener noreferrer">{{ repo.url }}</a>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">渠道 / 来源策略</span>
              <span class="info-value">
                {{ channelLabels[repo.channel] }} / {{ sourceStrategyLabels[repo.source_strategy] }}
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">检查间隔</span>
              <span class="info-value">
                {{ repo.effective_interval_minutes }} 分钟
                <span class="muted">（{{ repo.interval_minutes === null ? '跟随全局' : `仓库覆盖值 ${repo.interval_minutes}` }}）</span>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">首次抓取基线</span>
              <span class="info-value">
                {{ repo.effective_baseline_entries }} 个版本
                <span class="muted">（{{ repo.baseline_entries === null ? '跟随全局' : `仓库覆盖值 ${repo.baseline_entries}` }}）</span>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">代理模式</span>
              <span class="info-value">{{ proxyModeLabels[repo.proxy_mode] }}</span>
            </div>
            <div class="info-row">
              <span class="info-label">创建 / 更新</span>
              <span class="info-value">{{ formatDateTime(repo.created_at) }} / {{ formatDateTime(repo.updated_at) }}</span>
            </div>
          </div>
        </n-card>

        <n-card title="运行状态与统计" size="small" :bordered="true">
          <div class="info-list">
            <div class="info-row">
              <span class="info-label">最近版本</span>
              <span class="info-value">
                {{ repo.last_version || '—' }}
                <template v-if="repo.latest_release">
                  <n-tag v-if="repo.latest_release.is_prerelease" type="warning" size="small" :bordered="false">预发布</n-tag>
                  <span class="muted"> · {{ formatDateTime(repo.latest_release.published_at) }}</span>
                </template>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">上次检查 / 上次成功</span>
              <span class="info-value">{{ formatDateTime(repo.last_checked_at) }} / {{ formatDateTime(repo.last_success_at) }}</span>
            </div>
            <div class="info-row">
              <span class="info-label">下次检查</span>
              <span class="info-value">
                <template v-if="repo.next_check_at">
                  {{ formatDateTime(repo.next_check_at) }}（{{ formatRelative(repo.next_check_at, now) }}）
                </template>
                <template v-else>—</template>
              </span>
            </div>
          </div>

          <div class="stats-chips">
            <div class="stat-chip"><span class="stat-chip-label">版本总数</span><span class="stat-chip-value">{{ formatNumber(repo.stats.releases) }}</span></div>
            <div class="stat-chip"><span class="stat-chip-label">已通过</span><span class="stat-chip-value text-success">{{ formatNumber(repo.stats.approved) }}</span></div>
            <div class="stat-chip"><span class="stat-chip-label">待审</span><span class="stat-chip-value text-info">{{ formatNumber(repo.stats.draft) }}</span></div>
            <div class="stat-chip"><span class="stat-chip-label">审核失败</span><span class="stat-chip-value text-danger">{{ formatNumber(repo.stats.failed) }}</span></div>
            <div class="stat-chip"><span class="stat-chip-label">已驳回</span><span class="stat-chip-value">{{ formatNumber(repo.stats.rejected) }}</span></div>
            <div class="stat-chip"><span class="stat-chip-label">未审核</span><span class="stat-chip-value">{{ formatNumber(repo.stats.no_audit) }}</span></div>
          </div>

          <n-alert v-if="repo.last_error" type="error" :bordered="false" class="mt-12">
            最近错误：{{ repo.last_error }}
          </n-alert>
        </n-card>
      </div>

      <div class="repo-extra-stack mt-16">
        <n-card title="GitHub 简介" size="small" :bordered="true">
          <template #header-extra>
            <a class="link small" :href="repo.url" target="_blank" rel="noopener noreferrer">GitHub ↗</a>
          </template>
          <template v-if="repo.about">
            <div class="about-description-head">
              <p class="about-description">{{ repo.about.description || '暂无简介' }}</p>
              <n-tag v-if="repo.about.translated" size="small" type="success" :bordered="false">
                中文翻译
              </n-tag>
            </div>
            <div
              v-if="repo.about.translated && repo.about.description_original && repo.about.description_original !== repo.about.description"
              class="about-original"
            >
              <n-button size="tiny" quaternary @click="showAboutOriginal = !showAboutOriginal">
                {{ showAboutOriginal ? '收起原文' : '查看原文' }}
              </n-button>
              <p v-if="showAboutOriginal" class="muted small">{{ repo.about.description_original }}</p>
            </div>
            <div v-if="aboutHomepage" class="about-row">
              <span class="detail-label">主页</span>
              <a class="link" :href="aboutHomepage" target="_blank" rel="noopener noreferrer">{{ aboutHomepage }}</a>
            </div>
            <div v-if="repo.about.topics.length" class="about-topics">
              <n-tag v-for="topic in repo.about.topics" :key="topic" size="small" :bordered="false" type="info">
                {{ topic }}
              </n-tag>
            </div>
            <div class="about-meta muted small">
              <span v-if="repo.about.language">语言：{{ repo.about.language }}</span>
              <span>Star {{ formatNumber(repo.about.stars) }}</span>
              <span>Fork {{ formatNumber(repo.about.forks) }}</span>
              <span v-if="repo.about.license">许可证：{{ repo.about.license }}</span>
              <n-tag v-if="repo.about.archived" size="small" type="warning" :bordered="false">已归档</n-tag>
              <span v-if="repo.about.translated_at">翻译时间：{{ formatDateTime(repo.about.translated_at) }}</span>
            </div>
          </template>
          <div v-else class="muted small">GitHub 简介尚未抓取；下次检查后会自动更新。</div>
        </n-card>

        <n-card title="最新安装包" size="small" :bordered="true">
          <template #header-extra>
            <router-link
              v-if="repo.latest_packages"
              class="link small"
              :to="{ name: 'version-detail', params: { id: repo.latest_packages.release_id } }"
            >
              {{ repo.latest_packages.version }} →
            </router-link>
          </template>
          <template v-if="repo.latest_packages">
            <div class="muted small mb-8">
              来自最新一个有匹配安装包的版本 · {{ formatDateTime(repo.latest_packages.published_at) }}
            </div>
            <PackageLinks :packages="repo.latest_packages.packages" />
          </template>
          <div v-else class="muted small">最新版本没有匹配的安装包。</div>
        </n-card>
      </div>

      <n-card size="small" :bordered="true" class="mt-16">
        <template #header>
          <span>版本时间线</span>
          <span class="muted small">（共 {{ formatNumber(total) }} 个）</span>
        </template>
        <template #header-extra>
          <div style="display: flex; gap: 8px; align-items: center">
            <n-button size="small" :loading="backfilling" @click="handleBackfill">彻底重新获取</n-button>
            <span class="muted small">按发布时间倒序</span>
          </div>
        </template>

        <div class="filter-bar">
          <n-select
            :value="statusFilter"
            :options="versionFilterOptions"
            class="filter-select"
            @update:value="handleStatusChange"
          />
          <div class="filter-search">
            <n-input
              v-model:value="qInput"
              placeholder="搜索版本号 / 标题 / 原文"
              clearable
              @keyup.enter="applyFilters"
              @update:value="(value: string) => { if (!value) clearSearch() }"
            />
            <n-button type="primary" secondary @click="applyFilters">查询</n-button>
          </div>
        </div>

        <div v-if="versionsLoading" class="center-state center-state--small">
          <n-spin size="small" />
          <span class="muted">正在加载版本…</span>
        </div>

        <n-alert v-else-if="versionsError" type="error" :bordered="false">
          加载版本列表失败：{{ versionsError }}
          <div class="alert-actions">
        <n-button size="small" @click="loadVersions()">重试</n-button>
      </div>
        </n-alert>

        <n-empty v-else-if="versions.length === 0" description="没有符合条件的版本" class="empty-inline" />

        <template v-else>
          <div class="version-list">
            <article
              v-for="item in versions"
              :key="item.id"
              class="version-item"
              role="link"
              tabindex="0"
              @click="goVersion(item.id)"
              @keyup.enter="goVersion(item.id)"
            >
              <div class="version-item-main">
                <div class="version-item-head">
                  <span class="version-number">{{ item.version }}</span>
                  <audit-status-tag :status="item.audit?.status ?? null" />
                  <n-tag v-if="item.is_prerelease" type="warning" size="small" :bordered="false">预发布</n-tag>
                  <n-tag v-if="item.is_baseline" type="default" size="small" :bordered="false">基线</n-tag>
                  <n-tag v-if="!item.has_body" type="warning" size="small" :bordered="false">无正文</n-tag>
                  <confidence-tag v-if="item.audit?.confidence" :confidence="item.audit.confidence" />
                  <risk-tags
                    v-if="item.audit"
                    :flags="item.audit.risk_flags"
                    :high-risk="item.audit.high_risk"
                  />
                </div>
                <div class="version-item-meta muted small">
                  <span>发布时间：{{ formatDateTime(item.published_at) }}</span>
                  <span>抓取时间：{{ formatDateTime(item.fetched_at) }}</span>
                  <span>正文来源：{{ bodySourceLabel(item.body_source) }}</span>
                </div>
                <p v-if="item.summary" class="version-item-summary">
                  <span class="version-item-summary-label">版本概要</span>{{ item.summary }}
                </p>
              </div>
              <div class="version-item-side">
                <a
                  v-if="item.source_url"
                  class="link small"
                  :href="item.source_url"
                  target="_blank"
                  rel="noopener noreferrer"
                  @click.stop
                >
                  发布页 ↗
                </a>
                <span class="version-item-arrow">查看详情 →</span>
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
      </n-card>

      <n-card title="最近运行" size="small" :bordered="true" class="mt-16">
        <RunTable :runs="repo.recent_runs" :show-repo="false" expandable empty-text="暂无运行记录" />
      </n-card>
    </template>
  </div>
</template>

<style scoped>
.repo-extra-stack {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.about-description {
  margin: 0;
  line-height: 1.65;
  white-space: pre-wrap;
}
.about-description-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 10px;
}
.about-original {
  margin: -4px 0 10px;
}
.about-original p {
  margin: 4px 0 0;
  line-height: 1.6;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.about-row {
  display: flex;
  gap: 8px;
  align-items: baseline;
  margin-bottom: 8px;
  overflow-wrap: anywhere;
}
.about-topics {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 10px;
}
.about-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
</style>
