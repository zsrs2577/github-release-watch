<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  NAlert,
  NButton,
  NDatePicker,
  NEmpty,
  NInput,
  NIcon,
  NPagination,
  NSelect,
  NSpin,
} from 'naive-ui'
import { SearchOutline } from '@vicons/ionicons5'
import PageHeader from '../components/PageHeader.vue'
import AuditStatusTag from '../components/AuditStatusTag.vue'
import { reposApi, searchApi } from '../api/endpoints'
import type { RepoSummary, SearchItem } from '../api/types'
import { errorText, notifyWarning } from '../utils/feedback'
import { formatDateTime, formatNumber } from '../utils/format'

interface SearchBase {
  q: string
  repo_id?: number
  date_from?: string
  date_to?: string
}

const repos = ref<RepoSummary[]>([])
const qInput = ref('')
const repoFilter = ref(0)
const dateFrom = ref<string | null>(null)
const dateTo = ref<string | null>(null)

const lastQuery = ref<SearchBase | null>(null)
const items = ref<SearchItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const error = ref('')

const repoOptions = computed(() => [
  { label: '全部仓库', value: 0 },
  ...repos.value.map((repo) => ({ label: repo.name, value: repo.id })),
])

const highlightTerms = computed(() =>
  (lastQuery.value?.q ?? '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 8),
)

const highlightRegex = computed<RegExp | null>(() => {
  const terms = highlightTerms.value
  if (terms.length === 0) return null
  try {
    const escaped = terms.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    return new RegExp(`(${escaped.join('|')})`, 'i')
  } catch {
    return null
  }
})

function snippetSegments(text: string): { text: string; match: boolean }[] {
  const regex = highlightRegex.value
  if (!regex) return [{ text, match: false }]
  const parts = text.split(regex).filter((part) => part !== '')
  return parts.map((part) => ({ text: part, match: regex.test(part) }))
}

async function loadRepos(): Promise<void> {
  try {
    const response = await reposApi.list()
    repos.value = response.items
  } catch {
    repos.value = []
  }
}

function resetFilters(): void {
  qInput.value = ''
  repoFilter.value = 0
  dateFrom.value = null
  dateTo.value = null
  lastQuery.value = null
  items.value = []
  total.value = 0
  page.value = 1
  error.value = ''
}

async function executeSearch(pageArg: number): Promise<void> {
  const base = lastQuery.value
  if (!base) return
  loading.value = true
  error.value = ''
  try {
    const response = await searchApi.search({
      ...base,
      page: pageArg,
      page_size: pageSize.value,
    })
    items.value = response.items
    total.value = response.total
    page.value = response.page || pageArg
    if (response.items.length === 0 && pageArg > 1 && response.total > 0) {
      const lastPage = Math.max(1, Math.ceil(response.total / pageSize.value))
      if (lastPage !== pageArg) {
        await executeSearch(lastPage)
      }
    }
  } catch (caught) {
    error.value = errorText(caught)
  } finally {
    loading.value = false
  }
}

function handleSubmit(): void {
  const q = qInput.value.trim()
  if (!q) {
    notifyWarning('请输入搜索关键词')
    return
  }
  if (q.length > 200) {
    notifyWarning('搜索关键词不能超过 200 个字符')
    return
  }
  if (dateFrom.value && dateTo.value && dateFrom.value > dateTo.value) {
    notifyWarning('开始日期不能晚于结束日期')
    return
  }
  lastQuery.value = {
    q,
    repo_id: repoFilter.value > 0 ? repoFilter.value : undefined,
    date_from: dateFrom.value || undefined,
    date_to: dateTo.value || undefined,
  }
  page.value = 1
  void executeSearch(1)
}

function handlePageChange(nextPage: number): void {
  if (!lastQuery.value) return
  void executeSearch(nextPage)
}

function handlePageSizeChange(nextSize: number): void {
  pageSize.value = nextSize
  if (!lastQuery.value) return
  page.value = 1
  void executeSearch(1)
}

onMounted(() => {
  void loadRepos()
})
</script>

<template>
  <div class="page">
    <PageHeader
      title="搜索"
      description="全文搜索仓库名、版本号、原文、草稿与定稿内容，可按仓库与日期范围筛选。"
    />

    <div class="search-panel">
      <div class="search-main-row">
        <n-input
          v-model:value="qInput"
          size="large"
          placeholder="输入关键词，搜索版本号、标题、原文、草稿或定稿（必填，最多 200 字符）"
          maxlength="200"
          clearable
          @keyup.enter="handleSubmit"
        >
          <template #prefix>
            <n-icon><SearchOutline /></n-icon>
          </template>
        </n-input>
        <n-button type="primary" size="large" :loading="loading" @click="handleSubmit">搜索</n-button>
      </div>

      <div class="search-filter-row">
        <div class="search-filter-item">
          <span class="search-filter-label">仓库</span>
          <n-select v-model:value="repoFilter" :options="repoOptions" class="search-repo-select" />
        </div>
        <div class="search-filter-item">
          <span class="search-filter-label">日期范围</span>
          <n-date-picker
            :formatted-value="dateFrom"
            type="date"
            value-format="yyyy-MM-dd"
            placeholder="开始日期"
            clearable
            :first-day-of-week="1"
            @update:formatted-value="(value) => (dateFrom = typeof value === 'string' && value ? value : null)"
          />
          <span class="muted">至</span>
          <n-date-picker
            :formatted-value="dateTo"
            type="date"
            value-format="yyyy-MM-dd"
            placeholder="结束日期"
            clearable
            :first-day-of-week="1"
            @update:formatted-value="(value) => (dateTo = typeof value === 'string' && value ? value : null)"
          />
        </div>
        <n-button quaternary @click="resetFilters">重置条件</n-button>
      </div>
      <p class="search-hint muted small">日期按站点设置的时区解释，包含起止日期；全文搜索会安全转义输入，不会把原始语法暴露给 FTS。</p>
    </div>

    <div v-if="!lastQuery" class="empty-card">
      <n-empty description="输入关键词开始搜索">
        <template #extra>
          <p class="muted">例如搜索版本号「v1.2.0」、功能关键词「修复」或仓库名。</p>
        </template>
      </n-empty>
    </div>

    <template v-else>
      <p class="list-summary muted">
        关键词「{{ lastQuery.q }}」共找到 {{ formatNumber(total) }} 条结果
      </p>

      <div v-if="loading" class="center-state">
        <n-spin size="medium" />
        <p class="muted">正在搜索…</p>
      </div>

      <n-alert v-else-if="error && items.length === 0" type="error" :bordered="false" title="搜索失败">
        {{ error }}
        <div class="alert-actions">
        <n-button size="small" @click="executeSearch(page)">重试</n-button>
      </div>
      </n-alert>

      <template v-else>
        <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
          搜索请求失败：{{ error }}（当前展示上次结果）
        </n-alert>

        <div v-if="items.length === 0" class="empty-card">
          <n-empty description="未找到匹配的版本">
            <template #extra>
              <p class="muted">可以尝试缩短关键词、去掉日期限制或切换仓库范围。</p>
            </template>
          </n-empty>
        </div>

        <template v-else>
          <div class="search-results">
            <article v-for="item in items" :key="item.release_id" class="search-result">
              <div class="search-result-head">
                <div class="search-result-title">
                  <router-link class="link-strong version-number" :to="{ name: 'version-detail', params: { id: item.release_id } }">
                    {{ item.version }}
                  </router-link>
                  <router-link class="link" :to="{ name: 'repo-detail', params: { id: item.repo_id } }">
                    {{ item.repo_name }}
                  </router-link>
                  <audit-status-tag :status="item.audit_status" />
                </div>
                <div class="search-result-side muted small">
                  <span>发布时间：{{ formatDateTime(item.published_at) }}</span>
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
              </div>
              <p class="search-snippet">
                <template v-for="(segment, index) in snippetSegments(item.snippet)" :key="index">
                  <mark v-if="segment.match">{{ segment.text }}</mark>
                  <template v-else>{{ segment.text }}</template>
                </template>
              </p>
              <div class="search-result-foot">
                <router-link class="link small" :to="{ name: 'version-detail', params: { id: item.release_id } }">
                  查看版本详情 →
                </router-link>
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
    </template>
  </div>
</template>
