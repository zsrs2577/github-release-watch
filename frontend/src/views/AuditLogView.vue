<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NAlert, NButton, NInput, NSelect, NSpin, NTag } from 'naive-ui'
import PageHeader from '../components/PageHeader.vue'
import { auditLogApi } from '../api/endpoints'
import type { AuditLogItem, AuditLogResult } from '../api/types'
import { errorText } from '../utils/feedback'
import { formatDateTime, formatNumber, prettyJson } from '../utils/format'
import { auditLogResultLabels } from '../utils/labels'

const logs = ref<AuditLogItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')

const actionInput = ref('')
const appliedAction = ref('')
const resultFilter = ref<AuditLogResult | ''>('')
const expandedId = ref<number | null>(null)

const resultOptions = [
  { label: '全部结果', value: '' },
  { label: '成功（success）', value: 'success' },
  { label: '失败（failure）', value: 'failure' },
]

const hasFilters = computed(() => Boolean(appliedAction.value || resultFilter.value))

async function load(silent = false): Promise<void> {
  if (!silent) loading.value = true
  if (silent) refreshing.value = true
  error.value = ''
  try {
    const response = await auditLogApi.list({
      page: page.value,
      page_size: pageSize.value,
      action: appliedAction.value || undefined,
      result: resultFilter.value || undefined,
    })
    logs.value = response.items
    total.value = response.total
    if (response.items.length === 0 && page.value > 1 && response.total > 0) {
      page.value = Math.max(1, Math.ceil(response.total / pageSize.value))
      await load(true)
    }
  } catch (caught) {
    error.value = errorText(caught)
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

function applyFilters(): void {
  appliedAction.value = actionInput.value.trim()
  page.value = 1
  expandedId.value = null
  void load()
}

function resetFilters(): void {
  const hadResultFilter = resultFilter.value !== ''
  actionInput.value = ''
  appliedAction.value = ''
  resultFilter.value = ''
  page.value = 1
  expandedId.value = null
  // resultFilter 变化会触发 watch 重新加载；未变化时手动加载一次。
  if (!hadResultFilter) void load()
}

function handlePageChange(nextPage: number): void {
  page.value = nextPage
  expandedId.value = null
  void load()
}

function handlePageSizeChange(nextSize: number): void {
  pageSize.value = nextSize
  page.value = 1
  expandedId.value = null
  void load()
}

function toggleDetail(item: AuditLogItem): void {
  expandedId.value = expandedId.value === item.id ? null : item.id
}

function hasDetail(item: AuditLogItem): boolean {
  return item.detail !== null && item.detail !== undefined
}

function detailText(item: AuditLogItem): string {
  const value = prettyJson(item.detail)
  return value || '（空）'
}

watch(resultFilter, () => {
  page.value = 1
  expandedId.value = null
  void load()
})

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="page">
    <PageHeader
      title="审计日志"
      description="登录、二次验证、敏感设置、GitHub OAuth、仓库变更与批量审核等操作记录（敏感值不写入 detail）。"
    >
      <template #actions>
        <n-button :loading="refreshing" @click="load(true)">刷新</n-button>
      </template>
    </PageHeader>

    <div class="filter-bar filter-bar--card">
      <n-input
        v-model:value="actionInput"
        placeholder="按动作过滤，如 settings.update、repo.create"
        clearable
        class="filter-input"
        @keyup.enter="applyFilters"
      />
      <n-button type="primary" secondary @click="applyFilters">查询</n-button>
      <n-select v-model:value="resultFilter" :options="resultOptions" class="filter-select" />
      <n-button v-if="hasFilters || actionInput" quaternary @click="resetFilters">重置筛选</n-button>
    </div>

    <div v-if="loading" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载审计日志…</p>
    </div>

    <n-alert v-else-if="error && logs.length === 0" type="error" :bordered="false" title="加载审计日志失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="load()">重试</n-button>
      </div>
    </n-alert>

    <template v-else>
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-12">
        刷新审计日志失败：{{ error }}
      </n-alert>

      <p class="list-summary muted">共 {{ formatNumber(total) }} 条记录（最新在前）</p>

      <div v-if="logs.length === 0" class="empty-card">
        <p class="muted">暂无符合条件的审计日志。</p>
      </div>

      <div v-else class="table-card">
        <div class="table-wrap">
          <table class="data-table audit-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>IP</th>
                <th>动作</th>
                <th>目标</th>
                <th>结果</th>
                <th class="col-expand">详情</th>
              </tr>
            </thead>
            <tbody>
              <template v-for="item in logs" :key="item.id">
                <tr>
                  <td class="nowrap">{{ formatDateTime(item.ts) }}</td>
                  <td class="nowrap"><code v-if="item.ip" class="inline-code">{{ item.ip }}</code><span v-else class="muted">—</span></td>
                  <td><code class="inline-code">{{ item.action }}</code></td>
                  <td>{{ item.target || '—' }}</td>
                  <td>
                    <n-tag :type="item.result === 'success' ? 'success' : 'error'" size="small" :bordered="false">
                      {{ auditLogResultLabels[item.result] ?? item.result }}
                    </n-tag>
                  </td>
                  <td class="col-expand">
                    <n-button v-if="hasDetail(item)" text size="tiny" type="primary" @click="toggleDetail(item)">
                      {{ expandedId === item.id ? '收起' : '展开' }}
                    </n-button>
                    <span v-else class="muted">—</span>
                  </td>
                </tr>
                <tr v-if="expandedId === item.id" class="expand-row">
                  <td colspan="6">
                    <div class="audit-detail">
                      <div class="detail-item">
                        <span class="detail-label">记录 ID</span>
                        <span>#{{ item.id }} · 会话 {{ item.session_id || '—' }}</span>
                      </div>
                      <div class="detail-label">detail</div>
                      <pre class="code-block">{{ detailText(item) }}</pre>
                    </div>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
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
  </div>
</template>
