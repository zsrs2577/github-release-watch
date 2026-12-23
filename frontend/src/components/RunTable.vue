<script setup lang="ts">
import { computed, ref } from 'vue'
import { NAlert, NButton, NEmpty, NSpin } from 'naive-ui'
import { runsApi } from '../api/endpoints'
import type { Run } from '../api/types'
import RunStatusTag from './RunStatusTag.vue'
import { triggerLabels } from '../utils/labels'
import { errorText } from '../utils/feedback'
import { formatDateTime, formatNumber, formatRunDuration, formatTime, prettyJson, truncate } from '../utils/format'

const props = withDefaults(
  defineProps<{
    runs: Run[]
    showRepo?: boolean
    expandable?: boolean
    linkDetails?: boolean
    emptyText?: string
  }>(),
  {
    showRepo: true,
    expandable: false,
    linkDetails: false,
    emptyText: '暂无运行记录',
  },
)

const expandedId = ref<number | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const detail = ref<Run | null>(null)
const detailCache = new Map<number, Run>()
let requestToken = 0

const hasDetailColumn = computed(() => props.expandable || props.linkDetails)
const columnCount = computed(() => 9 + (props.showRepo ? 1 : 0) + (hasDetailColumn.value ? 1 : 0))

function triggerLabel(trigger: Run['trigger']): string {
  return triggerLabels[trigger] ?? trigger
}

async function toggle(runId: number): Promise<void> {
  if (expandedId.value === runId) {
    expandedId.value = null
    return
  }
  expandedId.value = runId
  detailError.value = ''
  const cached = detailCache.get(runId)
  if (cached) {
    detail.value = cached
    detailLoading.value = false
    return
  }
  detail.value = null
  detailLoading.value = true
  const token = ++requestToken
  try {
    const result = await runsApi.get(runId)
    detailCache.set(runId, result)
    if (token === requestToken && expandedId.value === runId) {
      detail.value = result
    }
  } catch (error) {
    if (token === requestToken && expandedId.value === runId) {
      detailError.value = errorText(error)
    }
  } finally {
    if (token === requestToken) detailLoading.value = false
  }
}

function hasMeta(run: Run): boolean {
  return run.meta !== null && run.meta !== undefined && Object.keys(run.meta).length > 0
}
</script>

<template>
  <div v-if="props.runs.length === 0" class="run-table-empty">
    <n-empty :description="props.emptyText" size="small" />
  </div>
  <div v-else class="table-wrap">
    <table class="data-table run-table">
      <thead>
        <tr>
          <th v-if="hasDetailColumn" class="col-expand">{{ props.linkDetails ? '详情' : '' }}</th>
          <th>开始时间</th>
          <th>耗时</th>
          <th v-if="props.showRepo">仓库</th>
          <th>触发</th>
          <th>状态</th>
          <th>路由</th>
          <th class="num">抓取</th>
          <th class="num">新增</th>
          <th class="num">延迟</th>
          <th>错误</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="run in props.runs" :key="run.id">
          <tr>
            <td v-if="hasDetailColumn" class="col-expand">
              <router-link
                v-if="props.linkDetails"
                class="link"
                :to="{ name: 'run-detail', params: { id: run.id } }"
              >
                查看
              </router-link>
              <n-button v-else text size="tiny" type="primary" @click="toggle(run.id)">
                {{ expandedId === run.id ? '收起' : '详情' }}
              </n-button>
            </td>
            <td>
              <div>{{ formatDateTime(run.started_at) }}</div>
              <div class="muted small">
                #{{ run.id }}
                <template v-if="run.finished_at">· 结束 {{ formatTime(run.finished_at) }}</template>
              </div>
            </td>
            <td class="nowrap">{{ formatRunDuration(run.started_at, run.finished_at) }}</td>
            <td v-if="props.showRepo">
              <router-link class="link" :to="{ name: 'repo-detail', params: { id: run.repo_id } }">
                {{ run.repo_name || `仓库 #${run.repo_id}` }}
              </router-link>
            </td>
            <td>{{ triggerLabel(run.trigger) }}</td>
            <td><run-status-tag :status="run.status" /></td>
            <td class="nowrap"><code v-if="run.route" class="inline-code">{{ run.route }}</code><span v-else>—</span></td>
            <td class="num">{{ formatNumber(run.fetched_count) }}</td>
            <td class="num">{{ formatNumber(run.new_count) }}</td>
            <td class="num">
              <span :class="{ 'text-warning': run.deferred_count > 0 }">{{ formatNumber(run.deferred_count) }}</span>
            </td>
            <td class="error-cell">
              <span v-if="run.error" :title="run.error" class="text-danger">{{ truncate(run.error, 36) }}</span>
              <span v-else class="muted">—</span>
            </td>
          </tr>
          <tr v-if="props.expandable && !props.linkDetails && expandedId === run.id" class="expand-row">
            <td :colspan="columnCount">
              <div class="run-detail">
                <div v-if="detailLoading" class="run-detail-loading">
                  <n-spin size="small" /> <span class="muted">正在加载任务详情…</span>
                </div>
                <n-alert v-else-if="detailError" type="error" :bordered="false">
                  加载运行详情失败：{{ detailError }}
                </n-alert>
                <template v-else-if="detail">
                  <div class="detail-grid">
                    <div class="detail-item">
                      <span class="detail-label">任务</span>
                      <span>#{{ detail.id }}（{{ detail.repo_name || `仓库 #${detail.repo_id}` }}）</span>
                    </div>
                    <div class="detail-item">
                      <span class="detail-label">触发 / 状态</span>
                      <span>{{ triggerLabel(detail.trigger) }} / <run-status-tag :status="detail.status" /></span>
                    </div>
                    <div class="detail-item">
                      <span class="detail-label">路由</span>
                      <code class="inline-code">{{ detail.route || '—' }}</code>
                    </div>
                    <div class="detail-item">
                      <span class="detail-label">开始</span>
                      <span>{{ formatDateTime(detail.started_at) }}</span>
                    </div>
                    <div class="detail-item">
                      <span class="detail-label">结束</span>
                      <span>{{ formatDateTime(detail.finished_at) }}</span>
                    </div>
                    <div class="detail-item">
                      <span class="detail-label">耗时</span>
                      <span>{{ formatRunDuration(detail.started_at, detail.finished_at) }}</span>
                    </div>
                    <div class="detail-item">
                      <span class="detail-label">数量</span>
                      <span>抓取 {{ detail.fetched_count }} · 新增 {{ detail.new_count }} · 延迟 {{ detail.deferred_count }}</span>
                    </div>
                  </div>
                  <div v-if="detail.error" class="detail-error">
                    <div class="detail-label">错误</div>
                    <pre class="code-block">{{ detail.error }}</pre>
                  </div>
                  <div v-if="hasMeta(detail)" class="detail-meta">
                    <div class="detail-label">meta</div>
                    <pre class="code-block">{{ prettyJson(detail.meta) }}</pre>
                  </div>
                  <div v-else class="muted small">该运行没有额外 meta 数据。</div>
                </template>
              </div>
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
</template>
