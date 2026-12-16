<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { NAlert, NButton, NCard, NSpin, NTag } from 'naive-ui'
import { statusApi } from '../api/endpoints'
import type { StatusResponse } from '../api/types'
import PageHeader from '../components/PageHeader.vue'
import RunTable from '../components/RunTable.vue'
import { useAppStore } from '../stores/app'
import { useNow } from '../composables/useNow'
import { errorText } from '../utils/feedback'
import { formatDateTime, formatNumber, formatRelative, formatTime } from '../utils/format'

const POLL_INTERVAL_MS = 15_000

const router = useRouter()
const app = useAppStore()
const now = useNow(10_000)

const status = ref<StatusResponse | null>(null)
const loading = ref(true)
const refreshing = ref(false)
const error = ref('')
const lastUpdatedAt = ref<number | null>(null)

let pollTimer: number | undefined
let requestSeq = 0

const schedulerLabel = computed(() => {
  const scheduler = status.value?.scheduler
  if (!scheduler) return '—'
  if (!scheduler.enabled) return '已停用'
  return scheduler.running ? '运行中' : '已启用，未运行'
})

const schedulerTagType = computed<'success' | 'warning' | 'default'>(() => {
  const scheduler = status.value?.scheduler
  if (!scheduler) return 'default'
  if (!scheduler.enabled) return 'default'
  return scheduler.running ? 'success' : 'warning'
})

const nextCheckAt = computed(() => status.value?.counts.next_check_at ?? null)

async function fetchStatus(manual = false): Promise<void> {
  const seq = ++requestSeq
  if (manual) refreshing.value = true
  try {
    const response = await statusApi.get()
    if (seq !== requestSeq) return
    status.value = response
    error.value = ''
    lastUpdatedAt.value = Date.now()
    app.setBackendVersion(response.version)
  } catch (caught) {
    if (seq !== requestSeq) return
    error.value = errorText(caught)
  } finally {
    if (seq === requestSeq) {
      loading.value = false
      refreshing.value = false
    }
  }
}

function stopPolling(): void {
  if (pollTimer !== undefined) {
    window.clearInterval(pollTimer)
    pollTimer = undefined
  }
}

function startPolling(): void {
  stopPolling()
  pollTimer = window.setInterval(() => {
    if (document.visibilityState === 'visible') void fetchStatus()
  }, POLL_INTERVAL_MS)
}

function handleVisibilityChange(): void {
  if (document.visibilityState === 'visible') {
    void fetchStatus()
    startPolling()
  } else {
    stopPolling()
  }
}

onMounted(() => {
  void fetchStatus()
  startPolling()
  document.addEventListener('visibilitychange', handleVisibilityChange)
})

onBeforeUnmount(() => {
  requestSeq += 1
  stopPolling()
  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<template>
  <div class="page">
    <PageHeader title="总览" description="查看监控服务运行状态、待审任务与最近抓取记录。每 15 秒自动刷新（页面可见时）。">
      <template #actions>
        <n-button :loading="refreshing" @click="fetchStatus(true)">刷新</n-button>
        <n-button type="primary" @click="router.push({ name: 'review' })">前往待审</n-button>
      </template>
    </PageHeader>

    <div v-if="loading && !status" class="center-state">
      <n-spin size="medium" />
      <p class="muted">正在加载运行状态…</p>
    </div>

    <n-alert v-else-if="error && !status" type="error" :bordered="false" title="加载状态失败">
      {{ error }}
      <div class="alert-actions">
        <n-button size="small" @click="fetchStatus(true)">重试</n-button>
      </div>
    </n-alert>

    <template v-else-if="status">
      <n-alert v-if="error" type="warning" :bordered="false" class="mb-16">
        后台刷新状态失败：{{ error }}（当前展示的是上次成功获取的数据）
      </n-alert>

      <div class="stat-grid">
        <router-link class="stat-card stat-card--link" :to="{ name: 'repos' }">
          <div class="stat-label">仓库数</div>
          <div class="stat-value">{{ formatNumber(status.counts.repos) }}</div>
          <div class="stat-sub">已启用 {{ status.counts.enabled_repos }} 个 · 共 {{ status.counts.releases }} 个版本</div>
        </router-link>

        <router-link class="stat-card stat-card--link" :to="{ name: 'review' }">
          <div class="stat-label">待审版本</div>
          <div class="stat-value" :class="{ 'text-warning': status.counts.pending_reviews > 0 }">
            {{ formatNumber(status.counts.pending_reviews) }}
          </div>
          <div class="stat-sub">草稿 {{ status.counts.draft_audits }} · 失败 {{ status.counts.failed_audits }}</div>
        </router-link>

        <div class="stat-card">
          <div class="stat-label">已通过</div>
          <div class="stat-value">{{ formatNumber(status.counts.approved) }}</div>
          <div class="stat-sub">通过审核后进入 changelog 与日报</div>
        </div>

        <router-link class="stat-card stat-card--link" :to="{ name: 'review', query: { status: 'failed' } }">
          <div class="stat-label">失败审核</div>
          <div class="stat-value" :class="{ 'text-danger': status.counts.failed_audits > 0 }">
            {{ formatNumber(status.counts.failed_audits) }}
          </div>
          <div class="stat-sub">检查 LLM 配置或重新审核</div>
        </router-link>

        <div class="stat-card">
          <div class="stat-label">下一检查时间</div>
          <div class="stat-value stat-value--small">
            {{ nextCheckAt ? formatTime(nextCheckAt) : '暂无计划' }}
          </div>
          <div class="stat-sub">
            <template v-if="nextCheckAt">
              {{ formatRelative(nextCheckAt, now) }} · {{ formatDateTime(nextCheckAt) }}
            </template>
            <template v-else>启用的仓库会在调度器下一次轮询时安排检查</template>
          </div>
        </div>

        <div class="stat-card">
          <div class="stat-label">调度器状态</div>
          <div class="stat-value stat-value--small">
            <n-tag :type="schedulerTagType" :bordered="false">{{ schedulerLabel }}</n-tag>
          </div>
          <div class="stat-sub">
            轮询 {{ status.scheduler.poll_seconds }} 秒 · 活跃抓取 {{ status.scheduler.active_fetch }} · 活跃审核
            {{ status.scheduler.active_llm }}
          </div>
        </div>
      </div>

      <div class="overview-grid">
        <n-card title="调度器与队列" size="small" :bordered="true">
          <div class="info-list">
            <div class="info-row">
              <span class="info-label">调度器</span>
              <span class="info-value">
                <n-tag :type="status.scheduler.enabled ? 'success' : 'default'" size="small" :bordered="false">
                  {{ status.scheduler.enabled ? '已启用' : '已停用' }}
                </n-tag>
                <n-tag :type="status.scheduler.running ? 'success' : 'warning'" size="small" :bordered="false">
                  {{ status.scheduler.running ? '运行中' : '未运行' }}
                </n-tag>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">上次轮询</span>
              <span class="info-value">{{ formatDateTime(status.scheduler.last_tick_at) }}</span>
            </div>
            <div class="info-row">
              <span class="info-label">队列（queued / running）</span>
              <span class="info-value">
                {{ status.scheduler.queue.queued }} / {{ status.scheduler.queue.running }}
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">待处理抓取 / 审核</span>
              <span class="info-value">
                {{ status.scheduler.queue.queued_fetch }} 个抓取 · {{ status.scheduler.queue.queued_llm }} 个审核
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">最近 24 小时失败任务</span>
              <span class="info-value" :class="{ 'text-danger': status.scheduler.queue.failed_last_24h > 0 }">
                {{ status.scheduler.queue.failed_last_24h }}
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">服务器时间</span>
              <span class="info-value">{{ formatDateTime(status.server_time) }}</span>
            </div>
          </div>
          <n-alert v-if="status.scheduler.last_error" type="error" :bordered="false" class="mt-12">
            调度器最近错误：{{ status.scheduler.last_error }}
          </n-alert>
        </n-card>

        <n-card title="配置与连接" size="small" :bordered="true">
          <div class="info-list">
            <div class="info-row">
              <span class="info-label">GitHub 授权</span>
              <span class="info-value tag-group">
                <n-tag :type="status.github.configured ? 'success' : 'default'" size="small" :bordered="false">
                  {{ status.github.configured ? '已配置' : '未配置' }}
                </n-tag>
                <n-tag :type="status.github.connected ? 'success' : 'default'" size="small" :bordered="false">
                  {{ status.github.connected ? '已连接' : '未连接' }}
                </n-tag>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">GitHub 账号</span>
              <span class="info-value">{{ status.github.login || '—' }}</span>
            </div>
            <div class="info-row">
              <span class="info-label">LLM</span>
              <span class="info-value tag-group">
                <n-tag :type="status.llm.configured ? 'success' : 'warning'" size="small" :bordered="false">
                  {{ status.llm.configured ? '已配置' : '未配置' }}
                </n-tag>
                <span>{{ status.llm.model || '未设置模型' }}</span>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">服务版本</span>
              <span class="info-value">
                后端 <code class="inline-code">v{{ status.version }}</code> · 前端
                <code class="inline-code">v{{ app.frontendVersion }}</code>
              </span>
            </div>
            <div class="info-row">
              <span class="info-label">最近刷新</span>
              <span class="info-value muted">
                {{ lastUpdatedAt ? formatDateTime(new Date(lastUpdatedAt).toISOString()) : '—' }}
              </span>
            </div>
          </div>
          <div class="card-footer-links">
            <router-link class="link" :to="{ name: 'settings' }">前往设置 / GitHub 授权</router-link>
          </div>
        </n-card>
      </div>

      <n-card title="最近运行" size="small" :bordered="true" class="mt-16">
        <template #header-extra>
          <router-link class="link" :to="{ name: 'runs' }">查看全部运行记录</router-link>
        </template>
        <RunTable :runs="status.recent_runs" :show-repo="true" empty-text="暂无运行记录" />
      </n-card>
    </template>
  </div>
</template>
